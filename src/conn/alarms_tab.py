"""The terminal console's Alarms tab: everything that can page a person or open a case, in one list by name, and a change to any
of it (areed145/conn#119).

An alarm is one of four things, each with its owner: one a person made (Sigint, with who hears in Dispatch), one a site came
with (Sigint), a page rule or trigger (Dispatch), or a watch on a piece of Ops OS (Relay). Where it came from doesn't matter to
somebody looking for the one that went off, so they are one list. The owner keeps a change and says no to one that can't be.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from rich.console import Group, RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static

from . import alarm_words as W
from .console import (
    ACCENT,
    BAD,
    CANVAS,
    DIM,
    GOOD,
    INK,
    LINE,
    PANEL,
    WARN,
    Refused,
    Row,
    Server,
    Unreachable,
    cell,
    clock,
    dim,
    grid,
    heading,
)
from .tabs import ALARMS

MADE, SITE, RULE, PIECE = "alarm", "site-alarm", "rule", "piece"
OWNER = {MADE: "sigint", SITE: "sigint", RULE: "dispatch", PIECE: "relay"}
CHANGES = {SITE: "alarm", RULE: "rule", PIECE: "piece"}  # change_alarm, restore_alarm and so on in conn.actions
TRIAL = timedelta(days=7)
LONGEST = timedelta(days=31)  # Sigint's

MAKES = ("0min", "5min", "10min", "15min", "30min", "1h", "2h", "4h", "6h", "8h", "12h", "1D", "2D", "3D")
WAITS = (30, 60, 120, 300, 600, 900, 1800, 3600)


async def read(server: Server, of_project: dict[str, str]) -> Row:
    """The list as a panel, with what the owners gave (``whole``) for the detail."""
    made, came, processes, now = await asyncio.gather(
        server.get("/api/alarms", **of_project),
        server.get("/api/site-alarms", **of_project),
        _processes(server),
        _going_off(server),
    )
    errors = made["errors"] | came["errors"]
    v = {**came, **made, "errors": errors, "processes": processes, "told": "dispatch" not in made["errors"],
         "now": now["going_off"] or []}  # fmt: skip
    says = "; ".join(f"{owner}: {why}" for owner, why in errors.items())
    if now["error"] and "sigint" not in errors:
        says = "; ".join(x for x in (says, f"what is going off now isn't known: {now['error']}") if x)
    return {"name": ALARMS, "title": "Alarms", "columns": [], "rows": rows_of(v), "error": says or None, "whole": v}


async def _going_off(server: Server) -> Row:
    try:
        async with asyncio.timeout(3):  # nobody waits for the alarms because of it
            return dict(await server.get("/api/going-off"))
    except TimeoutError:
        return {"going_off": None, "error": "sigint didn't say in time"}
    except Unreachable as e:
        return {"going_off": None, "error": str(e)}


async def _processes(server: Server) -> list[Row]:
    with contextlib.suppress(Unreachable):  # without them the alarms still show
        return list(await server.get("/api/processes"))
    return []


def rows_of(v: Row) -> list[Row]:
    """A row for each, by name: what it is called, when it goes off, who hears, and how far along it is. Those that are going off
    come first, and the rules that say who hears about them last."""
    rules: list[Row] = v.get("rules") or []
    known = "dispatch" not in v["errors"]
    out: list[Row] = []

    def add(kind: str, of: Row, title: str, when: str, who: str, state: str, now: str = "") -> None:
        states = ", ".join(x for x in (now, state) if x)  # one that is only partly watched can go off too
        out.append({"id": f"{kind}/{of['id']}", "kind": kind, "title": title, "goes_off": when, "who_hears": who,
                    "state": states, "now": bool(now), "of": of})  # fmt: skip

    for a in v.get("alarms") or []:
        when = W.readable(lambda a=a: W.says_when(a["alarm"], a.get("unit"), a.get("conditions"), a.get("tag")))  # type: ignore[misc]
        who = W.says_who(a.get("rule")) if v["told"] and a.get("stage") != "draft" else ""
        add(MADE, a, W.readable(lambda a=a: W.titled(a), str(a["id"])), when, who, W.says_stage(a),  # type: ignore[misc]
            W.going(a.get("asset"), None, v.get("now") or []))  # fmt: skip
    for g in v.get("site") or []:
        add(SITE, g, W.site_title(g), W.says_site(g), W.says_heard(g, rules) if known and g.get("on") else "", W.watching(g),
            W.going(g.get("asset"), g.get("monitor"), v.get("now") or []))  # fmt: skip
    for r in rules:
        add(RULE, r, W.wordy(r["name"]), W.says_title(r), W.says_hearing(r), "" if r.get("on") else "off")
    for p in v.get("pieces") or []:
        now = "stopped now" if p.get("on") and p.get("status") == "stopped" else ""
        who = W.says_piece_heard(p, rules) if p.get("on") and (known or p.get("to")) else ""
        add(PIECE, p, str(p["title"]), W.says_piece(p), who, "" if p.get("on") else "off", now)
    return sorted(out, key=lambda r: (r["kind"] == RULE, not r["now"], str(r["title"]).casefold()))


def state_cell(state: str) -> Text:
    """How far along it is, in the color that says whether it is as it should be."""
    if state in ("off", "paused", "draft", "on trial", "trial paused"):
        return Text(state, style=DIM)
    return Text(state, style=BAD if state == "not watching" or state.startswith(("going off", "stopped now")) else WARN)


# -- one in full --
def view(row: Row, v: Row) -> RenderableType:
    of, kind = row["of"], row["kind"]
    out: list[RenderableType] = [Text(str(row["title"]), style=f"bold {INK}")]
    if row["state"] and of.get("stage") not in ("draft", "trial"):  # those say it in a sentence
        out.append(state_cell(row["state"]))
    draw = {MADE: _made, SITE: _site, RULE: _rule, PIECE: _piece}[kind]
    try:
        out += draw(of, v)
    except (TypeError, ValueError, KeyError, AttributeError):  # a draft can say anything
        out += [state_cell(row["state"]), Text(W.UNREAD, style=BAD)]
    if of.get("change"):
        out.append(dim(f"changed {clock(of.get('at'))}" + (f" by {of['by']}" if of.get("by") else "")))
    return Group(*out)


def _facts(*facts: tuple[str, Any]) -> list[RenderableType]:
    said: list[tuple[str, RenderableType]] = [
        (k, x if isinstance(x, Text) else str(x)) for k, x in facts if isinstance(x, (str, Text)) and str(x)
    ]
    return [Text(""), grid(*said)] if said else []


def _made(g: Row, v: Row) -> list[RenderableType]:
    a, stage, out = g["alarm"], g.get("stage"), list[RenderableType]()
    active = g.get("status") == "active"
    if stage == "draft":
        by = str(g.get("by") or "")
        maker = f", made by {'Seer' if by == 'agent:seer' else by.removeprefix('agent:')}" if by.startswith("agent:") else ""
        out.append(Text(f"A draft{maker}. It isn't watching anything.", style=WARN))
    elif stage == "trial":
        until = "The trial is over" if g.get("over") else f"On trial until {clock(a.get('trial_until'))}"
        out.append(
            Text(f"{until}. Nobody is told" + (", and it stays quiet until you decide." if g.get("over") else "."), style=WARN)
        )
        n = len(g.get("times") or [])
        often = {1: "once", 2: "twice"}.get(n, f"{n} times")
        out.append(Text(f"It would have gone off {often} so far." if n else "It wouldn't have gone off so far." if active
                        else "It isn't watching, so it finds nothing."))  # fmt: skip
    if active and g.get("unsure"):
        silent = "; ".join(f"{name} is silent" + (f" since {clock(at)}" if at else "") for name, at in W.says_silent(g))
        out.append(Text(f"It can't tell whether to go off. {silent}", style=BAD))
    elif active and (held := g.get("suppressed")):
        mode = f"{W.says_held(g)} since {clock(held.get('since'))}"
        out.append(Text(f"Held back: {mode}, so nothing new is told. What it finds is kept.", style=WARN))
    elif active and W.modes_of(a) and g.get("note"):  # such as when the site's mode isn't known
        out.append(Text(str(g["note"]), style=BAD))
    elif not active and stage != "draft":
        out.append(Text(g.get("note") or "It isn't watching", style=BAD))
    said_who = v["told"] and (stage != "draft" or g.get("rule"))
    out += _facts(
        ("goes off when", W.says_when(a, g.get("unit"), g.get("conditions"), g.get("tag"))),
        ("only in mode", ", ".join(W.modes_of(a))),
        ("watches", "" if a.get("conditions") else _watches(g.get("name") or a.get("entity") or a.get("place"), a.get("role"))),
        ("why it matters", a.get("consequence")), ("what to do", a.get("response")),
        ("time to act", W.lasts(a.get("respond_within"))),
        ("would hear" if stage == "trial" else "who hears", W.says_who(g.get("rule")) if said_who else ""),
        ("priority", cell("priority", g.get("priority"))),
    )  # fmt: skip
    conditions = [c for c in g.get("conditions") or [] if "met" in c]
    if conditions:
        out += [Text(""), heading("Its conditions now"), grid(*(_condition(c, a) for c in conditions))]
    if stage != "draft" and v["told"] and (rule := g.get("rule")) and not rule["rule"].get("quiet"):
        trigger = rule["rule"].get("trigger")
        opens = [r for r in v["rules"] if r["kind"] == "trigger" and r["name"] == trigger and r.get("on")]
        out += _steps(opens, g | {"record": g["id"]}, v)
    times = sorted(g.get("times") or [], key=lambda t: str(t["start"]), reverse=True)
    if times:
        out += [Text(""), heading("When it would have gone off" if stage == "trial" else "When it went off")]
        out.append(
            grid(*((clock(t["start"]), f"until {clock(t['end'])}" if t.get("end") else "still going on") for t in times[:10]))
        )
        out += [dim(f"and {len(times) - 10} before that")] if len(times) > 10 else []
    out.append(Text(""))
    return [*out, dim(f"changed {clock(g.get('at'))}" + (f" by {g['by']}" if g.get("by") else ""))]


def _watches(name: Any, role: Any) -> str:
    return " · ".join(x for x in (W.bare(name), W.text(role)) if x)


def _condition(c: Row, a: Row) -> tuple[str, RenderableType]:
    """One condition as Sigint last saw it."""
    joined, met = a["conditions"], c.get("met")
    if met is None:
        says = Text("silent", style=BAD)
    elif c.get("not") and isinstance(joined, dict) and joined.get("all"):
        says = Text("doesn't stop it" if met else "stops it", style=DIM)
    else:
        says = Text("met" if met else "not met", style=WARN if met else GOOD)
    value = c.get("value")
    if value is None:
        now = "nothing read yet"
    elif c.get("holds") and 0.5 in (c.get("low"), c.get("high")):
        now = W.states_of(c.get("role"), c.get("tag"))[0 if value else 1]
    else:
        now = f"{W.num(round(float(value), 2))} {c.get('unit') or ''}".strip()
    at = f", read {clock(c['at'])}" if c.get("at") else ""
    return f"{W.bare(c.get('name') or c.get('entity') or c.get('place'))} · {c.get('role')}", Text.assemble(
        says, f"  {now}", (at, DIM)
    )


def _site(g: Row, v: Row) -> list[RenderableType]:
    rules, known, own = v["rules"], "dispatch" not in v["errors"], g.get("own") or {}
    notes: list[RenderableType] = [Text(str(g["note"]), style=BAD)] if g.get("note") else []
    if g.get("pending"):
        notes.append(dim("The change counts from Sigint's next look."))
    was = ", ".join(x for x in (W.says_site(g, own), f"“{own['summary']}”" if own.get("summary") else "") if x)
    heard = [r for r in rules if W.hears(g, r)]
    return [
        *notes,
        *_facts(
            ("goes off when", W.says_site(g)), ("the original", was if g.get("change") else ""),
            ("off or looser" if g.get("second_person") else "", W.says_tag(g["weakened"], clock) if g.get("weakened") and
             g.get("second_person") else ""),
            ("to turn it off", "two people have to want it" if g.get("second_person") else ""),
            ("waits", f"{g['waiting']['by']} asked for a change: {g['waiting'].get('why') or '-'}. See Approvals"
             if g.get("waiting") else ""),
            ("watches", _watches(g.get("name"), g.get("role"))), ("only in mode", ", ".join(g.get("modes") or [])),
            ("why it matters", g.get("consequence")), ("what to do", g.get("response")),
            ("who hears", "Nobody: it is off" if not g.get("on") else W.says_heard(g, rules) if known else ""),
            ("told through", ", ".join(W.wordy(r["name"]) for r in heard) if g.get("on") else ""),
            ("priority", cell("priority", g.get("priority"))),
            ("comes from", f"{g['from']}'s setup" if g.get("from") else "Sigint's assets file"),
        ),
        *(_steps([r for r in heard if r["kind"] == "trigger" and r.get("on")], g, v) if g.get("on") and known else []),
    ]  # fmt: skip


def _steps(triggers: list[Row], g: Row, v: Row) -> list[RenderableType]:
    """The steps of the case that it opens."""
    names = {W.starts_for(r, g).get("process") for r in triggers}
    out: list[RenderableType] = []
    for p in v.get("processes") or []:
        if p["name"] in names:
            out += [Text(""), heading("Steps when it goes off")]
            out += [dim(p["description"])] if p.get("description") else []
            out += [
                Text.assemble((f"{i} ", DIM), s.get("title") or W.wordy(s["name"])) for i, s in enumerate(p.get("steps") or [], 1)
            ]
    return out


def _rule(r: Row, v: Row) -> list[RenderableType]:
    whens, own = r.get("when") or [], r.get("own") or {}
    match = [" where ".join(x for x in (m, W.says_fields((whens[i] if i < len(whens) else {}) or {})) if x)
             for i, m in enumerate(r["match"])]  # fmt: skip
    was = ", ".join(x for x in (W.says_hearing(r | own), f"“{own['title']}”" if own.get("title") else "") if x)
    heard = [g for g in v.get("site") or [] if r.get("on") and g.get("on") and W.hears(g, r)]
    least = "at least " if r["kind"] == "trigger" else ""
    says = f"{least}{len(heard)} alarm{' tells' if len(heard) == 1 else 's tell'} people through this"
    return [
        *([Text(W.upper(str(r["note"])), style=BAD)] if r.get("note") else []),
        *_facts(
            ("what it does", W.says_hearing(r) if r.get("on") else "Nothing: it is off"), ("when it hears", "\nor ".join(match)),
            ("how it is worked", W.wordy(r["process"]) if r.get("process") else ""),
            ("with their own steps", ", ".join(W.wordy(x) for x in r.get("alarms") or {})),
            ("the page says", W.filled(r.get("title"))), ("under it", W.filled(r.get("message"))),
            ("the original", was if r.get("change") else ""),
            ("off or quiet" if r.get("weakened") else "", W.says_tag(W.rule_tag(r), clock) if r.get("weakened") else ""),
            ("to turn it off", "two people have to want it" if r.get("second_person") else ""),
            ("alarms", W.upper(says) if heard else ""),
            ("comes from", f"{r['site']}'s setup" if r.get("site") else "Dispatch's config file"),
        ),
        *(_steps([r], {}, v) if r["kind"] == "trigger" and r.get("on") else []),
        *([] if r.get("can") else [Text(""), dim("A plug-in decides what this hears, so it can't be changed here.")]),
    ]  # fmt: skip


def _piece(p: Row, v: Row) -> list[RenderableType]:
    if p.get("status") == "up":
        now = "It works"
    elif p.get("status") == "stopped" or p.get("problem"):
        now = f"{W.upper(str(p.get('problem') or 'no answer'))}, since {clock(p.get('since'))}"
    else:
        now = "Not known yet"
    known = "dispatch" not in v["errors"] or p.get("to")
    return [
        *([Text(W.upper(str(p["untold"])), style=BAD)] if p.get("untold") else []),
        *([dim(f"The change counts once {p['site']} has heard of it.")] if p.get("pending") else []),
        *_facts(
            ("now", now), ("goes off when", W.says_piece(p)),
            ("the original", W.says_piece(p, p["own"]) if p.get("change") else ""),
            ("why it matters", W.upper(W.text(p.get("means")))),
            ("who hears", "Nobody: it is off" if not p.get("on") else W.says_piece_heard(p, v["rules"]) if known else ""),
            ("comes from", f"Relay's config file at {p.get('site')}"),
        ),
    ]  # fmt: skip


# -- changing one --
@dataclass(frozen=True)
class Ask:
    """One field of a form: free text, a number, or one of some choices by what each is called."""

    name: str
    label: str
    value: Any
    kind: str = "text"  # text, number or choice
    choices: tuple[tuple[str, Any], ...] = ()
    note: str = ""


def times_with(now: Any, some: tuple[str, ...] = MAKES) -> tuple[tuple[str, Any], ...]:
    """The times to pick from, with the one in use as its owner writes it: 1d takes the place of 1D."""
    out = {W.lasts(t): t for t in some}
    if now:
        out[W.lasts(now)] = now
    return tuple(out.items())


def fields_of(kind: str, of: Row, roles: list[Row]) -> list[Ask]:
    """What a person can change of it, as it is now."""
    if kind == PIECE:
        now = of["after_s"]
        return [Ask("after_s", "once it has been so for", now, "choice", tuple((W.waits(s), s) for s in sorted({*WAITS, now})))]
    if kind == RULE:
        can, out = of.get("can") or [], []
        if "to" in can:
            held = {r["role"]: f"{r['role']}, " + (f"now {', '.join(r['people'])}" if r.get("people") else "nobody at this hour")
                    for r in roles}  # fmt: skip
            if of.get("to"):
                held.setdefault(of["to"], of["to"])
            first = () if of.get("to") else (("whoever has the case", ""),)
            out.append(
                Ask("to", "who hears", of.get("to") or "", "choice", (*first, *((says, role) for role, says in held.items())))
            )
        if "quiet" in can:
            out.append(Ask("quiet", "how", bool(of.get("quiet")), "choice", (("with a sound", False), ("without a sound", True))))
        if "title" in can:
            out.append(Ask("title", "what the page says", W.text(of.get("title"))))
        if "message" in can:
            out.append(Ask("message", "under it", W.text(of.get("message")), note="What is in { } is filled in from the event."))
        return out
    s, unit, out = of["settings"], f" ({of['unit']})" if of.get("unit") else "", []
    for k, word in (("low", "below"), ("high", "above")):
        if k in s and not (of.get("holds") and s[k] == 0.5):  # a door or a switch is open or not: there is no number to set
            out.append(Ask(k, f"goes off {word}{unit}", s[k], "number"))
    numbers = bool(out)
    if str(of.get("monitor")).startswith(("limits:", "forecast:")):
        now = s.get("on_delay") or "0min"
        out.append(Ask("on_delay", "once it has been so for", now, "choice", times_with(now)))
    for k, label in (("silent_after", "no reading for"), ("horizon", "looks ahead")):
        if k in s:
            out.append(Ask(k, label, s[k], "choice", times_with(s[k], MAKES[1:])))
    note = "If it names a limit that you change, change it here too." if numbers else ""
    return [*out, Ask("summary", "what the page says", W.text(s.get("summary")), note=note)]


def change_of(of: Row, now: Row) -> Row:
    """What to send: what was changed before and is in use, with what is changed now. What no
    longer fits isn't in use, and the form doesn't show it, so it goes. The owner leaves out what is as the site has it."""
    used = of.get("settings") or of
    kept = {k: x for k, x in (of.get("change") or {}).items() if x is not None and k != "on" and used.get(k) == x}
    return kept | now


def second_asks(of: Row, what: str, me: str) -> list[tuple[str, str, bool]]:
    """What else to ask about an alarm that takes two people: its owner needs why it is weakened, and why somebody
    else's change is taken back. A rule of Dispatch's is the same."""
    if not of.get("second_person") or what not in ("change", "off", "on", "restore", "remove"):
        return []
    if what in ("on", "restore"):
        if _anothers(of, me):
            return [("why", "why you turn it on for them", True)]
        return [("why", "needed if the original misses more, or tells others", False)] if what == "restore" else []
    if what == "remove":  # for good, so there is no end to it
        return [("why", "why it can go", True)]
    off = what == "off"
    return [("why", "why it can be off" if off else "needed to make it looser", off),
            ("for", f"such as 4h; empty is {W.lasts(of.get('longest'))}, the longest", False)]  # fmt: skip


def _anothers(of: Row, me: str) -> bool:
    by = (of.get("weakened") or {}).get("by")
    return bool(by) and str(by).strip().casefold() != me.strip().casefold()


def second_said(of: Row, what: str, me: str, got: Mapping[str, str]) -> Row:
    """That, as Sigint takes it. ``Refused`` when nobody can tell for how long."""
    out: Row = {"why": why} if (why := str(got.get("why") or "").strip()) else {}
    if what in ("on", "restore"):
        return out | ({"override": True} if of.get("second_person") and _anothers(of, me) else {})
    if what == "change" and _anothers(of, me):  # a stricter one takes theirs back
        out["override"] = True
    if took := str(got.get("for") or "").strip():
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(min|h|d)\w*", took, re.IGNORECASE)
        if not m:
            raise Refused(f"for how long: {took!r} isn't a time such as 4h or 2d")
        hours = float(m[1]) * {"min": 1 / 60, "h": 1, "d": 24}[m[2].lower()]
        out["until"] = (datetime.now(UTC) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return out


KEYS = {  # what a key does to the highlighted alarm: its key, its word in the footer, and the action its owner has for it
    "change": ("e", "change"), "off": ("o", "turn off"), "on": ("o", "turn on"), "restore": ("u", "undo the change"),
    "longer": ("l", "another week"), "remove": ("x", "remove"),
}  # fmt: skip


def takes(row: Row, v: Row, allowed: set[str]) -> dict[str, str]:
    """What can be done with this one here: each by its name in ``KEYS``, with the action it sends."""
    of, kind = row["of"], row["kind"]
    if kind == MADE:
        if not v["told"]:  # who hears can't be looked after, so nothing is changed
            return {}
        trial = of.get("stage") == "trial"
        found = {"change": "save_alarm", "remove": "remove_alarm"}
        found |= {"on": "save_alarm", "longer": "save_alarm"} if trial else {}
    else:
        change, restore = f"change_{CHANGES[kind]}", f"restore_{CHANGES[kind]}"
        can = kind != RULE or bool(of.get("can"))
        found = {("off" if of.get("on") else "on"): change} if can else {}
        if can and (kind != RULE or set(of["can"]) - {"on"}):
            found["change"] = change
        if of.get("change") or of.get("unread"):
            found["restore"] = restore
    return {k: a for k, a in found.items() if a in allowed}


REMOVED = "Its alarm was removed"  # for who hears about it, which may be on Dispatch's list alone


async def take_away(server: Server, of: Row, why: Row | None = None) -> str:
    """Dispatch is asked whether this person may, while nothing has changed. Then the alarm goes before who hears about it, so it
    is never on without them. Gives what became of it."""
    rule = of.get("rule")
    if rule:
        try:
            await server.act("save_recipient", of["id"], {"rule": rule["rule"], "version": rule["version"], "dry_run": True})
        except Unreachable as e:
            if e.status != 422:  # a rule that reaches nobody any more can still go
                raise
    got = await server.act("remove_alarm", of["id"], {"version": of["version"]} | (why or {}))
    if (got or {}).get("asked"):  # it is still on, so who hears stays too
        return "it waits: somebody else has to agree"
    if rule:
        try:
            said = (why or {}).get("why") or REMOVED
            gone = await server.act("remove_recipient", of["id"], {"version": rule["version"], "why": said})
            if (gone or {}).get("asked"):
                return "the alarm is removed. Who heard about it stays until somebody else agrees"
        except Unreachable as e:
            return f"the alarm is removed, but who hears about it is still kept in Dispatch: {e}"
    return "removed"


async def decide(server: Server, of: Row, on: bool) -> str:
    """End a trial by turning it on, or run it another week. Gives what became of it."""
    alarm: Row = {k: x for k, x in of["alarm"].items() if k not in ("stage", "trial_until")}
    if on:
        if rule := of.get("rule"):  # it still reaches someone
            await server.act("save_recipient", of["id"], {"rule": rule["rule"], "version": rule["version"], "dry_run": True})
    else:
        now = datetime.now(UTC)
        try:
            until = datetime.fromisoformat(str(of["alarm"].get("trial_until")))
        except ValueError:
            until = now
        until = until if until.tzinfo else until.replace(tzinfo=UTC)
        alarm |= {"stage": "trial", "trial_until": min(max(now, until) + TRIAL, now + LONGEST - timedelta(minutes=1)).isoformat()}
    got = await server.act("save_alarm", of["id"], {"alarm": alarm, "version": of["version"]}) or {}
    if got.get("status") not in (None, "active"):
        return "saved, but it isn't watching yet"
    return "it's on" if on else "the trial goes on"


class Form(ModalScreen[bool]):
    """A form over the screen. ``send`` gets what was changed and gives why not, if the owner says no: then the form stays,
    with everything in it."""

    DEFAULT_CSS = f"""
    Form {{ align: center middle; background: {CANVAS} 60%; }}
    Form > VerticalScroll {{ width: 72; max-width: 96%; height: auto; max-height: 96%; padding: 1 2; background: {PANEL};
                             border: round {ACCENT}; }}
    Form Input {{ border: round {LINE}; background: {CANVAS}; }}
    Form Input:focus {{ border: round {ACCENT}; }}
    Form SelectCurrent {{ border: round {LINE}; background: {CANVAS}; }}
    Form Select:focus > SelectCurrent {{ border: round {ACCENT}; background: {CANVAS}; }}
    Form Label {{ color: {DIM}; margin-top: 1; }}
    Form .note {{ color: {DIM}; }}
    Form #why {{ color: {BAD}; height: auto; }}
    Form Horizontal {{ height: auto; margin-top: 1; }}
    Form Button {{ margin-right: 2; min-width: 12; }}
    """
    BINDINGS = [Binding("escape", "cancel", "cancel")]

    def __init__(self, title: str, fields: list[Ask], send: Callable[[Row], Awaitable[str | None]], word: str = "Save") -> None:
        super().__init__()
        self.says, self.fields, self.send, self.word = title, fields, send, word
        self.sending, self.before = False, Row()

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(Text(self.says, style=f"bold {INK}"))
            for i, f in enumerate(self.fields):
                yield Label(Text(f.label))
                if f.kind == "choice":
                    yield Select([(Text(says), x) for says, x in f.choices], value=f.value, allow_blank=False, id=f"ask-{i}")
                else:
                    yield Input(W.num(f.value) if f.kind == "number" else str(f.value), id=f"ask-{i}")
                if f.note:
                    yield Static(Text(f.note), classes="note")
            yield Static(id="why")
            with Horizontal():
                yield Button(self.word, variant="primary", id="send")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        with contextlib.suppress(ValueError):  # as the form has it: a field may hold a text a little differently
            self.before = dict(self.filled())
        self.query("Input, Select").first().focus()

    def filled(self) -> Mapping[str, Any]:
        """What is in it. ``ValueError`` says which field isn't right."""
        out: Row = {}
        for i, f in enumerate(self.fields):
            w = self.query_one(f"#ask-{i}")
            if isinstance(w, Select):
                out[f.name] = w.value
                continue
            assert isinstance(w, Input)
            typed = w.value.strip()
            if f.kind == "number":
                try:  # 1,500 is a number, and 1,5 could be one and a half
                    x = float(typed.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d*)?", typed) else typed)
                except ValueError:
                    x = float("nan")
                if x != x or abs(x) == float("inf"):
                    raise ValueError(f"{f.label}: give a number")
                out[f.name] = int(x) if x.is_integer() else x
            else:
                out[f.name] = typed
        return out

    def why(self, text: str) -> None:
        self.query_one("#why", Static).update(Text(text))

    @on(Input.Submitted)
    @on(Button.Pressed, "#send")
    def _press(self) -> None:
        if self.is_current and not self.sending:
            self._send()

    @work
    async def _send(self) -> None:
        try:
            got = {k: x for k, x in self.filled().items() if x != self.before.get(k)}
        except ValueError as e:
            return self.why(str(e))
        self.sending = True
        self.why("sending")
        try:
            no = await self.send(got)
        finally:
            self.sending = False
        if no is None:
            self.dismiss(True)
        else:
            self.why(no)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if self.is_current and not self.sending:
            self.dismiss(False)
