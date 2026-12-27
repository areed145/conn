"""One more condition of an alarm in the terminal (areed145/conn#140): what else has to be so, or not, before it goes off."""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from typing import Any

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Input, Select, Static

from . import alarm_draft as D
from . import alarm_words as W
from .alarms_tab import times_with
from .console import DIM, INK, WARN, Row
from .forms import Paper

KINDS = {
    "below": "below a limit", "above": "above a limit", "falling": "falling toward a limit", "rising": "rising toward a limit",
    "on": "on too long", "off": "off too long", "silent": "silent",
}  # fmt: skip
ONE = {"below": "below a limit", "above": "above a limit", "on": "on", "off": "off"}
HOW = {
    "limit": ("0min", "5min", "10min", "15min", "30min", "1h", "2h", "6h", "12h", "1D"),
    "trend": ("1h", "2h", "4h", "6h", "12h", "1D", "2D", "3D"),
    "silent": ("30min", "1h", "2h", "6h", "12h", "1D", "2D"),
}
MOST = 11  # more than the alarm's own


def marked(d: Row, name: str) -> Iterator[Static]:
    """What Seer has to say about a field it filled in, or didn't, until a person sets it."""
    if says := D.mark_of(d, name):
        yield Static(Text(says, WARN), id=f"{name}-mark", classes="note")


def settle(form: Paper[Any], d: Row, name: str) -> None:
    """A person set the field, so it is theirs."""
    D.settled(d, name)
    for x in form.query(f"#{name}-mark"):
        x.display = False


def steps_of(d: Row) -> bool | None:
    """Whether it is on or off, a number, or nobody knows yet."""
    if "steps" in d:
        return None if d["steps"] is None else bool(d["steps"])
    return d["kind"] in D.FLIPS if d.get("kind") in D.LIMITS else False if d.get("unit") else None


def kind_says(d: Row, kind: str, long: str = " too long") -> str:
    """What the reading is when it is wrong, in its own words: a door is open, a lock is unlocked."""
    if kind in D.FLIPS:
        return W.states_of(d.get("role"), d.get("tag"))[D.FLIPS.index(kind)] + long
    return KINDS[kind]


def condition_says(d: Row, m: Row) -> str:
    """One of the other conditions in words."""
    either = d.get("join") == "any"
    word = ("Or not" if m.get("not") else "Or") if either else "Unless" if m.get("not") else "And"
    alone = D.joined_of(d | {"join": "all", "more": [m | {"not": False}]})["all"][1]
    return f"{word} {W.says_joined({'all': [alone]}, [m | {'name': W.name_of(m['name'], m['role'])}])}"


def condition_line(d: Row, m: Row) -> Text:
    """The line that opens it, with whether Seer left something to look at."""
    check = ("  check it", WARN) if any((m.get("seer") or {}).values()) else ""
    return Text.assemble(condition_says(d, m), check, (" ›", DIM))


class Condition(Paper["Row | None"]):
    """One of the other conditions. Gives it as it is now, an empty one to leave it out, or None when nothing changes."""

    BINDINGS = [Binding("escape", "cancel", "leave it")]

    def __init__(self, m: Row, join: str, new: bool) -> None:
        super().__init__()
        self.m, self.join, self.new = deepcopy(m), join, new
        self.turned = m.get("kind") in D.FLIPS

    def compose(self) -> ComposeResult:
        m, steps = self.m, steps_of(self.m)
        with VerticalScroll(can_focus=False):
            what = "" if W.name_of(m["name"], m["role"]) == m["name"] else f" · {W.role_says(m['role']).lower()}"
            head = ("One more condition", f"bold {INK}")
            yield Static(Text.assemble(head, f"  {m['name']}{what}", (f"  {m.get('now') or ''}", DIM)))
            other = "when it isn't" if self.join == "any" else "unless it is"
            yield self.row("It counts", self.pick("not", [("when it is", False), (other, True)], bool(m.get("not"))))
            kinds = [k for k in ONE if steps is None or (k in D.FLIPS) == steps]
            yield self.row("", self.pick("kind", [(kind_says(m, k, ""), k) for k in kinds], m.get("kind")))
            yield from marked(m, "kind")
            yield self.row(f"Limit ({m['unit']})" if m.get("unit") else "Limit", self.box("limit", D.typed(m.get("limit"))))
            yield from marked(m, "limit")
            times = list(times_with(m.get("lasting"), HOW["limit"]))
            yield self.row("For at least", self.pick("lasting", times, m.get("lasting")))
            yield from marked(m, "lasting")
            yield Static(id="why")
            with Horizontal(classes="buttons"):
                yield Button("Add it" if self.new else "Done", variant="primary", id="done")
                if not self.new:
                    yield Button("Leave it out", id="drop")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self._follow()
        self.query_one("#limit" if self.m.get("kind") in ("below", "above") else "#kind").focus()

    def _follow(self) -> None:
        self.query_one("#limit-row").display = self.m.get("kind") not in D.FLIPS

    @on(Select.Changed)
    def _chosen(self, ev: Select.Changed) -> None:
        name, value, m = str(ev.select.id), ev.value, self.m
        if value is Select.NULL or m.get(name) == value:
            return
        m[name] = value
        if name == "kind" and (value in D.FLIPS) != self.turned:
            self.turned, m["holds"] = not self.turned, False
        settle(self, m, name)
        self._follow()

    @on(Input.Changed)
    def _typed(self, ev: Input.Changed) -> None:
        if ev.value.strip() != D.typed(self.m.get("limit")):  # not when it is only drawn
            self.m["limit"] = ev.value.strip()
            settle(self, self.m, "limit")

    @on(Input.Submitted)
    @on(Button.Pressed, "#done")
    def _done(self) -> None:
        if not self.m.get("kind"):
            return self.why("When does it count?")
        if D.lacks_limit(self.m):
            return self.why("What is the limit? Give it as a number.")
        if self.is_current:
            self.dismiss(self.m)

    @on(Button.Pressed, "#drop")
    def _drop(self) -> None:
        if self.is_current:
            self.dismiss({})

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if self.is_current:
            self.dismiss(None)
