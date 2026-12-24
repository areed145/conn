"""The terminal console: Conn's main interface for a person, opened by ``conn`` with no command and served in the
browser at ``/`` by ``conn serve`` (:mod:`conn.terminal`).

It has a tab for each panel this Conn is configured with, after a Home that says what needs a person. The highlighted
row is shown in full below its table: a case or a command with what every piece knows about it. The keys act on that row,
and each action goes to the piece that owns it, whose answer or refusal is shown as it is. Built on `Textual
<https://textual.textualize.io>`_, and laid out for a phone as well as a wide terminal.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from rich.console import RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, Static, TabbedContent, TabPane

from . import console as C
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
)
from .switcher import Switching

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

# The columns a narrow screen shows, in order. A panel that isn't here, such as another package's, shows its first three.
FEW: dict[str, tuple[str, ...]] = {
    "health": ("piece", "ok", "detail"),
    "alerts": ("summary", "state", "time"),
    "triage": ("title", "priority"),
    "work": ("title", "due", "state"),
    "handovers": ("offered", "due"),
    "on_call": ("role", "people", "warning"),
    "cases": ("title", "priority", "due"),
    "commands": ("action", "name", "on_hold"),
    "holds": ("what", "by"),
    "answers": ("question", "at"),
    "state": ("name", "value"),
    "hierarchy": ("name", "value"),
    "sources": ("source", "status", "since"),
    "sites": ("site", "status", "last_seen"),
}
# What identifies a row that has no id of its own.
PARTS = ("piece", "site", "entity", "component", "source", "role")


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
    Action("m", "merge_case", "part of another", "Which case is this one part of?", "into", "the other case's id", True),
)
ACTIONS: dict[str, tuple[Action, ...]] = {
    "triage": TRIAGE,
    "cases": (
        *TRIAGE,
        Action("o", "handoff_task", "hand off", "Hand this case's step to whom?", "to",
               "a person, queue:NAME or agent:NAME", True, step=True),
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
    "commands": (
        Action("a", "approve_command", "approve", "Approve this command? Helm checks it again, then runs it.", "note",
               "a note, if any"),
        Action("x", "reject_command", "reject", "Reject this command?", "note", "why it shouldn't run", True),
        Action("w", "cancel_command", "withdraw", "Withdraw your own command?", "note", "a note, if you like"),
        Action("p", "hold", "pause", "Pause this command? It can't run until someone who may approve it lifts that.", "reason",
               "why, if you like"),
    ),
    "holds": (
        Action("l", "lift_hold", "lift", "Lift this hold? A command still needs its approvals.", "reason",
               "why it is safe to go on", True),
    ),
    "answers": (Action("a", "ask", "ask Seer", "Ask Seer", "question", "a question about the site", True),),
}
APPROVALS = {"approve_command", "reject_command", "cancel_command", "hold", "lift_hold"}

HELP = f"""[b {ACCENT}]Keys[/]

[b]1-9[/]    a tab, by its number
[b]\\[ ][/]    the tab before, the tab after
[b]↑ ↓[/]    move; the row is in full below
[b]tab[/]    to the detail below, and back
[b]/[/]      filter this tab
[b]esc[/]    clear the filter
[b]r[/]      refresh now
[b]0[/]      go to another piece, when it is set up
[b]q[/]      quit

[b {ACCENT}]On the highlighted row[/]
[b]To triage, Open cases[/]
       [b]a[/] accept, [b]x[/] false alarm,
       [b]m[/] part of another case
[b]Open cases[/]
       [b]o[/] hand off its step, whoever has it
[b]My work[/]
       [b]c[/] claim, [b]d[/] done
[b]Handovers[/]
       [b]a[/] accept, [b]x[/] decline, [b]w[/] withdraw
[b]Waiting for approval[/]
       [b]a[/] approve, [b]x[/] reject, [b]p[/] pause,
       [b]w[/] withdraw your own
[b]On hold[/]
       [b]l[/] lift, and say why
[b]Seer's latest answers[/]
       [b]a[/] ask
[b]Pieces[/]
       [b]o[/] open its own console
[b]Where things are[/]
       [b]→[/] open, [b]←[/] close, or [b]enter[/]

[b {ACCENT}]Alarms[/]
See, make and change them on Conn's
phone page: /m/#/alarms, at this address.

Conn sends each to the piece that owns it,
and shows what that piece answers.

On a phone, tap a tab, a row or a key,
and swipe to scroll.

[dim]any key closes this[/]"""


def key_of(row: Row) -> str:
    if row.get("place"):  # a thing with two parents is in the hierarchy twice, with one id
        return str(row["place"])
    return str(row["id"]) if row.get("id") else "/".join(str(row[k]) for k in PARTS if row.get(k)) or C.compact(row)


def keyed(rows: list[Row]) -> dict[str, Row]:
    """The rows by a key each, in order. Two rows a panel can't tell apart still both show."""
    out: dict[str, Row] = {}
    for r in rows:
        k = key = key_of(r)
        n = 1
        while key in out:
            n += 1
            key = f"{k} ({n})"
        out[key] = r
    return out


def title_of(row: Row) -> str:
    """What to call a row in a question about it."""
    if row.get("action"):
        found = f" ({row['acts_on']})" if row.get("acts_on") else ""
        return f"{row.get('name') or row.get('target')}{found}: {row['action']}"
    if row.get("what") and row.get("by"):
        return f"{row['what']}, on hold by {row['by']}" + (f": {row['reason']}" if row.get("reason") else "")
    return str(row.get("title") or row.get("question") or row.get("offered") or key_of(row))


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

    def compose(self) -> ComposeResult:
        yield VerticalScroll(Static(HELP))

    def close(self) -> None:
        if self.is_current:  # a second key can be waiting behind the one that closed it
            self.dismiss()

    def on_key(self, event: Any) -> None:
        event.stop()
        self.close()

    def on_click(self) -> None:
        self.close()


class Ask(ModalScreen["dict[str, str] | None"]):
    """A question before anything is sent: what will happen to what, and what the owner needs to know. Gives the typed
    fields, or None when the person thinks better of it."""

    DEFAULT_CSS = f"""
    Ask {{ align: center middle; background: {CANVAS} 60%; }}
    Ask > VerticalScroll {{ width: 64; max-width: 96%; height: auto; max-height: 96%; padding: 1 2; background: {PANEL};
                            border: round {ACCENT}; }}
    Ask Input {{ border: round {LINE}; background: {CANVAS}; }}
    Ask Input:focus {{ border: round {ACCENT}; }}
    Ask #what {{ color: {DIM}; margin-bottom: 1; }}
    Ask #missing {{ color: {BAD}; height: auto; }}
    Ask Horizontal {{ height: auto; margin-top: 1; }}
    Ask Button {{ margin-right: 2; min-width: 12; }}
    """
    BINDINGS = [Binding("escape", "cancel", "cancel")]

    def __init__(self, question: str, about: str, send: str, fields: list[tuple[str, str, bool]]) -> None:
        super().__init__()
        self.question, self.about, self.send = question, about, send
        self.fields = fields  # name, hint, whether it is needed

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(Text(self.question, style=f"bold {INK}"))
            yield Static(Text(self.about), id="what")
            for i, (name, hint, _) in enumerate(self.fields):
                if len(self.fields) > 1 or name not in hint:
                    yield Label(Text(name.replace("_", " "), style=DIM))
                yield Input(placeholder=hint, id=f"field-{i}")
            yield Static(id="missing")
            with Horizontal():
                yield Button(Text(self.send.capitalize()), variant="primary", id="send")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query(Input if self.fields else Button).first().focus()

    @on(Input.Submitted)
    @on(Button.Pressed, "#send")
    def _send(self) -> None:
        if not self.is_current:  # a second Enter, waiting behind the one that sent it
            return
        got = {name: self.query_one(f"#field-{i}", Input).value.strip() for i, (name, _, _) in enumerate(self.fields)}
        missing = [name for name, _, needed in self.fields if needed and not got[name]]
        if missing:
            self.query_one("#missing", Static).update(Text(f"fill in: {', '.join(missing)}"))
            return
        self.dismiss({k: v for k, v in got.items() if v})

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if self.is_current:
            self.dismiss(None)


class Rows(DataTable[Any]):
    """A panel's table."""

    @property
    def key(self) -> str | None:
        """The highlighted row's key. The message that says it moved can still be on its way."""
        rows = self.ordered_rows
        return rows[self.cursor_row].key.value if 0 <= self.cursor_row < len(rows) else None


class PlaceRows(Rows):
    """The hierarchy's table: the arrows open and close a row, as in Lattice's tree, and so does Enter."""

    BINDINGS = [
        Binding("right", "app.open_place(True)", "open"),
        Binding("left", "app.open_place(False)", "close"),
    ]


def pane_for(title: str, panel: str, tid: str, allowed: set[str]) -> TabPane:
    """The panel's tab: its table over the highlighted row in full. Its actions are keys in both, and come first in the
    footer, because a phone's footer shows only a few."""
    keys = [Binding(a.key, f"app.act('{a.name}')", a.says) for a in ACTIONS.get(panel, ()) if a.name in allowed]
    if panel == "health":
        keys.append(Binding("o", "app.open_piece", "open"))
    keys += [Binding("slash", "app.filter", "filter"), Binding("escape", "app.unfilter", "clear", show=False)]
    kind: type[TabPane] = type("PanelPane", (TabPane,), {"BINDINGS": keys})
    rows = PlaceRows if panel == "hierarchy" else Rows
    table = rows(id=f"{tid}-rows", cursor_type="row", cursor_foreground_priority="renderable")
    return kind(Content(title), Vertical(table, VerticalScroll(Static(id=f"{tid}-detail"), classes="page")), id=tid)


class ConnConsole(Switching[None]):
    TITLE = "conn"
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
        Binding("r", "refresh", "refresh"),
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
        self.on_call: list[Row] = []  # who holds each role, and whether pages reach them, for Home
        self.ids: dict[str, str] = {HOME: HOME}  # each tab's widget id, by its panel: a panel's name can be anything
        self.filters: dict[str, str] = {}
        self.shown: dict[str, str] = {}  # the row each detail shows, by its key
        self.opened: set[str] | None = None  # what is open in the hierarchy, by id; None: as Conn opens it
        self.stale: set[str] = set()  # panels Conn says have changed since they were read

    # -- layout --
    def compose(self) -> ComposeResult:
        yield Header(icon="")
        with TabbedContent(id="tabs"):
            with TabPane("1 Home", id=HOME):
                with VerticalScroll(classes="page", id="home-page"):
                    yield Static(C.dim("asking the pieces"), id="home-view")
        yield Input(id="filter", placeholder="words to look for")
        yield Static(id="status")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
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
        return self.screen_stack[0].query_one(selector, kind)

    def say(self, what: str, style: str = "") -> None:
        line = Text.assemble(
            (self.where, f"bold {ACCENT}"), ("  ·  ", DIM), (what, style or DIM), no_wrap=True, overflow="ellipsis"
        )
        self._base("#status", Static).update(line)

    def on_resize(self, event: Any) -> None:
        self.call_after_refresh(self._redraw)

    def _redraw(self) -> None:
        if self.tab == HOME:
            self._draw_home()
        elif self.tab in self.panels:
            self._draw(self.tab)

    # -- reading --
    @work(exclusive=True, group="start")
    async def start(self) -> None:
        """Ask which panels this Conn has, for as long as it takes, then add a tab for each and keep them up to date."""
        while not self.info:
            try:
                info = await self.server.get("/api/info")
                overview, self.on_call = await asyncio.gather(
                    self.server.get("/api/overview"), self._who_is_on_call("dispatch" in info.get("neighbors", ()))
                )
            except Unreachable as e:
                self.say(str(e), BAD)
                await asyncio.sleep(3)
                continue
            try:
                allowed = {a for a in info["actions"] if not self.read_only and (self.approvals or a not in APPROVALS)}
                self.panels = {p["name"]: p for p in overview if p["name"] != HOME}  # the first tab has that name
                viewer, site = self.server.viewer or info["viewer"], info["site"]
                viewer += " (read only)" if self.read_only else ""
            except (KeyError, TypeError):
                self.say(f"{self.server.url} answers, but not as Conn does", BAD)
                await asyncio.sleep(3)
                continue
            tabs = self._base("#tabs", TabbedContent)
            for i, p in enumerate(self.panels.values(), 2):
                name = p["name"]
                tid = "p-" + tid if (tid := re.sub(r"[^\w-]", "-", name)) in self.ids.values() or tid[:1].isdigit() else tid
                self.ids[name] = tid if tid not in self.ids.values() else f"{tid}-{i}"
                await tabs.add_pane(pane_for(f"{i} {p['title']}" if i < 10 else p["title"], name, self.ids[name], allowed))
            self.info = info
            if self.is_web:  # a page starts without the focus, and the footer would hide the row's keys until a tap
                self.app_focus = True
            self.where = self.sub_title = f"{site} · {viewer}"
        self._draw_home()
        self._summary()
        if self.first_tab in self.panels:
            self.action_tab(self.first_tab)
        else:
            if self.first_tab != HOME:
                self.notify(f"no panel {self.first_tab!r} here", severity="warning", markup=False)
            self._focus()
        self.poll()
        self.follow()

    @work(exclusive=True, group="poll")
    async def poll(self, now: bool = False) -> None:
        """Read the current tab now and then every few seconds, and sooner when Conn says it changed."""
        while True:
            if now or self.tab != HOME:  # Home was read with the panels
                await self._read(self.tab)
            now = True
            for _ in range(int(self.every)):
                await asyncio.sleep(1)
                if self.stale and (self.tab == HOME or self.tab in self.stale):
                    break

    async def _read(self, name: str) -> None:
        try:
            if name == HOME:
                self.stale.clear()
                overview, self.on_call = await asyncio.gather(
                    self.server.get("/api/overview"), self._who_is_on_call("dispatch" in self.info.get("neighbors", ()))
                )
                got = {p["name"]: p for p in overview}
                if self.opened is not None and "hierarchy" in got:  # the overview doesn't know what is open there
                    got["hierarchy"] = await self._places()
                gone = {"rows": [], "error": "this Conn no longer has this panel"}
                self.panels = {name: got.get(name, p | gone) for name, p in self.panels.items()}
                self._draw_home()
            else:
                self.stale.discard(name)
                asked = self.opened
                places = name == "hierarchy" and asked is not None
                got = await (self._places() if places else self.server.get(f"/api/panels/{name}"))
                if name == "hierarchy" and asked != self.opened:  # something was opened meanwhile, and that is being read
                    return
                self.panels[name] = got
                self._draw(name)
            self._summary()
        except Unreachable as e:
            self.say(str(e), BAD)

    async def _who_is_on_call(self, asked: bool) -> list[Row]:
        """Who holds each role, and whether pages reach them. Nobody when Dispatch can't say: Home shows a Dispatch that is
        down."""
        with contextlib.suppress(Unreachable):
            if asked:
                return list(await self.server.get("/api/on-call"))
        return []

    async def _places(self) -> Any:
        """The hierarchy with what is open here."""
        return await self.server.get("/api/hierarchy", open=sorted(self.opened or ()) or [""])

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
    def _draw_home(self) -> None:
        if self.info:
            view = C.home_view(self.size.width - 4, self.info, self.panels, self.on_call, FEW)
            self._base("#home-view", Static).update(view)

    def _visible(self, name: str) -> dict[str, Row]:
        rows = keyed(self.panels[name]["rows"])
        want = self.filters.get(name, "").lower().split()
        return {k: r for k, r in rows.items() if all(w in C.compact(r).lower() for w in want)} if want else rows

    def _draw(self, name: str) -> None:
        """Fill the panel's table, staying on the selected row, and show that row in full."""
        panel, rows = self.panels[name], self._visible(name)
        t = self._table(name)
        columns = FEW.get(name, tuple(panel["columns"][:3])) if self.size.width < NARROW else panel["columns"]
        keys = list(rows)
        held = t.key or self.shown.get(name)
        at = keys.index(held) if held in rows else min(t.cursor_row, len(keys) - 1) if held else 0
        top = t.scroll_y
        with self.batch_update(), t.prevent(DataTable.RowHighlighted):
            t.clear(columns=True)
            t.add_columns(*(C.label(c) for c in columns))
            for k, r in rows.items():
                t.add_row(*(C.place_cell(c, r) if "place" in r else C.cell(c, r.get(c)) for c in columns), key=k)
            if rows:
                t.move_cursor(row=at, animate=False, scroll=False)
                t.scroll_to(y=top if at else 0, animate=False)
        self._detail(name, keys[at] if rows else None)

    def _detail(self, name: str, key: str | None) -> None:
        """Show a row in full: the row itself at once, then the case or command it is, from its owner."""
        view = self._base(f"#{self.ids[name]}-detail", Static)
        panel = self.panels[name]
        if key is None:
            if not panel["error"]:  # back on the same row when its owner answers again
                self.shown.pop(name, None)
            self.workers.cancel_group(self, "detail")
            empty = "nothing matches the filter" if self.filters.get(name) else "nothing here"
            view.update(Text(str(panel["error"]), style=BAD) if panel["error"] else C.dim(empty))
            return
        row = keyed(panel["rows"])[key]
        whole = self._whole(name, row)
        draw = C.place_view if "place" in row else C.row_view
        if self.shown.get(name) != key:
            self.shown[name] = key
            view.update(draw(row))
            if isinstance(view.parent, VerticalScroll):
                view.parent.scroll_home(animate=False)
        elif whole is None:
            view.update(draw(row))
        if whole:
            self._fetch(name, key, *whole)

    def _whole(self, name: str, row: Row) -> tuple[str, Callable[[Row], RenderableType]] | None:
        if name in ("triage", "cases") and row.get("id"):
            return f"/api/case/{row['id']}", C.case_view
        if name == "work" and row.get("case_id"):
            return f"/api/case/{row['case_id']}", C.case_view
        if name == "commands" and row.get("id"):
            return f"/api/command/{row['id']}", C.command_view
        return None

    @work(exclusive=True, group="detail")
    async def _fetch(self, name: str, key: str, path: str, draw: Callable[[Row], RenderableType]) -> None:
        await asyncio.sleep(0.15)  # rows passed on the way to another aren't read
        try:
            got = await self.server.get(path)
        except Unreachable as e:
            self.say(str(e), BAD)
            return
        if self.shown.get(name) == key:
            self._base(f"#{self.ids[name]}-detail", Static).update(draw(got))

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
        panel = self.panels[name]
        if panel["error"]:
            return self.say(str(panel["error"]), WARN)
        total, words = len(panel["rows"]), self.filters.get(name)
        what = f"{len(self._visible(name)):,} of {total:,} match {words!r}" if words else f"{total:,}"
        self.say(f"{panel['title'].lower()}: {what}")

    # -- acting --
    def action_act(self, name: str) -> None:
        """Ask before sending: which row, and what its owner needs to know."""
        panel = self.tab
        action = next((a for a in ACTIONS.get(panel, ()) if a.name == name), None)
        if action is None or self.read_only:
            return
        row = self._visible(panel).get(self._table(panel).key or "")
        if name == "ask":
            row = {"title": "Seer answers from what the other pieces know."}
        if row is None:
            return self.notify("no row to act on", severity="warning")
        if action.step:
            self._ask_step(action, panel, str(row["id"]))
            return
        fields = [(action.ask, action.hint, action.needed)] if action.ask else []
        form = _form(row) if name == "complete_task" else []
        target = None if name == "ask" else str(row["id"])

        def answered(got: dict[str, str] | None) -> None:
            if got is not None:
                self._send(action, target, {"result": _typed(row, got)} if form else dict(got))

        self.push_screen(Ask(action.question, title_of(row), action.says, form or fields), answered)

    async def _open_steps(self, case_id: str) -> tuple[list[Row], list[str]]:
        """A case's open steps, and the queues somebody holds."""
        got = await self.server.get(f"/api/case/{case_id}")
        return [t for t in got["case"].get("tasks") or [] if t.get("state") in ("ready", "claimed")], got.get("queues") or []

    @work(group="act")
    async def _ask_step(self, action: Action, panel: str, case_id: str) -> None:
        """Ask about an open step of a case, whoever has it. The panel has only the case, so its steps are read first."""
        try:
            steps, queues = await self._open_steps(case_id)
        except Unreachable as e:
            return self.notify(str(e), severity="warning", markup=False)
        if len(self.screen_stack) > 1 or self.tab != panel:  # they went on to something else meanwhile
            return
        if not steps:
            return self.notify("this case has no open step", severity="warning")
        many = len(steps) > 1
        hint = ", ".join([*(f"queue:{q}" for q in queues[:4]), "agent:NAME or a person"]) if queues else action.hint
        fields = [("step", f"its number, 1 to {len(steps)}", True)] if many else []
        fields += [("to", hint, True), ("note", "what they should know", False)]
        about = ", ".join((f"{i} " if many else "") + f"{t.get('title')} ({C.holder(t)})" for i, t in enumerate(steps, 1))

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
            await self.server.act(action.name, target, fields)
        except Refused as e:  # the owner's refusal, in its own words
            self.notify(str(e), title=f"not done: {action.says}", severity="error", timeout=12, markup=False)
        except Unreachable as e:  # an owner can be slow and still do it
            text = f"{e}. It may have been done all the same: look before you try again."
            self.notify(text, title=f"no answer: {action.says}", severity="warning", timeout=20, markup=False)
        else:
            self.notify("answered" if action.name == "ask" else f"sent: {action.says}", timeout=5)
        self.poll(now=True)

    # -- the front door --
    def action_open_piece(self, name: str = "") -> None:
        """Go to a piece's own console: the one named, or the highlighted one. ``0`` does it from any tab."""
        row: Row
        if name:
            row = next((r for r in self.panels["health"]["rows"] if r["piece"] == name), {})
        else:
            row = self._visible("health").get(self._table("health").key or "", {})
        if row.get("piece") == "conn":
            self.notify("you are here")
        elif row.get("url"):
            self.visit(row["piece"], row["url"])
        else:
            self.notify("no link to it: OPS_OS_LINKS says where the pieces are", severity="warning")

    @on(DataTable.RowSelected, "#health-rows")
    def _open(self) -> None:
        self.action_open_piece()

    # -- the hierarchy --
    def action_open_place(self, want: bool | None = None, key: str = "") -> None:
        """Open or close the highlighted thing; None does whichever it isn't. Closing one that is shut goes to its parent."""
        table, rows = self._table("hierarchy"), self._visible("hierarchy")
        key = key or table.key or ""
        row = rows.get(key)
        if row is None:
            return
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

    @on(DataTable.RowSelected, "#hierarchy-rows")
    def _toggle_place(self, ev: DataTable.RowSelected) -> None:
        self.action_open_place(key=ev.row_key.value or "")  # the cursor may have moved on

    # -- keys --
    def _focus(self) -> None:
        self._base("#home-page" if self.tab == HOME else f"#{self.ids[self.tab]}-rows", Widget).focus()

    def action_tab(self, name: str) -> None:
        self._base("#tabs", TabbedContent).active = self.ids[name]
        self._focus()

    def action_tab_at(self, i: int) -> None:
        if i <= len(self.tabs):
            self.action_tab(self.tabs[i - 1])

    def action_step(self, by: int) -> None:
        self.action_tab(self.tabs[(self.tabs.index(self.tab) + by) % len(self.tabs)])

    @on(TabbedContent.TabActivated)
    def _tab_changed(self) -> None:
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
        if self.info:
            self.poll(now=True)
        elif self.tabs == [HOME]:  # not while the tabs are being added
            self.start()

    def action_help(self) -> None:
        self.push_screen(Help())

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
        if self.tab in self.panels:
            self.filters[self.tab] = words
            self._draw(self.tab)
            self._summary()

    def on_key(self, event: Any) -> None:
        if event.key == "escape" and self._base("#filter", Input).has_class("open"):
            event.stop()
            self._close_filter()


def _to(got: dict[str, str]) -> Row:
    """``kate``, ``queue:ops`` or ``agent:seer``, as the field the action wants it in."""
    kind, _, name = got["to"].partition(":")
    to = {kind: name.strip()} if kind in ("queue", "agent") and name.strip() else {"person": got["to"]}
    return to | {"note": got.get("note", "")}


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
