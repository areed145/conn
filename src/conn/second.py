"""A second person before an important alarm is turned off (areed145/relay#748).

Sigint keeps the list of alarms that take two people, the changes that wait for the second one, and who weakened what until
when. Conn shows them beside the commands that wait for approval, and forwards a person's yes or no.
"""

from __future__ import annotations

import asyncio
from typing import Any

from .alarm_words import readable, site_title
from .neighbors import NeighborError, Neighbors

Row = dict[str, Any]
WORDS = {"low": "low limit", "high": "high limit", "on_delay": "delay", "silent_after": "silent after", "horizon": "looks ahead",
         "summary": "text"}  # fmt: skip


def called(alarms: list[Row]) -> dict[str, str]:
    """What the lists call each alarm a site came with, by its id. Sigint names one that no record words by its monitor."""
    return {g["id"]: readable(lambda g=g: site_title(g), str(g["id"])) for g in alarms}  # type: ignore[misc]


def title(w: Row, names: dict[str, str] | None = None) -> str:
    """What a change that waits would do, in words."""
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


async def listing(n: Neighbors, entity: str | None = None) -> Row:
    """``waiting``, the changes that somebody else has to agree to, and ``weakened``, the alarms that take two people and are off
    or looser now, each with who, why and until when. Only those about the thing ``entity``, when given. Both are empty
    without such a list, and null from a Sigint that is too old to have one."""
    errors: dict[str, str] = {}

    async def ask(path: str) -> list[Row] | None:
        try:
            return list(await n.get("sigint", path))
        except NeighborError as e:
            if e.status != 404:
                errors["sigint"] = str(e)
            return None

    if not n.has("sigint"):
        return {"waiting": None, "weakened": None, "errors": errors}
    waiting, alarms = await asyncio.gather(ask("/ops/waiting-changes"), ask("/ops/site-alarms"))
    names = called(alarms or [])
    if waiting is not None:
        rows = n.only.of(waiting) if n.only else waiting
        waiting = [w | {"title": title(w, names)} for w in rows
                   if entity is None or any(a.get("entity") == entity for a in w.get("alarms") or [])]  # fmt: skip
    weakened = None
    if waiting is not None and alarms is not None:
        weak = [g for g in alarms if g.get("second_person") and g.get("weakened") and entity in (None, g.get("entity"))]
        weakened = [{k: g.get(k) for k in ("id", "name", "entity", "site", "priority", "weakened")}
                    | {"title": names[g["id"]]}
                    for g in (n.only.of(weak) if n.only else weak)]  # fmt: skip
    return {"waiting": waiting, "weakened": weakened, "errors": errors}


class Changes:
    """The changes to alarms that wait for a second person. It goes along with the commands that wait, without being listed in
    the config, and the web page shows it only while something waits."""

    name, title, needs = "changes", "Alarm changes waiting", "sigint"
    columns = ["title", "by", "why", "until", "lapses", "needs"]
    watches = ["sigint.*.alarm_change.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[Row]:
        try:
            found = list(await n.get("sigint", "/ops/waiting-changes"))
            names = called(await n.get("sigint", "/ops/site-alarms")) if found else {}
            return [w | {"title": title(w, names)} for w in found]
        except NeighborError as e:
            if e.status == 404:  # a Sigint older than this
                return []
            raise


def with_changes(panels: list[str], sigint: bool) -> list[str]:
    """The panels of the config, with the changes that wait after the commands that do."""
    if not sigint or "commands" not in panels or Changes.name in panels:
        return panels
    at = panels.index("commands") + 1
    return [*panels[:at], Changes.name, *panels[at:]]
