"""What the terminal's bigger forms have in common: a sheet over the screen with a label beside each field, that holds still while
what is on it is sent."""

from __future__ import annotations

from typing import Any, TypeVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.content import Content
from textual.events import Click, DescendantFocus, Resize
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, Checkbox, Input, Label, Select, Static

from .console import ACCENT, BAD, CANVAS, DIM, INK, LINE, PANEL

T = TypeVar("T")
NARROW = 70  # fewer columns than this is a phone: labels go above their fields, and buttons under each other


class Paper(ModalScreen[T]):
    """One ``VerticalScroll`` with rows of :meth:`row`, headings and notes, a ``#why``, and a ``Horizontal`` of ``.buttons``."""

    DEFAULT_CSS = f"""
    Paper {{ align: center middle; background: {CANVAS} 60%; }}
    Paper > VerticalScroll {{ width: 84; max-width: 96%; height: auto; max-height: 96%; padding: 1 2; background: {PANEL};
                              border: round {ACCENT}; }}
    Paper .buttons {{ height: auto; margin-top: 1; }}
    Paper Button {{ margin-right: 1; min-width: 10; }}
    Paper Button.more {{ width: 100%; margin: 0; content-align: left middle; text-align: left; background: {PANEL}; }}
    Paper Button.more:focus {{ background: {LINE}; }}
    Paper #why {{ color: {BAD}; height: auto; }}
    Paper .row {{ height: auto; margin: 0; }}
    Paper .row > Label {{ width: 24; color: {DIM}; }}
    Paper .row.here > Label {{ color: {ACCENT}; }}
    Paper .row > .field {{ width: 1fr; }}
    Paper .heading {{ color: {ACCENT}; text-style: bold; margin-top: 1; }}
    Paper .note {{ color: {DIM}; margin-left: 24; }}
    Paper Input, Paper SelectCurrent, Paper SelectionList {{ background: {CANVAS}; }}
    Paper Input:focus, Paper Select:focus > SelectCurrent {{ background: {LINE}; }}
    Paper SelectionList {{ height: auto; }}
    Paper SelectionList > .selection-list--button {{ color: {LINE}; background: {LINE}; }}
    Paper SelectionList > .selection-list--button-highlighted {{ color: {LINE}; background: {LINE}; }}
    Paper SelectionList > .selection-list--button-selected {{ color: {ACCENT}; background: {LINE}; }}
    Paper SelectionList > .selection-list--button-selected-highlighted {{ color: {ACCENT}; background: {LINE}; }}
    Paper.narrow .row {{ layout: vertical; margin-bottom: 1; }}
    Paper.narrow .row > Label, Paper.narrow .row > .field {{ width: 100%; }}
    Paper.narrow .note {{ margin-left: 0; }}
    Paper.narrow .buttons {{ layout: vertical; }}
    Paper.narrow Button {{ width: 100%; margin: 0; }}
    """

    def __init__(self) -> None:
        super().__init__()
        self.busy = False
        self.at: Widget | None = None  # what had the focus before it was busy

    # -- its parts --
    @staticmethod
    def pick(name: str, choices: list[tuple[str, Any]], now: Any) -> Select[Any]:
        some = [(Text(says), x) for says, x in choices]
        known = any(x == now and type(x) is type(now) for _, x in choices)
        value = now if known else Select.NULL
        return Select(some, value=value, prompt="choose", allow_blank=not known, id=name, classes="field", compact=True)

    @staticmethod
    def box(name: str, now: Any, hint: str = "", max_length: int = 0) -> Input:
        return Input(now or "", placeholder=hint, id=name, classes="field", compact=True, max_length=max_length)

    @staticmethod
    def row(says: str, field: Widget) -> Horizontal:
        return Horizontal(Label(Text(says), id=f"{field.id}-says"), field, classes="row", id=f"{field.id}-row")

    # -- what it does by itself --
    def on_resize(self, ev: Resize) -> None:
        self.set_class(ev.size.width < NARROW, "narrow")

    def on_descendant_focus(self, ev: DescendantFocus) -> None:
        for row in self.query(".row"):
            row.set_class(ev.widget.parent is row, "here")

    def why(self, text: str, look: str = BAD) -> None:
        self.query_one("#why", Static).update(Text(text, style=look))
        self.query_one("#why").scroll_visible(animate=False)

    def hold(self, says: str) -> None:
        """Nothing on the form changes or is pressed until this is over, so what is tried or saved is what it shows."""
        self.busy, self.at = True, self.focused or self.at
        self.query_one(VerticalScroll).disabled = True
        self.why(says, DIM)

    def let_go(self, says: str = "") -> None:
        self.busy = False
        self.query_one(VerticalScroll).disabled = False
        if self.at:
            self.at.focus()
        self.why(says)


class Tick(Checkbox):
    """A box that is empty until it is ticked, not only in another color."""

    def render(self) -> Content:
        return Content("[✓]" if self.value else "[ ]")


class Check(Horizontal):
    """A box with its words beside it, all of them however narrow the screen is. A tap on the words ticks it too."""

    DEFAULT_CSS = """
    Check { height: auto; margin: 0; }
    Check > Tick { width: 5; height: 1; border: none; padding: 0; }
    Check > Tick:focus { color: ACCENT; text-style: bold reverse; }
    Check > .says { width: 1fr; height: auto; }
    """.replace("ACCENT", ACCENT)

    def __init__(self, number: int, says: str) -> None:
        super().__init__()
        self.number, self.says = number, says

    def compose(self) -> ComposeResult:
        yield Tick(id=f"check-{self.number}", compact=True)
        yield Static(Text(self.says), classes="says")

    @on(Click)
    def _words(self, ev: Click) -> None:
        if isinstance(ev.widget, Static) and not isinstance(ev.widget, Tick):
            self.query_one(Tick).toggle()


def boxes(checks: list[dict[str, Any]]) -> list[Check]:
    """A box for each thing that a person says they checked."""
    return [Check(i, str(c["says"])) for i, c in enumerate(checks)]


def unchecked(screen: ModalScreen[Any], checks: list[dict[str, Any]]) -> list[str]:
    return [str(c["says"]) for i, c in enumerate(checks) if not screen.query_one(f"#check-{i}", Checkbox).value]


class Ask(ModalScreen["dict[str, str] | None"]):
    """A question before anything is sent: what will happen to what, and what the owner needs to know. Gives the typed
    fields, or None when the person thinks better of it. With ``checks`` it gives them only once each is ticked."""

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

    def __init__(self, question: str, about: str, send: str, fields: list[tuple[str, str, bool]],
                 now: dict[str, str] | None = None, checks: list[dict[str, Any]] | None = None) -> None:
        super().__init__()
        self.checks = checks or []
        self.question, self.about, self.send = question, about, send
        self.fields = fields  # name, hint, whether it is needed
        self.now = now or {}  # what a field says already

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(Text(self.question, style=f"bold {INK}"))
            yield Static(Text(self.about), id="what")
            yield from boxes(self.checks)
            for i, (name, hint, _) in enumerate(self.fields):
                if len(self.fields) > 1 or name not in hint:
                    yield Label(Text(name.replace("_", " "), style=DIM))
                yield Input(self.now.get(name, ""), placeholder=hint, id=f"field-{i}")
            yield Static(id="missing")
            with Horizontal():
                yield Button(Text(self.send.capitalize()), variant="primary", id="send")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query(Checkbox if self.checks else Input if self.fields else Button).first().focus()

    @on(Input.Submitted)
    @on(Button.Pressed, "#send")
    def _send(self) -> None:
        if not self.is_current:  # a second Enter, waiting behind the one that sent it
            return
        got = {name: self.query_one(f"#field-{i}", Input).value.strip() for i, (name, _, _) in enumerate(self.fields)}
        missing = [name for name, _, needed in self.fields if needed and not got[name]]
        left = unchecked(self, self.checks)
        if missing or left:
            says = [f"fill in: {', '.join(missing)}"] if missing else []
            self.query_one("#missing", Static).update(Text("\n".join([*(f"first be sure: {x}" for x in left), *says])))
            return
        self.dismiss({k: v for k, v in got.items() if v})

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if self.is_current:
            self.dismiss(None)
