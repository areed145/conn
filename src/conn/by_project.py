"""One project at a time (areed145/relay#456): which there are, and which of them a row is part of.

A project is a namespace in Lattice and the sites whose things are in it. The pieces say which they have, and Conn joins what
they say and keeps no list of its own. An owner that takes ``project`` is asked for that one's rows, so that its limit counts
only those; what Conn puts together itself goes by the site it is about. What nobody places is in the node's own project, and
a row that says no site stays in all of them, so that nothing is ever in none.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterable
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .neighbors import Neighbors

Row = dict[str, Any]

# Who says which projects there are. The first to know a thing is believed: Dispatch counts the open cases, which is what a
# person has to do something about, and Sigint's alerts count where no case is open for them.
SAYS = {
    "dispatch": "/api/projects",
    "sigint": "/ops/projects",
    "helm": "/api/projects",
    "relay": "/api/projects",
    "seer": "/api/projects",
}
COUNTS = ("dispatch", "sigint")
# The lists that take ``project``. An owner that is too old for it gives every row, and those with a site are still sorted here.
TAKES = {
    ("dispatch", "/cases"),
    ("dispatch", "/work"),
    ("dispatch", "/queues"),
    ("dispatch", "/handovers"),
    ("dispatch", "/visits"),
    ("dispatch", "/visits/sites"),
    ("dispatch", "/api/on-call"),
    ("dispatch", "/api/processes"),
    ("helm", "/commands"),
    ("helm", "/holds"),
    ("relay", "/api/state"),
    ("seer", "/answers"),
    ("seer", "/drafts/lessons"),
    ("seer", "/methods"),
    ("sigint", "/ops/document-limits"),
}
WAIT = 2.0  # seconds: a piece that hangs doesn't hold up the others' panels
FRESH = 5.0  # seconds that an answer is used again: one look at the console reads many panels


@dataclass(frozen=True)
class Only:
    """The one project that is asked for."""

    name: str
    own: str
    names: frozenset[str]
    sites: dict[str, str]  # each site that a piece places, and its project

    def has_site(self, site: str) -> bool:
        return self.sites.get(site, self.own) == self.name

    def has_space(self, space: str) -> bool:
        return (space if space in self.names else self.own) == self.name

    def has(self, row: Row) -> bool:
        if row.get("project"):
            return self.has_space(str(row["project"]))
        return self.has_site(str(row["site"])) if row.get("site") else True

    def of(self, rows: Iterable[Row]) -> list[Row]:
        return [r for r in rows if self.has(r)]


class Projects:
    """What the pieces last said of their projects. One that doesn't answer has those it had, so that a restart of Dispatch
    doesn't put every project's rows on the screen."""

    def __init__(self) -> None:
        self._last: dict[str, list[Row]] = {}
        self._labels: dict[str, str] = {}
        self._at = -FRESH

    async def listed(self, n: Neighbors) -> list[Row]:
        """The node's own first: ``name``, ``label``, ``sites``, ``exercise``, ``own``, and how many are ``open`` and ``urgent``.
        ``label`` is what people call it, as Lattice has it. Empty when no piece here can say."""
        if monotonic() - self._at >= FRESH:
            await asyncio.gather(self._name(n), *(self._ask(n, piece) for piece in SAYS if n.has(piece)))
            self._at = monotonic()
        said = {p: self._last[p] for p in SAYS if p in self._last}
        rows = joined([*said.values()], [said[p] for p in COUNTS if p in said], n.cfg.site)
        return [{"name": r["name"], "label": self._labels.get(r["name"], r["name"]), **r} for r in rows]

    async def _name(self, n: Neighbors) -> None:
        """What Lattice calls each project. Until it has answered, and when it can't, they go by their names."""
        from .neighbors import NeighborError

        if not n.has("lattice"):
            return
        with contextlib.suppress(NeighborError, TimeoutError):
            async with asyncio.timeout(WAIT):
                spaces = (await n.get("lattice", "/api")).get("namespaces") or []
            self._labels = {s["name"]: str(s.get("label") or s["name"]) for s in spaces}

    async def _ask(self, n: Neighbors, piece: str) -> None:
        from .neighbors import NeighborError

        try:
            async with asyncio.timeout(WAIT):
                self._last[piece] = list(await n.get(piece, SAYS[piece]))
        except NeighborError as e:
            if e.status == 404:  # it is too old to say, also when it was newer before
                self._last.pop(piece, None)
        except TimeoutError:
            pass

    async def only(self, n: Neighbors, project: str | None) -> Neighbors:
        """The neighbors, asked about one project. All of them when none is named, or when no piece knows of any."""
        rows = await self.listed(n) if project else []
        if not project or not rows:
            return n
        own = next(r["name"] for r in rows if r["own"])
        return n.about(Only(project, own, frozenset(r["name"] for r in rows), {s: r["name"] for r in rows for s in r["sites"]}))


def joined(said: list[list[Row]], counted: list[list[Row]], site: str) -> list[Row]:
    """What several pieces say of the projects, as one list. The own project is the one that this node's site is in."""
    if not any(said):
        return []
    rows = [r for piece in said for r in piece]
    placed: dict[str, str] = {}
    for r in sorted(rows, key=lambda r: bool(r.get("own"))):  # "own" is also what a piece says of a site it knows nothing about
        for s in r.get("sites") or []:
            placed.setdefault(s, r["name"])
    first = next((r["name"] for r in rows if r.get("own")), rows[0]["name"])
    own = placed.get(site, first)
    out = []
    for name in dict.fromkeys([own, *(r["name"] for r in rows)]):
        # an alert opens a case, so the two are not added up
        of = [next((r for r in piece if r["name"] == name), {}) for piece in counted]
        out.append({
            "name": name,
            "sites": sorted(s for s, p in placed.items() if p == name),
            "exercise": name != own and any(r.get("exercise") is True for r in rows if r["name"] == name),
            "own": name == own,
            "open": next((r["open"] for r in of if r.get("open")), 0),
            "urgent": max((r.get("urgent") or 0 for r in of), default=0),
        })  # fmt: skip
    return out
