"""An alarm from a sentence in the terminal (areed145/conn#140): Seer drafts it, and a person finishes it in the same form."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Input, Static

from . import alarm_draft as D
from . import alarm_words as W
from .console import DIM, INK, Row, Server, Unreachable
from .forms import Paper

IN_ONE = ("reading", "kind", "limit", "minutes")  # Seer's names for what each condition says of its own
AT_ONCE = ("silent", *D.TRENDS)  # these can't be: they need a time


def _row(c: Row) -> Row:
    r = c.get("reading")
    out = {"kind": c.get("kind"), "limit": "" if c.get("limit") is None else c["limit"],
           "lasting": c.get("lasting") or ("6h" if c.get("kind") in AT_ONCE else "0min")}  # fmt: skip
    if r:
        steps = r["steps"] if r.get("steps") is not None else False if r.get("unit") else None
        out |= {"watch": {"entity": r["entity"]}, "role": r["role"], "name": W.bare(r["name"]), "tag": r.get("tag"),
                "unit": r.get("unit") or "", "steps": steps}  # fmt: skip
        if out["kind"] in D.LIMITS and steps is not None and (out["kind"] in D.FLIPS) != steps:
            out["steps"] = None  # Seer says otherwise, so both are there to choose
    return out


async def from_seer(server: Server, v: Row) -> Row:
    """Seer's answer as the form has it. The conditions are Seer's own rows: an alarm in Sigint can't say "above" before it has a
    limit. One without a reading isn't kept anywhere yet, and has no ``watch``."""
    a, rows = v["alarm"], v.get("conditions") or []
    c, more = (rows[0], rows[1:]) if rows else ({}, [])

    def own(x: Row) -> Row:
        return {k: list(x.get(k) or []) for k in ("missing", "guessed")}

    old = {"consequence_level": "severity"}  # the form's name for it
    whole = {k: [x for x in v.get(k) or [] if x not in IN_ONE] for k in ("missing", "guessed")}  # each condition has its own
    rest = {k: [old.get(x, x) for x in xs] for k, xs in whole.items()}
    d: Row = {
        "summary": a.get("summary") or "", "consequence": a.get("consequence") or "", "response": a.get("response") or "",
        "severity": W.level_of(a), "within": a.get("respond_within") or "", "modes": W.modes_of(a), "quiet": False,
        "to": None, "trigger": None, **_row(c), "join": "any" if (a.get("conditions") or {}).get("any") is not None else "all",
        "more": [_row(x) | {"not": bool(x.get("not")), "seer": own(x)} for x in more],
        "seer": {"text": v["text"], "left_out": v.get("left_out") or "", **{k: own(c)[k] + rest[k] for k in rest}},
    }  # fmt: skip
    if not v.get("id"):
        return d
    r, site = c["reading"], None
    got = (await server.get(D.alarm_at(v["id"])))["alarm"]
    with contextlib.suppress(Unreachable):  # only its site, for the modes and who can hear
        space = {"namespace": r["namespace"]} if r.get("namespace") else {}
        site = (await server.get("/api/readings", entity=r["entity"], **space)).get("site")
    where = {k: r[k] for k in ("entity", "namespace", "tag_scheme", "role_attribute") if r.get(k) is not None}
    return d | {"id": v["id"], "version": got["version"], "stage": "draft", "site": site, "thing": where}


def onto(d: Row, new: Row) -> Row:
    """What Seer filled in, on the reading that a person picked for it. ``new`` is a new alarm on that. What doesn't fit the
    reading is for the person to say again."""
    kind, flips, seer = d.get("kind"), new["kind"] == "on", {k: x[:] for k, x in d["seer"].items()}
    lock = flips and W.states_of(new["role"], new.get("tag"))[0] in W.LOCKS  # which way round a lock reads differs
    fits = bool(kind) and (kind == "silent" or ((kind in D.FLIPS) == flips and not lock))
    lasting = d["lasting"] if fits or kind not in AT_ONCE else "0min"  # how far ahead isn't how long
    if lasting != d["lasting"]:
        seer["missing"].append("minutes")
    if d.get("limit") not in ("", None):
        seer["guessed"].append("limit")  # Seer didn't know the unit
    at = {k: new.get(k) for k in ("watch", "thing", "name", "site", "role", "tag", "unit", "steps", "now")}
    return d | at | {"kind": kind if fits else None, "limit": d["limit"] if fits else "", "lasting": lasting, "seer": seer}


class Describe(Paper["Row | None"]):
    """A sentence to Seer. Gives its draft for the form, or None."""

    BINDINGS = [Binding("escape", "cancel", "cancel")]

    def __init__(self, server: Server) -> None:
        super().__init__()
        self.server = server

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(Text("What should the alarm tell you?", f"bold {INK}"))
            yield Static(Text("Seer fills in the form from it. Nothing is on until you have checked it and turned it on.", DIM))
            yield Input(id="text", placeholder="tell me if the front door is open for an hour while we're away", compact=True,
                        max_length=1000)  # fmt: skip
            yield Static(id="why")
            with Horizontal(classes="buttons"):
                yield Button("Draft it with Seer", variant="primary", id="go")
                yield Button("Cancel", id="cancel")

    @on(Input.Submitted)
    @on(Button.Pressed, "#go")
    def _go(self) -> None:
        if self.busy or not self.is_current:
            return
        if not (text := self.query_one("#text", Input).value.strip()):
            return self.why("Say what the alarm is for.")
        self.hold("Seer is drafting it. This can take a minute")
        self._draft(text)

    @work(group="seer")
    async def _draft(self, text: str) -> None:
        got: Row | None = None
        try:
            v = await self.server.act("draft_alarm", None, {"text": text})
        except Unreachable as e:
            return self._no(f"Seer couldn't draft it: {e}. With n in Alarms you can fill it in yourself.")
        try:
            got = await from_seer(self.server, v)
        except (Unreachable, KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
            kept = isinstance(v, dict) and v.get("id")
            return self._no(f"It can't be opened here: {e if isinstance(e, Unreachable) else 'the answer makes no sense'}."
                            + (" The draft is in the list of alarms." if kept else ""))  # fmt: skip
        while self.is_attached and self.app.screen is not self:  # something is over it
            await asyncio.sleep(0.1)
        if self.is_attached:
            self.dismiss(got)

    def _no(self, says: str) -> None:
        if self.is_attached:
            self.let_go(says)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if self.is_current:  # Seer can go on: a draft it has made by then is in the list
            self.dismiss(None)


def said(d: Row) -> Any:
    """What to say of a draft that is Seer's."""
    s = d.get("seer")
    if not s:
        return None
    says = " Check each field before you turn it on.\n"
    return Text.assemble(("Seer filled this in.", f"bold {INK}"), says, (f"“{s['text']}”", DIM))
