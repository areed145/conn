"""Where one thing is, as a small drawing of what is around it (areed145/conn#347). Lattice has the shapes; nothing else is
asked for a picture under them. A thing with no place of its own is at the nearest one it is in, such as a sensor in its room.

The shapes come flat, in units of the drawing, so that a page only has to draw them.
"""

from __future__ import annotations

import math
from typing import Any
from urllib.parse import quote

from .names import spaces
from .neighbors import NeighborError, Neighbors

Row = dict[str, Any]
Box = tuple[float, float, float, float]  # west, south, east, north, in meters from the middle
WIDE, HIGH = 1600, 900  # the drawing's own units
NEAR = 8  # how many neighbors the drawing reaches
MOST = 60  # shapes in it, the nearest first
POINTS = 200  # in one line of a shape: a screen this small shows no more
METERS = 111_320  # in a degree of latitude
LEAST, FAR = 40.0, 40_000.0  # meters across


def _lines(geometry: Row) -> list[list[list[float]]]:
    """A shape as lines of positions: a point is one of one."""
    c, kind = geometry["coordinates"], geometry["type"]
    if kind == "Point":
        return [[c]]
    if kind == "MultiPoint":
        return [[p] for p in c]
    if kind == "LineString":
        return [c]
    return [line for part in c for line in part] if kind == "MultiPolygon" else list(c)


def _box(lines: list[list[tuple[float, float]]]) -> Box:
    xs, ys = [x for line in lines for x, _ in line], [y for line in lines for _, y in line]
    return min(xs), min(ys), max(xs), max(ys)


def _away(b: Box) -> tuple[float, float]:
    """How far a box is from the middle, east or west and north or south. Nothing when the middle is in it."""
    return max(b[0], -b[2], 0.0), max(b[1], -b[3], 0.0)


def _reach(away: tuple[float, float]) -> float:
    """How wide a drawing has to be to have something this far away in it."""
    return 2 * max(away[0], away[1] * WIDE / HIGH)


def _thin(line: list[tuple[float, float]]) -> list[tuple[float, float]]:
    step = math.ceil(len(line) / POINTS)
    return line if step < 2 else [*line[::step], line[-1]]


def draw(features: list[Row], it: str) -> Row | None:
    """The drawing around one placed thing: its ``shapes``, each a ``point``, a ``line`` or an ``area``, and how many ``meters``
    it is across. None when there is nothing around a point to say where it is."""
    found = {str(f["id"]): f for f in features}
    if it not in found:
        return None
    west, south, east, north = _box([[(p[0], p[1]) for p in line] for line in _lines(found[it]["geometry"])])
    lon, lat = (west + east) / 2, (south + north) / 2
    wide = METERS * math.cos(math.radians(lat))

    def flat(p: list[float]) -> tuple[float, float]:
        return (p[0] - lon) * wide, (p[1] - lat) * METERS

    shapes = {i: [[flat(p) for p in line] for line in _lines(f["geometry"])] for i, f in found.items()}
    boxes = {i: _box(lines) for i, lines in shapes.items()}
    near = sorted((i for i in found if i != it), key=lambda i: _reach(_away(boxes[i])))
    b = boxes[it]
    own = max(b[2] - b[0], (b[3] - b[1]) * WIDE / HIGH)
    if not near and not own:
        return None
    apart = [r for i in near if (r := _reach(_away(boxes[i])))]  # not what it lies in or on
    meters = min(max(own * 1.6, 1.25 * apart[:NEAR][-1] if apart else 0.0, LEAST), max(FAR, own * 1.6))
    unit = WIDE / meters

    def put(i: str) -> Row:
        kind = found[i]["geometry"]["type"]
        lines = [[[round(WIDE / 2 + x * unit), round(HIGH / 2 - y * unit)] for x, y in _thin(line)] for line in shapes[i]]
        about = found[i].get("properties") or {}
        return {"id": i, "name": about.get("name"), "it": i == it, "lines": lines,
                "is": "area" if kind.endswith("Polygon") else "line" if kind.endswith("LineString") else "point"}  # fmt: skip

    there = [i for i in near if _reach(_away(boxes[i])) < meters][:MOST]
    there.sort(key=lambda i: _size(boxes[i]), reverse=True)  # what is large lies under what is small
    return {"meters": round(meters), "wide": WIDE, "high": HIGH, "shapes": [put(i) for i in [*there, it]]}


def _size(b: Box) -> float:
    return (b[2] - b[0]) * (b[3] - b[1])


async def spot(n: Neighbors, target: str) -> Row:
    """Where a thing is: ``at`` is the placed thing that it is or is in, and ``drawing`` what is around that. Both are null
    for a thing without a place, and with a Lattice that has no map."""
    none: Row = {"id": target, "at": None, "name": None, "drawing": None}
    if not n.has("lattice") or not (space := (await spaces(n, [target])).get(target)):
        return none
    try:
        got = await n.get("lattice", f"/api/ns/{quote(space, safe='')}/map", of=target)
    except NeighborError as e:
        if e.status == 404:
            return none
        raise
    at = got["of"].get(target)
    drawing = draw(got["features"], at) if at else None
    if drawing is None:
        return none
    return {"id": target, "at": at, "name": next(s["name"] for s in drawing["shapes"] if s["it"]), "drawing": drawing}
