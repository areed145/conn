"""Every alarm on a screen: what a person can pick from to make one (areed145/relay#200), the alarms they made, and those a
site came with (areed145/conn#71).

Conn keeps none of it, not even a half-made one. What there is to watch comes from Lattice (which things) and Sigint (which
readings), who can hear from Dispatch, and the alarm that comes of it is two things with two owners: Sigint has the alarm, and
Dispatch the recipient rule that says who hears about it. Both go by the alarm's id. The alarms a site came with are Sigint's
too, and the page rules and triggers that tell people, or open a case, are Dispatch's standing rules. Whether the pieces of
Ops OS still run is Relay's to watch.
"""

from __future__ import annotations

import asyncio
import math
from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

FOUND = 40  # things listed for a search: more than that needs a better word
EVERY = 1000  # things of a namespace that are looked through when nothing is searched for
ASKED = 80  # of what a search found, how many are looked up to list each thing once
SLOW = 8.0  # seconds: Sigint reads all of its events to find the open ones
PATIENCE = 60.0  # seconds: noisy readings take Sigint a while to try, and a save waits for a run that is going on


async def things(n: Neighbors, q: str) -> list[dict[str, Any]]:
    """The things in Lattice that fit ``q``, in every namespace this Conn may read, those with it in their name first. Asked about
    one project, its own come before the others'. Without words they are what there is to chart in it, and what an alarm watches
    is first: see :func:`_sending` and :func:`_watched`."""
    spaces = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]
    here = {s for s in spaces if n.only is None or n.only.has_space(s)}
    words = q.lower().split()
    if not words and here:
        spaces = [s for s in spaces if s in here]
    most = FOUND * 5 if words else EVERY
    pages, sending, watched = await asyncio.gather(
        asyncio.gather(*(n.get("lattice", f"/api/ns/{quote(s, safe='')}/entities", q=q, limit=most) for s in spaces)),
        _nothing() if words else _sending(n),
        _nothing() if words else _watched(n),
    )
    rows = [
        {"id": e["id"], "name": e.get("name") or e["id"], "kind": e.get("kind"), "namespace": space}
        for space, page in zip(spaces, pages, strict=True)
        for e in page.get("entities") or []
    ]
    rows = [r for r in rows if r["id"] in sending or r["id"] in watched] or rows
    rows.sort(key=lambda r: (r["namespace"] not in here, not all(w in str(r["name"]).lower() for w in words),
                             r["id"] not in watched, len(str(r["name"])), str(r["name"])))  # fmt: skip
    if not n.cfg.watch:
        return rows[:FOUND]
    fits = {r["namespace"] for r in rows if r["kind"] in n.cfg.watch}
    others = [s for s in dict.fromkeys(r["namespace"] for r in rows) if s not in fits]
    free = {s for s, has in zip(others, await asyncio.gather(*(_has_kinds(n, s) for s in others)), strict=True) if not has}
    return await whole(n, [r for r in rows if r["namespace"] in free or r["kind"] in n.cfg.watch][:ASKED], free)


async def _nothing() -> set[str]:
    return set()


async def _sending(n: Neighbors) -> set[str]:
    """What sends numbers now, from Relay, so that a view doesn't open on something with nothing to draw. Empty when Relay can't
    say."""
    if not n.has("relay"):
        return set()
    try:
        state = await n.get("relay", "/api/state")
    except NeighborError:
        return set()
    return {e["entity"] for e in state if any(_number(v.get("value")) for v in (e.get("components") or {}).values())}


async def _watched(n: Neighbors) -> set[str]:
    """What an alarm watches, from Sigint: somebody thought it worth looking at. Empty when Sigint can't say."""
    if not n.has("sigint"):
        return set()
    try:
        return {a["entity"] for a in await n.get("sigint", "/ops/assets") if a.get("entity") and a.get("monitors")}
    except NeighborError:
        return set()


def _number(value: Any) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


async def _has_kinds(n: Neighbors, space: str) -> bool:
    """Whether a namespace has anything of a kind in ``watch``. One site's kinds say nothing about another's."""
    at = f"/api/ns/{quote(space, safe='')}/entities"
    return any([(await n.get("lattice", at, kind=k, limit=1)).get("entities") for k in n.cfg.watch])


async def whole(n: Neighbors, found: list[dict[str, Any]], free: set[str]) -> list[dict[str, Any]]:
    """Each thing of a kind in ``watch`` once, with the names of what it ``has``, so nobody has to know a thing from a part of
    it. A part stands for the thing it is part of, when that is of such a kind too. Other kinds, such as a room, aren't
    offered: they have nothing of their own to watch. In a namespace in ``free`` each is listed as it was found."""
    links: dict[tuple[str, str], tuple[list[dict[str, Any]], list[str]]] = {}

    async def look(row: dict[str, Any]) -> None:
        """What a row is part of, and the names of its parts."""
        at = f"/api/ns/{quote(row['namespace'], safe='')}/entities/{quote(row['id'], safe='')}/neighbors"
        try:
            got = await n.get("lattice", at, type="part_of")
        except NeighborError:
            got = {}  # it is still listed, as it was found
        known, me = {e["id"]: e for e in got.get("entities") or []}, got.get("root") or row["id"]
        pairs = [(r["from_entity"], r["to_entity"]) for r in got.get("relations") or []]
        links[row["namespace"], row["id"]] = (
            [known[b] for a, b in pairs if a == me and b in known],
            [str(known[a].get("name") or "") for a, b in pairs if b == me and a in known],
        )

    await asyncio.gather(*(look(r) for r in found if r["namespace"] not in free))
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in found:
        within, _ = links.setdefault((row["namespace"], row["id"]), ([], []))
        if up := next((e for e in within if e.get("kind") in n.cfg.watch), None):
            row = {"id": up["id"], "name": up.get("name") or up["id"], "kind": up["kind"], "namespace": row["namespace"]}
        out.setdefault((row["namespace"], row["id"]), row)
    await asyncio.gather(*(look(r) for key, r in out.items() if key not in links))
    return [r | {"has": own(str(r["name"]), links[key][1])} for key, r in out.items()][:FOUND]


def own(name: str, parts: list[str]) -> list[str]:
    """The parts by what they add to the thing's own name: "Temperature" for "Bedroom · Temperature" in the bedroom's sensor."""
    said = (p.removeprefix(name).lstrip(" ·-:") if p.startswith(name) else p.rsplit("/", 1)[-1] for p in parts)
    return sorted({s for s in said if s})


async def readings(n: Neighbors, entity: str, namespace: str | None) -> Any:
    """What Sigint can watch about a thing."""
    return await n.get("sigint", "/ops/readings", entity=entity, namespace=namespace)


async def pace(n: Neighbors) -> dict[str, Any]:
    """How often Sigint looks (``every``): how much later than its delay an alarm can come. Null when it isn't looking."""
    got = await n.get("sigint", "/ops/scheduler") or {}
    return {"every": got.get("every") if got.get("scheduler") in ("running", "failing") else None}


async def modes(n: Neighbors) -> Any:
    """Each site's operating mode and the names it has, as Sigint judges its alarms by. None from one older than modes."""
    try:
        return await n.get("sigint", "/ops/modes")
    except NeighborError as e:
        if e.status == 404:
            return []
        raise


async def thing_modes(n: Neighbors, entity: str | None, namespace: str | None) -> Any:
    """The same of each thing with a mode of its own, such as a well in workover, or only of the one an alarm on ``entity`` goes
    by: its own, or that of the nearest it is part of, with its ``name``. None from a Sigint older than those."""
    try:
        rows = await n.get("sigint", "/ops/modes/things", entity=entity, namespace=namespace)
        # a Sigint that can't tell the nearest gives them all, without names
        return rows if entity is None else [m for m in rows if m.get("name") or m.get("entity") == entity]
    except NeighborError as e:
        if e.status == 404:
            return []
        raise


async def hears(n: Neighbors, site: str) -> dict[str, Any]:
    """Who can be told about an alarm at ``site``: Dispatch's triggers that hear it, and every role with who holds it
    now. One that nobody holds at this hour can still be the right one."""
    triggers, roles = await asyncio.gather(
        n.get("dispatch", "/api/triggers", subject=f"sigint.{site}.alert.opened"), n.get("dispatch", "/api/on-call")
    )
    return {"site": site, "triggers": triggers, "roles": roles}


async def ask(n: Neighbors, errors: dict[str, str], owner: str, path: str, what: str) -> list[dict[str, Any]]:
    """A list from its owner, or none, and why in ``errors``, so nobody takes a short list for a whole one."""
    try:
        got: list[dict[str, Any]] = await n.get(owner, path)
        return got
    except NeighborError as e:
        errors.setdefault(owner, f"it is too old to list {what}" if e.status == 404 else str(e))
        return []


async def going_off(n: Neighbors) -> dict[str, Any]:
    """What Sigint has an open alert about and tells people of: its ``asset`` and ``monitor``, since when, and since when its site
    is silent (``stale``). An alarm that a person made has an asset of its own. Asked for apart from the lists: Sigint can take
    seconds over it, and the alarms show without it. When it can't say, ``going_off`` is null and ``error`` says why."""
    try:
        got = await n.call("sigint", "GET", "/ops/events", params={"open": "true"}, timeout=SLOW)
    except NeighborError as e:
        return {"going_off": None, "error": str(e)}
    # one that is held back, or on trial, tells nobody
    told = [e for e in got if e.get("open") and e.get("sent", True) and (not e.get("suppressed") or "until" in e["suppressed"])]
    now = [
        {"asset": e["asset"], "monitor": e.get("monitor"), "since": e.get("start"), "stale": e.get("stale_since")} for e in told
    ]
    return {"going_off": now, "error": None}


async def listing(n: Neighbors) -> dict[str, Any]:
    """Every alarm made one at a time, each with its recipient rule (null: its trigger's process says who hears). What one
    owner can't say is empty."""
    errors: dict[str, str] = {}
    alarms, told = await asyncio.gather(
        ask(n, errors, "sigint", "/ops/alarms", "alarms"),
        ask(n, errors, "dispatch", "/api/recipients", "who hears about an alarm"),
    )
    by_alarm = {r["alarm"]: r for r in told}
    rows = [{**a, "rule": by_alarm.get(a["id"])} for a in alarms]
    return {"alarms": n.only.of(rows) if n.only else rows, "errors": errors}


async def came_with(n: Neighbors) -> dict[str, Any]:
    """What else can reach a person: the alarms a site came with (``site``), Dispatch's standing rules (``rules``), and Relay's
    watches on the pieces themselves (``pieces``)."""
    errors: dict[str, str] = {}

    async def watches() -> list[dict[str, Any]]:
        return await ask(n, errors, "relay", "/api/pieces", "what it watches") if n.has("relay") else []

    site, rules, pieces = await asyncio.gather(
        ask(n, errors, "sigint", "/ops/site-alarms", "all of its alarms"),
        ask(n, errors, "dispatch", "/api/standing-rules", "its page rules and triggers"),
        watches(),
    )
    if n.only:  # but Relay's watches are on the pieces, which work every project
        site, rules = n.only.of(site), n.only.of(rules)
    return {"site": site, "rules": rules, "pieces": pieces, "errors": errors}


async def one(n: Neighbors, alarm_id: str) -> dict[str, Any]:
    """One alarm and its recipient rule."""
    got = await n.get("sigint", f"/ops/alarms/{quote(alarm_id, safe='')}")
    errors: dict[str, str] = {}
    rule = None
    try:
        rule = await n.get("dispatch", f"/api/recipients/{quote(alarm_id, safe='')}")
    except NeighborError as e:
        if e.status != 404:
            errors["dispatch"] = str(e)
    return {"alarm": got, "rule": rule, "errors": errors}


async def rule_of(n: Neighbors, alarm_id: str) -> dict[str, Any]:
    """The recipient rule under an alarm's id, whether or not Sigint has that alarm: one can be left behind."""
    try:
        return {"rule": await n.get("dispatch", f"/api/recipients/{quote(alarm_id, safe='')}")}
    except NeighborError as e:
        if e.status != 404:
            raise
        return {"rule": None}


async def attempt(n: Neighbors, alarm: dict[str, Any], since: str) -> Any:
    """When an alarm that isn't saved would have gone off, as Sigint works it out. Nothing is saved or sent."""
    return await n.call("sigint", "POST", "/ops/alarms/try", params={"since": since}, json=alarm, timeout=PATIENCE)
