"""A site's map in characters, for the terminal console (areed145/conn#251): where things are, where the trouble is, what it
reaches and who has it.

It takes what ``GET /api/map`` answers (:mod:`conn.site_map`) and knows nothing of what the things are. Straight walls are box
characters and any other line is dots, so a street plan and a pipeline come out of the same few lines. Things too close together
for this many characters are drawn as the place they are in, with a mark for each. What is wrong is drawn first and calm things
give way to it, so a small screen still says it.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from rich.cells import cell_len
from rich.text import Text

from .console import ACCENT, BAD, CANVAS, DIM, INK, WARN, Row

WALL, FAINT, LINK, REACH = "#4a4e57", "#6b6e78", "#33363d", "#b88a1e"
# What is so of a thing, the worst first: its mark and color. The triangles are the ones Trends has.
STATES = {
    "alarm": ("▲", BAD),
    "set_off": ("△", BAD),
    "reached": ("△", WARN),
    "hold": ("‖", WARN),
    "no_news": ("?", DIM),
    "": ("•", FAINT),
}
WORST = {s: i for i, s in enumerate(STATES)}
UP, DOWN, LEFT, RIGHT = 1, 2, 4, 8
BOX = {UP: "│", DOWN: "│", UP | DOWN: "│", LEFT: "─", RIGHT: "─", LEFT | RIGHT: "─", DOWN | RIGHT: "┌", DOWN | LEFT: "┐",
       UP | RIGHT: "└", UP | LEFT: "┘", UP | DOWN | RIGHT: "├", UP | DOWN | LEFT: "┤", LEFT | RIGHT | DOWN: "┬",
       LEFT | RIGHT | UP: "┴", UP | DOWN | LEFT | RIGHT: "┼"}  # fmt: skip
DOTS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))  # braille, by row and column of the dot
METERS = math.radians(1) * 6_371_000  # in a degree of latitude
NEAR = (4, 2)  # cells between two marks that would meet
ROOMY = (16, 4)  # cells an area needs before the things in it are drawn where they are
WALLS = (6, 2)  # cells an area needs before its walls are drawn
STRIP = 12  # things a place shows a mark each for; with more it says how many


@dataclass
class Spot:
    """Where a thing can be tapped, and what an arrow key moves between."""

    id: str
    col: int
    row: int
    width: int


@dataclass
class Drawing:
    text: Text
    spots: list[Spot] = field(default_factory=list)

    def at(self, col: int, row: int) -> str | None:
        """The thing at a cell, or the nearest within a finger of it."""
        near = [
            (max(abs(s.row - row) * 2, s.col - col, col - s.col - s.width + 1), s.id)
            for s in self.spots
        ]  # fmt: skip
        return min(near)[1] if near and min(near)[0] <= 3 else None


@dataclass(frozen=True)
class View:
    """What part is shown: the middle of it, on the map, and how much larger than the whole."""

    x: float
    y: float
    zoom: float = 1.0


Point = tuple[float, float]


@dataclass
class Shape:
    """A feature of the map in meters, on a plane that touches the Earth in the middle of the site."""

    id: str
    name: str
    parts: list[list[Point]]  # its lines, or the outer rings of its areas
    area: bool
    within: str | None
    state: str

    @property
    def shaped(self) -> bool:
        """Whether it has a length, so more than one point."""
        return any(len(p) > 1 for p in self.parts)

    @property
    def box(self) -> tuple[float, float, float, float]:
        xs, ys = [p[0] for part in self.parts for p in part], [p[1] for part in self.parts for p in part]
        return min(xs), min(ys), max(xs), max(ys)


def _parts(geometry: Row) -> list[list[list[float]]]:
    c = geometry["coordinates"]
    out: dict[str, Any] = {"Point": lambda: [[c]], "MultiPoint": lambda: [[p] for p in c], "LineString": lambda: [c],
                           "MultiLineString": lambda: c, "Polygon": lambda: [c[0]], "MultiPolygon": lambda: [p[0] for p in c]}
    return list(out[geometry["type"]]())


def flat(features: Iterable[Row]) -> dict[str, Shape]:
    """The things on a map, by id. Over a few tens of kilometers the Earth is flat enough for a screen of characters."""
    found = [(f, _parts(f["geometry"])) for f in features]
    lats = [p[1] for _, parts in found for part in parts for p in part]
    across = METERS * math.cos(math.radians((min(lats) + max(lats)) / 2)) if lats else METERS
    out = {}
    for f, parts in found:
        p = f["properties"]
        placed = [[(q[0] * across, q[1] * METERS) for q in part] for part in parts]
        area = f["geometry"]["type"].endswith("Polygon")
        out[f["id"]] = Shape(f["id"], str(p["name"]), placed, area, p.get("in"), p.get("state") or "")
    return out


def around(things: Iterable[Shape]) -> tuple[float, float, float, float]:
    boxes = [t.box for t in things]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


class Canvas:
    def __init__(self, width: int, height: int) -> None:
        self.w, self.h = width, height
        self.dots: dict[tuple[int, int], tuple[int, str]] = {}
        self.arms: dict[tuple[int, int], tuple[int, str]] = {}
        self.chars: dict[tuple[int, int], tuple[str, str]] = {}

    def slant(self, a: tuple[float, float], b: tuple[float, float], style: str, every: int = 1) -> None:
        """A line of dots between two places, given in cells."""
        ax, ay, bx, by = a[0] * 2 + 1, a[1] * 4 + 2, b[0] * 2 + 1, b[1] * 4 + 2
        n = int(max(abs(bx - ax), abs(by - ay), 1))
        for i in range(0, n + 1, every):
            x, y = round(ax + (bx - ax) * i / n), round(ay + (by - ay) * i / n)
            cell = (x // 2, y // 4)
            if 0 <= cell[0] < self.w and 0 <= cell[1] < self.h:
                self.dots[cell] = (self.dots.get(cell, (0, ""))[0] | DOTS[y % 4][x % 2], style)

    def wall(self, a: tuple[int, int], b: tuple[int, int], style: str) -> None:
        """A straight line of box characters, joined to those it meets."""
        (ax, ay), (bx, by) = sorted((a, b))
        for x, y in [(x, ay) for x in range(ax, bx + 1)] if ay == by else [(ax, y) for y in range(ay, by + 1)]:
            ahead, back = (RIGHT, LEFT) if ay == by else (DOWN, UP)
            arms = (ahead if (x, y) < (bx, by) else 0) | (back if (x, y) > (ax, ay) else 0)
            if 0 <= x < self.w and 0 <= y < self.h:
                had, was = self.arms.get((x, y), (0, style))
                self.arms[x, y] = (had | arms, style if style != WALL else was)

    def free(self, col: int, row: int, width: int) -> bool:
        if row < 0 or row >= self.h or col < 0 or col + width > self.w:
            return False
        return not any((x, row) in self.chars for x in range(col - 1, col + width + 1))

    def put(self, col: int, row: int, text: Text) -> None:
        for one in text.divide(range(1, len(text))):
            if 0 <= col < self.w and 0 <= row < self.h:
                self.chars[col, row] = (one.plain, str(one.spans[-1].style if one.spans else one.style))
            col += cell_len(one.plain)

    def text(self) -> Text:
        out = Text(no_wrap=True)
        for y in range(self.h):
            for x in range(self.w):
                if (x, y) in self.chars:
                    out.append(*self.chars[x, y])
                elif (x, y) in self.arms:
                    out.append(BOX[self.arms[x, y][0]] if self.arms[x, y][0] else "·", self.arms[x, y][1])
                elif (x, y) in self.dots:
                    out.append(chr(0x2800 + self.dots[x, y][0]), self.dots[x, y][1])
                else:
                    out.append(" ")
            if y < self.h - 1:
                out.append("\n")
        return out


def short(name: str) -> str:
    return name.rpartition("/")[2]


class Frame:
    """Which part of the plane the cells show. A cell is twice as high as it is wide."""

    def __init__(self, things: dict[str, Shape], width: int, height: int, view: View | None) -> None:
        x0, y0, x1, y1 = around(things.values())
        self.view = view or View((x0 + x1) / 2, (y0 + y1) / 2)
        side = 12 if width >= 60 else 7  # room for names at the edges
        fits = min((width - side) / max(x1 - x0, 1.0), (height - 3) * 2 / max(y1 - y0, 1.0))
        self.w, self.h, self.scale = width, height, fits * self.view.zoom  # cells in a meter

    def cell(self, p: Point) -> Point:
        return (p[0] - self.view.x) * self.scale + self.w / 2 - 0.5, (self.view.y - p[1]) * self.scale / 2 + self.h / 2 - 0.5

    def box(self, t: Shape) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = t.box
        (a, b), (c, d) = self.cell((x0, y1)), self.cell((x1, y0))
        return a, b, c, d

    def middle(self, t: Shape) -> Point:
        a, b, c, d = self.box(t)
        return (a + c) / 2, (b + d) / 2


def held_in(things: dict[str, Shape]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for t in things.values():
        if t.within in things:
            out.setdefault(str(t.within), []).append(t.id)
    return out


def _shut(things: dict[str, Shape], inside: dict[str, list[str]], frame: Frame) -> dict[str, str]:
    """Each thing that is drawn as the place it is in, because that is too small here to show it, and that place. One that
    lies far from that place is drawn where it is."""
    out: dict[str, str] = {}

    def beside(i: str, into: str) -> bool:
        (a, b, c, d), (e, f, g, h) = frame.box(things[i]), frame.box(things[into])
        return a > e - NEAR[0] and b > f - NEAR[1] and c < g + NEAR[0] and d < h + NEAR[1]

    def close(i: str, into: str) -> None:
        for k in inside.get(i, []):
            if k in out or k == into:
                continue
            if beside(k, into):
                out[k] = into
                close(k, into)
            else:
                look(k)

    def look(i: str) -> None:
        a, b, c, d = frame.box(things[i])
        if c - a < ROOMY[0] or d - b < ROOMY[1]:
            return close(i, i)
        for k in inside.get(i, []):
            look(k)

    for i, t in things.items():
        if i in inside and t.within not in things:
            look(i)
    return out


def draw(m: Row, things: dict[str, Shape], width: int, height: int, picked: str | None = None,
         view: View | None = None) -> Drawing:  # fmt: skip
    """The map in ``width`` by ``height`` cells. ``picked`` is a case, whose reach is drawn, or a thing, by its id."""
    if not things:
        return Drawing(Text("Nothing here has a place yet. Lattice keeps them.", style=DIM))
    c, frame, inside = Canvas(width, height), Frame(things, width, height, view), held_in(things)
    shut = _shut(things, inside, frame)
    cases = m["cases"]
    n_of = {i: int(r["n"]) for r in reversed(cases) for i in r["at"][:1]}
    who_of = {i: r["next"]["who"] for r in reversed(cases) if (r["next"] or {}).get("who") for i in r["at"][:1]}

    # what depends on what, a line between two places however many things in them do, under everything
    pairs = {(shut.get(a, a), shut.get(b, b)) for a, b in m["links"] if a in things and b in things}
    for a, b in sorted(pairs):
        if a != b:
            c.slant(frame.middle(things[a]), frame.middle(things[b]), LINK, every=2)
    for r in cases:
        if r["at"] and picked in (r["id"], r["at"][0]):
            start = shut.get(r["at"][0], r["at"][0])
            ends = {shut.get(i, i) for i in r["reaches"]} - {start}
            for i in sorted(i for i in ends if things[i].within not in ends):  # the place is enough
                c.slant(frame.middle(things[start]), frame.middle(things[i]), REACH, every=2)

    members: dict[str, list[Shape]] = {}
    for i, into in shut.items():
        if i not in inside:
            members.setdefault(into, []).append(things[i])

    def worst(t: Shape) -> int:
        return min(WORST[x.state] for x in (t, *members.get(t.id, [])))

    shown = [t for i, t in things.items() if i not in shut]
    for t in sorted(shown, key=lambda t: -WORST[t.state]):  # the worst last, so on top
        a, b, x, y = frame.box(t)
        if not t.shaped or (t.area and (x - a < WALLS[0] or y - b < WALLS[1])):
            continue
        style = STATES[t.state][1] if t.state else WALL
        for part in t.parts:
            cells = [frame.cell(p) for p in part]
            for start_at, end_at in zip(cells, cells[1:], strict=False):
                one, two = (round(start_at[0]), round(start_at[1])), (round(end_at[0]), round(end_at[1]))
                if t.area and (one[0] == two[0] or one[1] == two[1]):
                    c.wall(one, two, style)
                else:
                    c.slant(start_at, end_at, style if t.area or t.state else DIM)

    def first(t: Shape) -> tuple[int, int]:
        """Whose name goes down before the others': a case's, then the worst, then the place with most in it."""
        cased = any(x.id in n_of for x in (t, *members.get(t.id, [])))
        return -1 if cased else worst(t), -len(inside.get(t.id, []))

    spots: list[Spot] = []
    for t in sorted(shown, key=first):
        of = members.get(t.id, [])
        ns = sorted({n_of[x.id] for x in (t, *of) if x.id in n_of})
        who = next((who_of[x.id] for x in (t, *of) if x.id in who_of), None)
        loud = bool(ns or t.state)
        a, b, x, y = frame.box(t)
        mx, my = round((a + x) / 2), round((b + y) / 2)
        walls = t.area and x - a >= WALLS[0] and y - b >= WALLS[1]
        alone = not walls and not of and not (t.shaped and not t.area)  # one mark is all there is of it
        name = Text()
        for i in ns:
            name.append(f" {i} ", f"bold {CANVAS} on {BAD}").append(" ")
        if (alone and not ns) or (t.state and not alone):
            name.append(f"{STATES[t.state][0]} ", STATES[t.state][1])
        name.append(short(t.name), f"bold {ACCENT}" if t.id == picked else f"bold {BAD}" if ns else INK if loud else DIM)
        strip = Text()
        if of and len(of) <= STRIP:
            for one_of in of:
                strip.append(*STATES[one_of.state])
        elif of:
            hit = sum(1 for k in of if k.state)
            strip.append(f"{hit} of {len(of)}" if hit else str(len(of)), WARN if hit else DIM)
        if of and walls:
            c.put(round((a + x - strip.cell_len) / 2), my, strip)
        elif of:
            name.append(" ").append_text(strip)
        if who:
            name.append(f" {who}", ACCENT)
        if walls:
            name = Text.assemble(" ", name, " ")
        size = name.cell_len
        if walls:
            tries = [(round(a) + 2, round(b)), (round(a) + 2, round(y)), (round(a) + 2, round(b) - 1)]
        elif alone:
            over = mx - size // 2
            tries = [(mx, my), (mx, my - 1), (mx, my + 1), (mx - size + 1, my), (over, my - 1), (over, my + 1)]
        else:
            tries = [(mx - size // 2, my + dy) for dy in ((0, -1, 1) if of or t.area else (-1, 1, -2, 2))]
        if mx < 0 or my < 0 or mx >= width or my >= height:  # it is outside what is shown
            if not walls or x < 0 or y < 0 or a >= width or b >= height:
                continue
        tries = [(max(0, min(p, width - size)), max(0, min(q, height - 1))) for p, q in tries]
        at = next(((p, q) for p, q in tries if c.free(p, q, size)), None)
        if at is None and not loud:
            if alone and c.free(mx, my, 1):  # its mark alone still says that it is there
                c.put(mx, my, Text(*STATES[""]))
                spots.append(Spot(t.id, mx, my, 1))
            continue
        p, q = at or tries[0]
        c.put(p, q, name)
        spots.append(Spot(t.id, p, q, size))
    return Drawing(c.text(), sorted(spots, key=lambda s: (s.row, s.col)))
