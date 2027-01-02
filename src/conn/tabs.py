"""The terminal console's tabs: which panels each one joins, and what its rows say.

A panel is one owner's list. A person asks fewer questions than there are lists: what is there to do, what is wrong, where
is it, what waits for a yes, and is everything working. Each tab here answers one of them from the panels this Conn is
configured with, and leaves the panels themselves as they are. A panel that no tab joins, such as another package's, has a tab
of its own.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from typing import Any

from rich.text import Text

from . import console as C
from .console import ACCENT, BAD, DIM, GOOD, WARN, Row, on_hold

# What identifies a row that has no id of its own.
PARTS = ("piece", "site", "entity", "component", "source", "role", "person")
TRENDS = "trends"  # a tab of its own kind (conn.trends): it is drawn from no panel
ALARMS = "+alarms"  # the panel under Alarms: the console makes it from what the owners list (conn.alarms_tab)
VALUES = "+values"  # the key of the row in Places that every last value is under


def key_of(row: Row) -> str:
    if row.get("place"):  # a thing with two parents is in the hierarchy twice, with one id
        return str(row["place"])
    return str(row["id"]) if row.get("id") else "/".join(str(row[k]) for k in PARTS if row.get(k)) or C.compact(row)


def title_of(row: Row) -> str:
    """What to call a row in a question about it."""
    if row.get("case_id") and row.get("case"):  # a step's own title reads the same for every case
        return f"{row['case']}: {row.get('title')}"
    if row.get("action"):
        found = f" ({row['acts_on']})" if row.get("acts_on") else ""
        given = f" ({row['with']})" if row.get("with") else ""
        return f"{row.get('name') or row.get('target')}{found}: {row['action']}{given}"
    if row.get("what") and row.get("by"):
        return f"{row['what']}, {on_hold(row)}"
    return str(row.get("title") or row.get("question") or row.get("offered") or key_of(row))


@dataclass(frozen=True)
class Line:
    """One row of a tab: the panel it is from, the owner's row, what its columns say, and the rows a key can act on, each
    with the panel whose actions it takes."""

    panel: str
    row: Row
    cells: Mapping[str, Any]
    acts: tuple[tuple[str, Row], ...] = ()

    @property
    def key(self) -> str:
        return key_of(self.row)

    @property
    def about(self) -> str:
        """What the row is about, which stays when its key doesn't: a case that becomes someone's step, a piece that goes down."""
        r = self.row
        if self.panel in ("work", "cases", "undecided", "retrospectives"):
            return f"case/{r.get('case_id') or r.get('id')}"
        return f"piece/{r['piece']}" if self.panel == "health" else f"{self.panel}/{self.key}"

    @property
    def text(self) -> str:
        """What a filter looks in."""
        return " ".join([C.compact(self.row), *(str(v) for v in self.cells.values() if v)]).lower()


def drawn(column: str, line: Line) -> Text:
    v = line.cells.get(column)
    if isinstance(v, Text):
        return v
    return C.place_cell(column, line.row) if "place" in line.row else C.cell(column, v)


Rows = Mapping[str, list[Row]]  # by panel


def cases(got: Rows, _: bool) -> list[Line]:
    """Every open case: the viewer's own steps first, a row each, then what is handed over, what closed before they said what
    they decided, the big ones they haven't looked back on, what nobody accepted yet, and the rest. Last is who is on call.
    Dispatch's list of cases doesn't say who has their steps; a case in full does."""
    known = {c["id"]: c for panel in ("cases", "triage") for c in got.get(panel, []) if c.get("id")}
    sites = len({c["site"] for c in known.values() if c.get("site")}) > 1
    out, mine = [], set()
    for t in got.get("work", []):
        case_id = t.get("case_id")
        case: Row = known.get(case_id) or (
            {"id": case_id, "title": t.get("case") or t.get("title"), "copied": t.get("copied")} if case_id else {}
        )
        mine.add(case_id)
        word = "yours" if t.get("assignee") else "to claim"  # one that waits in a queue is anyone's there
        offer = f"  offered {t['offered']}" if t.get("offered") else ""
        says = Text.assemble((f"{word}: ", ACCENT), str(t.get("title")), (offer, WARN))
        cells = {
            "title": t.get("case") or case.get("title") or t.get("title"), "next": says, "state": Text(word, style=ACCENT),
            "priority": t.get("priority"), "loss": t.get("loss"), "due": t.get("due"), "mark": t.get("mark"),
            "site": case.get("site") if sites else None, "no_news_since": case.get("no_news_since") or t.get("no_news_since"),
        }  # fmt: skip
        out.append(Line("work", t, cells, (("work", t), *(_case_acts(case) if case else ()))))
    for h in got.get("handovers", []):
        cells = {
            "title": h.get("summary") or "Handover", "next": Text(f"handover {h.get('offered')}", style=WARN),
            "state": Text("handover", style=WARN), "due": h.get("due"), "mark": "escalated" if h.get("escalated") else None,
        }  # fmt: skip
        out.append(Line("handovers", h, cells, (("handovers", h),)))
    for note in got.get("notes", []):
        about = f"  on {note['about']}" if note.get("about") else ""
        cells = {
            "title": note.get("text"), "next": Text(f"a note of yours{about}", style=DIM), "state": Text("note", style=DIM),
            "due": note.get("remind") if not note.get("reminded") else None,
        }  # fmt: skip
        out.append(Line("notes", note, cells, (("notes", note),)))
    big = {c["id"]: c for c in got.get("retrospectives", [])}
    for c in got.get("undecided", []):
        says = Text.assemble(("say what you decided", WARN), (f"  closed {at}" if (at := C.clock(c.get("closed"))) else "", DIM))
        cells = c | {"next": says, "state": Text("undecided", style=WARN), "due": None, "site": c.get("site") if sites else None}
        back = big.pop(c["id"], None)  # it can wait for both, and is one row all the same
        out.append(Line("undecided", c, cells, (("undecided", c), *([("retrospectives", back)] if back else []))))
    for c in big.values():
        says = Text.assemble(("look back on it", WARN), (f"  over {at}" if (at := C.clock(c.get("closed"))) else "", DIM))
        cells = c | {"next": says, "state": Text("look back", style=WARN), "due": None, "site": c.get("site") if sites else None}
        out.append(Line("retrospectives", c, cells, (("retrospectives", c),)))
    waiting = {c.get("id") for c in got.get("triage", [])}
    rest = [(c, c["id"] in waiting or c.get("triage") == "pending") for c in known.values() if c["id"] not in mine]
    for c, pending in sorted(rest, key=lambda x: not x[1]):  # known has each panel's own order
        often = f", {n} times" if (n := c.get("occurrences") or 1) > 1 else ""
        since = f" since {at}" if (at := C.clock(c.get("opened"))) else ""
        word = "to triage" if pending else "open"
        style = WARN if pending else ""
        cells = c | {"next": Text.assemble((word, style), (since + often, DIM)), "state": Text(word, style=style),
                     "site": c.get("site") if sites else None}  # fmt: skip
        out.append(Line("cases", c, cells, _case_acts(c, pending)))
    out.sort(key=lambda x: x.row.get("exercise") is True)  # what isn't real is after everything that is
    for r in got.get("on_call", []):
        who = ", ".join(map(str, r.get("people") or [])) or "nobody"
        until = f" until {at}" if (at := C.clock(r.get("until"))) else ""
        says = Text.assemble((who, "" if r.get("people") else BAD), (until, DIM))
        title = Text.assemble((f"On call: {r.get('role')}", DIM))
        out.append(Line("on_call", r, {"title": title, "next": says, "state": Text(who, style="" if r.get("people") else BAD)}))
    return out


def _case_acts(case: Row, waiting: bool = False) -> tuple[tuple[str, Row], ...]:
    """What a case takes. Whether it is a real problem comes before what to do about it."""
    return (("triage" if waiting or case.get("triage") == "pending" else "undecided", case), ("cases", case))


def alarms(got: Rows, _: bool) -> list[Line]:
    """Everything that can page a person or open a case, by name. A long text is cut, so who hears stays on the screen: the
    highlighted one is in full below."""
    from .alarms_tab import state_cell

    def cut(says: str, most: int) -> str:
        return says if len(says) <= most else says[: most - 1].rstrip(" ,:;") + "…"

    return [
        Line(ALARMS, r, r | {"title": cut(r["title"], 44), "goes_off": cut(r["goes_off"], 32), "state": state_cell(r["state"])},
             ((ALARMS, r),))
        for r in got.get(ALARMS, [])
    ]  # fmt: skip


def alerts(got: Rows, _: bool) -> list[Line]:
    """Each alert, then those it set off, which are ``under`` it and fold away. Another package's rows are as it has them."""
    out = []
    for r in got.get("alerts", []):
        out.append(Line("alerts", r, r))
        for x in r.get("knock_ons") or []:
            out.append(Line("alerts", x | {"under": r["id"]}, x | {"summary": Text(f"    {x.get('summary')}")}))
    return out


def places(got: Rows, every: bool) -> list[Line]:
    """Where things are. Every last value is under one row at the end, because the hierarchy only has what Lattice knows."""
    out = [Line("hierarchy", r, r) for r in got.get("hierarchy", [])]
    values = got.get("state", [])
    if not values:
        return out
    under = bool(out)
    if under:
        head = {"place": VALUES, "name": "Every last value", "open": every, "value": f"{len(values)} values"}
        out.append(Line("state", head, head))
    if every or not under:
        many = len({v.get("site") for v in values}) > 1
        for v in values:
            name = f"{v['site']}: {v.get('name')}" if many else str(v.get("name"))
            says = v.get("component") if v.get("component") not in ("state", None) else ""
            out.append(Line("state", v, v | {"name": Text.assemble("    " if under else "", name, (f"  {says}", DIM))}))
    return out


def approvals(got: Rows, _: bool) -> list[Line]:
    """What waits for a yes, then what people have stopped."""
    out = []
    for c in got.get("commands", []):
        held, more = c.get("on_hold"), c.get("approvals_needed")
        says = (
            Text(f"on hold {held}", style=BAD)
            if held
            else Text(f"needs {more} approvals" if (more or 1) > 1 else "needs approval", style=WARN)
        )
        out.append(Line("commands", c, {"what": title_of(c), "state": says, "by": c.get("requested_by"),
                                        "reason": c.get("reason")}, (("commands", c),)))  # fmt: skip
    for w in got.get("changes", []):
        needs = Text("needs one more person" if w.get("needs") == 1 else f"needs {w.get('needs')} people", style=WARN)
        out.append(Line("changes", w, w | {"what": w.get("title"), "state": needs, "by": w.get("by"),
                                           "reason": w.get("why"), "since": w.get("at")}, (("changes", w),)))  # fmt: skip
    for h in got.get("holds", []):
        out.append(Line("holds", h, h | {"what": h.get("what"), "state": Text("on hold", style=BAD), "since": h.get("at")},
                        (("holds", h),)))  # fmt: skip
    return out


def system(got: Rows, _: bool) -> list[Line]:
    """Whether everything works, what doesn't first: pages, sites, pieces and sources."""
    on_call = got.get("on_call", [])
    found: list[tuple[int, Line]] = []
    for p, why in {p: why for r in on_call for p, why in (r.get("doubts") or r.get("unreached") or {}).items()}.items():
        roles = ", ".join(str(r.get("role")) for r in on_call if p in (r.get("people") or []))
        lost = any(p in (r.get("unreached") or {}) for r in on_call)
        state = Text("don't arrive", style=BAD) if lost else Text("might not arrive", style=WARN)
        found.append((0 if lost else 1, Line("on_call", {"person": p, "on_call_as": roles, "why": why},
                                             {"kind": "pages", "name": p, "state": state, "why": why})))  # fmt: skip
    for s in got.get("sites", []):
        wrong = s.get("status") == "quiet"
        why = s.get("reason") or (f"last heard {C.clock(s.get('last_seen'))}" if wrong else "")
        found.append((0 if wrong else 2, Line("sites", s, {
            "kind": "site", "name": s.get("site"), "state": _state(s.get("status")), "since": s.get("since"),
            "why": why})))  # fmt: skip
    for h in got.get("health", []):
        ok = h.get("ok")
        state = Text("not read", style=DIM) if ok is None else Text("up", style=GOOD) if ok else Text("down", style=BAD)
        found.append((1 if ok is None else 2 if ok else 0, Line("health", h, {
            "kind": "piece", "name": h.get("piece"), "state": state, "why": h.get("detail"), "site": h.get("site"),
        }, (("health", h),))))  # fmt: skip
    for s in got.get("sources", []):
        found.append((0 if s.get("status") == "offline" else 2, Line("sources", s, {
            "kind": "source", "name": s.get("source"), "state": _state(s.get("status")), "since": s.get("since"),
            "why": s.get("reason"), "site": s.get("site")})))  # fmt: skip
    return [line for _, line in sorted(found, key=lambda x: x[0])]


def _state(status: Any) -> Text:
    return C.cell("status", status)


@dataclass(frozen=True)
class Tab:
    """``few`` are the columns a narrow screen shows, in order. ``lines`` makes the rows; without it they are the one panel's
    own, under its own columns."""

    title: str
    panels: tuple[str, ...]
    columns: tuple[str, ...] = ()
    few: tuple[str, ...] = ()
    lines: Callable[[Rows, bool], list[Line]] | None = field(default=None, compare=False)


JOINED: dict[str, Tab] = {
    "cases": Tab("Cases", ("work", "handovers", "notes", "undecided", "retrospectives", "triage", "cases", "on_call"),
                 ("title", "next", "priority", "loss", "due", "site", "mark", "no_news_since"), ("due", "state", "title"), cases),
    "alerts": Tab("Alerts", ("alerts",), few=("summary", "set_off", "state", "time"), lines=alerts),
    "alarms": Tab("Alarms", (ALARMS,), ("title", "goes_off", "who_hears", "state"), ("state", "title"), alarms),
    "places": Tab("Places", ("hierarchy", "state"), ("name", "value", "quality", "age_s"), ("name", "value"), places),
    "approvals": Tab("Approvals", ("commands", "changes", "holds"), ("what", "state", "by", "reason", "since"),
                     ("what", "state"), approvals),
    "system": Tab("System", ("health", "sites", "sources"), ("kind", "name", "state", "since", "why", "site"),
                  ("name", "state", "why"), system),
    "answers": Tab("Seer's answers", ("answers",), few=("question", "at")),
}  # fmt: skip
MOVED = {panel: name for name, t in JOINED.items() for panel in t.panels}  # a panel's name also opens the tab that has it


def tabs_for(panels: Mapping[str, Row]) -> dict[str, Tab]:
    """The tabs a Conn with these panels has, by name."""
    out = {}
    for name, t in JOINED.items():
        if here := tuple(p for p in t.panels if p in panels):
            out[name] = Tab(t.title, here, t.columns or tuple(panels[here[0]]["columns"]), t.few, t.lines)
    for name, p in panels.items():
        if name not in MOVED:
            key = f"{name}-panel" if name in out or name == TRENDS else name
            out[key] = Tab(p["title"], (name,), tuple(p["columns"]), tuple(p["columns"][:3]))
    return out


def lines_of(tab: Tab, panels: Mapping[str, Row], on_call: Sequence[Row] = (), every: bool = False,
             unfolded: Set[str] = frozenset()) -> list[Line]:  # fmt: skip
    """A tab's rows. ``on_call`` is who holds each role, for System; ``every`` opens the last values in Places, and ``unfolded``
    are the alerts under which those they set off show."""
    got = {p: list(panels[p]["rows"]) for p in tab.panels}
    if tab.lines is None:
        return [Line(p, r, r, ((p, r),)) for p, rows in got.items() for r in rows]
    if tab.lines is system:
        got["on_call"] = list(on_call)
    return [x for x in tab.lines(got, every) if not x.row.get("under") or x.row["under"] in unfolded]


def errors_of(tab: Tab, panels: Mapping[str, Row]) -> str:
    """Why part of a tab, or all of it, isn't there."""
    return "; ".join(dict.fromkeys(str(panels[p]["error"]) for p in tab.panels if panels[p]["error"]))


def columns_for(tab: Tab, lines: Sequence[Line], narrow: bool) -> tuple[str, ...]:
    """The columns to show: not one that says nothing in any row."""
    columns = tab.few if narrow else tab.columns
    if not lines:
        return columns
    return tuple(c for c in columns if any(drawn(c, x).plain.strip() for x in lines)) or columns[:1]
