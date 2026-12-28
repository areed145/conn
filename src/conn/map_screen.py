"""The terminal console's map (areed145/conn#251): the whole screen, drawn from ``GET /api/map``, with the open cases beside it.

It is the simpler view. The page at ``/map`` has the real map, with backgrounds and map files, and a key opens it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from urllib.parse import quote

from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Footer, Static

from . import console as C
from .console import ACCENT, BAD, CANVAS, DIM, INK, LINE, PANEL, WARN, Row, Server, Unreachable
from .map_draw import STATES, Drawing, Shape, View, draw, flat

SIDE = 100  # columns before the cases go beside the map, not under it
CLOSEST = 64.0
SAYS = {"alarm": "in alarm", "set_off": "an alarm set off by another", "reached": "a case reaches it", "hold": "on hold",
        "no_news": "no news from it"}  # fmt: skip
STEPS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


class Drawn(Widget, can_focus=True):
    """The map itself. A tap picks the nearest thing."""

    def __init__(self, picked: Callable[[str], None]) -> None:
        super().__init__(id="map")
        self.picked, self.drawing = picked, Drawing(Text("asking where things are", style=DIM))

    def render(self) -> Text:
        return self.drawing.text

    def on_click(self, ev: events.Click) -> None:
        at = ev.get_content_offset(self)
        if at and (found := self.drawing.at(at.x, at.y)):
            self.picked(found)


class MapScreen(ModalScreen[str | None]):
    """Gives the case to open, or None. ``start`` are the things it opens on, the first that has a place."""

    DEFAULT_CSS = f"""
    MapScreen {{ background: {CANVAS}; }}
    MapScreen #map-head, MapScreen #map-thing {{ height: 1; padding: 0 1; background: {PANEL}; color: {DIM}; }}
    MapScreen Horizontal {{ height: 1fr; }}
    MapScreen #map {{ width: 1fr; height: 1fr; }}
    MapScreen #map-cases {{ width: 42; height: 1fr; padding: 0 1; border-left: solid {LINE}; scrollbar-size: 1 1; }}
    MapScreen.narrow Horizontal {{ layout: vertical; }}
    MapScreen.narrow #map-cases {{ width: 100%; height: auto; max-height: 40%; border-left: none; border-top: solid {LINE}; }}
    """
    BINDINGS = [
        Binding("escape,q,M", "leave", "back", key_display="esc"),
        Binding("enter", "open", "open case"),
        Binding("tab", "trouble(1)", "next trouble", priority=True),
        Binding("shift+tab", "trouble(-1)", show=False, priority=True),
        Binding("plus,equals_sign", "zoom(2)", "closer", key_display="+"),
        Binding("minus", "zoom(0.5)", "wider", key_display="-"),
        Binding("f", "whole", "all of it"),
        Binding("o", "web", "in the browser"),
        *(Binding(k, f"go('{k}')", show=False) for k in STEPS),
        *(Binding(str(i), f"case({i})", show=False) for i in range(1, 10)),
    ]

    def __init__(self, server: Server, project: dict[str, str], start: list[str] | None = None, every: float = 15.0) -> None:
        super().__init__()
        self.server, self.project, self.every = server, project, every
        self.start = start or []
        self.got: Row = {}
        self.things: dict[str, Shape] = {}
        self.picked: str | None = None
        self.view: View | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="map-head")
        with Horizontal():
            yield Drawn(self.pick)
            with VerticalScroll(id="map-cases", can_focus=False):
                yield Static()
        yield Static(id="map-thing")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.query_one(Drawn).focus()
        self.follow()

    @work(exclusive=True)
    async def follow(self) -> None:
        while True:
            await self.read()
            await asyncio.sleep(self.every)

    async def read(self) -> None:
        try:
            got = await self.server.get("/api/map", **self.project)
            things = flat(got["features"])
        except (Unreachable, KeyError, TypeError) as e:  # an older Conn has none
            said = str(e) if isinstance(e, Unreachable) else "this Conn's map makes no sense to this console"
            return self.query_one("#map-head", Static).update(Text(said, style=BAD))
        self.got, self.things = got, things
        if self.start:
            self.picked = next((i for i in self.start if i in things), None)
            self.start = []
        elif self.picked not in things:
            self.picked = None
        self.draw()

    # -- drawing --
    def on_resize(self) -> None:
        self.set_class(self.size.width < SIDE, "narrow")
        self.call_after_refresh(self.draw)  # the map's own size is the old one until then

    def draw(self) -> None:
        if not self.got:
            return
        at = self.query_one(Drawn)
        size = at.size
        if size.width < 1 or size.height < 1:
            return
        at.drawing = draw(self.got, self.things, size.width, size.height, self.picked, self.view)
        at.refresh()
        self.query_one("#map-cases Static", Static).update(self._cases())
        self.query_one("#map-thing", Static).update(self._thing())
        self.query_one("#map-head", Static).update(self._head())
        self.refresh_bindings()

    def _head(self) -> Text:
        out = Text.assemble(("Map  ", f"bold {ACCENT}"), str(self.got.get("project") or ""), "  ")
        here = {t.state for t in self.things.values()}
        for state, says in SAYS.items():
            if state in here:
                out.append(f" {STATES[state][0]} ", STATES[state][1]).append(says)
        wrong = [*self.got["errors"].values(), *self.got["problems"]]
        if wrong:
            out.append(f"  {wrong[0]}" + (f", and {len(wrong) - 1} more" if len(wrong) > 1 else ""), WARN)
        return out

    def _cases(self) -> Text:
        """What is open, by its number on the map: where, who has it and by when."""
        out = Text()
        chosen = self._case()
        for r in self.got["cases"]:
            here = chosen is not None and r["id"] == chosen["id"]
            out.append(f" {r['n']} ", f"bold {CANVAS} on {BAD if r['at'] else DIM}")
            out.append(f" {r['title']}\n", f"bold {ACCENT if here else INK}")
            step = r["next"] or {}
            who = step.get("who") or (f"nobody yet, in {step['queue']}" if step.get("queue") else "nobody yet")
            due = f", by {C.clock(step['due'])}" if step.get("due") else ""
            out.append(f"    {step.get('title') or 'no step'}  {who}", DIM).append(f"{due}\n", BAD if step.get("late") else DIM)
            if r["reached"]:
                out.append(f"    reaches {r['reached']} thing{'s' * (r['reached'] != 1)}\n", WARN)
            if not r["at"]:
                out.append("    it has no place on this map\n", DIM)
        for a in self.got["alerts"]:
            out.append(" ▲ ", BAD).append(f"{a['title']}\n", INK).append("    an alert, with no case\n", DIM)
        return out if out else Text("nothing is open here", style=DIM)

    def _thing(self) -> Text:
        """The picked thing, in a line."""
        t = self.things.get(self.picked or "")
        if t is None:
            return Text("arrows go from thing to thing, 1 to 9 to a case")
        kind = next((f["properties"].get("kind") for f in self.got["features"] if f["id"] == t.id), None)
        out = Text.assemble((t.name, f"bold {ACCENT}"), f"  {kind or ''}")
        if t.within in self.things:
            out.append(f", in {self.things[str(t.within)].name}")
        if t.state:
            out.append(f"  {STATES[t.state][0]} {SAYS[t.state]}", STATES[t.state][1])
        return out

    # -- moving --
    def _case(self) -> Row | None:
        """The case of the picked thing, or the one that reaches it."""
        cases = self.got.get("cases", [])
        return next((r for part in ("at", "reaches") for r in cases if self.picked in r[part]), None)

    def pick(self, thing: str) -> None:
        self.picked = thing
        if self.view and thing in self.things:  # stay close, and go there
            a, b, c, d = self.things[thing].box
            self.view = View((a + c) / 2, (b + d) / 2, self.view.zoom)
        self.draw()

    def action_go(self, way: str) -> None:
        """The next thing that way: near, and not far off the line."""
        spots = self.query_one(Drawn).drawing.spots
        if not spots:
            return
        at = next((s for s in spots if s.id == self.picked), None)
        if at is None:
            return self.pick(spots[0].id)
        dx, dy = STEPS[way]
        found = []
        for s in spots:
            x, y = s.col - at.col, (s.row - at.row) * 2
            along, off = x * dx + y * dy, abs(x * dy) + abs(y * dx)
            if along > 0:
                found.append((along + 2 * off, s.id))
        if found:
            self.pick(min(found)[1])

    def _troubles(self) -> list[str]:
        """Where something is wrong, the cases first."""
        ids = [i for r in self.got.get("cases", []) for i in r["at"][:1]]
        return list(dict.fromkeys(ids + [i for a in self.got.get("alerts", []) for i in a["at"][:1]]))

    def action_trouble(self, by: int) -> None:
        if ids := self._troubles():
            at = ids.index(self.picked) + by if self.picked in ids else 0 if by > 0 else -1
            self.pick(ids[at % len(ids)])

    def action_case(self, n: int) -> None:
        if at := next((r["at"] for r in self.got.get("cases", []) if r["n"] == n), None):
            self.pick(at[0])

    def action_zoom(self, by: float) -> None:
        """Closer to the picked thing, or to the middle."""
        if not self.things:
            return
        zoom = min((self.view.zoom if self.view else 1.0) * by, CLOSEST)
        if zoom <= 1:
            return self.action_whole()
        boxes = [t.box for i, t in self.things.items() if self.picked in (None, i)]
        x = (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2
        y = (min(b[1] for b in boxes) + max(b[3] for b in boxes)) / 2
        self.view = View(x, y, zoom)
        self.draw()

    def action_whole(self) -> None:
        self.view = None
        self.draw()

    def action_web(self) -> None:
        """The real map, in a browser."""
        page = "/map" + (f"#thing={quote(self.picked)}" if self.picked else "")
        self.app.open_url(page if self.app.is_web else self.server.url + page)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "open":
            return self._case() is not None
        if action == "whole":
            return self.view is not None
        return super().check_action(action, parameters)

    def action_open(self) -> None:
        if case := self._case():
            self.dismiss(str(case["id"]))

    def action_leave(self) -> None:
        self.dismiss(None)
