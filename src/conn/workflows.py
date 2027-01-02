"""How cases are worked, in the terminal (areed145/conn#120): each workflow with its steps, and a short form for a step. The
words, the marks and what is sent are those of the phone's ``processes.js``, and test_workflows.py compares the two.

Every change goes into Dispatch's draft, which does nothing until a person turns it on. Nothing is kept here."""

from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import quote

from rich.console import Group, RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Resize
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, OptionList, Static
from textual.widgets.option_list import Option

from .alarm_draft import id_of
from .alarm_words import upper
from .console import ACCENT, BAD, CANVAS, DIM, INK, LINE, WARN, Refused, Row, Server, Unreachable, clock
from .forms import NARROW, Ask, Paper

SPANS = {
    "5m": "5 minutes", "10m": "10 minutes", "15m": "15 minutes", "30m": "30 minutes", "1h": "1 hour", "2h": "2 hours",
    "4h": "4 hours", "8h": "8 hours", "12h": "12 hours", "1d": "1 day", "2d": "2 days", "3d": "3 days", "7d": "7 days",
}  # fmt: skip
WHO = ("role", "person", "agent")


# -- the words --
def spoken(name: Any) -> str:
    return upper(re.sub(r"[-_]+", " ", str(name or "")))


def title_of(s: Row) -> str:
    return str(s.get("title") or spoken(s.get("name")))


def steps_of(p: Row) -> list[Row]:
    """Its steps, or its draft's when it has one."""
    steps: list[Row] = (p.get("draft") or p)["steps"]
    return steps


def timed(p: Row, s: Row | None) -> bool:
    """Whether the alarm that starts it gives this step its time."""
    each = [t["timed"] for t in p["started_by"] if t.get("timed") is not None]
    return any(not names or bool(s and s.get("name") in names) for names in each)


def who_says(p: Row, s: Row, i: int) -> str:
    if s.get("role") or s.get("person"):
        return str(s.get("role") or s["person"])
    if s.get("agent"):
        return f"{spoken(s['agent'])}, an agent"
    accepted = any(t.get("triage") for t in p["started_by"])  # a person accepts the case at the first step
    return "Whoever accepted the case" if i and accepted else "Whoever the case goes to"


def time_says(p: Row, s: Row) -> str:
    if timed(p, s):
        return "the alarm's own time"
    return SPANS.get(s["sla"], str(s["sla"])) if s.get("sla") else "no time limit"


def late_says(p: Row, s: Row) -> str:
    if not s.get("sla") and not timed(p, s):
        return ""
    to = s.get("escalate_to")
    return f"Not done in time: goes to {to}" if to else "Not done in time: its priority goes up"


def opens_it(p: Row) -> str:
    """Which alarms open its cases: the only ones it is for, or any without steps of its own."""
    starts = p["started_by"]
    if not starts:
        return "Someone starts the case"
    only = [a for t in starts for a in t["alarms"]] if all(t.get("alarms") for t in starts) else []
    names = " or ".join(f"“{spoken(a)}”" for a in only)
    return f"The alarm {names} opens the case" if only else "An alarm or event opens the case"


def flat(x: Any) -> Any:
    """A step in one form, whatever fields its owner leaves out, to tell whether two are the same."""
    if isinstance(x, dict):
        return {k: flat(v) for k, v in x.items() if v is not None and v != ""}
    return [flat(v) for v in x] if isinstance(x, list) else x


def marks(p: Row) -> list[str]:
    """What turning the draft on would change about each of its steps: new, changed, moved, or nothing."""
    steps = steps_of(p)
    if not p.get("draft"):
        return [""] * len(steps)
    was, now = {s["name"]: flat(s) for s in p["steps"]}, {s["name"] for s in steps}

    def before(rows: list[Row], name: str, both: Any) -> set[str]:
        names = [x["name"] for x in rows]
        return {n for n in names[: names.index(name)] if n in both}

    def mark(s: Row) -> str:
        name = s["name"]
        if name not in was:
            return "new"
        if was[name] != flat(s):
            return "changed"
        return "moved" if before(p["steps"], name, now) != before(steps, name, was) else ""

    return [mark(s) for s in steps]


def gone(p: Row) -> list[str]:
    """The steps that the draft takes out."""
    now = {s["name"] for s in steps_of(p)}
    return [title_of(s) for s in p["steps"] if s["name"] not in now]


def branch_at(steps: list[Row], at: int) -> str:
    """The branch of a new step at a place: that of the step before it, when it stands among teams that work side by side. Without
    one it would part them."""
    inside = 0 < at < len(steps) and steps[at].get("branch")
    return str(steps[at - 1].get("branch") or "") if inside else ""


def filled(p: Row, was: Row | None, title: str, who: str, sla: str, late: str, at: int = 0) -> Row:
    """The step as the form has it. What the form doesn't show stays, such as the step's own form. ``who`` is ``role:ops``."""
    out = {k: v for k, v in (was or {}).items() if k not in (*WHO, "sla", "escalate_to")}
    if was is None or title != title_of(was):
        out["title"] = title
    kind, _, name = who.partition(":")
    out |= {k: v for k, v in ((kind, name), ("sla", sla), ("escalate_to", late)) if k and v}
    if was is None and (branch := branch_at(steps_of(p), at)):
        out["branch"] = branch
    if was is None:  # a name of its own, which no step here has had
        rows = [*p["steps"], *steps_of(p), *((p.get("changed") or {}).get("site_steps") or [])]
        taken, n = {s["name"] for s in rows}, 1
        while id_of(title, n) in taken:
            n += 1
        out["name"] = id_of(title, n)
    return out


def not_done(p: Row, command: Row) -> str:
    """Where a case goes when Helm doesn't do what a step asked for."""
    to = command.get("otherwise")
    named = next((title_of(s) for s in steps_of(p) if s["name"] == to), to)
    return f"Refused, or not seen to work: goes to {named}" if to else "Refused, or not seen to work: a person does it by hand"


def step_says(p: Row, i: int, mark: str = "") -> Text:
    """One step as the picture has it."""
    s = steps_of(p)[i]
    out = Text.assemble((f"{i + 1} · {title_of(s)}", f"bold {INK}"), (f"  {mark}", WARN) if mark else "")
    facts = [who_says(p, s, i), time_says(p, s)]
    facts += [f"at the same time as others, in “{spoken(s['branch'])}”"] if s.get("branch") else []
    facts += ["fills in a form"] if s.get("form") else []
    facts += ["says what they decided"] if s.get("decision") else []
    facts += [f"asks Helm for {k.get('action')}"] if (k := s.get("command")) else []
    out.append("\n    " + " · ".join(facts), DIM)
    if late := late_says(p, s):
        out.append(f"\n    {late}", DIM)
    if k:
        out.append(f"\n    {not_done(p, k)}", DIM)
    return out


def state_says(p: Row) -> RenderableType:
    """What is under the steps: how it stands with the draft, and what Dispatch says of it."""
    d, out = p.get("draft"), list[Text]()
    if "cleared" in (p.get("close_on") or []):
        out.append(Text("It also closes by itself when what opened it clears.", DIM))
    if (d or p.get("changed") or {}).get("site_moved_on"):
        out.append(Text("The site's setup has brought other steps since. These go before them.", WARN))
    if not d:
        if c := p.get("changed"):
            out.append(Text(f"Changed {clock(c['at'])} by {c['by']}.", DIM))
        return Group(*out)
    if out_of := gone(p):
        out.append(Text(f"Taken out: {', '.join(out_of)}", WARN))
    out.append(Text.assemble((f"A draft, {clock(d['at'])} by {_by(d['by'])}. ", f"bold {INK}"), ("Nothing follows it yet.", INK)))
    if d["problems"]:
        out.append(Text("It can't be turned on yet:", f"bold {BAD}"))
    out += [Text(upper(x), BAD) for x in d["problems"]]
    out += [Text(upper(x), WARN) for x in d["warnings"]]
    return Group(*out)


def _by(by: str) -> str:
    return "Seer" if by == "agent:seer" else by.removeprefix("agent:")


def at_of(name: str) -> str:
    return f"/api/processes/{quote(name, safe='')}"


# -- on the screen --
class Steps(OptionList):
    """The steps of one workflow. The first and last lines say what opens the case and that it closes."""

    BINDINGS = [
        Binding("o", "screen.turn_on", "turn it on"),  # first, as a phone's footer shows only a few: there is one with a draft
        Binding("e", "screen.change", "change"),
        Binding("a", "screen.add", "add after"),
        Binding("less_than_sign", "screen.move(-1)", "earlier", key_display="<"),
        Binding("greater_than_sign", "screen.move(1)", "later", key_display=">"),
        Binding("x", "screen.take_out", "take out"),
    ]


class Workflows(ModalScreen[None]):
    """Every workflow and the steps of the highlighted one."""

    DEFAULT_CSS = f"""
    Workflows {{ background: {CANVAS}; }}
    Workflows #flows-title {{ padding: 1 2 0 2; height: auto; }}
    Workflows #flows-body {{ height: 1fr; padding: 1 1 0 1; }}
    Workflows OptionList {{ background: {CANVAS}; border: round {LINE}; padding: 0 1; }}
    Workflows OptionList:focus {{ border: round {ACCENT}; background-tint: transparent; }}
    Workflows #flows {{ width: 30; height: 100%; }}
    Workflows #flows-one {{ width: 1fr; height: 100%; }}
    Workflows #flows-steps {{ height: auto; max-height: 1fr; }}
    Workflows #flows-says {{ height: auto; max-height: 40%; padding: 0 2; }}
    Workflows.narrow #flows-body {{ layout: vertical; }}
    Workflows.narrow #flows {{ width: 100%; height: auto; max-height: 7; }}
    Workflows.narrow #flows-one {{ width: 100%; height: 1fr; }}
    """
    BINDINGS = [
        Binding("o", "turn_on", "turn it on"),
        Binding("u", "undo", "undo"),
        Binding("r", "again", "refresh", show=False),
        Binding("escape", "back", "back"),
    ]

    def __init__(self, server: Server, can_change: bool, first: str | None = None) -> None:
        super().__init__()
        self.server, self.can_change, self.first = server, can_change, first
        self.rows: list[Row] = []
        self.one: Row | None = None  # the workflow that is shown, with who holds each role
        self.busy = False

    def compose(self) -> ComposeResult:
        yield Static(id="flows-title")
        with Horizontal(id="flows-body"):
            yield OptionList(id="flows")
            with Vertical(id="flows-one"):
                yield Steps(id="flows-steps")
                with VerticalScroll(id="flows-says", can_focus=False):
                    yield Static(id="flows-state")
        yield Footer(show_command_palette=False)

    def on_resize(self, ev: Resize) -> None:
        self.set_class(ev.size.width < NARROW, "narrow")

    def on_mount(self) -> None:
        self.say("asking Dispatch")
        self._list()

    def say(self, text: str, look: str = DIM) -> None:
        self.query_one("#flows-title", Static).update(Text.assemble(("How cases are worked", f"bold {INK}"), (f"  {text}", look)))

    @work(exclusive=True, group="flows")
    async def _list(self) -> None:
        try:
            self.rows = await self.server.get("/api/processes")
        except Unreachable as e:
            return self.say(str(e), BAD)
        self.say("the steps each kind of case goes through" if self.rows else "this site was set up without any")
        flows = self.query_one("#flows", OptionList)
        flows.clear_options().add_options([Option(self.named(p)) for p in self.rows])
        if self.rows:
            at = next((i for i, p in enumerate(self.rows) if p["name"] == self.first), 0)
            flows.highlighted = at
            (self.query_one(Steps) if self.first else flows).focus()

    @staticmethod
    def named(p: Row) -> Text:
        return Text.assemble(spoken(p["name"]), ("  draft", WARN) if p.get("draft") else "")

    @on(OptionList.OptionHighlighted, "#flows")
    def _shown(self, ev: OptionList.OptionHighlighted) -> None:
        name = self.rows[ev.option_index]["name"]
        if self.p is None or self.p["name"] != name:
            self.one = None
            self.refresh_bindings()
            self.look(name)

    @on(OptionList.OptionSelected, "#flows")
    def _into(self) -> None:
        self.query_one(Steps).focus()

    @property
    def p(self) -> Row | None:
        return self.one["process"] if self.one else None

    @property
    def highlighted(self) -> str | None:
        """The name of the workflow that is highlighted in the list."""
        at = self.query_one("#flows", OptionList).highlighted
        return str(self.rows[at]["name"]) if at is not None and at < len(self.rows) else None

    @property
    def i(self) -> int | None:
        """The highlighted step."""
        at = self.query_one(Steps).highlighted
        return at // 2 - 1 if self.p and at else None

    @work(exclusive=True, group="look")
    async def look(self, name: str, step: str | None = None) -> None:
        """Show a workflow as Dispatch has it now, with the ``step`` highlighted."""
        try:
            got = await self.server.get(at_of(name))
        except Unreachable as e:
            self.one = None
            self.query_one(Steps).clear_options()
            self.query_one("#flows-state", Static).update(Text(f"{e}. Press r to ask again.", BAD))
            return self.refresh_bindings()
        finally:
            self.busy = False
        self.one = got
        p, flows = got["process"], self.query_one("#flows", OptionList)
        at = next((i for i, x in enumerate(self.rows) if x["name"] == name), None)
        if at is not None:
            self.rows[at] = p
            flows.replace_option_prompt_at_index(at, self.named(p))
        steps = steps_of(p)
        view, rows = self.query_one(Steps), [Option(Text(opens_it(p), DIM), disabled=True)]
        for i, mark in enumerate(marks(p)):  # an arrow, then the step: step i is at 2 * i + 2
            rows += [Option(Text("    ↓", DIM), disabled=True), Option(step_says(p, i, mark))]
        view.clear_options().add_options([*rows, Option(Text("    ↓\nThe case closes", DIM), disabled=True)])
        view.highlighted = 2 * next((i for i, s in enumerate(steps) if s["name"] == step), 0) + 2 if steps else None
        out: list[RenderableType] = [Text(p["description"], INK)] if p.get("description") else []
        out += [state_says(p), *(Text(str(x), BAD) for x in got["errors"].values())]
        self.query_one("#flows-state", Static).update(Group(*out))
        self.refresh_bindings()

    # -- what is done with it --
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Show and take only the keys that do something."""
        if action not in ("change", "add", "move", "take_out", "turn_on", "undo"):
            return True
        p, i = self.p, self.i
        if not self.can_change or p is None or self.busy:
            return False
        n, d = len(steps_of(p)), p.get("draft")
        if action == "turn_on":
            return bool(d and not d["problems"])
        if action == "undo":
            return bool(d or p.get("changed"))
        if action == "add":
            return True
        if i is None:
            return False
        return 0 <= i + int(str(parameters[0])) < n if action == "move" else n > 1 if action == "take_out" else True

    @on(OptionList.OptionHighlighted, "#flows-steps")
    def _moved(self) -> None:
        self.refresh_bindings()

    @on(OptionList.OptionSelected, "#flows-steps")
    def action_change(self) -> None:
        if self.check_action("change", ()):
            self._form(self.i)

    def action_add(self) -> None:
        self._form(None)

    @work(group="act")
    async def _form(self, i: int | None) -> None:
        if (one := self.one) is None:
            return
        place = self.i
        form = StepForm(self.server, one, i, len(steps_of(one["process"])) if place is None else place + 1)
        if done := await self.app.push_screen_wait(form):
            says, step = done
            self.notify(says)
            self.busy = True  # until the picture has it
            self.look(one["process"]["name"], step)
        elif form.stale:
            self.look(one["process"]["name"])

    def action_move(self, by: int) -> None:
        p, i = self.p, self.i
        if p and i is not None:
            steps = list(steps_of(p))
            steps.insert(i + by, step := steps.pop(i))
            fields = {"process": {"steps": steps, "stage": "draft"}}
            self._send("save_process", fields, "moved, in the draft", p["version"], step["name"])

    def action_take_out(self) -> None:
        p, i = self.p, self.i
        if p and i is not None:
            steps = list(steps_of(p))
            del steps[i]
            fields = {"process": {"steps": steps, "stage": "draft"}}
            self._send("save_process", fields, "taken out, in the draft", p["version"], steps[min(i, len(steps) - 1)]["name"])

    @work(group="act")
    async def action_turn_on(self) -> None:
        if (p := self.p) is None:
            return
        steps = steps_of(p)
        what = [f"{title_of(s)}: {mark}" for s, mark in zip(steps, marks(p), strict=True) if mark]
        what += [f"{x}: taken out" for x in gone(p)] + [upper(x) for x in p["draft"]["warnings"]]
        about = "\n".join([*what, "", "The next case follows it. Cases that are open keep the steps they have."])
        two = bool(p.get("second_person"))  # a workflow on Dispatch's list takes two people
        said = await self._sure(f"Turn on the new steps of “{spoken(p['name'])}”?", about.strip(), "turn it on", two)
        if said is not None:
            fields = {"process": {"steps": steps, "stage": "on"}} | said
            self._send("save_process", fields, "it's on: the next case follows it", p["version"])

    @work(group="act")
    async def action_undo(self) -> None:
        if (p := self.p) is None:
            return
        if p.get("draft"):
            if await self._sure("Drop the draft?", "What was changed in it is lost.", "drop it") is not None:
                self._send("restore_process", {"draft": True}, "dropped", p["version"])
            return
        two = bool(p.get("second_person"))
        said = await self._sure("Go back to the site's own steps?", "It counts from the next case on.", "go back", two)
        if said is not None:
            self._send("restore_process", said, "the next case follows the site's own steps", p["version"])

    async def _sure(self, question: str, about: str, send: str, two: bool = False) -> Row | None:
        """What goes along with a yes, or None. One that takes ``two`` people needs why."""
        asks = [("why", "why, for whoever agrees to it", True)] if two else []
        about = f"{about}\n\nIt waits until somebody else agrees." if two else about
        said: Row | None = await self.app.push_screen_wait(Ask(question, about, send, asks))
        return said

    @work(group="send")
    async def _send(self, action: str, fields: Row, said: str, version: int, step: str | None = None) -> None:
        """Send a change to the version that was on the screen, then show what Dispatch has."""
        if (p := self.p) is None or self.busy:
            return
        self.busy = True  # until what came of it is on the screen
        self.refresh_bindings()
        try:
            got = await self.server.act(action, p["name"], fields | {"version": version})
            self.notify("it waits: somebody else has to agree" if (got or {}).get("asked") else said)
        except Refused as e:
            says = "someone changed it just now: look again" if e.status == 409 else str(e)
            self.notify(says, title="not done", severity="error", timeout=12, markup=False)
        except Unreachable as e:  # the answer can be what was lost
            self.notify(str(e), title="it may have been done: look at the steps", severity="error", timeout=12, markup=False)
        except asyncio.CancelledError:
            self.busy = False
            raise
        now = self.highlighted  # they can have gone on to another
        self.look(now or p["name"], step if now in (None, p["name"]) else None)

    def action_again(self) -> None:
        if self.busy:
            return
        if (name := self.highlighted) is None:
            return self.on_mount()
        i = self.i
        self.look(name, steps_of(self.p)[i]["name"] if self.p and i is not None else None)

    def action_back(self) -> None:
        if self.busy:
            self.notify("still sending", timeout=3)
        elif self.is_current:
            self.dismiss(None)


class StepForm(Paper["tuple[str, str] | None"]):
    """One step to change, or a new one at ``place``. Gives what was done and the step's name, or None."""

    DEFAULT_CSS = "StepForm .title { margin-bottom: 1; }"
    BINDINGS = [Binding("escape", "cancel", "leave it")]

    def __init__(self, server: Server, one: Row, i: int | None, place: int) -> None:
        super().__init__()
        self.server, self.p, self.people = server, one["process"], one["roles"]
        self.was: Row | None = None if i is None else steps_of(self.p)[i]
        self.i = place if i is None else i
        self.after = steps_of(self.p)[self.i - 1]["name"] if i is None and self.i else ""
        self.sent: Row | None = None  # what may have got there, though its answer was lost
        self.lost = ""  # why there is nothing left to save it to
        self.stale = False  # Dispatch may have something else than the picture shows

    def compose(self) -> ComposeResult:
        p, s, i = self.p, self.was or {}, self.i
        steps = steps_of(p)
        holds = {r["role"]: r["people"] for r in self.people}
        roles = list(dict.fromkeys(x for x in (*holds, s.get("role"), s.get("escalate_to")) if x))
        people = sorted({x for x in (*(x for r in holds.values() for x in r), s.get("person")) if x})
        agents = list(dict.fromkeys(x["agent"] for x in (*p["steps"], *steps) if x.get("agent")))

        def role(r: str) -> str:
            return f"{r}, now {', '.join(holds[r])}" if holds.get(r) else r

        who = [(who_says(p, {}, i), ""), *((role(r), f"role:{r}") for r in roles), *((x, f"person:{x}") for x in people),
               *((f"{spoken(a)}, an agent", f"agent:{a}") for a in agents)]  # fmt: skip
        sla = str(s.get("sla") or "")
        spans = [("no time limit", ""), *((says, k) for k, says in SPANS.items())]
        spans += [(sla, sla)] if sla not in ("", *SPANS) else []
        head = f"Step {i + 1}" if self.was else "A new step"
        where = f"  {spoken(p['name'])}" + (f", after “{title_of(steps[i - 1])}”" if self.was is None and i else "")
        with VerticalScroll(can_focus=False):
            yield Static(Text.assemble((head, f"bold {INK}"), (where, DIM)), classes="title")
            yield self.row("What is to be done", self.box("title", title_of(s) if self.was else "", "Check the house", 200))
            yield self.row("Who does it", self.pick("who", who, next((f"{k}:{s[k]}" for k in WHO if s.get(k)), "")))
            yield self.row("How long they have", self.pick("sla", spans, sla))
            if timed(p, s):
                yield Static("An alarm that says its own time to respond goes before this.", classes="note")
            late = [("it stays with them, more urgent", ""), *((f"it goes to {role(r)}", r) for r in roles)]
            yield self.row("When time runs out", self.pick("late", late, s.get("escalate_to") or ""))
            if s.get("form"):
                yield Static("They also fill in a form. That stays as it is.", classes="note")
            yield Static(id="why")
            with Horizontal(classes="buttons"):
                yield Button("Save to the draft" if self.was else "Add it to the draft", variant="primary", id="save")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#title").focus()

    @on(Input.Submitted)
    @on(Button.Pressed, "#save")
    def _enter(self) -> None:
        if self.busy or not self.is_current:
            return
        title, who, sla, late = (str(self.query_one(f"#{x}").value).strip() for x in ("title", "who", "sla", "late"))  # type: ignore[attr-defined]
        if self.lost or not title:
            return self.why(self.lost or "What is to be done?")
        self.hold("saving")
        self._save(filled(self.p, self.was, title, who, sla, late, self.i))

    @work(group="save")
    async def _save(self, step: Row) -> None:
        steps, says = steps_of(self.p), "it wasn't saved"
        rest = steps if self.was is None else [s for n, s in enumerate(steps) if n != self.i]
        fields = {"process": {"steps": [*rest[: self.i], step, *rest[self.i :]], "stage": "draft"}, "version": self.p["version"]}
        try:
            await self.server.act("save_process", self.p["name"], fields)
            says = ""
        except Unreachable as e:
            self.stale, says = True, str(e)
            if e.status == 409:
                try:
                    says = await self._again(step)
                except Unreachable as e2:
                    says = str(e2)
            else:
                self.sent = step
        finally:
            if says and self.is_attached:
                self.let_go(says)
        if not says:
            self.dismiss(("saved to the draft" if self.was else "added to the draft", step["name"]))

    async def _again(self, step: Row) -> str:
        """It isn't the version it was: what was typed stays, on top of what is there now. Nothing to say when that is this very
        step, which got there although its answer was lost."""
        self.p = (await self.server.get(at_of(self.p["name"])))["process"]
        steps, was = steps_of(self.p), self.was
        for n, s in enumerate(steps):
            if self.sent and flat(s) == flat(self.sent):
                if {k: v for k, v in step.items() if k != "name"} == {k: v for k, v in self.sent.items() if k != "name"}:
                    return ""
                self.was, self.i = s, n
                return "What you sent before did get there. Save again to put this in its place."
        find = self.after if was is None else was["name"]
        at = next((n for n, s in enumerate(steps) if s["name"] == find), None)
        if was is None:
            self.i = min(self.i, len(steps)) if at is None else at + 1
            return "Someone changed it just now. Save again to add yours to theirs."
        if at is None:
            self.lost = "Someone took this step out just now. Leave this, and add it again if it is still needed."
            return self.lost
        self.i = at
        if flat(steps[at]) == flat(was):
            return "Someone changed it just now. Save again to add yours to theirs."
        return "Someone changed this step just now. Save again to put yours in place of theirs."

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if self.is_current and not self.busy:
            self.dismiss(None)
