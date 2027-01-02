"""Asking for a command from the terminal (areed145/conn#121): what Helm offers a person on one thing, the form for its values,
and the command followed until Helm says how it ended.

Helm decides about all of it: what is offered, whether it may run, and who has to approve. Nothing is sent before a person has
read what will happen and pressed the button for it, and nothing is ever sent twice: what got no answer may have arrived."""

from __future__ import annotations

from collections.abc import Callable
from time import monotonic
from typing import Any

from rich.console import Group, RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, OptionList, Select, Static
from textual.widgets.option_list import Option

from . import holding
from .console import (
    ACCENT,
    BAD,
    CANVAS,
    DIM,
    INK,
    LINE,
    WARN,
    Refused,
    Row,
    Server,
    Unreachable,
    asked_to_lift,
    clock,
    command_view,
    on_hold,
    starts_again,
)  # fmt: skip
from .forms import Ask, Paper, boxes, unchecked

SAYS = {
    "set_temperature": "Set the temperature", "turn_on": "Turn on", "turn_off": "Turn off", "lock": "Lock", "unlock": "Unlock",
    "open_cover": "Open", "close_cover": "Close", "open_valve": "Open", "close_valve": "Close",
}  # fmt: skip
PARAMS = {"temperature": "Temperature", "target_temp_low": "Heat to", "target_temp_high": "Cool to"}
STATES = {"pending": "waiting for approval", "cancelled": "withdrawn", "succeeded": "ran"}
EVERY = 2.0  # seconds between looks at a command that isn't over
LOOK = "It may have arrived all the same, so it isn't sent again. Close this and look under Before, where it shows if it did."
SETTLE = 0.8  # seconds in which a button that just came to mean something else takes no press
RAN_OUT = "your sign-in ran out. Open the console again, and ask there."


def verb_of(action: Any) -> str:
    x = str(action).rsplit(".", 1)[-1]
    return SAYS.get(x) or x.replace("_", " ").capitalize()


def param_name(name: str) -> str:
    return PARAMS.get(name) or name.replace("_", " ").capitalize()


def alone(a: Row) -> bool:
    """Whether the person's own yes is enough, as Helm says it of them and this thing. It checks again when they give it."""
    return not a.get("restart") and bool(a.get("own_approval")) and a.get("approvals_needed") == 1


def takes(a: Row) -> str:
    """What happens once it is asked for."""
    if alone(a):
        return "It then waits for your own approval, on the next screen."
    n = a.get("approvals_needed")
    if n == 0:
        return "It runs at once."
    return "It waits for someone else's approval." if n == 1 else f"It waits for {n or 'its'} approvals."


def wants(expected: Row | None) -> str:
    """What Helm looks for afterwards, to see that it worked."""
    if not expected:
        return ""
    if some := expected.get("attributes"):
        return ", ".join(f"{param_name(k).lower()} {v}" for k, v in some.items())
    return f"{expected.get('component') or ''} {expected.get('value')}".strip()


def hint(p: Row) -> str:
    """What a value is now, and what it may be."""
    unit = f" {p['unit']}" if p.get("unit") else ""
    low, high = p.get("min"), p.get("max")
    out = [] if p.get("now") is None else [f"now {p['now']}{unit}"]
    if low is not None and high is not None:
        out.append(f"{low} to {high}{unit}")
    elif low is not None or high is not None:
        out.append(f"at least {low}{unit}" if high is None else f"at most {high}{unit}")
    return ", ".join(out)


def value_of(p: Row, said: str) -> float | int:
    """What was typed, as Helm takes it. A ``ValueError`` says why it can't be sent."""
    name = param_name(p["name"])
    try:
        x = float(said)
    except ValueError:
        raise ValueError(f"{name}: put in a number") from None
    low, high = p.get("min"), p.get("max")
    if x != x or x in (float("inf"), float("-inf")):
        raise ValueError(f"{name}: put in a number")
    if (low is not None and x < low) or (high is not None and x > high):
        raise ValueError(f"{name}: {hint(p | {'now': None})}")
    return int(x) if x.is_integer() else x


def sent(e: Unreachable) -> bool:
    """Whether what got this answer may have arrived. Only a refusal, or a sign-in that wasn't taken, says that it did nothing."""
    return not isinstance(e, Refused) and e.status != 401 and " answered 401:" not in str(e)


class EntityCommands(ModalScreen["str | None"]):
    """One thing: what holds it, what can be asked of it, and what was asked before. Gives the id of a command to follow."""

    DEFAULT_CSS = f"""
    EntityCommands {{ background: {CANVAS}; }}
    EntityCommands > VerticalScroll {{ padding: 1 2; }}
    EntityCommands OptionList {{ height: auto; max-height: 16; background: {CANVAS}; border: round {LINE}; }}
    EntityCommands OptionList:focus {{ border: round {ACCENT}; }}
    EntityCommands #before {{ margin-top: 1; }}
    """
    BINDINGS = [
        Binding("w", "work", "I'm working on it"),
        Binding("p", "pause", "pause it"),
        Binding("l", "lift", "lift the hold"),
        Binding("r", "again", "refresh"),
        Binding("escape", "back", "back"),
    ]

    def __init__(self, server: Server, target: str, name: str, allowed: set[str]) -> None:
        super().__init__()
        self.server, self.target, self.called, self.allowed = server, target, name, allowed
        self.told: Text | None = None  # how the last hold or lift went
        self.sending = False  # a hold or a lift, and how it went isn't known yet
        self.row: Row | None = None
        self.asking = False  # a form is open, or on its way

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(id="thing")
            yield OptionList(id="offers")
            yield Static(id="before")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.query_one("#offers").display = False
        self.query_one("#thing", Static).update(Group(self._title(), Text("asking Helm", DIM)))
        self.read()

    def _title(self) -> Text:
        return Text(self.called, f"bold {INK}")

    @work(exclusive=True, group="thing")
    async def read(self) -> None:
        try:
            self.row = await self.server.get(f"/api/thing/{self.target}")
        except Unreachable as e:
            e = Unreachable(RAN_OUT.capitalize()) if e.status == 401 else e
            told = [self.told] if self.told else []
            if self.is_attached:
                self.query_one("#thing", Static).update(Group(self._title(), *told, Text(f"{e} (r asks again)", BAD)))
            return
        if self.is_attached:
            self.draw(self.row)

    def draw(self, v: Row) -> None:
        self.called = str(v.get("name") or self.called)
        out: list[RenderableType] = [self._title()]
        out += [
            Text("\n".join([f"{holding.scope(h)} {on_hold(h)}", *([x] if (x := asked_to_lift(h)) else [])]), WARN)
            for h in v.get("holds") or []
        ]
        if any(h.get("for_work") for h in v.get("holds") or []):
            done = holding.until(v["holds"], str(v.get("viewer") or ""))
            out.append(Text(f"{holding.stops(self.called, v.get('inside'))} {done}. {holding.GOES_ON}", DIM))
        out += [self.told] if self.told else []
        out += [Text(str(e), BAD) for e in (v.get("errors") or {}).values()]
        offers = list({a["action"]: a for a in v.get("actions") or []}.values())
        out.append(Text("What do you want to ask for?" if offers else "Helm offers you nothing here.", DIM))
        self.query_one("#thing", Static).update(Group(*out))
        some = self.query_one(OptionList)
        at = some.highlighted
        some.clear_options()
        some.add_options(Option(self._offer(a), id=str(a["action"]), disabled=not a.get("allowed")) for a in offers)
        some.display = bool(offers)
        if offers:
            some.highlighted = at if at is not None and at < len(offers) else None
            some.focus()
        self.query_one("#before", Static).update(before(v.get("commands") or []))
        self.refresh_bindings()

    @staticmethod
    def _offer(a: Row) -> Text:
        ok = bool(a.get("allowed"))
        out = Text(verb_of(a["action"]), INK if ok else DIM)
        return out if ok else out.append(f"  {'; '.join(map(str, a.get('reasons') or [])) or 'not now'}", WARN)

    @on(OptionList.OptionSelected)
    def _picked(self, ev: OptionList.OptionSelected) -> None:
        offer = next((a for a in (self.row or {}).get("actions") or [] if a["action"] == ev.option_id), None)
        if self.is_current and not self.asking and offer:
            self.asking = True
            self.ask(offer)

    @work(group="ask")
    async def ask(self, offer: Row) -> None:
        try:
            got = await self.app.push_screen_wait(Asking(self.server, self.target, self.called, offer))
        finally:
            self.asking = False
        if got is not None and self.is_current:
            self.dismiss(got)
        elif self.is_attached:  # what it was may have changed meanwhile
            self.read()

    # -- holds --
    def _may(self) -> set[str]:
        """What a person can do about holds now. What Helm lets them, it says itself."""
        v = self.row
        if self.sending or v is None or (v.get("errors") or {}).get("helm"):
            return set()
        holds, viewer = v.get("holds") or [], v.get("viewer")
        can = {"lift"} if holds and "lift_hold" in self.allowed else set()
        if "hold" in self.allowed:
            can |= {"pause"} if v.get("actions") and not holds else set()
            can |= set() if any(h.get("for_work") and h.get("by") == viewer for h in holds) else {"work"}
        return can

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return action in self._may() if action in ("work", "pause", "lift") else super().check_action(action, parameters)

    def action_work(self) -> None:
        ask = holding.work(self.called, (self.row or {}).get("inside"))
        self._hold(ask, "hold", self.target, lambda got: {"on": "thing", "for_work": True} | got)

    def action_pause(self) -> None:
        self._hold(holding.pause(self.called), "hold", self.target, lambda got: {"on": "thing"} | got)

    def action_lift(self) -> None:
        v = self.row or {}
        viewer = str(v.get("viewer") or "")
        if h := holding.first(v.get("holds") or [], viewer):
            ask = holding.lift(h, viewer, self.called)
            self._hold(ask, "lift_hold", str(h["id"]), lambda got: holding.lifted(h, viewer, got))

    def _hold(self, ask: Ask, action: str, target: str, fields: Callable[[Row], Row]) -> None:
        if not self.asking and self.is_current:
            self.asking = True
            self._held(ask, action, target, fields)

    @work(group="ask")
    async def _held(self, ask: Ask, action: str, target: str, fields: Callable[[Row], Row]) -> None:
        try:
            if (got := await self.app.push_screen_wait(ask)) is None:
                return
            self.sending, self.told = True, Text("sending: wait for Helm's answer", WARN)
            self.draw(self.row or {})
            try:
                answer = await self.server.act(action, target, fields(got))
                self.told = None  # what is on hold says it
                if holding.still_on(action, answer):
                    self.told = Text("It stays on until somebody else who may says so too", WARN)
            except Unreachable as e:
                if sent(e):
                    self.told = Text(f"No clear answer: {e}. It may have been done all the same: see what is on hold here.", BAD)
                else:
                    # In its own words alone: an older Helm can have done a part of it, which Conn then says.
                    self.told = Text(f"Not done: {RAN_OUT}" if e.status == 401 else str(e), BAD)
        finally:
            self.asking = self.sending = False
        if self.is_attached:
            self.read()

    def action_again(self) -> None:
        if not self.sending:
            self.told = None
            self.read()

    def action_back(self) -> None:
        if self.is_current and not self.sending:  # else nobody would hear whether it is on hold
            self.dismiss(None)


def before(commands: list[Row]) -> RenderableType:
    if not commands:
        return Text("")
    out = [Text("Before", f"bold {ACCENT}")]
    for c in commands:
        ended = str((c.get("confirmation") or {}).get("state") or "")
        state = "not seen to work" if ended == "unconfirmed" else STATES.get(str(c.get("state")), str(c.get("state")))
        out.append(
            Text.assemble((f"{clock(c.get('created'))}  ", DIM), (verb_of(c.get("action")), INK), f"  {state}",
                          (f"  {c.get('requested_by')}", DIM))
        )  # fmt: skip
    return Group(*out)


class Asking(Paper["str | None"]):
    """One command before it is asked for: its values, and what will happen. The button sends it, and Enter in a field doesn't.
    With values to give, Helm is asked first what it would do with them. Gives the command's id."""

    BINDINGS = [Binding("escape", "cancel", "don't")]

    def __init__(self, server: Server, target: str, name: str, offer: Row) -> None:
        super().__init__()
        self.server, self.target, self.called, self.offer = server, target, name, offer
        self.params: list[Row] = list(offer.get("params") or [])
        self.checks: list[Row] = (offer.get("restart") or {}).get("checks") or []  # before it starts again
        self.ready: Row | None = None if self.params else {}  # the values Helm has looked at
        self.over = False  # something was sent that may have arrived
        self.settled = 0.0  # when the button takes a press again

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(Text(f"{verb_of(self.offer['action'])}: {self.called}", f"bold {INK}"))
            yield Static(self._says(self.offer), id="says")
            for i, p in enumerate(self.params):
                at = f"param-{i}"
                if p.get("allowed"):
                    field = self.pick(at, [(str(x), x) for x in p["allowed"]], p.get("now"))
                    yield self.row(param_name(p["name"]), field)
                else:
                    now = "" if p.get("now") is None else str(p["now"])
                    yield self.row(param_name(p["name"]), self.box(at, now, hint(p)))
                    yield Static(Text(hint(p)), classes="note")
            yield from boxes(self.checks)
            why = "why it stopped, and what was done about it" if self.checks else "you can leave this empty"
            yield self.row("Why", self.box("reason", "", why, max_length=200))
            yield Static(id="why")
            with Horizontal(classes="buttons"):
                yield Button("Don't", id="no")
                yield Button(Text(self._verb()), variant="primary", id="yes")

    def on_mount(self) -> None:
        self.query_one("#param-0" if self.params else "#no").focus()  # an Enter held too long sends nothing

    def _verb(self, now: Row | None = None) -> str:
        if self.ready is None:
            return "Look at what it does"
        return verb_of(self.offer["action"]) if (now or self.offer).get("approvals_needed") == 0 else "Ask for it"

    @staticmethod
    def _says(a: Row) -> Text:
        looks = f" Helm then checks that it worked: {w}." if (w := wants(a.get("expected"))) else ""
        return Text(starts_again(a["restart"]) if a.get("restart") else takes(a), DIM).append(looks)

    @on(Input.Changed)
    @on(Select.Changed)
    def _changed(self, ev: Input.Changed | Select.Changed) -> None:
        """Other values are not the ones Helm looked at."""
        if self.params and self.ready is not None and ev.control.id != "reason" and self._values(quiet=True) != self.ready:
            self.ready = None
            self.query_one("#yes", Button).label = Text(self._verb())
            self.query_one("#says", Static).update(self._says(self.offer))

    @on(Input.Submitted)
    def _next(self) -> None:
        self.focus_next()

    def _values(self, quiet: bool = False) -> Row | None:
        out: Row = {}
        try:
            for i, p in enumerate(self.params):
                if p.get("allowed"):
                    x = self.query_one(f"#param-{i}", Select).value
                    if x is Select.NULL:
                        raise ValueError(f"{param_name(p['name'])}: choose one")
                    out[p["name"]] = x
                else:
                    out[p["name"]] = value_of(p, self.query_one(f"#param-{i}", Input).value.strip())
        except ValueError as e:
            if not quiet:
                self.why(str(e))
            return None
        return out

    @on(Button.Pressed, "#yes")
    def _yes(self) -> None:
        if self.busy or self.over or not self.is_current or (values := self._values()) is None:
            return
        if self.ready is None or values != self.ready:
            self.look(values)
        elif monotonic() >= self.settled:
            reason = self.query_one("#reason", Input).value.strip()
            if left := unchecked(self, self.checks):
                self.why("\n".join(f"First be sure: {x}" for x in left))
            elif self.checks and not reason:
                self.why("Say why it stopped and what was done: whoever agrees has to know")
            else:
                self.send(values, reason)

    @work(group="send")
    async def look(self, values: Row) -> None:
        """Ask Helm what it would do with these values. Nothing changes."""
        self.hold("asking Helm what it would do")
        try:
            seen = await self.server.preview(self.target, self.offer["action"], values)
        except Unreachable as e:
            return self.let_go(f"Nothing was sent: {RAN_OUT if e.status == 401 else e}")
        if not self.is_attached:
            return
        if not seen.get("allowed"):
            return self.let_go("Helm wouldn't: " + ("; ".join(map(str, seen.get("reasons") or [])) or "it doesn't say why"))
        if bool(seen.get("restart")) != bool(self.checks):  # it stopped or was worked on since this form was drawn
            return self.let_go("What it takes to start it has changed. Close this and open it again.")
        now = self.offer | {k: seen[k] for k in ("approvals_needed", "expected") if k in seen}
        self.ready, self.settled = values, monotonic() + SETTLE
        self.query_one("#says", Static).update(self._says(now))
        self.query_one("#yes", Button).label = Text(self._verb(now))
        self.at = self.query_one("#no")  # an Enter held too long, or pressed again, must not send what nobody has read
        self.let_go()
        said = ", ".join(f"{param_name(k).lower()} {v}" for k, v in values.items())
        self.why(f"Helm would allow {said}. Nothing is sent yet.", WARN)

    @work(group="send")
    async def send(self, values: Row, reason: str) -> None:
        self.hold("sending")
        fields = {"action": self.offer["action"], "params": values, "reason": reason}
        fields |= {"checked": [c["id"] for c in self.checks]} if self.checks else {}
        try:
            c = await self.server.act("request_command", self.target, fields)
            got = str(c["id"])
        except Unreachable as e:
            if self.is_attached:
                self._not_sent(e)
            return
        except (KeyError, TypeError):
            return self._unclear("Conn's answer isn't one.")
        self.busy = False
        if self.is_current:
            self.dismiss(got)

    def _not_sent(self, e: Unreachable) -> None:
        if sent(e):
            self._unclear(f"No clear answer: {e}.")
        elif e.status == 401:
            self.let_go(f"Nothing was sent: {RAN_OUT}")
        else:
            self.let_go(f"Nothing was done: {e}")

    def _unclear(self, says: str) -> None:
        self.over = True
        self.let_go(f"{says} {LOOK}")
        self.query_one("#yes", Button).disabled = True
        self.query_one("#no", Button).label = "Close"
        self.query_one("#no", Button).focus()

    @on(Button.Pressed, "#no")
    def action_cancel(self) -> None:
        if self.is_current and not self.busy:
            self.dismiss(None)


class Followed(ModalScreen[None]):
    """A command that was asked for, until Helm says how it ended. The person's own approval, if it is enough, is given here."""

    DEFAULT_CSS = f"""
    Followed {{ background: {CANVAS}; }}
    Followed > VerticalScroll {{ padding: 1 2; }}
    """
    BINDINGS = [
        Binding("a", "approve", "approve it"),
        Binding("x", "withdraw", "withdraw it"),
        Binding("escape", "back", "back"),
    ]

    def __init__(self, server: Server, command_id: str, allowed: set[str]) -> None:
        super().__init__()
        self.server, self.command_id, self.allowed = server, command_id, allowed
        self.row: Row | None = None
        self.wrong = ""
        self.tried: set[str] = set()  # what was sent already, and is never sent again
        self.sending = self.reading = False
        self.asked = 0  # how many reads were begun: only the last one's answer counts

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            yield Static(Text("asking Helm", DIM), id="command")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.read()
        self.set_interval(EVERY, self._due)

    @property
    def over(self) -> bool:
        c = (self.row or {}).get("command") or {}
        looking = (c.get("confirmation") or {}).get("state") == "waiting"
        return bool(c) and c.get("state") not in ("pending", "running") and not looking

    def _due(self) -> None:
        if self.is_current and not (self.over or self.sending or self.reading):  # a slow answer is waited for
            self.read()

    @work(group="read")
    async def read(self) -> None:
        self.reading, self.asked = True, self.asked + 1
        mine, got = self.asked, self.row
        try:
            got, wrong = await self.server.get(f"/api/command/{self.command_id}"), ""
        except Unreachable as e:
            wrong = f"{RAN_OUT.capitalize() if e.status == 401 else e} What is below may be old."
        finally:
            if mine == self.asked:
                self.reading = False
        if self.is_attached and mine == self.asked:
            self.row = got
            self.draw(wrong)

    def draw(self, late: str = "") -> None:
        out: list[RenderableType] = [Text(x, BAD) for x in (self.wrong, late) if x]
        if self.row:
            c = self.row["command"]
            if self.can("approve"):
                out.append(Text("It waits for your own approval: a approves it, and then it runs.", WARN))
            elif c.get("state") == "pending":
                out.append(Text("It waits for an approval. You can leave: it is in Approvals.", DIM))
            elif c.get("state") == "succeeded" and not c.get("confirmation"):
                out.append(Text("It was sent. Helm can't see whether it worked.", WARN))
            out.append(command_view(self.row))
        self.query_one("#command", Static).update(Group(*out))
        self.refresh_bindings()

    def can(self, what: str) -> bool:
        c = (self.row or {}).get("command") or {}
        mine = c.get("state") == "pending" and c.get("owner") == (self.row or {}).get("viewer") and not self.sending
        if what == "approve":
            return mine and alone(c) and not c.get("holds") and "approve_command" in self.allowed - self.tried
        return mine and "cancel_command" in self.allowed - self.tried

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return self.can(action) if action in ("approve", "withdraw") else True

    def action_approve(self) -> None:
        if self.can("approve"):
            self._once("approve_command")

    def action_withdraw(self) -> None:
        if self.can("withdraw"):
            self._once("cancel_command")

    def _once(self, action: str) -> None:
        self.sending = True  # before the next key is looked at
        self.tried.add(action)
        self.send(action)

    @work(group="send")
    async def send(self, action: str) -> None:
        try:
            await self.server.act(action, self.command_id, {})
            self.wrong = ""
        except Unreachable as e:
            if sent(e):
                self.wrong = f"No clear answer: {e}. It isn't sent again: see below what became of it."
            else:
                self.tried.discard(action)
                self.wrong = f"Not done: {RAN_OUT if e.status == 401 else e}"
        finally:
            self.sending = False
        if self.is_attached:
            self.read()

    def action_back(self) -> None:
        if self.is_current and not self.sending:  # what Helm says of it would be lost
            self.dismiss()


def offered(info: Row, allowed: set[str], row: Row | None) -> str | None:
    """The thing a command can be asked for on the highlighted row: only for a person who signed in, where Conn reads a Helm."""
    if not info.get("person") or "helm" not in info.get("neighbors", ()) or "request_command" not in allowed or not row:
        return None
    return str(at) if (at := row.get("id") or row.get("entity")) else None


