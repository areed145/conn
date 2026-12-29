"""Notes and reminders (areed145/relay#580): what a person noticed, on a case, a thing or the shift.

Dispatch keeps them, reminds whoever has them, and gives them to the next person with a shift. Conn lists what it answers.
"""

from __future__ import annotations

from typing import Any

from .neighbors import NeighborError, Neighbors


async def listing(n: Neighbors, viewer: str, entity: str | None = None) -> list[dict[str, Any]] | None:
    """The viewer's notes that aren't done, newest first, or everyone's about the thing ``entity``. None
    from a Dispatch that is too old to keep any."""
    try:
        return list(await n.get("dispatch", "/notes", **({"entity": entity} if entity else {"for": viewer})))
    except NeighborError as e:
        if e.status == 404:
            return None
        raise


class Notes:
    """The viewer's own notes: those that remind them first, the soonest at the top."""

    name, title, needs = "notes", "Notes", "dispatch"
    columns = ["text", "remind", "about", "by"]
    watches = ["work.*.note.>", "work.*.handover.accepted", "work.*.case.closed"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        rows = [r | {"about": r.get("case_title") or r.get("entity_name")} for r in await listing(n, viewer) or []]
        ahead = [r for r in rows if r.get("remind") and not r.get("reminded")]
        return sorted(ahead, key=lambda r: str(r["remind"])) + [r for r in rows if r not in ahead]
