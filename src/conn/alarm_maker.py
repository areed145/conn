"""Making or changing an alarm in the terminal (areed145/conn#119): one form for what it watches, when it is wrong, what that
means and who hears, then what it would have done in the past week. Nothing is saved until a person has seen that, except a
draft, which does nothing. How it is saved is :mod:`conn.alarm_draft`.
"""

from __future__ import annotations

import contextlib
from typing import Any

from rich.console import Group, RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.events import Resize
from textual.widgets import Button, Input, Label, Select, SelectionList, Static

from . import alarm_draft as D
from . import alarm_seer
from . import alarm_words as W
from .alarm_parts import HOW, KINDS, MOST, Condition, condition_line, kind_says, marked, settle
from .alarms_tab import times_with
from .chart import chart, number
from .console import BAD, DIM, GOOD, INK, WARN, Row, Server, Unreachable, cell, clock, dim, grid
from .forms import Ask, Paper
from .layout import Reading
from .trends import Pick

WORDS = ("name", "site", "role", "unit", "summary", "consequence", "response", "lasting", "within", "severity", "to", "trigger")
WITHIN = ("15min", "30min", "1h", "2h", "4h", "8h", "1D", "2D")
SEVERITY = (("minor", "minor"), ("major", "major"), ("severe", "severe"))
OFTEN = 7  # more times in a week than this is more than once a day


def sort_of(kind: Any) -> str:
    return "silent" if kind == "silent" else "trend" if kind in D.TRENDS else "limit"


# -- what it starts from --
async def new_draft(server: Server, tag: str, where: Row) -> Row:
    """A new alarm on one reading. ``where`` is the thing it was picked from, as ``/api/readings`` gives it. The reading is
    watched as a thing of its own: a role of the whole can go to another sensor when one is added or gone."""
    space = {"namespace": where["namespace"]} if where.get("namespace") else {}
    v = await server.get("/api/readings", entity=f"{where['tag_scheme']}={tag}", **space)
    r = next((x for x in v["readings"] if x["tag"] == tag), None)
    if r is None:
        raise Unreachable("Sigint can't watch that one by itself")
    # Before the first reading nobody knows whether it is on or off, and then one without a unit most likely is
    flips = r["steps"] if r.get("steps") is not None else not r.get("unit") and not v.get("note")
    now = "nothing read lately"
    if r.get("now") is not None:
        state = W.states_of(r["role"], tag)[0 if r["now"] else 1]
        is_now = state if flips else f"{number(r['now'])} {r.get('unit') or ''}".strip()
        now = f"{is_now} now"
    return {
        "watch": {"entity": v["entity"]}, "thing": {k: v[k] for k in ("entity", "namespace", "tag_scheme", "role_attribute")},
        "name": W.bare(v["name"]), "site": v.get("site"), "role": r["role"], "tag": tag, "unit": r.get("unit") or "", "now": now,
        "steps": r["steps"] if r.get("steps") is not None else False if r.get("unit") else None,  # None: nobody knows yet
        "kind": "on" if flips else "below", "limit": "", "lasting": "10min", "summary": "", "consequence": "", "response": "",
        "severity": "major", "within": "2h", "modes": [], "to": None, "trigger": None, "quiet": False,
    }  # fmt: skip


async def draft_from(server: Server, alarm_id: str) -> Row | None:
    """An alarm that is there, to change. None when it says more than the form can show."""
    got = await server.get(D.alarm_at(alarm_id))
    if why := got.get("errors", {}).get("dispatch"):  # who hears can't be looked after, so nothing is changed
        raise Unreachable(f"who hears about it isn't known: {why}")
    g = got["alarm"]
    await _named(server, g)
    try:
        d = D.draft_of(g, got.get("rule"))
        if d is None or any(not isinstance(d.get(k), str | None) for k in WORDS):
            return None
        if not isinstance(d.get("limit"), int | float | str | None):
            return None
        kind = d.get("kind")
        d["steps"] = (False if d.get("unit") else None) if kind in (None, "silent") else kind in D.FLIPS
        D.alarm_of(d)
        W.lasts(d.get("lasting"))
        return d
    except (AttributeError, KeyError, TypeError, ValueError):  # Sigint keeps a draft as it was sent, whatever it says
        return None


async def _named(server: Server, g: Row) -> None:
    """Sigint doesn't look up what a draft watches until it is on, so ask what it is: its words, its site's people and modes
    and the unit all go by that."""
    a, space = g["alarm"], {}
    if a.get("namespace"):
        space = {"namespace": a["namespace"]}

    async def read(entity: Any, role: Any) -> Row:
        v = await server.get("/api/readings", entity=entity, **space)
        one: Row = next((r for r in v["readings"] if r["role"] == role), {})
        return {"name": v["name"], "site": v.get("site"), "tag": one.get("tag"), "unit": one.get("unit")}

    if a.get("entity") and not g.get("name"):
        g |= await read(a["entity"], a.get("role"))
    if a.get("conditions") and not g.get("conditions"):
        each = _leaves(a["conditions"])
        g["conditions"] = [await read(x["entity"], x.get("role")) if x.get("entity") else {"name": x.get("place")} for x in each]


def _leaves(c: Any) -> list[Row]:
    if not isinstance(c, dict):
        return []
    some = next((c[k] for k in ("all", "any") if isinstance(c.get(k), list)), [c["not"]] if c.get("not") else None)
    return [c] if some is None else [x for one in some for x in _leaves(one)]


def missing(d: Row) -> str:
    """What a person still has to say before it can be tried."""
    if not d.get("kind"):
        return "When is it wrong?"
    if D.lacks_limit(d):
        return "What is the limit? Give it as a number."
    if any(not m.get("kind") for m in d.get("more") or []):
        return "One of the other conditions doesn't say yet when it counts."
    if any(D.lacks_limit(m) for m in d.get("more") or []):
        return "One of the other conditions has no limit yet."
    if not (d.get("summary") or "").strip():
        return "What should the page say?"
    if not d.get("severity"):
        return "How bad is it if nobody acts?"
    if not d.get("trigger"):
        return "Nothing in Dispatch listens to alarms here, so nobody would hear. Set the site up first."
    return "" if d.get("to") else "Who should hear?"


class Maker(Paper["Row | None"]):
    """The form. Gives what was saved, or None. What was filled in stays in ``draft`` either way."""

    BINDINGS = [Binding("escape", "cancel", "leave it")]

    def __init__(self, server: Server, draft: Row, hears: Row, modes: Row) -> None:
        super().__init__()
        self.redrawing = False
        self.server, self.draft, self.hears = server, draft, hears
        # Sigint goes by the thing's mode or its site's, whichever has all the names: both at once would hold nothing back
        self.own: list[str] = list(modes["own"])
        self.whose = modes.get("whose")
        self.modes = list(dict.fromkeys([*modes["site"], *(m for m in draft.get("modes") or [] if m not in self.own)]))
        d = draft
        triggers = list(hears.get("triggers") or [])
        if d.get("trigger") and all(t["name"] != d["trigger"] for t in triggers):
            triggers.append({"name": d["trigger"], "process": "as it is now", "when": {}})
        self.triggers = triggers
        t = next((x for x in triggers if x["name"] == d.get("trigger")), None) or next(
            (x for x in triggers if "alarm" in str(x.get("when"))), triggers[0] if triggers else None
        )
        d["trigger"] = t["name"] if t else None
        usual = t.get("to") if t else None
        roles = [r for r in hears.get("roles") or [] if r["people"] or r["role"] in (d.get("to"), usual)]
        if not d.get("to") and any(r["role"] == usual for r in roles):
            d["to"] = usual
        if d.get("to") and all(r["role"] != d["to"] for r in roles):
            roles.append({"role": d["to"], "people": []})
        self.roles = roles
        D.reword(d)

    @property
    def there(self) -> bool:
        """Whether it is an alarm that is on or on trial: it would fall silent as a draft, and nobody would see why."""
        return bool(self.draft.get("was")) and self.draft.get("stage") != "draft"

    def compose(self) -> ComposeResult:
        d = self.draft
        seer = d.get("seer") or {}
        head = "Change alarm" if self.there else "Finish alarm" if d.get("was") else "New alarm"
        with VerticalScroll(can_focus=False):
            what = "" if W.name_of(d["name"], d["role"]) == d["name"] else f" · {W.role_says(d['role']).lower()}"
            about = f"  {d['name']}{what}"
            yield Static(Text.assemble((head, f"bold {INK}"), about, (f"  {d.get('now') or ''}", DIM)), classes="title")
            if seer:
                yield Static(alarm_seer.said(d), id="seer")
            if seer.get("left_out"):
                yield Static(Text(f"Not in the alarm: {seer['left_out']}", BAD))
            kinds = [k for k in KINDS if k in D.LIMITS or not D.joined(d)]
            if (steps := d.get("steps")) is not None:  # a door has no limit, and a temperature isn't open
                kinds = [k for k in kinds if k == "silent" or (k in D.FLIPS) == steps]
            yield Static("When", classes="heading")
            yield self.row("It is wrong when it is", self.pick("kind", [(kind_says(d, k), k) for k in kinds], d.get("kind")))
            yield from marked(d, "kind")
            limit = D.typed(d.get("limit"))
            yield self.row(f"Limit ({d['unit']})" if d.get("unit") else "Limit", self.box("limit", limit))
            yield from marked(d, "limit")
            yield self.row("", self.pick("lasting", self._times(), d.get("lasting")))
            yield from marked(d, "lasting")
            for i, m in enumerate(d.get("more") or []):
                yield Button(condition_line(d, m), id=f"more-{i}", classes="more", compact=True)
            if D.joined(d):
                both = [("all of these are so", "all"), ("any of these is so", "any")]
                yield self.row("It goes off when", self.pick("join", both, d.get("join") or "all"))
                yield Static(id="joined", classes="note")
            yield Button("+ Add a condition, such as only when it's freezing outside", id="also", classes="more", compact=True)
            says = {
                "own-modes": f"Only in these modes of {W.bare(self.whose)}" if self.whose else "Only in these of its own modes",
                "modes": "Or in these of the site" if self.own else "Only in these modes",
            }
            for which, names in (("own-modes", self.own), ("modes", self.modes)):
                if names:
                    some = [(Text(m), m, m in (d.get("modes") or [])) for m in names]
                    yield self.row(says[which], SelectionList(*some, id=which, classes="field", compact=True))
            if self.own or self.modes:
                yield Static("None picked is all of them.", classes="note")
                yield from marked(d, "modes")
            yield Static("What it means", classes="heading")
            yield self.row("What the page says", self.box("summary", d.get("summary"), max_length=200))
            yield self.row("Why it matters", self.box("consequence", d.get("consequence"), "The food spoils"))
            yield from marked(d, "consequence")
            yield self.row("What to do", self.box("response", d.get("response"), "Check the door is shut and it has power"))
            yield from marked(d, "response")
            yield self.row("How bad if nobody acts", self.pick("severity", list(SEVERITY), d.get("severity")))
            yield from marked(d, "severity")
            within = [("no hurry", ""), *times_with(d.get("within"), WITHIN)]
            yield self.row("Time to act", self.pick("within", within, d.get("within") or ""))
            yield from marked(d, "within")
            yield Static("Who hears", classes="heading")
            yield self.row("Who", self.pick("to", [(self._who(r), r["role"]) for r in self.roles], d.get("to")))
            loud = [("a loud page, and a case", False), ("a quiet page: no sound, no case", True)]
            yield self.row("How", self.pick("quiet", loud, bool(d.get("quiet"))))
            yield Static("", id="how", classes="note")
            if len(self.triggers) > 1:
                ways = [(f"{t['process']} ({t['name']})", t["name"]) for t in self.triggers]
                yield self.row("How the case is worked", self.pick("trigger", ways, d["trigger"]))
            yield Static(id="why")
            with Horizontal(classes="buttons"):
                yield Button("Try it on the past week", variant="primary", id="try")
                if not self.there:
                    yield Button("Save as a draft", id="later")
                yield Button("Cancel", id="cancel")

    @staticmethod
    def _who(r: Row) -> str:
        return f"{r['role']}, " + (f"now {', '.join(r['people'])}" if r["people"] else "nobody at this hour")

    def _times(self) -> list[tuple[str, Any]]:
        d = self.draft
        return list(times_with(d.get("lasting"), HOW[sort_of(d.get("kind"))]))

    def on_mount(self) -> None:
        self._follow()
        self.query_one("#kind" if not self.draft.get("kind") or self.draft["kind"] in (*D.FLIPS, "silent") else "#limit").focus()

    # -- what is filled in --
    @on(Select.Changed)
    def _chosen(self, ev: Select.Changed) -> None:
        name, value, d = str(ev.select.id), ev.value, self.draft
        if value is Select.NULL or d.get(name) == value:
            return
        before = sort_of(d.get("kind"))
        d[name] = value
        settle(self, d, name)
        if name == "kind" and ((now := sort_of(value)) != before or not d.get("lasting")):  # how far ahead isn't how long
            times = d["times"] = {**(d.get("times") or {}), before: d.get("lasting")}
            if times.get(now) and now != before:  # as it was before, whatever it was
                d["lasting"] = times[now]
            elif d.get("lasting") not in HOW[now]:
                d["lasting"] = "10min" if now == "limit" else "6h"
            box = self.query_one("#lasting", Select)
            with self.prevent(Select.Changed):
                box.set_options([(Text(says), x) for says, x in self._times()])
                box.value = d["lasting"]
        self._follow()

    @on(Input.Changed)
    def _typed(self, ev: Input.Changed) -> None:
        name = str(ev.input.id)
        if ev.value.strip() != D.typed(self.draft.get(name)):  # not when it is only drawn
            settle(self, self.draft, name)
        if name == "limit":
            self.draft["limit"] = ev.value.strip()
        else:
            self.draft[name] = ev.value
        if name != "summary":
            self._follow()

    @on(SelectionList.SelectedChanged)
    def _modes(self, ev: SelectionList.SelectedChanged[str]) -> None:
        mine = ev.selection_list
        names = self.own if mine.id == "own-modes" else self.modes
        picked = [m for m in names if m in mine.selected]
        for other in self.query(SelectionList):
            if picked and other is not mine:
                with self.prevent(SelectionList.SelectedChanged):
                    for m in list(other.selected):
                        if m not in names:
                            other.deselect(m)
                picked += [m for m in other.selected if m not in picked]
        self.draft["modes"] = picked or [m for other in self.query(SelectionList) for m in other.selected]
        settle(self, self.draft, "modes")

    def _follow(self) -> None:
        """What follows from the rest: which fields there are, and the form's own words until a person has theirs."""
        if self.redrawing:
            return
        d = self.draft
        limited = d.get("kind") not in (*D.FLIPS, "silent")
        self.query_one("#limit-row").display = limited
        sort = sort_of(d.get("kind"))
        says = {"trend": "Within", "silent": "For at least", "limit": "And has been so for"}[sort]
        self.query_one("#lasting-says", Label).update(says)
        D.reword(d)
        box = self.query_one("#summary", Input)
        if box.value != d["summary"]:
            with self.prevent(Input.Changed):
                box.value = d["summary"]
        silent = not (d.get("response") or "").strip()
        self.query_one("#quiet-row").display = not silent
        self.query_one("#how", Static).update(
            "One quiet page, without a sound or a case. To page out loud, say what to do about it." if silent else ""
        )
        if D.joined(d):
            whole = W.says_when(D.alarm_of(d), "", D.seen_of(d))
            says = f"{whole}."
            each = [d, *d["more"]]
            if any(x.get("kind") in ("below", "above") for x in each):  # alone, a reading stands until the next one
                stands = "a while" if any(x.get("stale") for x in each) else W.lasts("2h")
                says += f" A number counts for {stands} after it was read. A sensor that has been silent for longer "
                says += "neither sets the alarm off nor clears it."
            self.query_one("#joined", Static).update(Text(says))
        for i, m in enumerate(d.get("more") or []):  # and / or, as they are joined
            self.query_one(f"#more-{i}", Button).label = condition_line(d, m)
        self.query_one("#also").display = d.get("kind") in D.LIMITS and len(d.get("more") or []) < MOST

    # -- the other conditions --
    @on(Button.Pressed, ".more")
    def _condition(self, ev: Button.Pressed) -> None:
        if not self.busy and self.is_current:
            self._change(None if ev.button.id == "also" else int(str(ev.button.id).partition("-")[2]))

    @work(group="maker", exclusive=True)
    async def _change(self, at: int | None) -> None:
        d = self.draft
        more: list[Row] = list(d.get("more") or [])
        if at is None:
            pick = Pick(self.server, title="What else has to be so?")
            if not isinstance(got := await self.app.push_screen_wait(pick), Reading):
                return
            self.hold("asking what it is now")
            try:
                new = await new_draft(self.server, got.tag, pick.where)
            except Unreachable as e:
                return self.let_go(str(e))
            self.let_go()
            space, its = (d.get("was") or d.get("thing") or {}).get("namespace"), new["thing"].get("namespace")
            if space and its != space:
                return self.why(f"{new['name']} is in another namespace, and one alarm can only watch things in one.")
            m = {k: new[k] for k in ("watch", "name", "role", "tag", "unit", "now", "steps", "kind")}
            m |= {"limit": "", "lasting": "0min", "not": False}
        else:
            m = more[at]
        changed = await self.app.push_screen_wait(Condition(m, d.get("join") or "all", at is None))
        if changed is None:
            return
        if at is None:
            more.append(changed)
        elif changed:
            more[at] = changed
        else:
            del more[at]
        d["more"] = more
        self.redrawing = True  # what a field says meanwhile finds half a form
        await self.recompose()
        self.redrawing = False
        self._follow()
        self.query_one("#also" if at is None or not changed else f"#more-{at}").focus()

    # -- what is done with it --
    @on(Input.Submitted)
    @on(Button.Pressed, "#try")
    def _enter(self) -> None:
        if self.busy or not self.is_current:
            return
        if lacks := missing(self.draft):
            return self.why(lacks)
        self.hold("trying it on the past week")
        self._try()

    @work(group="maker")
    async def _try(self) -> None:
        got, why, mind = None, "", list[str]()
        try:
            alarm, d = D.alarm_of(self.draft), self.draft
            try:
                got = await self.server.attempt(alarm)
            except Unreachable as e:
                why = str(e)
            fields = {"rule": D.rule_of(d), "version": d.get("ruleVersion"), "dry_run": True}
            try:  # what Dispatch would say about who hears, while it can still be changed
                said = await self.server.act("save_recipient", d.get("id") or D.id_of(alarm["summary"]), fields)
                mind = [str(x) for x in (said or {}).get("warnings") or []]
            except Unreachable as e:
                mind = [] if e.status == 409 else [str(e)]
        finally:
            self.let_go()
        if self.is_current and (stage := await self.app.push_screen_wait(Tried(self.draft, got, why, mind))):
            if stage != "draft" and not d.get("why") and any("two people" in x for x in mind):  # who hears is on Dispatch's list
                asks = [("why", "why others hear of it, or it makes no sound", True)]
                said = await self.app.push_screen_wait(Ask("Who hears waits for somebody else", "\n".join(mind), "save it", asks))
                if said is None:
                    return
                d["why"] = said["why"]
            self.hold("saving")
            await self._save(stage)

    @on(Button.Pressed, "#later")
    def _later(self) -> None:
        if not self.busy and self.is_current:
            self.hold("saving")
            self._save_draft()

    @work(group="maker")
    async def _save_draft(self) -> None:
        await self._save("draft")

    async def _save(self, stage: str) -> None:
        says = "it wasn't saved"
        try:
            got = await D.turn_on(self.draft, self.server.act, self.server.get, stage)
        except Unreachable as e:
            says = str(e)
            self.draft["moved"] = getattr(e, "moved", False)  # it can't be saved any more, so it isn't one to go on with
        else:
            says = ""
            self.dismiss(got | {"stage": stage})
        finally:
            if says and self.is_attached:
                self.let_go(says)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if self.is_current and not self.busy:
            self.dismiss(None)


def saved_says(got: Row, changed: bool) -> str:
    """What became of it, for a person."""
    if got["stage"] == "draft":
        return f"draft saved, but not who hears: {got['lost']}" if got["lost"] else "draft saved"
    if got["saved"].get("waits"):
        return str(got["saved"]["waits"])
    if got["saved"].get("status") not in (None, "active"):
        return "saved, but it isn't watching yet"
    return "on trial: nobody is told" if got["stage"] == "trial" else "saved" if changed else "it's on"


class Tried(Paper["str | None"]):
    """What it would have done in the past week, and what to do with it: ``on``, ``trial``, ``draft``, or None to change it."""

    BINDINGS = [Binding("escape", "back", "change it")]

    def __init__(self, draft: Row, got: Row | None, why: str, mind: list[str]) -> None:
        super().__init__()
        self.draft, self.got, self.no, self.mind = draft, got, why, mind

    def compose(self) -> ComposeResult:
        d = self.draft
        there, on_now = bool(d.get("was")) and d.get("stage") != "draft", bool(d.get("was")) and d.get("stage") == "on"
        with VerticalScroll(can_focus=False):
            yield Static(id="tried")
            with Horizontal(classes="buttons"):
                yield Button("Save the change" if on_now else "Turn it on", variant="primary", id="on")
                if not on_now:
                    yield Button("Quiet trial for a week", id="trial")
                if not there:
                    yield Button("Save as a draft", id="draft")
                yield Button("Change it", id="back")

    def on_mount(self) -> None:
        # Enter turns nothing on that wasn't tried, or that would go off all the time
        v = self.got
        unsure = v is None or len(v.get("times") or []) > OFTEN or not (v.get("times") or count_of(v))
        first = "#on" if not unsure else "#trial" if self.query("#trial") else "#back"
        self.query_one(first).focus()

    def on_resize(self, _: Resize) -> None:  # as well as the sheet's own
        self.call_after_refresh(self._draw)

    def _draw(self) -> None:
        view = self.query_one("#tried", Static)
        view.update(tried_view(self.draft, self.got, self.no, self.mind, max(view.content_size.width, 20)))

    @on(Button.Pressed)
    def _pressed(self, ev: Button.Pressed) -> None:
        if self.is_current:
            self.dismiss(None if ev.button.id == "back" else ev.button.id)

    def action_back(self) -> None:
        if self.is_current:
            self.dismiss(None)


def tried_view(d: Row, v: Row | None, why: str, mind: list[str], width: int) -> RenderableType:
    a = D.alarm_of(d)
    unit = d.get("unit") or ((v or {}).get("readings") or {}).get("unit") or ""
    out: list[RenderableType] = [
        Text(a["summary"], style=f"bold {INK}"),
        grid(("goes off when", W.says_when(a, unit, D.seen_of(d), d.get("tag"))),
             ("who hears", W.says_who({"rule": D.rule_of(d)})),
             *([("priority", cell("priority", v.get("priority")))] if v else [])),
        Text(""),
    ]  # fmt: skip
    if v is None:
        out.append(Text(f"It couldn't be tried: {why}", style=BAD))
    else:
        out += _past(d, a, v, width)
    out += [Text(W.upper(x), style=BAD) for x in mind]
    if left := (d.get("seer") or {}).get("left_out"):
        out.append(Text(f"Not in the alarm: {left}", style=BAD))
    return Group(*out)


def count_of(v: Row) -> int:
    """How many readings there were to try it on."""
    return sum(r.get("count") or 0 for r in ([c["readings"] for c in v.get("conditions") or []] or [v["readings"]]))


def _past(d: Row, a: Row, v: Row, width: int) -> list[RenderableType]:
    times, parts = v.get("times") or [], v.get("conditions")
    n = len(times)
    count = count_of(v)
    out: list[RenderableType] = []
    if not count and not n:
        out.append(Text("There is nothing to try it on", style=WARN))
    elif n:
        often = {1: "once", 2: "twice"}.get(n, f"{n} times")
        out.append(Text(f"It would have gone off {often} this week", style=f"bold {WARN}"))
    else:
        out.append(Text("It wouldn't have gone off this week", style=f"bold {GOOD}"))
    if n > OFTEN:
        out.append(Text("That is more than once a day. People stop looking at an alarm like that.", style=BAD))
    pairs = [(c["readings"], {"limit": c}, f"{W.bare(c.get('name') or c.get('entity'))} · {c.get('role')}") for c in parts or []]
    for r, of, name in pairs or [(v["readings"], a, "")]:
        out += [dim(name)] if name else []
        out += chart(_row(r, of), v["since"], v["until"], width, 10)
    out += [
        grid(*((clock(t["start"]), f"until {clock(t['end'])}" if t.get("end") else "still going on") for t in times[::-1][:6]))
    ] if times else []  # fmt: skip
    out += [dim(f"and {n - 6} before that")] if n > 6 else []
    out.append(dim("Nothing was sent." + ("" if count else " No reading came in the past week.") + (
        f" This counts every mode; it will only go off in {' or '.join(d['modes'])}." if d.get("modes") else "")))  # fmt: skip
    return out


def _row(r: Row, a: Row) -> Row:
    """The readings of a try as :mod:`conn.chart` draws them. An older Sigint doesn't say what each stretch ended at."""
    drawn = [[t, lo, hi, *(more or [hi])][:4] for t, lo, hi, *more in r.get("drawn") or []]
    x = a.get("limit") or a.get("forecast") or {}
    limit = {"kind": "limits" if a.get("limit") else "forecast", "low": x.get("low"), "high": x.get("high")}
    if x.get("holds") and 0.5 in (x.get("low"), x.get("high")):
        limit = {"kind": "conditions", "low": None, "high": None}  # a door is drawn as on and off
    return {"unit": r.get("unit"), "now": drawn[-1][3] if drawn else None, "drawn": drawn, "limits": [limit]}


async def modes_for(server: Server, d: Row) -> Row:
    """The operating modes of what a draft watches (``own``), or of the nearest it is part of, named in ``whose``, and those of
    its ``site``. The alarm can be made without."""
    of = [d.get(k) or {} for k in (("was", "watch", "thing") if D.joined(d) else ("watch", "thing", "was"))]
    out: Row = {"own": [], "site": []}
    with contextlib.suppress(Unreachable):
        rows = await server.get("/api/modes")
        out["site"] = next((_names(m) for m in rows if m.get("site") == d.get("site")), [])
    ids = list(dict.fromkeys(str(x.get("entity") or x["place"]) for x in of if x.get("entity") or x.get("place")))
    space = next(({"namespace": x["namespace"]} for x in of if x.get("namespace")), {})
    for entity in ids:
        with contextlib.suppress(Unreachable):
            rows = await server.get("/api/modes/things", entity=entity, **space)
            if near := next((m for m in rows if m.get("modes")), None):
                whose = None if near.get("entity") in ids else near.get("name")
                return out | {"own": _names(near), "whose": whose}
    return out


def _names(m: Row) -> list[str]:
    return [str(x) for x in m.get("modes") or []]
