"""A second person before an important alarm is turned off (areed145/relay#748).

Sigint keeps the alarms that take two people, Dispatch the rules, the workflows and the shelving, and Helm its policies: each has
its list, the changes that wait for the second person, and who weakened what until when. Conn shows them beside the commands that
wait for approval, and forwards a person's yes or no to the one whose change it is.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from .actions import CHANGES
from .alarm_words import readable, rule_tag, site_title, wordy
from .neighbors import NeighborError, Neighbors, Partly

Row = dict[str, Any]
SOON = 2.0  # seconds
AGAIN = 300.0  # seconds before one that lists nothing is asked for all of its alarms or rules again: they can be hundreds
WORDS = {"low": "low limit", "high": "high limit", "on_delay": "delay", "silent_after": "silent after", "horizon": "looks ahead",
         "summary": "text"}  # fmt: skip


def called(alarms: list[Row]) -> dict[str, str]:
    """What the lists call each alarm a site came with, by its id. Sigint names one that no record words by its monitor."""
    return {g["id"]: readable(lambda g=g: site_title(g), str(g["id"])) for g in alarms}  # type: ignore[misc]


def title(w: Row, names: dict[str, str] | None = None) -> str:
    """What a change that waits would do, in words. Dispatch and Helm have their own, and Sigint's is worded here."""
    if w.get("owner") not in (None, "sigint"):
        said, does = str(w.get("title") or w.get("target")), w.get("does") or []
        return f"{said.partition(':')[0]}: {'; '.join(does)}" if len(does) > 3 else said  # Helm's own stops at three
    change, what = (w.get("change") or {}), w.get("what")
    alarms = [(names or {}).get(a.get("id", "")) or str(a.get("name") or a.get("id")) for a in w.get("alarms") or []]
    named = ", ".join(alarms[:3]) + (f" and {len(alarms) - 3} more" if len(alarms) > 3 else "") or str(w.get("target"))
    if what == "setup":
        return f"{'Remove' if w.get('takes_away') else 'Change'} the setup of {w.get('target')}, which weakens {named}"
    if what == "alarm":
        return f"{'Remove' if w.get('takes_away') else 'Change'} the alarm {named}"
    if change.get("on") is False:
        return f"Turn off {named}"
    sets = ", ".join(f"{WORDS[k]} {x}" for k, x in change.items() if k in WORDS and k != "summary" and x is not None)
    return f"Loosen {named}" + (f": {sets}" if sets else "")


async def _asks(n: Neighbors, owner: str, within: float | None = None) -> tuple[list[Row], str | None]:
    """What waits at one piece, each with its ``owner``, and why it can't be told. One that is older than this, or was never seen
    to have any, misses nothing."""
    if not n.has(owner):
        return [], None
    lists = n.lists[owner]
    try:
        async with asyncio.timeout(within):
            rows = [dict(w) | {"owner": owner} for w in await n.get(owner, CHANGES[owner])]
    except TimeoutError:
        return [], f"{owner} did not answer in time" if lists.some else None
    except NeighborError as e:
        lists.old = e.status == 404
        return [], str(e) if not lists.old and lists.some else None
    lists.some, lists.old = lists.some or bool(rows), False
    return rows, None


async def _waiting(n: Neighbors, within: float | None = None) -> tuple[list[Row], dict[str, str]]:
    got = await asyncio.gather(*(_asks(n, x, within) for x in CHANGES))
    return [w for rows, _ in got for w in rows], {x: e for x, (_, e) in zip(CHANGES, got, strict=True) if e}


async def _listed(n: Neighbors, owner: str, path: str, waits: bool) -> tuple[list[Row] | None, str | None]:
    """All of a piece's alarms or rules, if it has any on a list or may have by now. None when they can't be read."""
    lists = n.lists[owner]
    if lists.old:
        return None, None
    if not n.has(owner) or not (waits or lists.some or time.monotonic() >= lists.ask_at):
        return [], None
    try:
        rows = list(await n.get(owner, path))
    except NeighborError as e:
        return None, str(e) if waits or lists.some else None
    lists.some = waits or any(g.get("second_person") for g in rows)
    lists.ask_at = time.monotonic() + AGAIN
    return rows, None


async def listing(n: Neighbors, entity: str | None = None) -> Row:
    """``waiting``, the changes that somebody else has to agree to, and ``weakened``, the alarms and rules that take two people
    and are off or looser now, each with who, why and until when. Only those about the thing ``entity``, when given: a rule is
    about none. Both are empty without such a list, and ``weakened`` is null where Sigint can't say. What a piece can't say is an
    error only where it is known to list some: elsewhere nothing is missing."""
    rows, errors = await _waiting(n)
    has = {w["owner"] for w in rows}
    (alarms, why), (rules, no_rules) = await asyncio.gather(
        _listed(n, "sigint", "/ops/site-alarms", "sigint" in has),
        _listed(n, "dispatch", "/api/standing-rules", "dispatch" in has) if entity is None else _nothing())  # fmt: skip
    errors |= {k: e for k, e in (("sigint", why), ("dispatch", no_rules)) if e}
    names = called(alarms or [])
    waiting = [w | {"title": title(w, names)} for w in (n.only.of(rows) if n.only else rows)
               if entity is None or any(a.get("entity") == entity for a in w.get("alarms") or [])]  # fmt: skip
    weak = [g for g in alarms or [] if g.get("second_person") and g.get("weakened") and entity in (None, g.get("entity"))]
    weakened = [{k: g.get(k) for k in ("id", "name", "entity", "site", "priority", "weakened")}
                | {"kind": "alarm", "title": names[g["id"]]} for g in weak]  # fmt: skip
    weakened += [{k: r.get(k) for k in ("id", "name", "site")} | {"kind": "rule", "title": wordy(r["name"]),
                  "weakened": rule_tag(r)} for r in rules or [] if r.get("second_person") and r.get("weakened")]  # fmt: skip
    shown = n.only.of(weakened) if n.only else weakened
    return {"waiting": waiting, "weakened": None if alarms is None and not shown else shown, "errors": errors}


async def _nothing() -> tuple[list[Row], None]:
    return [], None


async def on_the_map(n: Neighbors) -> list[Row]:
    """What waits, for a screen that doesn't wait for its owners: it has plenty without this."""
    found, errors = await _waiting(n, SOON)
    rows = [w | {"title": title(w)} for w in found]
    if errors:
        raise Partly("; ".join(errors.values()), rows)
    return rows


class Changes:
    """The changes that wait for a second person, whoever's they are. It goes along with the commands that wait, without being
    listed in the config, and the web page shows it only while something waits."""

    name, title, needs = "changes", "Waiting for a second person", None
    columns = ["title", "by", "why", "until", "lapses", "needs"]
    watches = ["sigint.*.alarm_change.>", "work.*.change.>", "control.*.setup_change.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[Row]:
        found, errors = await _waiting(n)
        try:
            names = called(await n.get("sigint", "/ops/site-alarms")) if any(w["owner"] == "sigint" for w in found) else {}
        except NeighborError:  # Sigint's own name for it says enough
            names = {}
        rows = [w | {"title": title(w, names)} for w in found]
        if errors:
            raise Partly("; ".join(errors.values()), rows)
        return rows


def with_changes(panels: list[str], n: Neighbors) -> list[str]:
    """The panels of the config, with the changes that wait after the commands that do."""
    if "commands" not in panels or Changes.name in panels or not any(n.has(x) for x in CHANGES):
        return panels
    at = panels.index("commands") + 1
    return [*panels[:at], Changes.name, *panels[at:]]
