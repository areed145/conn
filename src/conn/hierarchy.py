"""Where things are, with their last values: Lattice's hierarchies opened a level at a time, and Relay's last value of each
thing in them (areed145/conn#54).

Lattice says what is under what, and Relay how good a value is and when it expired. Conn joins the two by Lattice id, and
keeps neither. The rows are flat and in the order they are drawn, each with its ``depth``, so every screen draws the same.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any
from urllib.parse import quote

from .names import WAIT, spaces
from .neighbors import NeighborError, Neighbors, Partly
from .panels import components

Row = dict[str, Any]

DEPTH, WIDTH = 12, 1000  # the most Lattice gives in one answer: levels down, and things under each
# How a thing with several values is counted: by the one that most needs a look. It has gone without news only when all have.
WORST = ("bad", "uncertain", "good", "stale")
NONE = "none"  # it is of a kind that sends values, and has none


async def _trees(n: Neighbors, space: str) -> list[tuple[Row, Row]]:
    """The hierarchies of a namespace that say where things are and have something in them, each with its tree from the tops
    down: those the config names, in its order, or every one. So does a namespace with nothing in those: one site's names say
    nothing about another's. Of every one, the one Lattice calls physical is first: it says what is part of what, and the others
    are ways to look at it, such as a person's route. One from before it said so has those first where a thing has one parent."""
    at = f"/api/ns/{quote(space, safe='')}/hierarchies"
    whole, wanted = {"depth": DEPTH, "limit": WIDTH}, n.cfg.hierarchies
    if not wanted:
        try:
            tree = await n.get("lattice", f"{at}/-/tree", **whole)  # the only one there is
            return [({"name": tree.get("hierarchy")} | tree, tree)] if tree["roots"] else []
        except NeighborError as e:
            if e.status != 400:
                raise
    there = (await n.get("lattice", at))["hierarchies"]
    named = [h for x in wanted for h in there if h["name"] == x]
    others = sorted((h for h in there if h not in named), key=lambda h: (not h.get("physical"), h.get("single_parent") is False))
    for some in (named, others):
        trees = await asyncio.gather(*(n.get("lattice", f"{at}/{quote(h['name'], safe='')}/tree", **whole) for h in some))
        if found := [(h, t) for h, t in zip(some, trees, strict=True) if t["roots"]]:
            return found
    return []


async def last_values(n: Neighbors) -> dict[str, list[Row]]:
    """Relay's last values by Lattice id. One past its expiry is still the last there was, with the quality ``stale``."""
    out: dict[str, list[Row]] = {}
    for e in await n.get("relay", "/api/state"):
        expired = [v | {"quality": "stale", "why": None} for v in components([e | {"components": e.get("stale")}])]
        out.setdefault(e["entity"], []).extend(components([e]) + expired)
    return out


class _Tree:
    """One hierarchy, by id. A thing with two parents is under both, and counted once in whatever holds both."""

    def __init__(self, tree: Row, values: dict[str, list[Row]] | None) -> None:
        self.kinds = tree.get("kind_info") or {}
        self.under: dict[str, list[Row]] = {}
        self.more: dict[str, int] = {}
        self.kind: dict[str, str] = {}
        todo = list(tree["roots"])
        for x in todo:  # grows as it goes
            self.kind[x["id"]] = x["kind"]
            if not x.get("seen"):  # Lattice opens a thing once, where it comes first
                self.under[x["id"]] = x.get("children") or []
                self.more[x["id"]] = x.get("more") or 0
                todo += self.under[x["id"]]
        self.values = values or {}
        self.known = values is not None
        self.senders: set[str] = set()  # the kinds that send values, in any hierarchy: rows() fills it in
        self.readings: dict[str, dict[str, str]] = {}  # a thing's own, each with its quality, where they aren't in this tree

    def read_from(self, physical: _Tree) -> None:
        """What flows to what has the wells and not their readings, so those come from where they are part of the well, all the
        way down. What is in this tree itself, such as a jacket under a field, has its own."""
        for i in self.kind:
            inside = [x["id"] for x in physical.under.get(i, []) if x["id"] not in self.kind]
            for thing in inside:  # grows as it goes
                inside += [x["id"] for x in physical.under.get(thing, []) if x["id"] not in self.kind and x["id"] not in inside]
            if got := {x: q for x in inside if (q := physical.quality(x))}:
                self.readings[i] = got

    def holds(self, i: str) -> bool:
        return bool(self.under.get(i) or self.more.get(i))

    def quality(self, i: str) -> str | None:
        """How a thing's last value is; ``none`` when it has none and its kind sends them; null when it isn't expected to."""
        if got := {str(v["quality"]) for v in self.values.get(i, [])}:
            return next((q for q in WORST if q in got), "uncertain")
        sends = self.kind[i] in self.senders or not self.senders
        return NONE if self.known and sends and not self.holds(i) and i not in self.readings else None

    def counts(self, i: str) -> dict[str, int]:
        """How many things there are under this one, by the quality of their last value, and its own readings from elsewhere."""
        seen, todo = {i}, [i]
        for x in todo:
            for child in self.under.get(x, []):
                if child["id"] not in seen:
                    seen.add(child["id"])
                    todo.append(child["id"])
        readings = {x: q for thing in seen for x, q in self.readings.get(thing, {}).items()}
        return dict(Counter([*(q for x in seen - {i} if (q := self.quality(x))), *readings.values()]))


async def inside(n: Neighbors, i: str) -> int | None:
    """How many things there are in a thing, all the way down: what a hold for work on it stops too. None when that can't be
    said for sure, or not soon enough: nobody should wait for a number to stop a command. Helm goes by one hierarchy, and Conn
    doesn't know which, so where two that the config names have different things in it there is no number. A namespace with none
    of those goes by its only one, or by the one Lattice calls physical."""
    if not n.has("lattice"):
        return None

    async def under(at: str, **ask: str) -> set[str] | None:
        try:
            tree = _Tree(await n.get("lattice", at, depth=DEPTH, limit=WIDTH, **ask), None)
        except NeighborError as e:
            if e.status == 404:  # this namespace has no such hierarchy
                return None
            raise
        if any(tree.more.values()):
            raise LookupError("Lattice didn't list all of them")
        return set(tree.kind) - {i}

    async def own(space: str, at: str) -> set[str] | None:
        try:
            return await under(at)  # the only one that its namespace has
        except NeighborError as e:
            if e.status != 400:
                raise
        there = (await n.get("lattice", f"/api/ns/{quote(space, safe='')}/hierarchies"))["hierarchies"]
        physical = next((h["name"] for h in there if h.get("physical")), None)
        return await under(at, hierarchy=physical) if physical else None

    try:
        async with asyncio.timeout(WAIT):
            space = (await spaces(n, [i]))[i]
            at = f"/api/ns/{quote(space, safe='')}/entities/{quote(i, safe='')}/tree"
            found = [x for x in await asyncio.gather(*(under(at, hierarchy=h) for h in n.cfg.hierarchies)) if x is not None]
            if not found and (one := await own(space, at)) is not None:
                found = [one]
    except (NeighborError, LookupError, TypeError, AttributeError, TimeoutError):
        return None
    return len(found[0]) if found and all(x == found[0] for x in found) else None


async def contents(n: Neighbors, i: str) -> tuple[str | None, list[str]]:
    """The namespace a thing is in, and the things in it, all the way down in any of its namespace's hierarchies that contain, the
    nearest first. As far as Lattice says soon enough: what is known of the thing itself doesn't wait for it."""
    space: str | None = None
    if not n.has("lattice"):
        return space, []
    try:
        async with asyncio.timeout(WAIT):
            space = (await spaces(n, [i]))[i]
            at = f"/api/ns/{quote(space, safe='')}"
            there = (await n.get("lattice", f"{at}/hierarchies"))["hierarchies"]
            names = [h["name"] for h in there if h.get("contains") is not False]  # else it only flows to it, say
            tree = f"{at}/entities/{quote(i, safe='')}/tree"
            whole = {"depth": DEPTH, "limit": WIDTH}
            trees = [_Tree(t, None) for t in await asyncio.gather(*(n.get("lattice", tree, hierarchy=h, **whole) for h in names))]
    except (NeighborError, LookupError, TypeError, AttributeError, TimeoutError):
        return space, []
    return space, [x for x in dict.fromkeys(x for t in trees for x in t.kind) if x != i]


def says(counts: dict[str, int]) -> str:
    """``41 with a value, 1 bad, 2 no news, 3 no value yet``."""
    live = sum(counts.get(q, 0) for q in ("good", "uncertain", "bad"))
    parts = [(live, "with a value"), (counts.get("bad", 0), "bad"), (counts.get("uncertain", 0), "uncertain"),
             (counts.get("stale", 0), "no news"), (counts.get(NONE, 0), "no value yet")]  # fmt: skip
    return ", ".join(f"{n} {what}" for n, what in parts if n)


def _rows(tree: _Tree, tops: list[Row], opened: set[str] | None) -> list[Row]:
    out: list[Row] = []

    sites = {str(x.get("name") or "").rpartition("/")[0] for x in tops}  # "field" when every top is such as "field/Sales"
    site = next(iter(sites)) if len(sites) == 1 else ""

    def add(x: Row, above: tuple[str, ...], top: str) -> None:
        i, name = x["id"], str(x.get("name") or x["id"])
        name = name.removeprefix(f"{site}/") if site else name
        head, _, rest = name.partition("/")
        if above and head and rest and head.lower() in top.split():  # "lake/Garage", when it is under Lake or Lake House
            name = rest
        holds, values = tree.holds(i) and i not in above, tree.values.get(i, [])
        shut = not holds or (bool(above) if opened is None else i not in opened)
        counts = tree.counts(i) if holds or i in tree.readings else {}
        own = ", ".join(f"{v['component']} {v['value']}" if len(values) > 1 else str(v["value"]) for v in values)
        quality = tree.quality(i)
        # when it came: the newest of those that made it this good or bad
        newest = min((v for v in values if v["quality"] == quality), key=lambda v: v.get("age_s") or 0, default={})
        out.append({
            "place": "/".join((*above, i)), "id": i, "name": name, "depth": len(above), "open": not shut if holds else None,
            "kind": (tree.kinds.get(x["kind"]) or {}).get("label") or x["kind"],
            "value": "; ".join(x for x in (own, says(counts)) if x), "quality": quality,
            "time": newest.get("time"), "age_s": newest.get("age_s"), "why": newest.get("why"),
            "values": values, "counts": counts,
        })  # fmt: skip
        if shut:
            return
        for child in tree.under.get(i, []):
            add(child, (*above, i), top)
        if more := tree.more.get(i):
            out.append({"place": f"{'/'.join((*above, i))}/+", "id": None, "name": f"and {more} more, in Lattice", "kind": "",
                        "depth": len(above) + 1, "open": None, "value": "", "quality": None, "time": None, "age_s": None,
                        "why": None, "values": [], "counts": {}})  # fmt: skip

    for x in tops:
        add(x, (), str(x.get("name") or "").lower())
    return out


async def rows(n: Neighbors, opened: set[str] | None = None, hierarchy: str | None = None, choices: list[Row] | None = None
               ) -> list[Row]:  # fmt: skip
    """The tops of a hierarchy of each namespace that Conn may read, and what is under each thing in ``opened`` (default: the
    tops). It is the one called ``hierarchy``, or else the namespace's first: two of them have the same things, so one under the
    other reads as if there were two sites. ``choices`` is filled with those there are to pick from, when there are several and
    one namespace has them all. Without Relay the things still show, in a :class:`Partly` that says why they have no values."""
    spaces = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]
    if n.only:
        spaces = [s for s in spaces if n.only.has_space(s)]
    missing: NeighborError | None = None

    async def last() -> dict[str, list[Row]] | None:
        nonlocal missing
        try:
            return await last_values(n)
        except NeighborError as e:
            missing = e
            return None

    values, every = await asyncio.gather(last(), asyncio.gather(*(_trees(n, s) for s in spaces)))
    found = [[(h, _Tree(t, values), t["roots"]) for h, t in ts] for ts in every if ts]
    senders = {k for ts in found for _, tree, _ in ts for i, k in tree.kind.items() if i in tree.values}
    out: list[Row] = []
    for ts in found:
        shown, tree, tops = next((x for x in ts if x[0]["name"] == hierarchy), ts[0])
        tree.senders = senders
        physical = next((t for h, t, _ in ts if h.get("contains") is not False), None)
        if shown.get("contains") is False and physical:
            physical.senders = senders
            tree.read_from(physical)
        out += _rows(tree, tops, opened)
        if choices is not None and len(found) == 1 and len(ts) > 1:
            choices += [{"name": h["name"], "label": h.get("label") or h["name"], "description": h.get("description") or None,
                         "shown": h is shown} for h, _, _ in ts]  # fmt: skip
    if missing:
        raise Partly(str(missing), out)
    return out
