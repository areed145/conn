"""Making an alarm on a screen (areed145/relay#200): what a person can pick from, and the alarms they made.

Conn keeps none of it, not even a half-made one. What there is to watch comes from Lattice (which things) and Sigint (which
readings), who can hear from Dispatch, and the alarm that comes of it is two things with two owners: Sigint has the alarm, and
Dispatch the recipient rule that says who hears about it. Both go by the alarm's id.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

FOUND = 40  # things listed for a search: more than that needs a better word
PATIENCE = 60.0  # seconds: noisy readings take Sigint a while to try, and a save waits for a run that is going on


async def things(n: Neighbors, q: str) -> list[dict[str, Any]]:
    """The things in Lattice that fit ``q``, in every namespace this Conn may read, those with it in their name first."""
    spaces = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]
    pages = await asyncio.gather(
        *(n.get("lattice", f"/api/ns/{quote(s, safe='')}/entities", q=q, limit=FOUND * 5) for s in spaces)
    )
    rows = [
        {"id": e["id"], "name": e.get("name") or e["id"], "kind": e.get("kind"), "namespace": space}
        for space, page in zip(spaces, pages, strict=True)
        for e in page.get("entities") or []
    ]
    words = q.lower().split()
    rows.sort(key=lambda r: (not all(w in str(r["name"]).lower() for w in words), len(str(r["name"])), str(r["name"])))
    return rows[:FOUND]


async def readings(n: Neighbors, entity: str, namespace: str | None) -> Any:
    """What Sigint can watch about a thing."""
    return await n.get("sigint", "/ops/readings", entity=entity, namespace=namespace)


async def modes(n: Neighbors) -> Any:
    """Each site's operating mode and the names it has, as Sigint judges its alarms by. None from one older than modes."""
    try:
        return await n.get("sigint", "/ops/modes")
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


async def listing(n: Neighbors) -> dict[str, Any]:
    """Every alarm made one at a time, each with its recipient rule (null: its trigger's process says who hears). Without
    Dispatch they still show, and ``errors`` says why nobody is named."""
    errors: dict[str, str] = {}

    async def rules() -> dict[str, Any]:
        try:
            return {r["alarm"]: r for r in await n.get("dispatch", "/api/recipients")}
        except NeighborError as e:
            errors["dispatch"] = str(e)
            return {}

    alarms, by_alarm = await asyncio.gather(n.get("sigint", "/ops/alarms"), rules())
    return {"alarms": [{**a, "rule": by_alarm.get(a["id"])} for a in alarms], "errors": errors}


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


async def attempt(n: Neighbors, alarm: dict[str, Any], since: str) -> Any:
    """When an alarm that isn't saved would have gone off, as Sigint works it out. Nothing is saved or sent."""
    return await n.call("sigint", "POST", "/ops/alarms/try", params={"since": since}, json=alarm, timeout=PATIENCE)
