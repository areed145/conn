"""The terminal console's Trends tab: a panel for each reading a person picked, with its value now, a chart of its past and the
limits its alarms have (areed145/conn#117).

The readings and the limits are Sigint's (``GET /api/trends``). Which panels there are, and in which order, is the person's:
the browser keeps it for them, or a file of their own when the console runs in a shell. Conn's server keeps nothing, and its
config can only say what a person who has arranged nothing starts with.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

from rich.console import Group, RenderableType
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

from .chart import chart, exact, number, onoff, past
from .console import ACCENT, BAD, CANVAS, DIM, INK, LINE, PANEL, WARN, Row, Server, Unreachable, clock, dim, grid, moment

SPANS = {"1h": "hour", "1D": "day", "7D": "week"}
KEPT = "CONSOLE_KEPT"  # what the browser kept (terminal.py)
KEPT_MOST = 6000  # and how much of it, as terminal.py has it
MOST = 24  # panels: as many as Sigint gives at a time
FRESH = 60.0  # seconds: the past is a heavier read than the other tabs'
AGAIN = 30.0  # and after one that failed
WIDE, TALL, TALLEST = 46, 11, 20  # a panel's least width, and its height


@dataclass(frozen=True)
class Reading:
    """One reading on a panel: Sigint's tag for it, and what a person calls it."""

    tag: str
    name: str
    unit: str | None = None


@dataclass
class Layout:
    """The panels in order, and how far back they go."""

    panels: list[Reading] = field(default_factory=list)
    span: str = "1D"

    def text(self) -> str:
        """As one line, to keep, in plain letters: the console's start takes no others (terminal.py)."""
        rows = [[r.tag, r.name, r.unit] if r.unit else [r.tag, r.name] for r in self.panels]
        return json.dumps({"span": self.span, "panels": rows}, separators=(",", ":"))

    @classmethod
    def read(cls, text: str | None) -> Layout | None:
        """What was kept, or None when it is nothing, or not a layout: anyone can write in their browser."""
        try:
            got = json.loads(text or "")
            rows = [Reading(*map(str, r[:3])) for r in got["panels"] if len(r) > 1 and r[0]]
            span = got.get("span")
        except (ValueError, KeyError, TypeError):
            return None
        return cls(list({r.tag: r for r in rows}.values())[:MOST], span if isinstance(span, str) and span in SPANS else "1D")


class Shelf:
    """Where a person's layout is kept: in the browser, or, in a shell, in a file with one for each Conn they open."""

    def __init__(self, url: str, web: bool, open_url: Callable[[str], None]) -> None:
        self.url, self.web, self.open_url = url, web, open_url
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        self.file = Path(base) / "conn" / "trends.json"

    def _all(self) -> dict[str, Any]:
        with contextlib.suppress(OSError, ValueError):
            got = json.loads(self.file.read_text())
            return got if isinstance(got, dict) else {}
        return {}

    def load(self) -> Layout | None:
        if self.web:
            return Layout.read(os.environ.get(KEPT))
        return Layout.read(json.dumps(self._all().get(self.url)))

    def save(self, layout: Layout) -> str | None:
        """Keep it. Gives why not, when it can't."""
        if self.web:
            url = "#keep:" + quote(layout.text())
            if len(url) > KEPT_MOST:
                return "that is more than the browser keeps: these panels are gone when you close the page"
            self.open_url(url)
            return None
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps(self._all() | {self.url: json.loads(layout.text())}, indent=1, ensure_ascii=False))
            new.replace(self.file)
        except OSError as e:
            return f"the layout can't be kept in {self.file}: {e.strerror}"
        return None


# -- one panel --
def value_of(r: Reading, row: Row) -> Text:
    """What it is now."""
    if row.get("now") is None:
        return dim("no reading")
    says = ("on" if row["now"] else "off") if onoff(row) else f"{number(row['now'])} {row.get('unit') or r.unit or ''}".strip()
    return Text(says, style=f"bold {BAD if past(row, row['now']) else INK}")


def limits_say(r: Reading, row: Row) -> Text:
    """Its limits in words, each once. One that the mode its site is in holds back is faint."""
    said: dict[str, str] = {}
    unit = row.get("unit") or r.unit or ""
    for x in sorted(row.get("limits") or [], key=lambda x: (x.get("kind") != "limits", bool(x.get("held")))):
        for k, word in (("low", "below"), ("high", "above")):
            if x.get(k) is None:
                continue
            what = {"forecast": "warns before it is", "conditions": "part of an alarm"}.get(str(x.get("kind")), "alarm")
            at = ("on" if word == "above" else "off") if onoff(row) else f"{word} {exact(x[k])} {unit}".strip()
            held = f", not in {x['held']}" if x.get("held") else ""
            said.setdefault(at, f"{what} {at}{held}")
    out = Text(" · ".join(said.values()), style=WARN if said else DIM, no_wrap=True, overflow="ellipsis")
    return out if said else dim("no alarm on it")


class Trend(Static, can_focus=True):
    """A reading's panel. ``Enter`` or a double click shows it large."""

    DEFAULT_CSS = f"""
    Trend {{ height: 100%; border: round {LINE}; border-title-color: {INK}; border-subtitle-color: {DIM}; padding: 0 1; }}
    Trend:focus {{ border: round {ACCENT}; }}
    """

    def __init__(self, reading: Reading) -> None:
        super().__init__()
        self.reading = reading
        self.border_title = Text(reading.name)
        self.row: Row | None = None
        self.times = ("", "")

    def show(self, row: Row | None, since: str, until: str) -> None:
        unit = (row or {}).get("unit") or self.reading.unit  # Sigint has none for a reading no alarm is about
        self.row, self.times = row and row | {"unit": unit}, (since, until)
        self.draw()

    def on_resize(self) -> None:
        self.draw()

    def draw(self) -> None:
        w, h = self.content_size
        if self.row is None:
            self.update(dim("reading its past"))
            return
        if w < 10 or h < 4:
            return
        head = Text.assemble(value_of(self.reading, self.row), "   ", limits_say(self.reading, self.row), no_wrap=True)
        head.truncate(w, overflow="ellipsis")
        self.border_subtitle = f"since {clock(self.row['at'])}" if self._quiet() else ""
        self.update(Group(head, *(chart(self.row, *self.times, w, h - 1) or [dim("nothing in this time")])))

    def _quiet(self) -> bool:
        """Whether its last reading is a while ago, for the time the chart shows: more than a sixth of it."""
        at, since, until = (moment(x) for x in ((self.row or {}).get("at"), *self.times))
        return bool(at and since and until and until - at > (until - since) / 6)


class Large(ModalScreen[None]):
    """One reading over the whole screen, with every limit and the alarm it is from."""

    DEFAULT_CSS = f"""
    Large {{ align: center middle; background: {CANVAS} 60%; }}
    Large > Static {{ width: 96%; height: 92%; padding: 1 2; background: {PANEL}; border: round {ACCENT}; }}
    """

    def __init__(self, panel: Trend) -> None:
        super().__init__()
        self.of = panel

    def compose(self) -> ComposeResult:
        yield Static(id="large")

    def on_resize(self) -> None:
        self.call_after_refresh(self.draw)

    def draw(self) -> None:
        view, row, r = self.query_one("#large", Static), self.of.row or {}, self.of.reading
        w, h = view.content_size
        seen = [x for _, lo, hi, _ in row.get("drawn") or [] for x in (lo, hi)]
        facts: list[tuple[str, RenderableType]] = [("now", value_of(r, row)), ("arrived", clock(row.get("at")) or "never")]
        if seen and not onoff(row):
            unit = row.get("unit") or r.unit or ""
            facts.append(("from", f"{number(min(seen))} to {number(max(seen))} {unit}".strip()))
        for x in row.get("limits") or []:
            says = str(x.get("summary") or x.get("alarm"))
            facts.append((limits_say(r, row | {"limits": [x]}).plain, says))
        facts.append(("tag", r.tag))
        tall = max(h - len(facts) - 3, 6)
        drawn = chart(row, *self.of.times, w, tall) or [dim("nothing in this time")]
        view.update(Group(Text(r.name, style=f"bold {INK}"), Text(""), *drawn, Text(""), grid(*facts)))

    def on_key(self, event: Any) -> None:
        event.stop()
        self.on_click()

    def on_click(self) -> None:
        if self.is_current:
            self.dismiss()


# -- picking a reading --
class Pick(ModalScreen["Reading | None"]):
    """A thing by its name, then one of its readings. ``entity`` starts at that thing's readings."""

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

    def __init__(self, server: Server, entity: str | None = None, title: str = "Which reading?") -> None:
        super().__init__()
        self.server, self.entity, self.title_says = server, entity, title
        self.things: list[Row] = []
        self.readings: list[Reading] = []
        self.where: Row = {}  # the thing they are of, as Sigint gave it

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
        if len(rows) == 1:
            return self.leave(self.readings[0])
        if not rows:  # such as a room: what else is called that stays listed
            return self.say(f"{name} has no reading of its own that Sigint knows" + (": pick another" if self.things else ""))
        self.say(f"{name}: which reading?")
        options = self.query_one(OptionList)
        options.clear_options()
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
        if self.readings:
            self.leave(self.readings[ev.option_index])
        elif ev.option_index < len(self.things):
            self.look(self.things[ev.option_index])

    def action_cancel(self) -> None:
        self.leave(None)

    def leave(self, got: Reading | None) -> None:
        if self.is_current:
            self.dismiss(got)


def _called(name: str, role: str) -> str:
    """``Chest Freezer temperature``, and not ``Freezer Temperature temperature``."""
    role = role.replace("_", " ")
    return name if role.lower() in name.lower() else f"{name} {role}".strip()


def sound(got: Any) -> Row:
    """Sigint's answer, when it is one that can be drawn. Raises when it isn't."""
    for r in got["tags"]:
        numbers = [r.get("now"), *(x.get(k) for x in r.get("limits") or [] for k in ("low", "high"))]
        if before := r.get("before"):
            numbers.append(before["value"])
        for _, low, high, last in r.get("drawn") or []:
            numbers += [math.nan if x is None else x for x in (low, high, last)]
        if not isinstance(r["tag"], str) or not all(x is None or isinstance(x, (int, float)) and abs(x) < 1e100 for x in numbers):
            raise TypeError("not readings")
    return dict(got)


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
        *(Binding(k, f"go('{k}')", show=False) for k in ("left", "right", "up", "down")),
    ]

    def __init__(self, title: str, server: Server, shelf: Shelf, start: list[Row], tid: str) -> None:
        super().__init__(title, id=tid)
        self.server, self.shelf = server, shelf
        given = [Reading(str(r["tag"]), str(r.get("name") or r["tag"]), r.get("unit")) for r in start]
        self.chosen = shelf.load() or Layout(given)
        self.got: Row = {}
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
            await cells.remove_children()
            await cells.mount(*(Trend(r) for r in self.chosen.panels))
            self._arrange()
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
        empty.update("No panels yet. Press a to add a reading, or c on a thing in Places.")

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
        return span != self.chosen.span or not tags.issuperset(self._tags) or time.monotonic() >= self.next_at

    @property
    def _tags(self) -> list[str]:
        return [r.tag for r in self.chosen.panels]

    async def read(self) -> None:
        """Ask for the past of every panel, unless what there is, is recent enough. A change of the panels while Sigint answers is
        read by whoever made it."""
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

    def draw(self) -> None:
        rows = {r["tag"]: r for r in self.got.get("tags") or []}
        blank: Row = {"now": None}
        for p in self.panels:
            row = rows.get(p.reading.tag) or (blank if self.error else None)
            p.show(row, str(self.got.get("since")), str(self.got.get("until")))

    def says(self) -> tuple[str, str]:
        """The status line: what is wrong, or how much there is."""
        if self.error:
            return self.error, WARN
        if self.chosen.panels and self.asked[1] != self.chosen.span:
            return f"trends: reading the last {SPANS[self.chosen.span]}", ""
        n = len(self.chosen.panels)
        over = sum(1 for p in self.panels if p.row and past(p.row, p.row.get("now")))
        what = f"trends: {n} over the last {SPANS[self.chosen.span]}"
        return (f"{over} past {'its limit' if over == 1 else 'their limits'}, {what}", BAD) if over else (what, "")

    # -- arranging --
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in ("large", "remove", "shift") and self.current is None:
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

    def add(self, got: Reading | None) -> None:
        """Put a reading at the end, or go to the panel it already has."""
        if got is None:
            return
        tags = self._tags
        if got.tag in tags:
            return self.focus_one(tags.index(got.tag))
        if len(tags) >= MOST:
            self.notify(f"{MOST} panels are the most there can be: remove one first", severity="warning")
            return
        self.chosen.panels.append(got)
        self.going = len(tags)
        self._changed(len(tags))

    def action_add(self) -> None:
        self.app.push_screen(Pick(self.server), self.add)

    def action_large(self) -> None:
        if self.current and self.current.row:
            self.app.push_screen(Large(self.current))

    def on_click(self, event: Any) -> None:
        self.going = None  # a person chose one
        if isinstance(event.widget, Trend) and event.chain == 2:
            self.action_large()

    def action_remove(self) -> None:
        if (
            p := self.current
        ) and p.reading.tag in self._tags:  # gone already, when the key came twice before the panels were redrawn
            at = self._tags.index(p.reading.tag)
            del self.chosen.panels[at]
            self.notify(f"removed {p.reading.name}", timeout=4, markup=False)
            self._changed(at)

    def action_shift(self, by: int) -> None:
        panels = self.chosen.panels
        if (p := self.current) is None or p.reading.tag not in self._tags:
            return
        at = self._tags.index(p.reading.tag)
        if 0 <= (to := at + by) < len(panels):
            panels[at], panels[to] = panels[to], panels[at]
            self._changed(to)

    def action_span(self) -> None:
        spans = list(SPANS)
        self.chosen.span = spans[(spans.index(self.chosen.span) + 1) % len(spans)]
        p = self.current
        self._changed(self._tags.index(p.reading.tag) if p and p.reading.tag in self._tags else 0)

    def action_go(self, way: str) -> None:
        by = {"left": -1, "right": 1, "up": -self.across, "down": self.across}[way]
        at = self.panels.index(self.current) if self.current else -by
        if 0 <= at + by < len(self.panels):
            self.focus_one(at + by)
