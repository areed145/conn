"""The terminal console: Conn's main interface for a person, opened by ``conn`` with no command and served in the
browser at ``/`` by ``conn serve`` (:mod:`conn.terminal`).

After a Home that says what needs a person it has a tab for each question a person asks, which joins the panels this Conn
is configured with (:mod:`conn.tabs`). The highlighted
row is shown in full below its table: a case or a command with what every piece knows about it. The keys act on that row,
and each action goes to the piece that owns it, whose answer or refusal is shown as it is. Built on `Textual
<https://textual.textualize.io>`_, and laid out for a phone as well as a wide terminal.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from time import monotonic
from typing import Any, TypeVar

from rich.console import Group, RenderableType
from rich.style import Style
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.css.query import NoMatches
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Header, Input, Static, TabbedContent, TabPane

from . import alarm_draft, alarm_maker, alarm_seer, alarms_tab, asking, holding, workflows
from . import console as C
from .alarm_words import rule_tag, says_tag, upper
from .console import (
    ACCENT,
    ACCENT_SOFT,
    BAD,
    CANVAS,
    DIM,
    GOOD,
    INK,
    LINE,
    NARROW,
    PANEL,
    WARN,
    Refused,
    Row,
    Server,
    Unreachable,
    aged,
)
from .forms import Ask
from .layout import Kept, Reading, Shelf
from .map_screen import MapScreen
from .panels import cut_off
from .projects import Picking
from .readings import beside
from .story import Story, Which
from .tabs import ALARMS, JOINED, MOVED, TRENDS, VALUES, Line, Tab, columns_for, drawn, errors_of, lines_of, tabs_for, title_of
from .trends import Pick, TrendsPane

THEME = Theme(
    name="areed145-dark",
    dark=True,
    primary=ACCENT,
    secondary=ACCENT,
    accent=ACCENT,
    foreground=INK,
    background=CANVAS,
    surface=PANEL,
    panel=PANEL,
    success=GOOD,
    warning=WARN,
    error=BAD,
    variables={
        "block-cursor-background": ACCENT_SOFT,
        "block-cursor-foreground": INK,
        "block-cursor-text-style": "none",
        "footer-key-foreground": ACCENT,
        "border": LINE,
        "border-blurred": LINE,
    },
)
W = TypeVar("W", bound=Widget)
HOME = "home"


@dataclass(frozen=True)
class Action:
    """One thing a key does to the highlighted row. ``ask`` names the field a person types, if there is one."""

    key: str
    name: str  # in conn.actions
    says: str
    question: str
    ask: str | None = None
    hint: str = ""
    needed: bool = False
    step: bool = False  # on a case: it is for one of the case's open steps, not the case


TRIAGE = (
    Action("a", "accept_case", "accept", "Accept this case: you're on it?"),
    Action("x", "decline_case", "false alarm", "Decline this case as a false alarm?", "reason",
           "What was it? Sigint learns from this"),
    Action("m", "merge_case", "part of another", "Which case is this one part of?"),
)
STAYS, ANYWAY = "or_stays_closed_because", "close_anyway_because"  # names no step's form has
DECIDED, WHY = "what_was_decided", "why_it_was_decided"  # names no step's form has
ACTIONS: dict[str, tuple[Action, ...]] = {
    "triage": TRIAGE,
    "undecided": (Action("v", "decide_case", "decide", "What was decided on this case?"),),
    "retrospectives": (
        Action("b", "write_retrospective", "look back", "What did you learn from this case?"),
        Action("n", "skip_retrospective", "nothing to learn", "Is there nothing to learn from this case?", "reason",
               "why, if you like"),
    ),
    "cases": (
        Action("o", "handoff_task", "hand off", "Hand this case's step to whom?", "to",
               "a person, queue:NAME or agent:NAME", True, step=True),
        Action("e", "close_anyway", "close", "Close this case before everything is back?", "reason", "why it closes now", True),
    ),
    "work": (
        Action("c", "claim_task", "claim", "Claim this task?"),
        Action("d", "complete_task", "done", "Complete this task?"),
    ),
    "handovers": (
        Action("a", "accept_handover", "accept", "Accept this handover: its work becomes yours?"),
        Action("x", "decline_handover", "decline", "Decline this handover?", "reason", "why"),
        Action("w", "withdraw_handover", "withdraw", "Take your own offer back?"),
    ),
    "notes": (
        Action("d", "finish_note", "done", "Is this note done?"),
        Action("u", "remind_note", "remind", "When should it remind you?", "remind", "such as 20m, 15:00 or Friday", True),
    ),
    "commands": (
        Action("a", "approve_command", "approve", "Approve this command? Helm checks it again, then runs it.", "note",
               "a note, if any"),
        Action("x", "reject_command", "reject", "Reject this command?", "note", "why it shouldn't run", True),
        Action("w", "cancel_command", "withdraw", "Withdraw your own command?", "note", "a note, if you like"),
        Action("p", "hold", "pause", "Pause this command? It can't run until someone who may approve it lifts that.", "reason",
               "why, if you like"),
    ),
    "changes": (
        Action("a", "agree_change", "agree", "Agree to this change? Less is told or stopped while it holds."),
        Action("x", "turn_down_change", "turn down", "Turn this change down, or take back your own?", "why",
               "why not; your own needs none"),
    ),
    "holds": (
        Action("l", "lift_hold", "lift", "Lift this hold? A command still needs its approvals.", "reason",
               "why it is safe to go on", True),
    ),
    "answers": (Action("a", "ask", "ask Seer", "Ask Seer", "question", "a question about the site", True),),
}
NOTE = Action(".", "write_note", "note", "Write a note?")
NOTED = [("text", "what you noticed", True), ("remind", "when to remind you, such as 20m, 15:00 or Friday", False)]
CASES = ("cases", "triage", "undecided", "retrospectives")  # the panels whose rows are cases
BIG = Action("g", "change_retrospective_rule", "big cases", "Which cases should ask what you learned?")
LEARNED = [
    ("lesson", "what to do or check first the next time", True),
    ("why_it_happened", "as far as you know", False),
    ("left_to_do", "each becomes a case for you; put ; between two", False),
]
APPROVALS = {"approve_command", "reject_command", "cancel_command", "request_command", "hold", "lift_hold",
             "agree_change", "turn_down_change"}


def help_for(tabs: list[str], actions: Callable[[str], list[Action]], allowed: set[str], explains: bool = True,
             asks: bool = True) -> str:  # fmt: skip
    """The keys, and under each tab only the ones this console offers there."""
    where = {
        "triage": ("Cases", "a case to triage"), "cases": ("Cases", "any case"),
        "undecided": ("Cases", "a case after triage, or that closed before you decided"), "work": ("Cases", "a step of yours"),
        "retrospectives": ("Cases", "a big case that is over"),
        "handovers": ("Cases", "a handover"), "notes": ("Cases", "a note"),
        "commands": ("Approvals", "a command"), "holds": ("Approvals", "something on hold"),
        "changes": ("Approvals", "a change that waits for a second person"),
        "answers": ("Seer's answers", "ask, any time"),
    }  # fmt: skip
    out: list[str] = []
    for panel, (tab, what) in where.items():
        if MOVED[panel] in tabs and (offered := actions(panel)):
            keys = ", ".join(f"[b]{a.key}[/] {a.says}" for a in offered)
            out.append(f"[b]{tab}[/], {what}\n       {keys}")
    if explains and (some := " and ".join(f"[b]{x.capitalize()}[/]" for x in ("cases", "alerts") if x in tabs)):
        out.append(f"{some}\n       [b]y[/] why: what moved around the alarm, and what moved first")
    if "cases" in tabs:
        change = ", and change them" if "save_process" in allowed else ""
        out.append(f"[b]Cases[/], [b]Alarms[/], any time\n       [b]s[/] the steps of each kind of case{change}")
    if BIG.name in allowed and "cases" in tabs:
        out.append(f"[b]Cases[/], any time\n       [b]{BIG.key}[/] say which cases are big")
    if "places" in tabs:
        out.append("[b]Places[/]\n       [b]→[/] open, [b]←[/] close, or [b]enter[/]")
        if asks:
            out[-1] += ", [b]a[/] ask for a command"
        if TRENDS in tabs:
            out[-1] += ", [b]c[/] chart it in Trends"
    if "alarms" in tabs and "change_alarm" in allowed:
        out.append("[b]Alarms[/], what can page you\n       [b]n[/] new, [b]d[/] describe one to Seer, [b]e[/] change,"
                   "\n       [b]o[/] turn off or on,"
                   " [b]u[/] undo the change, [b]l[/] another week of a trial, [b]x[/] remove")
    if TRENDS in tabs:
        out.append("[b]Trends[/], a panel\n       [b]a[/] add, [b]x[/] remove, [b]<[/] [b]>[/] move it, [b]enter[/] large,"
                   "\n       [b]space[/] chart its next reading, [b]p[/] pin that one, [b]t[/] an hour, a day or a week")
    if "system" in tabs:
        out.append("[b]System[/], a piece\n       [b]o[/] open its own console")
    return HELP.replace("ROWS", "\n".join(out))


HELP = f"""[b {ACCENT}]Keys[/]

[b]1-9[/]    a tab, by its number
[b]\\[ ][/]    the tab before, the tab after
[b]↑ ↓[/]    move; the row is in full below
[b]tab[/]    to the detail below, and back
[b]/[/]      filter this tab
[b]esc[/]    clear the filter
[b]N[/]      another project, or all of them,
         when there are several
[b]M[/]      the map, on the highlighted row's place
[b]W[/]      charts, and pages of other services,
         when some are set up
[b].[/]      a note, on the highlighted case or
         alarm or on the shift, with a reminder
[b]r[/]      refresh now
[b]0[/]      go to another piece, when it is set up
[b]q[/]      quit

[b {ACCENT}]On the highlighted row[/]
ROWS

Conn sends each to the piece that owns it,
and shows what that piece answers.

On a phone, tap a tab, a row or a key,
and swipe to scroll.

[dim]any key closes this[/]"""


def keyed(lines: list[Line]) -> dict[str, Line]:
    """The rows by a key each, in order. Two rows a panel can't tell apart still both show."""
    out: dict[str, Line] = {}
    for line in lines:
        k = key = line.key
        n = 1
        while key in out:
            n += 1
            key = f"{k} ({n})"
        out[key] = line
    return out


class Splash(ModalScreen[None]):
    DEFAULT_CSS = f"""
    Splash {{ align: center middle; background: {CANVAS}; }}
    Splash > Static {{ width: auto; height: auto; }}
    """

    def compose(self) -> ComposeResult:
        yield Static(C.banner(self.app.size.width))

    def on_mount(self) -> None:
        self.set_timer(1.5, self.close)

    def close(self) -> None:
        if self.is_current:
            self.dismiss()

    def on_key(self, event: Any) -> None:
        event.stop()
        self.close()

    def on_click(self) -> None:
        self.close()


class Help(ModalScreen[None]):
    DEFAULT_CSS = f"""
    Help {{ align: center middle; background: {CANVAS} 60%; }}
    Help > VerticalScroll {{ width: 60; max-width: 96%; height: auto; max-height: 96%; padding: 1 2; background: {PANEL};
                             border: round {ACCENT}; }}
    """

    def __init__(self, says: str) -> None:
        super().__init__()
        self.says = says

    def compose(self) -> ComposeResult:
        yield VerticalScroll(Static(self.says))

    def close(self) -> None:
        if self.is_current:  # a second key can be waiting behind the one that closed it
            self.dismiss()

    def on_key(self, event: Any) -> None:
        event.stop()
        self.close()

    def on_click(self) -> None:
        self.close()


class Rows(DataTable[Any]):
    """A panel's table."""

    @property
    def key(self) -> str | None:
        """The highlighted row's key. The message that says it moved can still be on its way."""
        rows = self.ordered_rows
        return rows[self.cursor_row].key.value if 0 <= self.cursor_row < len(rows) else None


class AlertRows(Rows):
    """The alerts: the arrows and Enter show what one set off, and fold it away."""

    BINDINGS = [Binding("right", "app.fold(False)", "unfold"), Binding("left", "app.fold(True)", "fold")]


class PlaceRows(Rows):
    """The hierarchy's table: the arrows open and close a row, as in Lattice's tree, and so does Enter."""

    BINDINGS = [
        Binding("right", "app.open_place(True)", "open"),
        Binding("left", "app.open_place(False)", "close"),
    ]


def pane_for(title: str, name: str, tab: Tab, tid: str) -> TabPane:
    """The tab: its table over the highlighted row in full. Its actions are keys in both, and come first in the
    footer, because a phone's footer shows only a few. Only those the highlighted row takes show (``check_action``)."""
    acts = [a for panel in ("work", "undecided", "retrospectives", "triage", "cases", *tab.panels) for a in ACTIONS.get(panel, ())
            if MOVED.get(panel, panel) == MOVED.get(tab.panels[0], tab.panels[0])]  # fmt: skip
    keys = [Binding(a.key, f"app.act('{a.name}')", a.says) for a in dict.fromkeys(acts)]
    if "retrospectives" in tab.panels:
        keys.append(Binding(BIG.key, "app.big_cases", BIG.says))
    if "health" in tab.panels:
        keys.append(Binding("o", "app.open_piece", "open"))
    if name == "places":
        keys.append(Binding("a", "app.command", "ask for"))
        keys.append(Binding("c", "app.chart", "chart"))
        keys.append(Binding("h", "app.next_hierarchy", "arrange"))
    if name in ("cases", "alerts"):
        keys.append(Binding("y", "app.explain", "why"))
    if name == "alerts":
        keys.append(Binding("o", "app.case_of_alert", "its case"))
    if name in ("cases", "alarms"):
        keys.append(Binding("s", "app.workflows", "steps"))
    if name == "alarms":
        keys.append(Binding("n", "app.new_alarm", "new"))
        keys.append(Binding("d", "app.describe_alarm", "describe one"))
        keys += [Binding(key, f"app.alarm('{what}')", says) for what, (key, says) in alarms_tab.KEYS.items()]
    keys += [Binding("slash", "app.filter", "filter"), Binding("escape", "app.unfilter", "clear", show=False)]
    kind: type[TabPane] = type("PanelPane", (TabPane,), {"BINDINGS": keys})
    rows = {"places": PlaceRows, "alerts": AlertRows}.get(name, Rows)
    table = rows(id=f"{tid}-rows", cursor_type="row", cursor_foreground_priority="renderable")
    detail = VerticalScroll(Static(id=f"{tid}-detail"), classes="page")
    return kind(Content(title), Static(classes="choices"), Vertical(table, detail), id=tid)


class ConnConsole(Picking[None]):
    TITLE = "conn"
    OPEN_SAYS = ("case or alert is open", "cases or alerts are open")
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{ background: {CANVAS}; }}
    * {{ scrollbar-background: {CANVAS}; scrollbar-background-hover: {CANVAS}; scrollbar-corner-color: {CANVAS};
         scrollbar-color: {LINE}; }}
    Header {{ background: {PANEL}; color: {ACCENT}; }}
    Footer {{ background: {PANEL}; }}
    TabbedContent {{ height: 1fr; }}
    Tabs {{ background: {PANEL}; }}
    TabPane {{ padding: 0; }}
    DataTable {{ height: 1fr; background: {CANVAS}; border: round {LINE}; scrollbar-size: 1 1; }}
    DataTable:focus {{ border: round {ACCENT}; }}
    DataTable > .datatable--header {{ background: {PANEL}; color: {INK}; text-style: bold; }}
    DataTable > .datatable--cursor {{ background: {ACCENT_SOFT}; }}
    .page {{ height: 1fr; border: round {LINE}; padding: 0 1; scrollbar-size: 1 1; }}
    .page:focus {{ border: round {ACCENT}; }}
    #filter {{ display: none; height: 3; border: round {ACCENT}; background: {CANVAS}; }}
    #filter.open {{ display: block; }}
    #status {{ height: 1; padding: 0 1; background: {PANEL}; color: {DIM}; }}
    """
    BINDINGS = [
        Binding("q", "quit", "quit"),
        Binding("question_mark", "help", "keys"),
        *(Binding(str(i), f"tab_at({i})", f"tab {i}", show=False) for i in range(1, 10)),
        Binding("left_square_bracket", "step(-1)", "tab before", show=False),
        Binding("right_square_bracket", "step(1)", "tab after", show=False),
        Binding("M", "map", "map"),
        Binding("W", "widgets", "charts"),
        Binding("r", "refresh", "refresh"),
        Binding("full_stop", "note", "note"),
    ]

    def __init__(
        self, server: Server, *, tab: str = HOME, splash: bool = True, approvals: bool = True, read_only: bool = False,
        refresh: float = 15.0
    ) -> None:
        super().__init__()
        self.register_theme(THEME)
        self.theme = THEME.name
        self.server = server
        self.first_tab = tab
        self.splash = splash
        self.approvals = approvals
        self.read_only = read_only
        self.every = refresh
        self.where = self.switch_base = server.url
        self.info: Row = {}
        self.panels: dict[str, Row] = {}  # as Conn last gave them, in the order it is configured with
        self.layout: dict[str, Tab] = {}  # the tabs after Home, by name
        self.lines: dict[str, dict[str, Line]] = {}  # each tab's rows, by key
        self.allowed: set[str] = set()  # the actions offered here
        self.every_value = False  # whether the last values under Places are open
        self.unfolded: set[str] = set()  # the alerts under which those they set off show
        self.were_open = False  # and whether they were before a filter opened them
        self.making: list[Row] = []  # alarms that were left half made, the newest last
        self.partly: dict[str, Row] = {}  # changes to alarms that may be saved only in part, by the alarm
        self.trends: TrendsPane | None = None  # the tab of charts, when there is a Sigint to read
        self.on_call: list[Row] = []  # who holds each role, and whether pages reach them, for Home
        self.ids: dict[str, str] = {HOME: HOME}  # each tab's widget id, by its name: a panel's can be anything
        self.filters: dict[str, str] = {}
        self.about: dict[str, str] = {}  # and what that row is about
        self.shown: dict[str, str] = {}  # the row each detail shows, by its key
        self.latest: tuple[str, list[Row], float] | None = None  # the last case's latest values, and when they were read
        self.opened: set[str] | None = None  # what is open in the hierarchy, by id; None: as Conn opens it
        self.hierarchy: str | None = None  # the one that was picked of a namespace's several; None: its first
        self.stale: set[str] = set()  # panels Conn says have changed since they were read

    # -- layout --
    def compose(self) -> ComposeResult:
        yield Header(icon="")
        with TabbedContent(id="tabs"):
            with TabPane("1 Home", id=HOME):
                yield Static(classes="choices")
                with VerticalScroll(classes="page", id="home-page"):
                    yield Static(C.dim("asking the pieces"), id="home-view")
        yield Input(id="filter", placeholder="words to look for")
        yield Static(id="status")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.shelf = Shelf(self.server.url, self.is_web, lambda url: self.open_url(url, new_tab=False))
        self.project = self.shelf.project()  # as it was left; the node's own when there is none, or it is gone
        self.say("connecting")
        self._focus()
        if self.splash:
            self.push_screen(Splash(), lambda _: self.refresh_bindings())
        self.start()

    async def on_unmount(self) -> None:
        await self.server.close()

    @property
    def tab(self) -> str:
        active = self._base("#tabs", TabbedContent).active
        return next((name for name, tid in self.ids.items() if tid == active), HOME)

    @property
    def tabs(self) -> list[str]:
        return list(self.ids)

    def _table(self, name: str) -> Rows:
        return self._base(f"#{self.ids[name]}-rows", Rows)

    def _base(self, selector: str, kind: type[W]) -> W:
        """A widget of the main screen, also while the splash, the keys or a question cover it."""
        if not self.screen_stack:
            raise NoMatches(f"the screen with {selector} is gone")
        return self.screen_stack[0].query_one(selector, kind)

    @contextlib.contextmanager
    def _till_closed(self) -> Iterator[None]:
        """For what can still be under way as the console closes: its widgets and its screen go first, and only then this."""
        try:
            yield
        except NoMatches:
            if self.is_running:
                raise

    def say(self, what: str, style: str = "") -> None:
        line = Text.assemble(
            (self.where, f"bold {ACCENT}"), ("  ·  ", DIM), (what, style or DIM), no_wrap=True, overflow="ellipsis"
        )
        self._base("#status", Static).update(line)

    def on_resize(self, event: Any) -> None:
        self.call_after_refresh(self._redraw)

    def _redraw(self) -> None:
        with self._till_closed():
            self.draw_choices()
            if self.tab == HOME:
                self._draw_home()
            elif self.tab in self.layout:
                self._draw(self.tab)

    # -- reading --
    @work(exclusive=True, group="start")
    async def start(self) -> None:
        """Ask which panels this Conn has, for as long as it takes, then add a tab for each and keep them up to date."""
        with self._till_closed():
            await self._start()

    async def _start(self) -> None:
        while not self.info:
            try:
                info = await self.server.get("/api/info")
                await self._read_projects()
                overview, self.on_call = await asyncio.gather(
                    self.server.get("/api/overview", **self.of_project),
                    self._who_is_on_call("dispatch" in info.get("neighbors", ()))
                )
            except Unreachable as e:
                self.say(str(e), BAD)
                await asyncio.sleep(3)
                continue
            try:
                self.allowed = {a for a in info["actions"] if not self.read_only and (self.approvals or a not in APPROVALS)}
                self.panels = {p["name"]: p for p in overview if p["name"] != HOME}  # the first tab has that name
                if {"sigint", "dispatch"} & set(info.get("neighbors", ())):
                    self.panels[ALARMS] = {"name": ALARMS, "title": "Alarms", "columns": [], "rows": [], "error": None}
                viewer, site = self.server.viewer or info["viewer"], info["site"]
                viewer += " (read only)" if self.read_only else ""
            except (KeyError, TypeError):
                self.say(f"{self.server.url} answers, but not as Conn does", BAD)
                await asyncio.sleep(3)
                continue
            tabs = self._base("#tabs", TabbedContent)
            if self.is_web:  # a page starts without the focus, and the footer would hide the row's keys until a tap
                self.app_focus = True  # before the tabs are added: it goes back to Home, which would open over the tab asked for
            self.layout = tabs_for(self.panels)
            self._sort()  # before the tabs are there: a key can open one while the others are added
            # Trends comes after Places, or last of the tabs that are always the same
            known = [name for name in self.layout if name in JOINED]
            before = "places" if "places" in known else known[-1] if known else ""
            if "sigint" not in info.get("neighbors", ()):
                before = "+none"
            elif not before:
                await self._add_trends(tabs, info, 2)
            for name, tab in self.layout.items():
                i = len(self.ids) + 1
                tid = "p-" + tid if (tid := re.sub(r"[^\w-]", "-", name)) in self.ids.values() or tid[:1].isdigit() else tid
                self.ids[name] = tid if tid not in self.ids.values() else f"{tid}-{i}"
                await tabs.add_pane(pane_for(f"{i} {tab.title}" if i < 10 else tab.title, name, tab, self.ids[name]))
                if name == before:
                    await self._add_trends(tabs, info, len(self.ids) + 1)
            self.info = info
            self.draw_choices()  # on the tabs that are there now
            self.where = self.sub_title = f"{site} · {viewer}"
        self._draw_home()
        self._summary()
        here = {*self.layout} | ({TRENDS} if self.trends else set())
        first = self.first_tab if self.first_tab in here else MOVED.get(self.first_tab, self.first_tab)
        if first in self.ids and first != HOME:
            self.action_tab(first)
        else:
            if first != HOME:
                self.notify(f"no tab {self.first_tab!r} here", severity="warning", markup=False)
            self._focus()
        self.poll()
        self.follow()

    async def _add_trends(self, tabs: TabbedContent, info: Row, i: int) -> None:
        self.ids[TRENDS] = TRENDS
        self.trends = TrendsPane(f"{i} Trends" if i < 10 else "Trends", self.server, self.shelf, info.get("trends") or [], TRENDS)
        if {"save_alarm", "save_recipient"} <= self.allowed:
            self.trends.start_alarm = lambda reading: self._make(None, reading)
        await tabs.add_pane(self.trends)

    @work(exclusive=True, group="poll")
    async def poll(self, now: bool = False) -> None:
        """Read the current tab now and then every few seconds, and sooner when Conn says it changed."""
        with self._till_closed():
            while True:
                if self.tab == TRENDS and self.trends:
                    await self.trends.read()
                    self._summary()
                elif now or self.tab != HOME:  # Home was read with the panels
                    await self._read(self.tab)
                now = True
                for _ in range(int(self.every)):
                    await asyncio.sleep(1)
                    here = self.layout[self.tab].panels if self.tab in self.layout else ()
                    if self.stale and (self.tab == HOME or self.stale & set(here)):
                        break

    async def _read(self, name: str) -> None:
        try:
            await self._read_projects()
            shown = self.project
            if name == HOME:
                self.stale.clear()
                overview, self.on_call = await asyncio.gather(
                    self.server.get("/api/overview", **self.of_project),
                    self._who_is_on_call("dispatch" in self.info.get("neighbors", ()))
                )
                if shown != self.project:  # another was picked meanwhile, and that is being read
                    return
                got = {p["name"]: p for p in overview}
                if (self.opened is not None or self.hierarchy) and "hierarchy" in got:  # the overview doesn't know which
                    got["hierarchy"] = await self._places()
                gone = {"rows": [], "error": "this Conn no longer has this panel"}
                self.panels = {name: p if name == ALARMS else got.get(name, p | gone) for name, p in self.panels.items()}
                self._sort()
                self._draw_home()
            else:
                panels = self.layout[name].panels
                self.stale.difference_update(panels)
                asked = self.opened, self.hierarchy
                read = await asyncio.gather(*(self._panel(p) for p in panels))
                if name == "system":
                    self.on_call = await self._who_is_on_call("dispatch" in self.info.get("neighbors", ()))
                if shown != self.project:
                    return
                fresh: dict[str, Row] = dict(zip(panels, read, strict=True))
                if asked != (self.opened, self.hierarchy):  # something was opened or picked meanwhile, and that is being read
                    fresh.pop("hierarchy", None)
                self.panels |= fresh
                self._sort(name)
                self._draw(name)
            self._summary()
        except Unreachable as e:
            self.say(str(e), BAD)

    async def _read_projects(self) -> None:
        """Which projects there are. When Conn can't say, those there were: an older one has none."""
        with contextlib.suppress(Unreachable):
            if rows := await self.server.get("/api/projects"):
                self.projects_read(rows)

    def project_changed(self) -> None:
        """Nothing of the one before stays on the screen, and what was open in its places isn't there in this one."""
        if why := self.shelf.save_project(self.project):
            self.notify(why, severity="warning", markup=False)
        self.panels = {name: p | {"rows": [], "error": None} for name, p in self.panels.items()}
        self.on_call, self.opened, self.hierarchy = [], None, None
        self._sort()
        self._redraw()
        self._summary()
        self.poll(True)

    async def _panel(self, name: str) -> Any:
        """One panel. When Conn can't give it, its last rows and why, so that the tab's other panels go on."""
        try:
            if name == "hierarchy":
                return await self._places()
            if name == ALARMS:
                return await alarms_tab.read(self.server, self.of_project)
            return await self.server.get(f"/api/panels/{name}", **self.of_project)
        except Unreachable as e:
            return self.panels[name] | {"error": str(e)}

    async def _who_is_on_call(self, asked: bool) -> list[Row]:
        """Who holds each role, and whether pages reach them. Nobody when Dispatch can't say: Home shows a Dispatch that is
        down."""
        with contextlib.suppress(Unreachable):
            if asked:
                return list(await self.server.get("/api/on-call", **self.of_project))
        return []

    async def _places(self) -> Any:
        """The hierarchy that was picked, with what is open here."""
        picked = {"hierarchy": self.hierarchy} if self.hierarchy else {}
        opened = {} if self.opened is None else {"open": sorted(self.opened) or [""]}
        return await self.server.get("/api/hierarchy", **opened, **picked, **self.of_project)

    @work(exclusive=True, group="follow")
    async def follow(self) -> None:
        """Hear which panels changed, while this Conn follows Relay. Without that, the timer alone redraws them."""
        while self.info.get("live"):
            with contextlib.suppress(Unreachable):  # the panels' own reads say why
                async for event in self.server.live():
                    if event.get("type") == "refresh":
                        self.stale.update(event["panels"])
            await asyncio.sleep(5)

    # -- drawing --
    def _sort(self, *names: str) -> None:
        """Put the panels' rows on the tabs that show them."""
        for name in names or self.layout:
            self.lines[name] = keyed(lines_of(self.layout[name], self.panels, self.on_call, self.every_value, self.unfolded))

    def _draw_home(self) -> None:
        if self.info:
            view = home_view(self.size.width - 4, self.layout, self.lines, self.panels, self.on_call)
            self._base("#home-view", Static).update(view)

    def _visible(self, name: str) -> dict[str, Line]:
        want = self.filters.get(name, "").lower().split()
        lines = self.lines[name]
        return {k: x for k, x in lines.items() if all(w in x.text for w in want)} if want else lines

    def _line(self) -> Line | None:
        """The highlighted row of the tab on the screen."""
        return self._visible(self.tab).get(self._table(self.tab).key or "") if self.tab in self.layout else None

    def _draw(self, name: str) -> None:
        """Fill the tab's table, staying on the selected row, and show that row in full."""
        rows = self._visible(name)
        t = self._table(name)
        columns = columns_for(self.layout[name], list(rows.values()), self.size.width < NARROW)
        keys = list(rows)
        held = t.key or self.shown.get(name)
        if held not in rows:  # its key can change, and a key of the keyboard should still be about the same thing
            held = next((k for k, x in rows.items() if x.about == self.about.get(name)), held)
        at = keys.index(held) if held in rows else min(t.cursor_row, len(keys) - 1) if held else 0
        top = t.scroll_y
        with self.batch_update(), t.prevent(DataTable.RowHighlighted):
            t.clear(columns=True)
            if name == "places":
                t.border_title = self._arranged()
            t.add_columns(*(C.label(c) for c in columns))
            for k, r in rows.items():
                t.add_row(*(drawn(c, r) for c in columns), key=k)
            if rows:
                t.move_cursor(row=at, animate=False, scroll=False)
                t.scroll_to(y=top if at else 0, animate=False)
        self._detail(name, keys[at] if rows else None)

    def _detail(self, name: str, key: str | None) -> None:
        """Show a row in full: the row itself at once, then the case or command it is, from its owner."""
        view = self._base(f"#{self.ids[name]}-detail", Static)
        self.refresh_bindings()  # which keys show depends on the row
        error = errors_of(self.layout[name], self.panels)
        if key is None:
            if not error:  # back on the same row when its owner answers again
                self.shown.pop(name, None)
            self.workers.cancel_group(self, "detail")
            empty = "nothing matches the filter" if self.filters.get(name) else "nothing here"
            view.update(Text(error, style=BAD) if error else C.dim(empty))
            return
        line = self.lines[name][key]
        self.about[name] = line.about
        row, whole = line.row, self._whole(line)
        views: dict[str, Callable[[Row], RenderableType]] = {
            "hierarchy": C.place_view, "alerts": C.alert_view, "answers": C.answer_view, "sites": C.liveness_view,
            "sources": C.liveness_view}  # fmt: skip
        draw = _every_view if key == VALUES else views.get(line.panel, C.row_view)
        if line.panel == ALARMS:
            draw = self._alarm_view
        if self.shown.get(name) != key:
            self.shown[name] = key
            view.update(draw(row))
            if isinstance(view.parent, VerticalScroll):
                view.parent.scroll_home(animate=False)
        elif whole is None:
            view.update(draw(row))
        if whole:
            self._fetch(name, key, *whole)

    def _whole(self, line: Line) -> tuple[str, Callable[[Row], RenderableType]] | None:
        name, row = line.panel, line.row
        if name in ("cases", "undecided", "retrospectives") and row.get("id"):
            return f"/api/case/{row['id']}", C.case_view
        if name == "alerts" and row.get("case_id"):
            return f"/api/case/{row['case_id']}", lambda got: C.alert_view(row, got)
        if name == "work" and row.get("case_id"):
            return f"/api/case/{row['case_id']}", C.case_view
        if name == "commands" and row.get("id"):
            return f"/api/command/{row['id']}", C.command_view
        return None

    @work(exclusive=True, group="detail")
    async def _fetch(self, name: str, key: str, path: str, draw: Callable[[Row], RenderableType]) -> None:
        await asyncio.sleep(0.15)  # rows passed on the way to another aren't read
        with self._till_closed():
            await self._show(name, key, path, draw)

    async def _show(self, name: str, key: str, path: str, draw: Callable[[Row], RenderableType]) -> None:
        try:
            got = await self.server.get(path)
        except Unreachable as e:
            self.say(str(e), BAD)
            if self.shown.get(name) == key and name == "alerts" and (line := self.lines[name].get(key)):
                self._base(f"#{self.ids[name]}-detail", Static).update(C.alert_view(line.row))  # it can have cleared since
            return
        if self.shown.get(name) != key:
            return
        view = self._base(f"#{self.ids[name]}-detail", Static)
        case = got.get("case") or {} if path.startswith("/api/case/") else {}
        if case.get("state") != "open" or not case.get("entities"):
            view.update(draw(got))
            return
        # The latest values take a moment, and nobody waits for them to accept an alarm. Those there were stay meanwhile, and when
        # Sigint doesn't say them this time: Relay's own would show a value that is in alarm as a good one.
        had = self.latest if self.latest and self.latest[0] == path else None
        view.update(draw(got | {"state": aged(had[1], monotonic() - had[2])} if had else got))
        try:
            now = await self.server.get("/api/latest", entity=case["entities"][:100])
        except Unreachable as e:
            now = {"state": got.get("state") or [], "errors": {"sigint": str(e)}}  # Relay's, as the case has them
        if self.shown.get(name) != key:
            return
        state = now["state"]
        if had and "sigint" in now["errors"]:  # Relay's are new, and Sigint's the ones there were
            state = beside(state, [x for x in aged(had[1], monotonic() - had[2]) if x.get("from") == "sigint"])
        self.latest = (path, state, monotonic())
        view.update(draw(got | {"state": state, "errors": (got.get("errors") or {}) | now["errors"]}))

    @on(DataTable.RowHighlighted)
    def _moved(self, ev: DataTable.RowHighlighted) -> None:
        name = next((n for n, tid in self.ids.items() if ev.data_table.id == f"{tid}-rows"), HOME)
        key = self._table(name).key if name != HOME else None  # where it is now, not where it was when this was sent
        if key and key != self.shown.get(name) and key in self._visible(name):
            self._detail(name, key)

    def _summary(self) -> None:
        name = self.tab
        if name == HOME:
            n = len(C.attention(self.panels, self.on_call))
            return self.say(f"{n} thing{'s' if n > 1 else ''} to look at" if n else "nothing needs you")
        if name == TRENDS and self.trends:
            return self.say(*self.trends.says())
        tab, lines = self.layout[name], self.lines[name]
        if error := errors_of(tab, self.panels):
            return self.say(error, WARN)
        words = self.filters.get(name)
        n = _count(lines.values())
        what = f"{_count(self._visible(name).values()):,} of {n:,} match {words!r}" if words else f"{n:,}"
        self.say(f"{tab.title.lower()}: {what}")

    # -- acting --
    def _offered(self, panel: str) -> list[Action]:
        """What this console may do to a row of this panel."""
        return [a for a in ACTIONS.get(panel, ()) if a.name in self.allowed]

    def _act_on(self, name: str) -> tuple[Action, Row] | None:
        """The action, and what of the highlighted row it is about; None when that row doesn't take it."""
        if name == "ask" and self.tab == "answers":  # it needs no row
            return next(((a, {"title": "Seer answers from what the other pieces know."}) for a in self._offered("answers")), None)
        line = self._line()
        acts = [(panel, row) for panel, row in line.acts if not cut_off(row)] if line else []
        return next(((a, row) for panel, row in acts for a in self._offered(panel) if a.name == name), None)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Show and take only the keys that do something to the highlighted row."""
        if action == "act" and self.tab in self.layout:
            return self._act_on(str(parameters[0])) is not None
        if action == "workflows":
            return "cases" in self.tabs and self.tab in ("cases", "alarms")
        if action == "map":
            return "lattice" in self.info.get("neighbors", ())
        if action == "widgets":
            return bool(self.info.get("charts") or self.info.get("widgets"))
        if action == "command":
            return self._thing() is not None
        if action == "next_hierarchy":
            return bool(self._hierarchies())
        if action == "case_of_alert":
            return self._case_line() is not None
        if action == "fold":
            row = line.row if self.tab == "alerts" and (line := self._line()) else {}
            head = row.get("under") or (row.get("id") if row.get("knock_ons") else None)
            return head is not None and (head in self.unfolded) is parameters[0]
        if action == "explain":
            return self._alert_of(self._line()) is not None
        if action == "note":
            return NOTE.name in self.allowed and "dispatch" in self.info.get("neighbors", ())
        if action == "big_cases":
            return BIG.name in self.allowed
        if action == "chart" and self.tab in self.layout:
            return bool(self.trends and (line := self._line()) and (line.row.get("id") or line.row.get("entity")))
        if action == "new_alarm":
            return self.tab == "alarms" and {"save_alarm", "save_recipient"} <= self.allowed
        if action == "describe_alarm":
            needs = {"draft_alarm", "save_alarm", "save_recipient"}
            return self.tab == "alarms" and needs <= self.allowed and "seer" in self.info.get("neighbors", ())
        if action == "alarm":
            return str(parameters[0]) in self._alarm_takes()
        if action == "filter" and self.tab in (HOME, TRENDS):
            return False
        if action == "open_piece" and not parameters and self.tab in self.layout:
            return (line := self._line()) is not None and line.panel == "health"
        return super().check_action(action, parameters)

    def action_note(self) -> None:
        """Keep what a person noticed: on the highlighted case, or on the shift."""
        line = self._line() if self.tab in self.layout else None
        case, thing, row = None, {}, line.row if line else {}
        if line and not cut_off(row):  # one at a site that can't be reached takes no note
            case = row.get("id") if line.panel in CASES else row.get("case_id") if line.panel in ("work", "alerts") else None
            if line.panel == "alerts" and not case and row.get("entities"):  # it may never have one
                thing = {"entity": str(row["entities"][0]), "entity_name": str(row.get("name") or row["entities"][0])}
        about = f"On the case: {title_of(row)}" if case else f"On {thing['entity_name']}" if thing else "On the shift."

        def answered(got: dict[str, str] | None) -> None:
            if got is not None:
                self._send(NOTE, str(case) if case else None, got | (thing if not case else {}))

        self.push_screen(Ask(NOTE.question, about, "keep it", NOTED), answered)

    def action_act(self, name: str) -> None:
        """Ask before sending: which row, and what its owner needs to know."""
        panel, found = self.tab, self._act_on(name)
        if found is None:
            return
        action, row = found
        if action.step:
            self._ask_step(action, panel, str(row["id"]), str(row.get("title") or ""))
            return
        if name == "close_anyway":
            self._ask_anyway(action, panel, row)
            return
        if name == "merge_case":
            self._ask_into(action, panel, row)
            return
        if name == "write_retrospective":
            self._ask_back(action, panel, row)
            return
        if name == "complete_task" and {"estimates", "unsafe_while"} & set(row.get("decision") or {}):
            self._ask_options(action, panel, row)
            return
        self._ask_about(action, row)

    @work(group="act")
    async def _ask_options(self, action: Action, panel: str, row: Row) -> None:
        """Ask what was decided with what each option would cost in view, and keep that with the decision. Without an answer the
        site's own estimates stand alone: nobody waits for Seer to decide."""
        compared = None
        with contextlib.suppress(Unreachable, TimeoutError):
            async with asyncio.timeout(2):
                seen = await self.server.get(f"/api/case/{row['case_id']}")
                compared = seen.get("options")
                now: Row = next((t for t in (seen.get("case") or {}).get("tasks") or [] if t["id"] == row["id"]), {})
                row = row | {"unsafe": now.get("unsafe")}  # an alarm since the row was drawn
        if len(self.screen_stack) > 1 or self.tab != panel:  # they went on to something else meanwhile
            return
        self._ask_about(action, row, compared)

    def _ask_about(self, action: Action, row: Row, compared: Row | None = None) -> None:
        """Ask what the owner of a row needs to know, then send it."""
        name = action.name
        fields = [(action.ask, action.hint, action.needed)] if action.ask else []
        form = _form(row) if name == "complete_task" else []
        asked = row.get("decision") if name == "complete_task" else {} if name == "decide_case" else None
        if asked is not None:
            fields = _decision_fields(asked)
        left = row.get("still_on") if name == "complete_task" else None  # finishing it closes the case, with an alarm on
        if left and left.get("may_stay_closed") and left.get("again_after_s"):  # last: the first field is the step's own
            form = [*form, (STAYS, "only if nobody is to hear of it again", False)]
        missing = row.get("not_back") if name == "complete_task" else None  # finishing it leaves the case open for these
        if missing:
            form = [*form, (ANYWAY, "leave empty to keep it open until they are back", False)]
        target = None if name == "ask" else str(row["id"])

        def answered(got: dict[str, str] | None) -> None:
            if got is None:
                return
            stays = {"stay_closed": why} if (why := got.pop(STAYS, "")) else {}
            stays |= {"close_anyway": why} if (why := got.pop(ANYWAY, "")) else {}
            made = _decision(asked, got) if asked is not None else {}  # leaves what the form asked for in got
            if made and (by := C.went_by(row, compared, str(made["decided"]))):
                made["evidence"] = by
            if name in ("agree_change", "turn_down_change"):
                self._send(action, target, dict(got) | {"owner": row.get("owner") or "sigint"})
            elif name != "complete_task":
                done = {"checked": [c["id"] for c in again["checks"]]} if again else {}
                self._send(action, target, (made or dict(got)) | done)
            else:
                result = {"result": _typed(row, got)} if _form(row) else {}
                self._send(action, target, result | ({"decision": made} if made else {}) | stays)

        if name == "lift_hold":
            who = str(self.info.get("person") or self.server.viewer or self.info.get("viewer") or "")

            def lifts(got: dict[str, str] | None) -> None:
                if got is not None:
                    self._send(action, target, holding.lifted(row, who, got))

            self.push_screen(holding.lift(row, who, str(row.get("what") or "")), lifts)
            return
        options = [f"{i} {o}" for i, o in enumerate((asked or {}).get("options") or [], 1)]  # a line each: a phone is narrow
        if costs := C.options_of(row, compared) if asked else []:
            money = str((row["decision"].get("worth") or {}).get("money") or "")
            says = {o["name"]: C.says_option(o, money) for o in costs}
            options = [f"{line}\n   {says[o]}" if o in says else line
                       for line, o in zip(options, row["decision"]["options"], strict=True)]  # fmt: skip
            options += [compared["result"]["says"]] if compared else []
        again = row.get("restart") if name == "approve_command" else None  # then whoever approves says what they checked
        about = "\n".join([title_of(row), *([C.starts_again(again)] if again else []), *C.leaves_on(left), *C.not_back(missing),
                           *options])  # fmt: skip
        checks = again["checks"] if again else None
        self.push_screen(Ask(action.question, about, action.says, fields + form, checks=checks), answered)

    async def _open_steps(self, case_id: str) -> tuple[list[Row], list[str]]:
        """A case's open steps, and who could take one: whoever is on call or next, and the queues somebody holds. A step that
        somebody else has can go to a queue, and only they can offer it to a person."""
        got = await self.server.get(f"/api/case/{case_id}")
        steps = [t for t in got["case"].get("tasks") or [] if t.get("state") in ("ready", "claimed")]
        theirs = all(t.get("assignee") not in (None, "", got.get("viewer")) for t in steps)
        people = [] if theirs else (got.get("people") or [])[:4]
        return steps, [*people, *(f"queue:{q}" for q in (got.get("queues") or [])[:4])]

    @work(group="act")
    async def _ask_step(self, action: Action, panel: str, case_id: str, title: str) -> None:
        """Ask about an open step of a case, whoever has it. The panel has only the case, so its steps are read first."""
        try:
            steps, takers = await self._open_steps(case_id)
        except Unreachable as e:
            return self.notify(str(e), severity="warning", markup=False)
        if len(self.screen_stack) > 1 or self.tab != panel:  # they went on to something else meanwhile
            return
        if not steps:
            return self.notify("this case has no open step", severity="warning")
        many = len(steps) > 1
        hint = ", ".join([*takers, "agent:NAME or a person"]) if takers else action.hint
        fields = [("step", f"its number, 1 to {len(steps)}", True)] if many else []
        fields += [("to", hint, True), ("note", "what they should know", False)]
        steps_say = ", ".join((f"{i} " if many else "") + f"{t.get('title')} ({C.holder(t)})" for i, t in enumerate(steps, 1))
        about = f"{title}: {steps_say}"

        def answered(got: dict[str, str] | None) -> None:
            if got is None:
                return
            which = {str(i): t for i, t in enumerate(steps, 1)}
            if step := which.get(got.pop("step", "1")):
                self._send(action, str(step["id"]), _to(got), case_id, step)
            else:
                self.notify(f"there is no such step: say 1 to {len(steps)}", severity="warning")

        self.push_screen(Ask(action.question, about, action.says, fields), answered)

    @work(group="act")
    async def _ask_anyway(self, action: Action, panel: str, row: Row) -> None:
        """Ask why a case closes though something isn't back. Any other case closes with its last step."""
        try:
            back = (await self.server.get(f"/api/case/{row['id']}"))["case"].get("recovery") or {}
        except Unreachable as e:
            return self.notify(str(e), severity="warning", markup=False)
        if len(self.screen_stack) > 1 or self.tab != panel:  # they went on to something else meanwhile
            return
        if not back.get("missing"):
            return self.notify("it waits for nothing to be back: it closes with its last step, or by itself")

        def answered(got: dict[str, str] | None) -> None:
            if got is not None:
                self._send(action, str(row["id"]), dict(got))

        about = "\n".join([title_of(row), *C.how_far_back(back)])
        self.push_screen(Ask(action.question, about, action.says, [("reason", action.hint, True)]), answered)

    @work(group="act")
    async def _ask_into(self, action: Action, panel: str, row: Row) -> None:
        """Ask which other open case a case is part of, those that opened nearest to it first."""
        try:
            seen = await self.server.get(f"/api/case/{row['id']}")
        except Unreachable as e:
            return self.notify(str(e), severity="warning", markup=False)
        if len(self.screen_stack) > 1 or self.tab != panel:  # they went on to something else meanwhile
            return
        others = seen.get("others")
        if seen["case"].get("triage") != "pending":
            return self.notify("somebody else answered this case meanwhile", severity="warning")
        if others is None:
            return self.notify("the other cases couldn't be read: try again in a moment", severity="warning")
        if not others:
            return self.notify("no other case is open")
        at = await self.push_screen_wait(Which(action.question, [
            Text.assemble(str(x.get("title")), (f"  {C.clock(x.get('opened'))}", DIM)) for x in others]))  # fmt: skip
        if at is None:
            return
        into = others[at]
        about = f"{title_of(row)}\nis part of\n{into.get('title')}\n\nThis one closes, and its alarms go on in the other."

        def answered(got: dict[str, str] | None) -> None:
            if got is not None:
                self._send(action, str(row["id"]), {"into": into["id"]})

        self.push_screen(Ask("Part of another case?", about, action.says, []), answered)

    @work(group="act")
    async def _ask_back(self, action: Action, panel: str, row: Row) -> None:
        """Ask what a case taught, under what happened, which only the whole case says."""
        try:
            facts = (await self.server.get(f"/api/case/{row['id']}"))["case"].get("facts") or []
        except Unreachable as e:
            return self.notify(str(e), severity="warning", markup=False)
        if len(self.screen_stack) > 1 or self.tab != panel:  # they went on to something else meanwhile
            return

        def answered(got: dict[str, str] | None) -> None:
            if got is not None:
                left = [x for t in got.get("left_to_do", "").split(";") if (x := t.strip())]
                self._send(action, str(row["id"]), {"lesson": got["lesson"], "why": got.get("why_it_happened", ""),
                                                    "follow_ups": left})  # fmt: skip

        about = "\n".join(x for x in (title_of(row), C.what_happened(facts)) if x)
        self.push_screen(Ask(action.question, about, "keep it", LEARNED), answered)

    def _alert_of(self, line: Line | None) -> tuple[str | None, str | None] | None:
        """The alert, or the case, that the highlighted row can be explained by."""
        if line is None or self.trends is None:
            return None
        if line.panel == "alerts":
            return str(line.row["id"]), None
        case = line.row.get("case_id") if line.panel == "work" else line.row.get("id") if line.panel in CASES else None
        return (None, str(case)) if case else None

    def _case_line(self) -> str | None:
        """The key of the row under Cases of the case that the highlighted alert is on, or else of one that it set off."""
        line = self._line() if self.tab == "alerts" else None
        if line is None:
            return None
        there = {x.about: k for k, x in reversed(self.lines.get("cases", {}).items())}
        # when somebody declined the case of a cause, what it set off is on a case of its own
        on = [x.get("case_id") for x in (line.row, *(line.row.get("knock_ons") or []))]
        return next((there[f"case/{c}"] for c in on if f"case/{c}" in there), None)

    def action_case_of_alert(self) -> None:
        """Go to the case, where it can be accepted and worked."""
        if key := self._case_line():
            self._go_to_case(key)

    def _go_to_case(self, key: str) -> None:
        self.action_look("cases")
        self._draw("cases")
        self._table("cases").move_cursor(row=list(self._visible("cases")).index(key))

    @work(group="act")
    async def action_map(self) -> None:
        """Where the highlighted row is, with everything else that is open. A case picked there opens under Cases."""
        if len(self.screen_stack) > 1:
            return
        row = line.row if (line := self._line()) else {}
        if case := row.get("case_id") if line and line.panel != "alerts" else None:  # a step says which case, not where
            known = [c for p in ("cases", "triage") for c in self.panels.get(p, {}).get("rows", [])]
            row = next((c for c in known if c.get("id") == case), row)
        start = [str(i) for i in [*(row.get("entities") or []), row.get("entity"), row.get("target"), row.get("id")] if i]
        found = await self.push_screen_wait(MapScreen(self.server, self.of_project, start, self.every))
        if found is None or "cases" not in self.layout:
            return
        if (key := self._row_of(found)) is None:  # opened since Cases was read
            await self._read("cases")
            key = self._row_of(found)
        if key:
            self._go_to_case(key)
        else:
            self.notify("that case is no longer open", severity="warning")

    @work(group="act")
    async def action_widgets(self) -> None:
        """Conn's charts, and the pages its web page shows in frames. A terminal can't, so the one picked opens in a browser."""
        widgets = [{"title": "Charts", "url": at}] if (at := self.info.get("charts")) else []
        widgets += self.info.get("widgets") or []
        if len(self.screen_stack) > 1 or not widgets:
            return
        picked = await self.push_screen_wait(Which("Open in a browser", [Text(str(w["title"])) for w in widgets]))
        if picked is not None:
            url = str(widgets[picked].get("link") or widgets[picked]["url"]).replace("{theme}", "dark")
            self.open_url(url if self.is_web or not url.startswith("/") else self.server.url.rstrip("/") + url)

    def _row_of(self, case: str) -> str | None:
        return next((k for k, x in self.lines.get("cases", {}).items() if x.about == f"case/{case}"), None)

    @work(group="act")
    async def action_explain(self) -> None:
        """What moved around the alarm of the highlighted row."""
        line = self._line()
        if line is None or (of := self._alert_of(line)) is None or len(self.screen_stack) > 1:
            return
        alert, case = of

        async def find() -> str | None:
            if alert or case is None:
                return alert
            rows = (await self.server.get(f"/api/case/{case}"))["case"].get("alerts") or []
            first = next((a for a in rows if a.get("joined") == "opened"), rows[0] if rows else None)
            return str(first["id"]) if first else None

        accept = self._act_on("accept_case")
        can = accept is not None and accept[1].get("id") == case
        watch = {"save_alarm", "save_recipient"} <= self.allowed
        called = str(line.row.get("case") or line.row.get("summary") or title_of(line.row))
        got = await self.push_screen_wait(Story(self.server, called, find, can, watch))
        if got is None:
            return
        what, track = got
        if what == "watch" and track:
            self._make(None, track)
        elif (now := self._act_on("accept_case")) and now[1].get("id") == case:
            self.action_act("accept_case")
        else:
            self.notify("somebody else took this case meanwhile", severity="warning")

    def action_workflows(self) -> None:
        """How each kind of case is worked, from the one the highlighted case is of."""
        row = line.row if self.tab == "cases" and (line := self._line()) else {}
        self.push_screen(workflows.Workflows(self.server, "save_process" in self.allowed, row.get("process")))

    @work(group="act")
    async def action_big_cases(self) -> None:
        """Ask which cases are big, starting from what Dispatch goes by now."""
        panel = self.tab
        try:
            seen = await self.server.get("/api/retrospective-rule")
        except Unreachable as e:
            return self.notify(f"Dispatch doesn't say which cases are big: {e}", severity="warning", markup=False)
        if len(self.screen_stack) > 1 or self.tab != panel:
            return

        def answered(got: dict[str, str] | None) -> None:
            if got is None:
                return
            rule, version = _rule(got), seen["version"]
            if seen["changed"] and rule == _rule(_rule_now(seen["own"])):  # as the file has it, so go by the file again
                self._send(replace(BIG, name="restore_retrospective_rule"), None, {"version": version})
            else:
                self._send(BIG, None, {"rule": rule, "version": version})

        about = "Any one of these makes a case big. It counts for cases that end from now on."
        about += f"\nThe config file says: {_rule_says(seen['own'])}"
        self.push_screen(Ask(BIG.question, about, "save", RULE, _rule_now(seen["rule"])), answered)

    @work(group="act")
    async def _send(
        self, action: Action, target: str | None, fields: Row, case_id: str = "", step: Row | None = None
    ) -> None:
        """Send it, unless the ``step`` it is about changed hands while the question was open."""
        if step:
            try:
                now = next((t for t in (await self._open_steps(case_id))[0] if t["id"] == step["id"]), None)
            except Unreachable as e:
                return self.notify(str(e), title=f"not done: {action.says}", severity="warning", markup=False)
            if now is None or any(now.get(k) != step.get(k) for k in ("state", "assignee", "queue")):
                text = f"it changed while you were asked: {f'now {C.holder(now)}' if now else 'no longer open'}"
                return self.notify(text, title=f"not done: {action.says}", severity="warning", timeout=12, markup=False)
        if action.name == "ask":
            self.notify("asked; the answer shows here when Seer has it")
        try:
            got = await self.server.act(action.name, target, fields)
        except Refused as e:  # the owner's refusal, in its own words
            self.notify(str(e), title=f"not done: {action.says}", severity="error", timeout=12, markup=False)
        except Unreachable as e:  # an owner can be slow and still do it
            text = f"{e}. It may have been done all the same: look before you try again."
            self.notify(text, title=f"no answer: {action.says}", severity="warning", timeout=20, markup=False)
        else:
            waits = action.name not in ("agree_change", "turn_down_change") and isinstance(got, dict) and got.get("asked") is True
            waits = waits or holding.still_on(action.name, got)
            self.notify("answered" if action.name == "ask" else f"{'it waits, somebody else has to agree' if waits else 'sent'}"
                        f": {action.says}", timeout=5)
        self.poll(now=True)

    # -- alarms --
    def _alarm_view(self, row: Row) -> RenderableType:
        return alarms_tab.view(row, self.panels[ALARMS]["whole"])

    def _alarm_takes(self) -> dict[str, str]:
        """What can be done with the highlighted alarm, each with its owner's action for it."""
        line = self._line() if self.tab == "alarms" else None
        return alarms_tab.takes(line.row, self.panels[ALARMS]["whole"], self.allowed) if line else {}

    def action_alarm(self, what: str) -> None:
        takes, line = self._alarm_takes(), self._line()
        if line and what in takes:
            if what == "change" and line.row["kind"] == alarms_tab.MADE:
                self._make(line.row["of"]["id"])
            else:
                self._alarm(what, takes[what], line.row)

    def action_new_alarm(self) -> None:
        self._make(None)

    @work(group="act")
    async def action_describe_alarm(self) -> None:
        """Say what an alarm is for, and go on with what Seer makes of it."""
        if len(self.screen_stack) == 1 and (draft := await self.push_screen_wait(alarm_seer.Describe(self.server))):
            self._make(None, seers=draft)

    @work(group="act")
    async def _make(self, alarm_id: str | None, on: Row | None = None, seers: Row | None = None) -> None:
        """Make an alarm, or change one that a person made. A new one that was left half filled in is there again, unless it is
        ``on`` a reading that is picked already, or ``seers`` draft."""
        draft, server, tab = seers, self.server, self.tab
        if seers:
            self.making.append(seers)  # from here on it is only gone once it is saved
        try:
            if not (alarm_id or on or seers):
                draft = await self._left_half_made()
            if alarm_id and (draft := self.partly.get(alarm_id)) is None:
                draft = await alarm_maker.draft_from(server, alarm_id)
                if draft is None:
                    says = "it says more than this form can show, so changing it here would lose some of it"
                    self.notify(says, title="can't be changed here", severity="warning", timeout=12)
                    return
            elif on:
                draft = await alarm_maker.new_draft(server, on["tag"], await server.get("/api/readings", **on["where"]))
            elif draft is None or "watch" not in draft:  # Seer didn't find what to watch
                pick = Pick(server, title="What should the alarm watch?")
                if not isinstance(got := await self.push_screen_wait(pick), Reading):
                    self._half_made(draft)
                    return
                new = await alarm_maker.new_draft(server, got.tag, pick.where)
                if draft:
                    self._made(draft)
                    self.making.append(new := alarm_seer.onto(draft, new))
                draft = new
            site = {"site": draft["site"]} if draft.get("site") else {}
            hears = await server.get("/api/hears", **site)
            modes = await alarm_maker.modes_for(server, draft)
        except Unreachable as e:
            self.notify(str(e), title="can't start", severity="error", timeout=12, markup=False)
            self._half_made(seers)
            return
        if self.tab != tab or len(self.screen_stack) > 1:  # they went on to something else
            self._half_made(seers)
            return
        if draft.get("two"):
            asks = [("why", "why, if it is to miss more than now", False)]
            about = "Such a change waits until somebody else agrees. A stricter one is made at once."
            said = await self.push_screen_wait(Ask("It takes two people to weaken this alarm", about, "go on", asks))
            if said is None:
                return
            draft["why"] = said.get("why") or ""
        saved = await self.push_screen_wait(alarm_maker.Maker(server, draft, hears, modes))
        if not alarm_id:
            self._made(draft)
            if not saved and not draft.get("moved"):
                self.making.append(draft)
                self._half_made(draft)
        elif saved or draft.get("moved") or not draft.get("tries"):
            self.partly.pop(alarm_id, None)
        else:
            self.partly[alarm_id] = draft
            says = "it may be saved only in part: check who hears about it, or press e to go on where you left it"
            self.notify(says, severity="warning", timeout=15)
        if saved:
            says = alarm_maker.saved_says(saved, draft.get("stage") == "on")
            self.notify(says, timeout=5 if len(says) < 60 else 15, markup=False)
        self.poll(now=True)

    def _made(self, draft: Row) -> None:
        self.making = [d for d in self.making if d is not draft]

    def _half_made(self, draft: Row | None) -> None:
        if draft:
            self.notify("n in Alarms goes on where you left it", timeout=6)

    async def _left_half_made(self) -> Row | None:
        """The newest that was left. Seer's is in the list of alarms too: one that was finished or removed there is over."""
        while self.making:
            d = self.making[-1]
            if not d.get("id") or d.get("tries"):  # what came of a try is found out when it is saved again
                return d
            try:
                if (await self.server.get(alarm_draft.alarm_at(d["id"])))["alarm"]["version"] == d["version"]:
                    return d
            except Unreachable as e:
                if e.status != 404:
                    raise
            self._made(d)
        return None

    @work(group="act")
    async def _alarm(self, what: str, action: str, row: Row) -> None:
        """Change an alarm, after a form or a question. Its owner says no in its own words."""
        of, title, says = row["of"], str(row["title"]), alarms_tab.KEYS[what][1]
        asked = False  # whether the owner was asked to change it
        maybe = "It may have been done all the same: look before you try again."

        me = str(self.info.get("person") or self.server.viewer or self.info.get("viewer") or "")
        two = alarms_tab.second_asks(of, what, me)  # for an alarm that takes two people to turn off

        def later(got: Any) -> str:
            if (got or {}).get("asked"):
                return ": it waits, somebody else has to agree"
            return ": it counts in a moment" if (got or {}).get("pending") else ""

        said_why: Row = {}

        async def change(now: Row) -> Any:
            if of.get("second_person") and what == "change":
                said_why.clear()  # what was typed before Sigint said no
                said_why.update(alarms_tab.second_said(of, what, me, {k: now.pop(k) for k in ("why", "for") if k in now}))
            fields = {"version": of["version"], "change": alarms_tab.change_of(of, now) | {"on": what != "off" and (
                what == "on" or bool(of.get("on")))} | said_why}  # fmt: skip
            return await self.server.act(action, of["id"], fields)

        try:
            if what == "change":
                roles = []
                if "to" in (of.get("can") or []):
                    site = {"site": of["site"]} if of.get("site") else {}
                    roles = (await self.server.get("/api/hears", **site))["roles"]
                asks = alarms_tab.fields_of(row["kind"], of, roles)
                asks += [alarms_tab.Ask(name, name, "", note=hint) for name, hint, _ in two]

                async def send(now: Row) -> str | None:
                    try:
                        got = await change(now) or {}
                    except Refused as e:
                        return str(e)
                    except Unreachable as e:
                        return f"{e}. {maybe}"
                    self.notify("saved" + later(got), timeout=5)
                    return None

                if self.tab == "alarms" and len(self.screen_stack) == 1:  # they can have gone on to something else
                    await self.push_screen_wait(alarms_tab.Form(title, asks, send))
                self.poll(now=True)
                return
            about, question = [title], {
                "off": "Turn it off: nobody is told any more?", "on": "Turn it on?", "restore": "Go back to the original?",
                "longer": "Run the trial another week? Nobody is told.",
                "remove": "Remove it, and what it listed?" if of.get("stage") in ("draft", "trial") else
                          "Remove it: nobody is told any more?",
            }[what]  # fmt: skip
            if what == "off":  # what else goes quiet with it
                fields = {"version": of["version"], "change": alarms_tab.change_of(of, {}) | {"on": False}, "dry_run": True}
                mind = await self.server.act(action, of["id"], fields)
                about += [upper(str(x)) + "." for x in (mind or {}).get("warnings") or []]
            if self.tab != "alarms" or len(self.screen_stack) > 1:
                return
            if of.get("weakened") and two:
                about.append(says_tag(of["weakened"] if of["weakened"].get("how") else rule_tag(of), C.clock))
            if (got := await self.push_screen_wait(Ask(question, "\n".join(about), says, two))) is None:
                return
            said_why.update(alarms_tab.second_said(of, what, me, got))
            said, asked = f"done: {says}", True
            if what == "remove":
                said = await alarms_tab.take_away(self.server, of, said_why)
            elif row["kind"] == alarms_tab.MADE:
                said = await alarms_tab.decide(self.server, of, what == "on")
            elif what == "restore":
                said += later(await self.server.act(action, of["id"], {"version": of["version"]} | said_why))
            else:
                said += later(await change({}))
            self.notify(said, timeout=5 if len(said) < 60 else 20, markup=False)
        except Refused as e:
            self.notify(str(e), title=f"not done: {says}", severity="error", timeout=12, markup=False)
        except Unreachable as e:
            text = f"{e}. {maybe if asked else 'Nothing was changed.'}"
            self.notify(text, title=f"no answer: {says}", severity="warning", timeout=20, markup=False)
        self.poll(now=True)

    # -- the front door --
    def action_open_piece(self, name: str = "") -> None:
        """Go to a piece's own console: the one named, or the highlighted one. ``0`` does it from any tab."""
        row: Row
        if name:
            row = next((r for r in self.panels["health"]["rows"] if r["piece"] == name), {})
        else:
            row = line.row if (line := self._line()) and line.panel == "health" else {}
        if row.get("piece") == "conn":
            self.notify("you are here")
        elif row.get("url"):
            self.visit(row["piece"], row["url"])
        else:
            self.notify("no link to it: OPS_OS_LINKS says where the pieces are", severity="warning")

    @on(DataTable.RowSelected, "#system-rows")
    def _open(self) -> None:
        if self.tab == "system" and (line := self._line()) and line.panel == "health":
            self.action_open_piece()

    # -- the hierarchy --
    def _hierarchies(self) -> list[Row]:
        """Those there are to pick from: none where there is only one."""
        return list((self.panels.get("hierarchy") or {}).get("hierarchies") or [])

    def _arranged(self) -> Text | None:
        """Which hierarchy the table shows, and the others."""
        if not (there := self._hierarchies()):
            return None
        return Text("  ").join(Text(str(h["label"]), style=f"bold reverse {ACCENT}" if h["shown"] else DIM) for h in there)

    def action_next_hierarchy(self) -> None:
        """Show the same things by the next hierarchy, such as by route."""
        names = [str(h["name"]) for h in self._hierarchies()]
        if not names:
            return
        now = self.hierarchy or next(str(h["name"]) for h in self._hierarchies() if h["shown"])
        self.hierarchy = names[(names.index(now) + 1) % len(names)] if now in names else names[0]
        self.opened = None
        self.poll(now=True)

    def action_open_place(self, want: bool | None = None, key: str = "") -> None:
        """Open or close the highlighted thing; None does whichever it isn't. Closing one that is shut goes to its parent."""
        table, rows = self._table("places"), self._visible("places")
        key = key or table.key or ""
        if (line := rows.get(key)) is None:
            return
        if line.panel == "state":  # these are all here already
            if key == VALUES and self.every_value is not want:
                self.every_value = not self.every_value
                self._sort("places")
                self._draw("places")
            elif want is False and VALUES in rows:
                table.move_cursor(row=list(rows).index(VALUES))
            return
        row = line.row
        is_open = row.get("open")
        if is_open is not None and self.opened is not None:  # what was asked for last, which may still be on its way
            is_open = str(row["id"]) in self.opened
        if want is False and not is_open:
            if (parent := key.rpartition("/")[0]) in rows:
                table.move_cursor(row=list(rows).index(parent))
            return
        if is_open is None:
            return
        if is_open is want:
            if row["open"] is not want:  # asked for already, and not read: perhaps nobody answered
                self.poll(now=True)
            return
        if self.opened is None:
            self.opened = {str(r["id"]) for r in self.panels["hierarchy"]["rows"] if r.get("open")}
        self.opened = self.opened ^ {str(row["id"])}
        self.poll(now=True)

    def action_fold(self, fold: bool | None = None, key: str = "") -> None:
        """Show what the highlighted alert set off, or fold it away; None does whichever it isn't."""
        table, rows = self._table("alerts"), self._visible("alerts")
        if (line := rows.get(key or table.key or "")) is None:
            return
        head = str(line.row.get("under") or line.key)
        if fold is None and line.row.get("under"):  # one under it has nothing to unfold
            return
        if not line.row.get("under") and not line.row.get("knock_ons") or fold is (head not in self.unfolded):
            return
        self.unfolded ^= {head}
        if head in rows:
            table.move_cursor(row=list(rows).index(head))
        self._sort("alerts")
        self._draw("alerts")

    @on(DataTable.RowSelected, "#alerts-rows")
    def _toggle_alert(self, ev: DataTable.RowSelected) -> None:
        self.action_fold(key=ev.row_key.value or "")

    @on(DataTable.RowSelected, "#places-rows")
    def _toggle_place(self, ev: DataTable.RowSelected) -> None:
        self.action_open_place(key=ev.row_key.value or "")  # the cursor may have moved on

    def _thing(self) -> str | None:
        line = self._line() if self.tab == "places" else None
        return asking.offered(self.info, self.allowed, line.row if line else None)

    @work(group="act")
    async def action_command(self) -> None:
        """Ask for a command on the highlighted thing, and follow it."""
        target, line = self._thing(), self._line()
        if target is None or line is None or len(self.screen_stack) > 1:
            return
        name = str(line.row.get("name") or target)
        if (got := await self.push_screen_wait(asking.EntityCommands(self.server, target, name, self.allowed))) is not None:
            await self.push_screen_wait(asking.Followed(self.server, got, self.allowed))
            self.poll(now=True)

    def action_chart(self) -> None:
        """Put the highlighted thing, or one of its readings, on a panel in Trends."""
        if (line := self._line()) and (found := line.row.get("id") or line.row.get("entity")) and self.trends:
            self.push_screen(Pick(self.server, str(found), "A panel about what?", whole=True), self._charted)

    def _charted(self, got: Kept | None) -> None:
        if got and self.trends:
            self.trends.add(got)  # before the tab is there, so that it knows where the focus goes
            self.action_tab(TRENDS)

    # -- keys --
    def _focus(self) -> None:
        if self.tab == TRENDS and self.trends:
            return self.trends.focus_one()
        self._base("#home-page" if self.tab == HOME else f"#{self.ids[self.tab]}-rows", Widget).focus()

    def action_tab(self, name: str) -> None:
        tabs = self._base("#tabs", TabbedContent)
        if tabs.active != self.ids[name]:  # hidden with the focus in it, a tab can take the screen back when its focus moves on
            tabs.screen.set_focus(None)
        tabs.active = self.ids[name]
        self._focus()

    def action_look(self, name: str) -> None:
        """Open the tab that has the rows a line on Home is about."""
        self.filters.pop(name, None)  # it could hide the very rows the line is about
        self.action_tab(name)

    def action_tab_at(self, i: int) -> None:
        if i <= len(self.tabs):
            self.action_tab(self.tabs[i - 1])

    def action_step(self, by: int) -> None:
        self.action_tab(self.tabs[(self.tabs.index(self.tab) + by) % len(self.tabs)])

    @on(TabbedContent.TabActivated)
    def _tab_changed(self) -> None:
        with self._till_closed():
            self._opened()

    def _opened(self) -> None:
        self._close_filter()
        if not self.info:
            return
        self._focus()  # also after a tap on the tab, so that the row's keys work and show
        if self.is_web:
            self.open_url(f"#{self.tab}", new_tab=False)  # the page puts it in its address (static/terminal.html)
        self._redraw()
        self._summary()
        self.poll(now=True)

    def action_refresh(self) -> None:
        self.say("refreshing")
        if self.trends:
            self.trends.next_at = self.trends.things_at = 0.0
        if self.info:
            self.poll(now=True)
        elif self.tabs == [HOME]:  # not while the tabs are being added
            self.start()

    def action_help(self) -> None:
        asks = asking.offered(self.info, self.allowed, {"id": "any"}) is not None
        self.push_screen(Help(help_for(self.tabs, self._offered, self.allowed, self.trends is not None, asks)))

    def action_filter(self) -> None:
        box = self._base("#filter", Input)
        box.value = self.filters.get(self.tab, "")
        box.add_class("open")
        box.focus()

    def _close_filter(self) -> None:
        box = self._base("#filter", Input)
        if box.has_class("open"):
            box.remove_class("open")
            self._focus()

    @on(Input.Submitted, "#filter")
    def _filtered(self, ev: Input.Submitted) -> None:
        self._apply(ev.value.strip())
        self._close_filter()

    def action_unfilter(self) -> None:
        self._apply("")

    def _apply(self, words: str) -> None:
        if self.tab in self.layout:
            had = self.filters.get(self.tab, "")
            self.filters[self.tab] = words
            if self.tab == "places" and bool(words) is not bool(had):  # look through the last values too, then as it was
                self.were_open, self.every_value = self.every_value, bool(words) or self.were_open
                self._sort("places")
            self._draw(self.tab)
            self._summary()

    def on_key(self, event: Any) -> None:
        if event.key == "escape" and self._base("#filter", Input).has_class("open"):
            event.stop()
            self._close_filter()


def home_view(
    width: int, tabs: dict[str, Tab], lines: dict[str, dict[str, Line]], panels: dict[str, Row], on_call: list[Row]
) -> RenderableType:
    """What needs a person, each line a way to its tab, then the pieces, then the first rows of every other tab."""
    todo: list[RenderableType] = []
    for panel, says in C.attention(panels, on_call):
        at = "system" if panel == "on_call" and "system" in tabs else MOVED.get(panel, panel)
        go = Style(meta={"@click": f"app.look({at!r})"}) if at in tabs else Style.parse(str(says.style))
        todo.append(Text.assemble(("● ", str(says.style)), (says.plain, go)))  # a link has a color of its own
    out: list[RenderableType] = [C.heading("Needs a look"), *(todo or [Text("nothing", style=GOOD)])]
    if (pieces := panels.get("health")) and not pieces["error"]:
        out += [Text(""), C.heading(pieces["title"]), C.pieces_view(pieces["rows"])]
    for name, tab in tabs.items():
        rows, error = [x for x in lines[name].values() if not x.row.get("under")], errors_of(tab, panels)
        if name == "alarms":  # they are what could happen: what did is under Alerts
            continue
        if name == "system" and "health" in tab.panels and not error:  # its pieces are above, and what is wrong at the top
            continue
        out += [Text(""), Text.assemble((tab.title, f"bold {ACCENT}"), (f"  {_count(rows)}", DIM))]
        if error:
            out.append(Text(error, style=DIM if all(e.startswith("add ") for e in error.split("; ")) else BAD))
        if not rows:
            out += [] if error else [C.dim("nothing")]
            continue
        columns = columns_for(tab, rows[:5], width < NARROW)
        t = C.table(*columns)
        for line in rows[:5]:
            t.add_row(*(drawn(c, line) for c in columns))
        out.append(t)
        if len(rows) > 5:
            out.append(C.dim(f"and {len(rows) - 5} more"))
    return Group(*out)


def _count(lines: Iterable[Line]) -> int:
    """How many there are. What an alert set off counts with it, who is on call isn't a case, and the row that opens the last
    values isn't a place."""
    return sum(1 for x in lines if not x.row.get("under") and not (x.panel == "on_call" and "role" in x.row) and x.key != VALUES)


def _every_view(row: Row) -> RenderableType:
    return C.dim("Relay's last value of every sensor, by the name its source gives it, whether or not Lattice knows where it is.")


def _to(got: dict[str, str]) -> Row:
    """``kate``, ``queue:ops`` or ``agent:seer``, as the field the action wants it in."""
    kind, _, name = got["to"].partition(":")
    to = {kind: name.strip()} if kind in ("queue", "agent") and name.strip() else {"person": got["to"]}
    return to | {"note": got.get("note", "")}


def _decision_fields(decision: Row) -> list[tuple[str, str, bool]]:
    """What to ask of a person who decides: one of the step's options, by its number, or words of their own."""
    options = decision.get("options") or []
    if not options:
        return [(DECIDED, "what you chose to do, or that nothing was needed", True), (WHY, "what made you choose that", True)]
    return [(DECIDED, f"1 to {len(options)}, or your own words", True), (WHY, "why, for own words or what isn't safe", False)]


def _decision(decision: Row, got: dict[str, str]) -> Row:
    """The typed decision, taken out of the rest of what was typed."""
    options = {str(i): o for i, o in enumerate(decision.get("options") or [], 1)}
    said = got.pop(DECIDED)
    return {"decided": options.get(said, said), "why": got.pop(WHY, "")}


RULE = [
    ("priority", "low, normal, high or urgent: this or above", False),
    ("lasting_at_least", "such as 1h, with a priority; empty: however short", False),
    ("alerts", "at least this many in one case, 2 or more", False),
    ("command_not_seen_to_work", "yes or no", False),
]


def _rule_now(rule: Row) -> dict[str, str]:
    """A retrospective rule as the form's fields say it."""
    return {"priority": rule.get("priority") or "", "lasting_at_least": rule.get("lasted") or "",
            "alerts": str(rule.get("alerts") or ""),
            "command_not_seen_to_work": "yes" if rule.get("unconfirmed") else "no"}  # fmt: skip


def _rule(got: dict[str, str]) -> Row:
    """The form's fields as a retrospective rule. What doesn't fit goes as it is: Dispatch says what's wrong."""
    alerts, seen = got.get("alerts"), got.get("command_not_seen_to_work", "no").lower()
    return {"priority": got.get("priority", "").lower() or None, "lasted": got.get("lasting_at_least") or None,
            "alerts": int(alerts) if alerts and alerts.isdecimal() else alerts or None,
            "unconfirmed": {"yes": True, "y": True, "no": False, "n": False}.get(seen, seen)}  # fmt: skip


def _rule_says(rule: Row) -> str:
    """A retrospective rule in words."""
    out = []
    if rule.get("priority"):
        out.append(f"{rule['priority']} priority or above" + (f", for {rule['lasted']} or more" if rule.get("lasted") else ""))
    if rule.get("alerts"):
        out.append(f"{rule['alerts']} alerts or more")
    if rule.get("unconfirmed"):
        out.append("a command that wasn't seen to work")
    return "; or ".join(out) or "no case is big"


def _form(task: Row) -> list[tuple[str, str, bool]]:
    """The fields a task's form asks for, from its JSON Schema: name, hint, and whether it is needed."""
    form = task.get("form") or {}
    needed = form.get("required") or []
    return [
        (name, str(p.get("description") or p.get("title") or " or ".join(map(str, p.get("enum") or [])) or p.get("type") or ""),
         name in needed)
        for name, p in _properties(task).items()
    ]  # fmt: skip


def _properties(task: Row) -> dict[str, Row]:
    """A form's fields by name, each with its schema. A schema can be just ``true``: anything goes."""
    properties = (task.get("form") or {}).get("properties") or {}
    return {name: p if isinstance(p, dict) else {} for name, p in properties.items()}


def _typed(task: Row, got: dict[str, str]) -> Row:
    """What was typed, as the types the form's schema names. What doesn't fit goes as it is: Dispatch says what's wrong."""
    properties = _properties(task)
    out: Row = {}
    for k, v in got.items():
        out[k] = v
        schema = properties.get(k, {})
        choices = {str(c): c for c in schema.get("enum") or []}
        types = schema.get("type") or "string"
        if v in choices:
            out[k] = choices[v]
        elif "string" not in types:  # one type's name, or a list of them
            with contextlib.suppress(ValueError):
                typed = json.loads(v.lower() if v.lower() in ("true", "false") else v)
                json.dumps(typed, allow_nan=False)  # refuses NaN and 1e999, which couldn't be sent
                out[k] = typed
    return out
