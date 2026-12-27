"""The terminal console's Trends tab: a panel for each thing or reading a person picked, with a chart of its past and the limits
its alarms have (areed145/conn#117, areed145/conn#137).

The readings, their limits and what watches them are Sigint's (``GET /api/trends`` and ``/api/trends/things``). Which panels there
are, and in which order, is the person's (:mod:`conn.layout`). Conn's config can only say what a person who has arranged nothing
starts with.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterable
from typing import Any

from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Grid, VerticalScroll
from textual.events import DescendantFocus
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Input, OptionList, Static, TabPane
from textual.widgets.option_list import Option

from .about import AboutLarge, AboutPanel, Left, pinned, with_pins
from .chart import number
from .console import ACCENT, BAD, CANVAS, DIM, INK, LINE, PANEL, WARN, Row, Server, Unreachable
from .layout import MOST, SPANS, About, Kept, Layout, Reading, Shelf
from .trend import Large, Trend, sound

FRESH = 60.0  # seconds: the past is a heavier read than the other tabs'
AGAIN = 30.0  # and after one that failed
WIDE, TALL, TALLEST = 46, 11, 20  # a panel's least width, and its height


# -- picking a reading --
class Pick(ModalScreen["Kept | None"]):
    """A thing by its name, then one of its readings. ``entity`` starts at that thing's readings. With ``whole`` the thing itself
    can be picked too, and one with no choice of readings is."""

    DEFAULT_CSS = f"""
    Pick {{ align: center middle; background: {CANVAS} 60%; }}
    Pick > VerticalScroll {{ width: 72; max-width: 96%; height: auto; max-height: 96%; padding: 1 2; background: {PANEL};
                             border: round {ACCENT}; }}
    Pick Input {{ border: round {LINE}; background: {CANVAS}; }}
    Pick Input:focus {{ border: round {ACCENT}; }}
    Pick OptionList {{ height: auto; max-height: 14; padding: 0; border: none; background: {PANEL}; }}
    Pick #says {{ color: {DIM}; height: auto; }}
    """
    BINDINGS = [Binding("escape", "cancel", "cancel"), Binding("down", "list", show=False)]

    def __init__(self, server: Server, entity: str | None = None, title: str = "Which reading?", whole: bool = False) -> None:
        super().__init__()
        self.server, self.entity, self.title_says = server, entity, title
        self.things: list[Row] = []
        self.readings: list[Reading] = []
        self.where: Row = {}  # the thing they are of, as Sigint gave it
        self.whole = whole
        self.thing: About | None = None

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(Text(self.title_says, style=f"bold {INK}"))
            yield Input(placeholder="part of a thing's name, such as freezer")
            yield Static("type a name", id="says")
            yield OptionList()

    def on_mount(self) -> None:
        if self.entity:
            self.query_one(Input).display = False
            self.look({"id": self.entity})
        else:
            self.query_one(Input).focus()

    def say(self, text: str, bad: bool = False) -> None:
        self.query_one("#says", Static).update(Text(text, style=BAD if bad else DIM))

    @on(Input.Changed)
    @work(exclusive=True, group="look")
    async def _typed(self, ev: Input.Changed) -> None:
        words = ev.value.strip()
        await asyncio.sleep(0.3)  # the next letter is often on its way
        self.things, self.readings = [], []
        self.query_one(OptionList).clear_options()
        if len(words) < 2:
            return self.say("type a name")
        self.say("looking")
        try:
            self.things = await self.server.get("/api/things", q=words)
        except Unreachable as e:
            return self.say(str(e), bad=True)
        self.say("which one?" if self.things else f"nothing is called {words!r}")
        self.query_one(OptionList).add_options(
            [Option(Text.assemble(str(t["name"]), (f"  {t.get('kind') or ''}", DIM))) for t in self.things]
        )

    @work(exclusive=True, group="look")
    async def look(self, thing: Row) -> None:
        """Show a thing's readings. The only one there is needs no picking."""
        self.say("asking what it measures")
        where = {"namespace": thing["namespace"]} if thing.get("namespace") else {}
        try:
            got = await self.server.get("/api/readings", entity=thing["id"], **where)
        except Unreachable as e:
            return self.say(str(e), bad=True)
        self.where = got
        name = str(got.get("name") or thing.get("name") or "").removeprefix(f"{got.get('site')}/")
        rows = [r for r in got.get("readings") or [] if r.get("tag")]
        self.readings = [Reading(str(r["tag"]), _called(name, str(r["role"])), r.get("unit")) for r in rows]
        if self.whole:
            self.thing = About(str(got.get("entity") or thing["id"]), name, got.get("namespace") or thing.get("namespace"))
            if len(rows) < 2:
                return self.leave(self.thing)
        if len(rows) == 1:
            return self.leave(self.readings[0])
        if not rows:  # such as a room: what else is called that stays listed
            return self.say(f"{name} has no reading of its own that Sigint knows" + (": pick another" if self.things else ""))
        self.say(f"{name}: which reading?")
        options = self.query_one(OptionList)
        options.clear_options()
        if self.whole:
            options.add_option(Option(Text.assemble((f"All of {name}", f"bold {INK}"), ("  what matters most is charted", DIM))))
        options.add_options([
            Option(Text.assemble(str(r["role"]).replace("_", " "), (f"  {number(r.get('now'))} {r.get('unit') or ''}", DIM)))
            for r in rows
        ])  # fmt: skip
        self.action_list()

    def action_list(self) -> None:
        """Go to the list, with something in it to press Enter on."""
        options = self.query_one(OptionList)
        if options.option_count:
            options.focus()
            options.highlighted = options.highlighted or 0

    @on(Input.Submitted)
    def _first(self) -> None:
        if self.things:
            self.action_list()

    @on(OptionList.OptionSelected)
    def _picked(self, ev: OptionList.OptionSelected) -> None:
        if self.readings and self.whole and not ev.option_index:
            self.leave(self.thing)
        elif self.readings:
            self.leave(self.readings[ev.option_index - self.whole])
        elif ev.option_index < len(self.things):
            self.look(self.things[ev.option_index])

    def action_cancel(self) -> None:
        self.leave(None)

    def leave(self, got: Kept | None) -> None:
        if self.is_current:
            self.dismiss(got)


def _given(r: Row) -> Kept:
    """A panel that the config starts people with."""
    if r.get("entity"):
        return About(str(r["entity"]), str(r.get("name") or r["entity"]), r.get("namespace"))
    return Reading(str(r["tag"]), str(r.get("name") or r["tag"]), r.get("unit"))


def _called(name: str, role: str) -> str:
    """``Chest Freezer temperature``, and not ``Freezer Temperature temperature``."""
    role = role.replace("_", " ")
    return name if role.lower() in name.lower() else f"{name} {role}".strip()


def _readable(thing: Row) -> Row:
    """What Sigint says of a thing, when it can be shown. Raises when it can't."""
    for r in thing["readings"]:
        numbers = [r["now"], *(x.get(k) for x in r.get("limits") or [] for k in ("low", "high"))]
        if not (isinstance(r["tag"], str) and isinstance(r["label"], str)) or not all(
            x is None or isinstance(x, (int, float)) and abs(x) < 1e100 for x in numbers
        ):
            raise TypeError("not readings")
        for x in r.get("watched") or []:
            x["by"]
    return thing


# -- the tab --
class TrendsPane(TabPane):
    """The grid of panels. The keys act on the one that has the focus."""

    DEFAULT_CSS = f"""
    TrendsPane {{ padding: 0; }}
    TrendsPane VerticalScroll {{ height: 1fr; scrollbar-size: 1 1; }}
    TrendsPane Grid {{ height: auto; grid-gutter: 0 1; }}
    TrendsPane #trends-empty {{ padding: 1 2; color: {DIM}; }}
    """
    BINDINGS = [
        Binding("a", "add", "add"),
        Binding("enter", "large", "large"),
        Binding("x", "remove", "remove"),
        Binding("less_than_sign,comma", "shift(-1)", "earlier", key_display="<"),
        Binding("greater_than_sign,full_stop", "shift(1)", "later", key_display=">"),
        Binding("t", "span", "hour/day/week"),
        Binding("space", "next", "next reading"),
        Binding("p", "pin", "pin"),
        *(Binding(k, f"go('{k}')", show=False) for k in ("left", "right", "up", "down")),
    ]

    def __init__(self, title: str, server: Server, shelf: Shelf, start: list[Row], tid: str) -> None:
        super().__init__(title, id=tid)
        self.server, self.shelf = server, shelf
        given = [_given(r) for r in start]
        self.chosen = shelf.load() or Layout(given)
        self.start_alarm: Callable[[Row], object] | None = None  # on a reading, for whoever may
        self.got: Row = {}
        self.things: dict[str, Row] = {}  # what Sigint says of each thing, by its panel's key
        self.things_at = 0.0  # when to ask again
        self.things_error = ""
        self.error = ""
        self.next_at = 0.0  # when to read again, unless what was asked for changes
        self.asked: tuple[set[str], str] = (set(), "")
        self.across = 1
        self.at = 0  # the panel with the focus, or that had it last
        self.going: int | None = None  # the panel that is to get the focus, until it has it

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(id="trends-empty")
            yield Grid(id="trends-grid")

    async def on_mount(self) -> None:
        await self._fill()

    @property
    def panels(self) -> list[Trend]:
        return list(self.query(Trend))

    @property
    def current(self) -> Trend | None:
        return self.app.focused if isinstance(self.app.focused, Trend) else None

    async def _fill(self, at: int | None = None) -> None:
        """Make the panels those of the layout, with the focus on the one at ``at``."""
        cells = self.query_one("#trends-grid", Grid)
        with self.app.batch_update():
            looks = {p.key: p.look for p in self.panels if isinstance(p, AboutPanel)}
            await cells.remove_children()
            await cells.mount(*(AboutPanel(k) if isinstance(k, About) else Trend(k) for k in self.chosen.panels))
            self._arrange()
        self._take()
        for p in self.panels:
            if isinstance(p, AboutPanel):
                p.look = looks.get(p.key)
        self.draw()
        if at is not None:
            self.focus_one(at)

    def on_resize(self) -> None:
        self.call_after_refresh(self._arrange)  # its size is the old one until then

    def _arrange(self) -> None:
        """As many side by side as fit, and tall enough to fill the screen when there are few."""
        cells, n = self.query_one("#trends-grid", Grid), len(self.chosen.panels)
        self.across = max(1, min(self.size.width // WIDE, n))
        down = -(-n // self.across) or 1
        cells.styles.grid_size_columns = self.across
        cells.styles.grid_rows = str(min(max(TALL, self.size.height // down), TALLEST))
        cells.display = bool(n)
        self.query_one(VerticalScroll).can_focus = not n  # or the tab's own keys would do nothing with no panel to have them
        empty = self.query_one("#trends-empty", Static)
        empty.display = not n
        empty.update("No panels yet. Press a to add a thing or a reading, or c on a thing in Places.")

    def on_descendant_focus(self, event: DescendantFocus) -> None:
        if event.widget not in (panels := self.panels):
            return
        at = panels.index(event.widget)
        if self.going in (None, at):  # else it is of one that had the focus on the way there
            self.at, self.going = at, None

    def focus_one(self, at: int | None = None) -> None:
        """Go to a panel, or back to the one that had the focus last. It has it a moment later."""
        panels = self.panels
        if at is None and self.going is not None:
            if self.going >= len(panels):  # it is still to come, and gets the focus then
                return
            at = self.going
        self.at = max(min(self.at if at is None else at, len(panels) - 1), 0)
        to: Widget = panels[self.at] if panels else self.query_one(VerticalScroll)
        self.going = self.at if panels and to is not self.screen.focused else None  # one that has it says nothing more
        to.focus()

    # -- reading --
    def _due(self) -> bool:
        """Whether there is something on the screen that wasn't asked for yet, or it is time to ask again."""
        tags, span = self.asked
        if not self._tags:
            return False
        return span != self.chosen.span or not tags.issuperset(self._tags) or time.monotonic() >= self.next_at

    @property
    def _tags(self) -> list[str]:
        """What the panels chart, each once."""
        return list(dict.fromkeys(t for p in self.panels if (t := p.tag)))

    @property
    def _keys(self) -> list[str]:
        return [k.key for k in self.chosen.panels]

    async def read(self) -> None:
        """Ask for the past of every panel, unless what there is, is recent enough. A change of the panels while Sigint answers is
        read by whoever made it."""
        await self._read_things()
        tags, span = self._tags, self.chosen.span
        if not tags or not self._due():
            return
        got, error = self.got, ""
        try:
            got = sound(await self.server.get("/api/trends", tag=tags, since=span))
        except Unreachable as e:
            error = str(e)
        except (TypeError, ValueError, KeyError, AttributeError):
            error = "Sigint's answer about the past of a reading makes no sense: it and Conn may be too far apart in version"
        if span != self.chosen.span or not set(tags).issuperset(self._tags):
            return
        self.asked, self.next_at = (set(tags), span), time.monotonic() + (AGAIN if error else FRESH)
        self.got, self.error = got, error or str(got.get("note") or "")
        self.draw()

    async def _read_things(self) -> None:
        """Ask what is in the things that have a panel, and which of their readings to chart."""
        abouts = {k.key: k for k in self.chosen.panels if isinstance(k, About)}
        if not abouts or (self.things.keys() >= abouts.keys() and time.monotonic() < self.things_at):
            return
        spaces: dict[str | None, list[About]] = {}
        for a in abouts.values():
            spaces.setdefault(a.namespace, []).append(a)
        errors, notes = [], []
        for space, some in spaces.items():
            where = {"namespace": space} if space else {}
            try:
                got = await self.server.get("/api/trends/things", entity=[a.entity for a in some], **where)
                found = {a.key: _readable(t) for a, t in zip(some, got["things"], strict=True)}
            except Unreachable as e:
                errors.append(str(e))
            except (TypeError, ValueError, KeyError, AttributeError):
                errors.append("Sigint's answer about a thing makes no sense: it and Conn may be too far apart in version")
            else:
                self.things |= found
                notes += [str(got["note"])] if got.get("note") else []
        for key in abouts.keys() - self.things.keys():  # there is nothing to show until it answers
            self.things[key] = {"readings": [], "note": errors[0] if errors else ""}
        self.things_at = time.monotonic() + (AGAIN if errors else FRESH)
        self.things_error = next(iter([*errors, *notes]), "")
        self._take()

    def _take(self) -> None:
        for p in self.panels:
            if isinstance(p, AboutPanel) and (thing := self.things.get(p.key)) is not None:
                p.take(thing)
        self.refresh_bindings()
        self.draw()

    def draw(self) -> None:
        rows = {r["tag"]: r for r in self.got.get("tags") or []}
        blank: Row = {"now": None}
        for p in self.panels:
            if isinstance(p, AboutPanel):
                p.past = rows | ({p.tag: blank} if self.error and p.tag and p.tag not in rows else {})
                p.times = (str(self.got.get("since")), str(self.got.get("until")))
                p.draw()
                continue
            row = rows.get(p.reading.tag) or (blank if self.error else None)
            p.show(row, str(self.got.get("since")), str(self.got.get("until")))

    def says(self) -> tuple[str, str]:
        """The status line: what is wrong, or how much there is."""
        if error := self.error or self.things_error:
            return error, WARN
        waits = self._tags and self.asked[1] != self.chosen.span
        if waits or any(isinstance(p, AboutPanel) and p.thing is None for p in self.panels):
            return f"trends: reading the last {SPANS[self.chosen.span]}", ""
        n = len(self.chosen.panels)
        needs = [p.needs() for p in self.panels]
        over, alerts = needs.count("past"), needs.count("alert")
        what = f"trends: {n} over the last {SPANS[self.chosen.span]}"
        bad = [f"{alerts} with an alert"] if alerts else []
        bad += [f"{over} past {'its limit' if over == 1 else 'their limits'}"] if over else []
        return (", ".join([*bad, what]), BAD) if bad else (what, "")

    # -- arranging --
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in ("large", "remove", "shift") and self.current is None:
            return False
        if action in ("next", "pin") and not (isinstance(self.current, AboutPanel) and self.current.rows):
            return False
        if action == "shift" and len(self.chosen.panels) < 2:
            return False
        return super().check_action(action, parameters)

    def _keep(self) -> None:
        if why := self.shelf.save(self.chosen):
            self.notify(why, severity="warning", markup=False)

    @work(exclusive=True, group="arrange")
    async def _changed(self, at: int) -> None:
        self._keep()
        await self._fill(at)
        summary = getattr(self.app, "_summary", lambda: None)
        self.app.call_later(summary)
        await self.read()  # also what a change before this one asked for and didn't get to
        self.app.call_later(summary)

    def add(self, got: Kept | None) -> None:
        """Put a thing or a reading at the end, or go to the panel it already has."""
        if got is None:
            return
        keys = self._keys
        if got.key in keys:
            return self.focus_one(keys.index(got.key))
        if len(keys) >= MOST:
            self.notify(f"{MOST} panels are the most there can be: remove one first", severity="warning")
            return
        self.chosen.panels.append(got)
        self.going = len(keys)
        self._changed(len(keys))

    def action_add(self) -> None:
        self.app.push_screen(Pick(self.server, title="A panel about what?", whole=True), self.add)

    def action_large(self) -> None:
        p = self.current
        if isinstance(p, AboutPanel):
            if p.thing is not None:
                large = AboutLarge(self.server, p, self.chosen.span, self.start_alarm is not None)
                self.app.push_screen(large, lambda left: self._left(p.key, left))
        elif p and p.row:
            self.app.push_screen(Large(p))

    def _left(self, key: str, left: Left | None) -> None:
        """Do what a person did in the large one, unless its panel is gone."""
        if left is None or key not in self._keys:
            return
        self._pin(key, left.pins)
        if left.look is not None:
            self._look(key, left.look)
        if left.watch is not None and self.start_alarm:
            self.start_alarm(left.watch)

    def _panel(self, key: str) -> AboutPanel | None:
        return next((p for p in self.panels if isinstance(p, AboutPanel) and p.key == key), None)

    def _look(self, key: str, tag: str) -> None:
        if p := self._panel(key):
            p.look = tag
            self._show()

    def _pin(self, key: str, pins: Iterable[str]) -> None:
        at = self._keys.index(key)
        about = self.chosen.panels[at]
        if isinstance(about, About) and about.pins != tuple(pins) and (p := self._panel(key)):
            self.chosen.panels[at] = p.about = with_pins(about, pins)
            if p.look not in p.about.pins:
                p.look = None  # it was let go of
            self._keep()
            self._show()

    @work(exclusive=True, group="look")
    async def _show(self) -> None:
        """Draw, and read the past of what is charted now."""
        self.draw()
        await self.read()

    def action_next(self) -> None:
        if isinstance(p := self.current, AboutPanel):
            p.next()
            self._show()

    def action_pin(self) -> None:
        """Pin the reading that is charted, or let go of it."""
        if isinstance(p := self.current, AboutPanel) and p.tag and p.key in self._keys:
            self._pin(p.key, pinned(p.about.pins, p.tag))

    def on_click(self, event: Any) -> None:
        self.going = None  # a person chose one
        if isinstance(event.widget, Trend) and event.chain == 2:
            self.action_large()

    def action_remove(self) -> None:
        if (p := self.current) and p.key in self._keys:  # gone already, when the key came twice before the panels were redrawn
            at = self._keys.index(p.key)
            del self.chosen.panels[at]
            self.notify(f"removed {p.reading.name}", timeout=4, markup=False)
            self._changed(at)

    def action_shift(self, by: int) -> None:
        panels = self.chosen.panels
        if (p := self.current) is None or p.key not in self._keys:
            return
        at = self._keys.index(p.key)
        if 0 <= (to := at + by) < len(panels):
            panels[at], panels[to] = panels[to], panels[at]
            self._changed(to)

    def action_span(self) -> None:
        spans = list(SPANS)
        self.chosen.span = spans[(spans.index(self.chosen.span) + 1) % len(spans)]
        p = self.current
        self._changed(self._keys.index(p.key) if p and p.key in self._keys else 0)

    def action_go(self, way: str) -> None:
        by = {"left": -1, "right": 1, "up": -self.across, "down": self.across}[way]
        at = self.panels.index(self.current) if self.current else -by
        if 0 <= at + by < len(self.panels):
            self.focus_one(at + by)
