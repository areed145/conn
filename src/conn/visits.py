"""Who is out at a place, as people said it (areed145/relay#577): the list, who is where a case is, and the places to pick from.

Dispatch keeps the visits, reminds whoever is due and opens a case for a check-in that was missed. Conn shows what it answers
and forwards what a person says. Nobody is looked for: a list with nobody on it means that nobody said so.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from .by_project import Projects
from .neighbors import NeighborError, Neighbors

FOUND = 12  # places a search gives


async def _ask(n: Neighbors, path: str) -> Any:
    """What Dispatch says. None from one that is too old to keep visits."""
    try:
        return await n.get("dispatch", path)
    except NeighborError as e:
        if e.status == 404:
            return None
        raise


async def listing(n: Neighbors) -> dict[str, Any]:
    """Who is out now, whose check-in is due first before the others, and the ``sites`` that keep visits. Both are null from a
    Dispatch that is too old."""
    from .panels import real_first  # it lists the panel here among its own

    if not n.has("dispatch"):
        return {"visits": None, "sites": None}
    visits, sites = await asyncio.gather(_ask(n, "/visits"), _ask(n, "/visits/sites"))
    return {"visits": None if visits is None else real_first(visits), "sites": sites}


async def at_case(n: Neighbors, case_id: str, errors: dict[str, str]) -> dict[str, Any] | None:
    """Who said that they are where a case is, and why there may be more. None where no site keeps it."""
    try:
        got = await _ask(n, f"/cases/{quote(case_id, safe='')}/visits")
    except NeighborError as e:  # somebody may be in there: not knowing is said, and never taken for nobody
        errors["dispatch"] = str(e)
        return {"kept": True, "visits": [], "unsure": f"Dispatch can't say: {e}"}
    return dict(got) if got and (got.get("kept") or got.get("visits")) else None


async def places(n: Neighbors, known: Projects, q: str, site: str) -> list[dict[str, Any]]:
    """The things in Lattice that fit ``q``, in the project of ``site``, those with it in their name first."""
    of = next((p["name"] for p in await known.listed(n) if site in p["sites"]), None)
    n = await known.only(n, of)
    spaces = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]
    if n.only:
        spaces = [s for s in spaces if n.only.has_space(s)]
    pages = await asyncio.gather(
        *(n.get("lattice", f"/api/ns/{quote(s, safe='')}/entities", q=q, limit=FOUND * 5) for s in spaces)
    )
    rows = [{"id": e["id"], "name": str(e.get("name") or e["id"]), "kind": e.get("kind")}
            for page in pages for e in page.get("entities") or []]  # fmt: skip
    words = q.lower().split()
    rows.sort(key=lambda r: (not all(w in r["name"].lower() for w in words), len(r["name"]), r["name"]))
    return rows[:FOUND]


class Out:
    """Who said that they are out at a place, whose check-in is due first before the others."""

    name, title, needs = "visits", "Who is out", "dispatch"
    columns = ["person", "place_name", "due", "check_in", "until", "site"]
    watches = ["work.*.visit.>", "work.*.case.>"]

    async def rows(self, n: Neighbors, viewer: str) -> list[dict[str, Any]]:
        from .panels import EXERCISE

        return [
            v | {"person": f"{EXERCISE if v.get('exercise') else ''}{v['person']}",
                 "check_in": "missed" if v.get("missed") else "late" if v.get("late") else None}
            for v in (await listing(n))["visits"] or []
        ]  # fmt: skip
