"""A site's map: where things are, from Lattice, with what is wrong, what it reaches and what is being done about it
(areed145/conn#251).

Lattice says where things are and what is in what, Sigint's alerts what is in alarm, Dispatch the open cases with what each
reaches and its next step, Helm what is on hold, Relay what has gone without news, and Dossier the layers of a map file that
aren't things, such as roads. Conn joins them by Lattice id and keeps nothing. Everything but the places can be missing:
``errors`` says what is.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from .hierarchy import last_values
from .neighbors import NeighborError, Neighbors, Partly
from .panels import EXERCISE, Commands, holds, latest_alerts, name_alerts, open_cases, quiet_sites, said_by
from .second import on_the_map
from .visits import out_now

Row = dict[str, Any]
MOST_ASKED = 1000  # things that Lattice says the place of in one answer
MOST_STEPS = 40  # cases that are asked for in full, for their next step: the most urgent ones
WORST = ("alarm", "set_off", "reached", "hold", "no_news")  # what is so of a thing, the worst first
OLD = "this Lattice is too old to have a map: update it"


def _chunks(ids: Iterable[str]) -> list[list[str]]:
    got = list(dict.fromkeys(i for i in ids if i))
    return [got[i : i + MOST_ASKED] for i in range(0, len(got), MOST_ASKED)] or [[]]


class _Places:
    """The map of each namespace Conn may read, as one, and where on it any thing is."""

    def __init__(self, n: Neighbors, spaces: list[str]) -> None:
        self.n, self.spaces = n, spaces
        self.of: dict[str, str] = {}
        self.features: list[Row] = []
        self.links: list[list[str]] = []
        self.problems: list[Row] = []

    async def _ask(self, space: str, ids: list[str]) -> Row:
        try:
            got: Row = await self.n.get("lattice", f"/api/ns/{quote(space, safe='')}/map", of=",".join(ids) or None)
        except NeighborError as e:
            raise NeighborError(OLD) if e.status == 404 else e from e
        self.of |= {i: at for i, at in got["of"].items() if at}
        return got

    async def read(self, ids: Iterable[str]) -> None:
        """The map, and where ``ids`` are on it."""
        first, *more = _chunks(ids)
        for got in await asyncio.gather(*(self._ask(s, first) for s in self.spaces)):
            self.features += got["features"]
            self.links += got["links"]
            self.problems += got["problems"]
        await asyncio.gather(*(self._ask(s, x) for s in self.spaces for x in more))

    async def also(self, ids: Iterable[str]) -> None:
        """Where more things are."""
        await asyncio.gather(*(self._ask(s, x) for x in _chunks(i for i in ids if i not in self.of) if x for s in self.spaces))

    def at(self, ids: Iterable[str | None]) -> list[str]:
        return list(dict.fromkeys(self.of[i] for i in ids if i and i in self.of))


def _next(case: Row) -> Row | None:
    """The open step of a case, and who has it."""
    t = next((t for t in case.get("tasks") or [] if t.get("state") in ("ready", "claimed")), None)
    return t and {"title": t.get("title"), "who": t.get("assignee"), "queue": t.get("queue"), "due": t.get("due"),
                  "late": bool(t.get("escalated"))}  # fmt: skip


async def _cases(n: Neighbors) -> list[Row]:
    """The open cases, the most urgent first, each with its next step where Dispatch says it."""

    async def one(c: Row) -> Row:
        try:
            return c | {"asked": True, "tasks": (await n.get("dispatch", f"/cases/{c['id']}")).get("tasks")}
        except NeighborError:
            return c

    found = await open_cases(n)
    if n.only:
        found = n.only.of(found)
    return [*await asyncio.gather(*(one(c) for c in found[:MOST_STEPS])), *found[MOST_STEPS:]]


async def _alerts(n: Neighbors) -> list[Row]:
    return (await latest_alerts(n))[0]  # the cases say which alerts they are about too, so no need to say when that isn't known


async def _layers(n: Neighbors) -> list[Row]:
    got = await n.get("dossier", "/api/layers", project=n.only.name if n.only else None)
    return [{k: x.get(k) for k in ("id", "name", "source", "features", "bounds")} for x in got["items"]]


async def layer(n: Neighbors, layer_id: str) -> Any:
    """One layer of a map file, as Dossier has it: a GeoJSON FeatureCollection."""
    return await n.get("dossier", f"/api/layers/{quote(layer_id, safe='')}")


SAID = ("id", "title", "priority", "triage", "opened", "due", "loss", "exercise", "no_news_since")  # as Dispatch has it

WAITS = ("id", "action", "name", "requested_by", "reason")  # of a command, as Helm has it
VISIT = ("id", "person", "place_name", "note", "due", "late", "missed")


async def site_map(n: Neighbors) -> Row:
    """The map, as GeoJSON in longitude and latitude, with what is so on it now.

    Each feature is a thing, with ``name``, ``kind``, ``in`` (the thing on the map that it is in) and ``state``, the worst
    that is so of it or of something in it that has no place of its own (:data:`WORST`, or null). ``cases`` are the open ones,
    the most urgent first and numbered (``n``), ``at`` where they are and ``reaches`` what they reach there. ``alerts`` are
    those that no case is open for. ``waiting`` are the commands that wait for a person's yes, ``changes`` those
    that wait for a second person, and ``visits`` who said that they are out, null where nobody can say. ``links`` go from a
    thing to what a failure of it reaches."""
    errors: dict[str, str] = {}

    async def second() -> list[Row]:
        try:
            return await on_the_map(n)
        except Partly as e:
            errors["second person"] = str(e)
            return e.rows
        except NeighborError as e:
            errors["second person"] = str(e)
            return []

    async def ask(piece: str, load: Any, without: Any) -> Any:
        """What a piece says, or ``without`` when it isn't here or doesn't answer."""
        if not n.has(piece):
            load.close()
            return without
        try:
            return await load
        except NeighborError as e:
            errors[piece] = str(e)
            return without

    spaces = [x["name"] for x in (await n.get("lattice", "/api"))["namespaces"]]
    if n.only:
        spaces = [s for s in spaces if n.only.has_space(s)]
    told_by: Any = await asyncio.gather(
        ask("dispatch", _cases(n), []), ask("relay", _alerts(n), []), ask("helm", holds(n), []),
        ask("helm", Commands().rows(n, ""), []), ask("dispatch", out_now(n), None),
        ask("relay", last_values(n), {}), quiet_sites(n), ask("dossier", _layers(n), []),
        second(),
    )  # fmt: skip
    cases, rows, held, waiting, visits, values, quiet, layers, changes = told_by
    if n.only:
        rows, held, waiting = n.only.of(rows), n.only.of(held or []), n.only.of(waiting)
        changes = n.only.of(changes)
        visits = visits and n.only.of(visits)
        quiet = {s: at for s, at in quiet.items() if n.only.has_site(s)}
    causes = [r for r in rows if r["state"] == "open"]
    set_off = [x for r in rows for x in r["knock_ons"] if x["state"] == "open"]
    reach = {c["id"]: [x["id"] for x in (c.get("data") or {}).get("_impact") or []] for c in cases}
    news = {i for i, vs in values.items() if any(v["quality"] != "stale" for v in vs)}
    silent = values.keys() - news

    places = _Places(n, spaces)
    about = [i for r in [*causes, *set_off] for i in r["entities"]] + [i for c in cases for i in c.get("entities") or []]
    on_hold = [h["target"] for h in held or [] if h.get("target")]
    there = [v["place"] for v in visits or []] + [c["target"] for c in waiting if c.get("target")]
    known = {f"{said_by(c)}/{a}" for c in cases for a in (c.get("data") or {}).get("_alerts") or {}}
    alone = [r for r in causes if r["id"] not in known]
    await asyncio.gather(
        places.read([*about, *on_hold, *there, *silent, *(i for ids in reach.values() for i in ids)]),
        name_alerts(n, alone),  # the only ones whose name is shown
    )
    if silent:  # a thing has gone quiet when everything in it has, and one silent gauge on it is less than that
        await places.also(news)

    state: dict[str, str] = {}
    told = {
        "alarm": places.at(i for r in [*causes, *cases] for i in (r.get("entities") or [])[:1]),
        "set_off": places.at(i for r in set_off for i in r["entities"][:1]),
        "reached": places.at(i for ids in reach.values() for i in ids),
        "hold": places.at(on_hold),
        "no_news": list(set(places.at(silent)) - set(places.at(news))),
    }
    for what in reversed(WORST):
        state |= dict.fromkeys(told[what], what)
    out = []
    for i, c in enumerate(cases, 1):
        at = places.at(c.get("entities") or [])
        out.append({
            "n": i, **{k: c.get(k) for k in SAID},
            "aside": c.get("aside") is not None, "at": at, "next": _next(c),
            "next_known": c.get("asked", False),
            "reaches": [x for x in places.at(reach[c["id"]]) if x not in at], "reached": len(reach[c["id"]]),
        })  # fmt: skip
    loose = [{"id": r["id"], "title": r["summary"], "name": r["name"], "priority": r["priority"], "time": r["time"],
              "reading": r["reading"], "at": places.at(r["entities"])}
             for r in alone]  # fmt: skip
    for f in places.features:
        f["properties"]["state"] = state.get(f["id"])
    project = n.only.name if n.only else None
    shown = {project} if project else set(spaces)
    grounds = [b.model_dump(exclude={"projects"}) for b in n.cfg.map.backgrounds if b.may_show(shown)]
    return {
        "type": "FeatureCollection", "project": project, "features": places.features, "links": places.links,
        "cases": out, "alerts": loose,
        "holds": [{"what": h["what"], "by": h.get("by"), "at": places.at([h.get("target")])} for h in held or []],
        "waiting": [{k: c.get(k) for k in WAITS} | {"at": places.at([c.get("target")])} for c in waiting],
        "changes": [{k: w.get(k) for k in ("id", "title", "by", "why", "at")} for w in changes],
        "visits": visits and [{k: v.get(k) for k in VISIT} | {"at": places.at([v["place"]]),
                               "person": f"{EXERCISE if v.get('exercise') else ''}{v['person']}"} for v in visits],
        "quiet": [{"site": s, "since": at} for s, at in quiet.items()], "layers": layers, "backgrounds": grounds,
        "problems": places.problems, "errors": errors,
    }  # fmt: skip


def _point(f: Any) -> bool:
    """Whether it is a feature with a place a map can draw."""
    at = ((f.get("geometry") or {}) if isinstance(f, dict) else {}).get("coordinates")
    return (
        isinstance(at, list) and f["geometry"].get("type") == "Point" and len(at) >= 2
        and all(isinstance(x, int | float) and not isinstance(x, bool) for x in at[:2]) and abs(at[0]) <= 180 and abs(at[1]) <= 90
    )  # fmt: skip


async def moving(n: Neighbors) -> Row:
    """What each sensor sees now that lives for minutes, such as aircraft, and so isn't a thing in Lattice (areed145/conn#254).

    A sensor is a thing whose last value in Relay has a GeoJSON FeatureCollection of points as its attributes. ``quality`` is
    Relay's, and one that has expired isn't here."""
    out = []
    for e in await n.get("relay", "/api/state") if n.has("relay") else []:
        if n.only and not n.only.has(e):
            continue
        for component, v in (e.get("components") or {}).items():
            seen = v.get("attributes") or {}
            if seen.get("type") == "FeatureCollection" and isinstance(seen.get("features"), list):
                out.append({
                    "id": e["entity"], "name": (e.get("refs") or [e["entity"]])[0].removesuffix(f".{component}"),
                    "component": component, "quality": v.get("quality"), "why": v.get("why"), "time": v.get("time"),
                    "age_s": v.get("age_s"), "features": [f for f in seen["features"] if _point(f)],
                })  # fmt: skip
    return {"sensors": out}
