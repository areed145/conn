"""What the terminal console draws and where it reads from: the banner, the shared colors, a view of each row, case and
command, and the client for a running Conn's HTTP API.

The console keeps nothing and works nothing out: every view takes the API's JSON as it comes back, and every action goes
to ``/api/act``. Brand colors appear only in the banner; everything else uses the shared areed145 dark tokens (Relay's
``docs/conventions.md``), where color means state.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
from rich import box
from rich.console import Group, RenderableType
from rich.style import Style
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from . import __version__
from .errors import Refused as Refused
from .errors import Row as Row
from .errors import Unreachable as Unreachable
from .links import SAYS

CANVAS, PANEL, LINE = "#111217", "#181b1f", "#2c2f35"
INK, DIM = "#f3f1ee", "#9fa1ab"
ACCENT, ACCENT_SOFT = "#36e8ff", "#163237"
GOOD, WARN, BAD = "#4ade80", "#fbbf24", "#f87171"
STATE = {
    "online": GOOD, "good": GOOD, "yes": GOOD, "accepted": GOOD, "done": GOOD, "succeeded": GOOD,
    "quiet": BAD, "offline": BAD, "bad": BAD, "stale": BAD, "no": BAD, "urgent": BAD, "failed": BAD, "blocked": BAD,
    "high": WARN, "uncertain": WARN, "unknown": WARN, "pending": WARN, "open": WARN,
}  # fmt: skip
NARROW = 70  # columns: below this the tables drop what the detail below them repeats

# -- the banner: a riveted console of four small screens --
TITLE_RAMP = ["#9a9ca3", "#a69879", "#b2934f", "#9c9261", "#6594b0", "#2e96ff"]
MARK_COLORS = {
    "a": "#8c8f96",
    "r": "#b8913a",
    "s": "#3d4048",
    "L": "bold #2e96ff",
    "1": "#2e96ff",
    "2": "#e0b860",
    "3": "#c9c2a8",
    "4": "#2e96ff",
}
MARK = [
    ("◘═════════════════◘", "raaaaaaaaaaaaaaaaar"),
    ("║ ┌──────┬──────┐ ║", "a sssssssssssssss a"),
    ("║ │▁▃▅▃▂▅│ ▮▮▯▮ │ ║", "a s111111s 2222 s a"),
    ("║ ├──────┼──────┤ ║", "a sssssssssssssss a"),
    ("║ │ ≡≡≡≡ │ ◆──○ │ ║", "a s 3333 s 4444 s a"),
    ("║ └──────┴──────┘●║", "a sssssssssssssssLa"),
    ("◘═════════════════◘", "raaaaaaaaaaaaaaaaar"),
]


def banner(width: int = 100) -> Group:
    """The mark beside the name, or above it where both don't fit."""
    import pyfiglet

    mark = Text("\n").join(
        Text.assemble(*((ch, MARK_COLORS.get(p, "")) for ch, p in zip(line, paint, strict=True))) for line, paint in MARK
    )
    art = [ln.rstrip() for ln in pyfiglet.figlet_format("CONN", font="ansi_shadow", width=200).splitlines() if ln.strip()]
    title = Text("\n").join(Text(ln, style=f"bold {c}") for ln, c in zip(art, TITLE_RAMP, strict=False))
    says = Text.assemble(("One screen over all of it", f"bold {INK}"), (f"  ·  v{__version__}", DIM))
    words = Text("alerts · work · commands · answers", style=DIM)
    if width < NARROW:
        return Group(mark, Text(""), title, Text(""), says, words)
    head = Table.grid(padding=(0, 3))
    head.add_column(vertical="middle")
    head.add_column(vertical="middle")
    head.add_row(mark, title)
    return Group(head, Text(""), says, words)


# Control characters, apart from tab and newline: in a terminal they are commands, and other people's text has none to give.
CONTROL = dict.fromkeys([*range(9), 11, 12, *range(13, 32), *range(127, 160)])


def clean(v: Any) -> Any:
    """What an API answered, with the control characters taken out of its text."""
    if isinstance(v, str):
        return v.translate(CONTROL)
    if isinstance(v, list):
        return [clean(x) for x in v]
    return {clean(k): clean(x) for k, x in v.items()} if isinstance(v, dict) else v


# -- reading a Conn --
class Server:
    """A running ``conn serve``, over its HTTP API. ``viewer`` is who is looking, when it isn't that Conn's own viewer."""

    def __init__(
        self, url: str, token: str | None = None, viewer: str | None = None, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.url, self.viewer = url.rstrip("/"), viewer
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.http = httpx.AsyncClient(base_url=self.url, headers=headers, timeout=20, transport=transport)

    async def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = await self.http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise Unreachable(f"no answer from {self.url}: {type(e).__name__}") from e
        self._check(r, r.text)
        try:
            return clean(r.json())
        except ValueError as e:
            raise Unreachable(f"{self.url} answered with something that isn't Conn's") from e

    async def get(self, path: str, **params: Any) -> Any:
        return await self._call("GET", path, params=({"viewer": self.viewer} if self.viewer else {}) | params)

    async def act(self, action: str, target: str | None, fields: Row) -> Any:
        # Sigint can take a minute over an alarm: it waits for a run that is going on
        # and Seer asks its model twice for a draft, which Conn waits 150 s for
        patience = 160 if action.startswith("draft_") else 120 if action == "ask" else 75 if "alarm" in action else 20
        body = {"action": action, "target": target, "fields": fields, "viewer": self.viewer}
        return await self._call("POST", "/api/act", json=body, timeout=patience)

    async def preview(self, target: str, action: str, params: Row) -> Any:
        """What Helm would do with a command. Nothing is asked for."""
        return await self._call("POST", "/api/preview", json={"target": target, "action": action, "params": params})

    async def attempt(self, alarm: Row, since: str = "7D") -> Any:
        """When an alarm that isn't saved would have gone off. Nothing is saved or sent."""
        return await self._call("POST", "/api/alarms/try", json={"alarm": alarm, "since": since}, timeout=75)

    async def live(self) -> AsyncIterator[Row]:
        """What Conn says to read again, until the connection ends."""
        try:
            async with self.http.stream("GET", "/api/live", timeout=httpx.Timeout(20, read=60)) as r:
                self._check(r, "")
                async for line in r.aiter_lines():
                    if line.startswith("data: "):
                        yield json.loads(line[6:])
        except httpx.HTTPError as e:
            raise Unreachable(f"no answer from {self.url}: {type(e).__name__}") from e

    def _check(self, r: httpx.Response, body: str) -> None:
        if r.status_code == 401:
            locked = Unreachable("this Conn needs its token: set CONN_TOKEN")
            locked.status = 401
            raise locked
        if r.is_redirect:
            raise Unreachable(f"{self.url} sends us on to {r.headers.get('location')}: open that instead")
        if r.is_error:
            kind = Refused if r.status_code in (400, 403, 404, 409, 422) else Unreachable
            try:
                detail = clean(json.loads(body)["detail"])
                if r.status_code == 503 and isinstance(detail, str):  # it says why nothing was done: a proxy's 503 doesn't
                    kind = Refused
                if isinstance(detail, list):  # what a request got wrong, a line each
                    detail = "; ".join(f"{e['loc'][-1]}: {e['msg']}" for e in detail)
            except (ValueError, LookupError, TypeError):
                detail = clean(body[:200])
            no = kind(detail if isinstance(detail, str) and detail else f"{r.status_code}: {detail or r.reason_phrase}")
            no.status = r.status_code
            raise no

    async def close(self) -> None:
        await self.http.aclose()


# -- small parts --
def on_hold(h: Row, what: str = "") -> str:
    """Who has something on hold, and why."""
    works = ", who is working on it" if h.get("for_work") else ""
    return f"on hold{what} by {h.get('by')}{works}" + (f": {h['reason']}" if h.get("reason") else "")


def asked_to_lift(h: Row) -> str:
    """Who wants to lift somebody else's hold for work, where that takes two people. Empty when nobody does."""
    first = h.get("override_asked") or {}
    return f"{first.get('by')} says nobody is there ({first.get('reason')}), and wants it lifted" if first else ""


def starts_again(restart: Row) -> str:
    """What it takes to start equipment again, as Helm says."""
    n = restart.get("people")
    who = "somebody else who may" if n == 1 else f"{'two' if n == 2 else n} people who may"
    return f"This starts it again: {restart.get('because')}. It takes a yes from {who}, and nobody may be working on it."


def holder(step: Row) -> str:
    """Who has a step, or whose queue it waits in."""
    return str(step.get("assignee") or (f"queue {step['queue']}" if step.get("queue") else "nobody"))


def dim(s: object) -> Text:
    return Text(str(s), style=DIM)


def heading(s: str) -> Text:
    return Text(s, style=f"bold {ACCENT}")


def moment(iso: Any) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(iso))
    except ValueError:
        return None
    return t.astimezone() if t.tzinfo else t.replace(tzinfo=UTC).astimezone()


def clock(iso: Any) -> str:
    """The time, with the day when it isn't today."""
    t = moment(iso)
    if t is None:
        return ""
    return t.strftime("%H:%M" if t.date() == datetime.now().astimezone().date() else "%b %d %H:%M")


def span(seconds: float) -> str:
    s = max(0, int(seconds))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if s >= size * (2 if unit == "d" else 1):
            return f"{s // size} {unit}"
    return f"{s} s"


def due(iso: Any) -> Text:
    """How long is left, or how late it is."""
    t = moment(iso)
    if t is None:
        return Text("")
    left = (t - datetime.now(UTC)).total_seconds()
    return Text(f"in {span(left)}", style=WARN if left < 900 else "") if left > 0 else Text(f"{span(-left)} late", style=BAD)


def compact(data: Any) -> str:
    return json.dumps(data, default=str, ensure_ascii=False, separators=(", ", ": "))


TIMES = {"time", "at", "opened", "closed", "ended", "since", "last_seen", "until", "created", "updated", "accepted"}


def says_loss(loss: Any) -> str:
    """What a case is losing now, such as 1,230 bbl/d."""
    return f"{loss['value']:,.10g} {loss['unit']}"


def cell(column: str, v: Any) -> Text:
    """One value of a row, by its column's name: a person's words stay plain text, never Rich markup."""
    if v is None or v == "" or v == []:
        return Text("")
    if column == "due":
        return due(v)
    if column == "no_news_since":
        return Text(clock(v) or str(v), style=BAD)
    if column in TIMES:
        return dim(clock(v) or v)
    if column == "loss":
        return Text(says_loss(v))
    if isinstance(v, bool):
        word = "yes" if v else "no"
        return Text(word, style=STATE[word] if column == "ok" else "")
    if column == "age_s" and isinstance(v, (int, float)):
        return Text(span(v))
    if column == "mark":
        return Text(str(v), style=WARN)
    if column in ("state", "status", "quality", "priority", "triage"):
        return Text(str(v), style=STATE.get(str(v), DIM))
    if isinstance(v, list) and all(isinstance(x, (str, int)) for x in v):
        return Text(", ".join(map(str, v)))
    return Text(" ".join(v.split()) if isinstance(v, str) else compact(v) if isinstance(v, (dict, list)) else str(v))


NO_VALUE = "no value yet"
QUALITY = {"none": NO_VALUE, "stale": "no news"}  # neither says that something is wrong, so neither is in a color


def place_cell(column: str, r: Row) -> Text:
    """One value of a thing in the hierarchy: its name as deep as it is, open or closed, and what its last value is worth."""
    if column == "name":
        mark = {True: "▾ ", False: "▸ "}.get(r.get("open"), "  ")  # type: ignore[arg-type]
        return Text.assemble("  " * int(r.get("depth") or 0), (mark, ACCENT), str(r.get("name")))
    if column == "quality" and r.get("quality") in QUALITY:
        return dim(QUALITY[str(r["quality"])])
    if column == "value":
        quality = r.get("quality")
        if quality is None:  # how many values it holds, not one of its own
            return dim(r.get("value") or "")
        return dim(NO_VALUE) if quality == "none" else Text(str(r.get("value")), style=DIM if quality == "stale" else "")
    return cell(column, r.get(column))


def label(column: str) -> str:
    return {"age_s": "age", "loss": "losing", "no_news_since": "no news since"}.get(column, column.replace("_", " "))


def grid(*rows: tuple[str, RenderableType]) -> Table:
    t = Table.grid(padding=(0, 2))
    t.add_column(style=DIM, no_wrap=True)
    t.add_column(overflow="fold")
    for k, v in rows:
        t.add_row(Text(k), Text(v) if isinstance(v, str) else v)
    return t


def as_json(data: Any) -> Syntax:
    text = json.dumps(data, indent=2, default=str, ensure_ascii=False)
    return Syntax(text, "json", theme="github-dark", background_color=CANVAS, word_wrap=True)


def table(*columns: str) -> Table:
    t = Table(box=box.SIMPLE_HEAD, header_style=f"bold {INK}", border_style=LINE, pad_edge=False)
    for c in columns:
        t.add_column(label(c), overflow="ellipsis", no_wrap=True)
    return t


# -- one view per kind of row --
def row_view(r: Row) -> RenderableType:
    """A row in full: what its table cuts short, and what it has no column for."""
    flat = [(label(k), cell(k, v)) for k, v in r.items() if not isinstance(v, dict) and v not in (None, "", [])]
    out: list[RenderableType] = [grid(*flat)]
    for k, v in r.items():
        if isinstance(v, dict) and v:
            out += [Text(""), heading(label(k)), as_json(v)]
    return Group(*out)


def liveness_view(r: Row) -> RenderableType:
    """A site or a source in full: how often it says it is there, and how many of those it may miss before it is called quiet."""
    every = float(r.get("interval_s") or 0)
    beat = f"every {f'{every / 60:g} min' if every >= 60 and every % 60 == 0 else f'{every:g} s'}" if every else ""
    if beat and r.get("grace"):
        beat += f", quiet after {r['grace']} missed"
    return row_view({k: v for k, v in r.items() if k not in ("interval_s", "grace")} | {"heartbeat": beat})


def answer_view(a: Row) -> RenderableType:
    """An answer of Seer's in full: the question, what it said, the lessons it recalled and what it looked up."""
    out: list[RenderableType] = [Text(str(a.get("question") or ""), style=f"bold {INK}"), Text("")]
    out.append(Text(str(a.get("text") or "")))
    if a.get("recalled"):
        out += [Text(""), heading("Lessons it recalled")]
        for x in a["recalled"]:
            used = x.get("id") in (a.get("lessons") or [])
            word = "cited" if used else "not cited" if x.get("applies", True) else "may not apply here"
            says = str(x.get("title") or x.get("id") or "")
            out.append(Text.assemble((says, INK), (f"  {word}{': ' + str(x['why']) if x.get('why') else ''}", DIM)))
    elif a.get("lessons"):  # an older Seer gives their ids alone
        out += [Text(""), heading("Lessons it cited"), Text(", ".join(map(str, a["lessons"])))]
    if a.get("steps"):
        out += [Text(""), heading("What it looked up")]
        for s in a["steps"]:
            failed = f"  failed: {s.get('note') or 'no reason given'}" if not s.get("ok", True) else ""
            out.append(Text.assemble((str(s.get("tool") or "").replace("_", " "), INK), (failed, BAD)))
    facts = (("asked by", a.get("asked_by")), ("at", clock(a.get("at"))), ("about", ", ".join(map(str, a.get("entities") or []))),
             ("case", a.get("case_id")), ("model", a.get("model")))  # fmt: skip
    return Group(*out, Text(""), grid(*((k, str(x)) for k, x in facts if x)))


def _minutes(s: Any) -> str:
    return span(float(s)) if isinstance(s, (int, float)) and s else ""


FEW = 5  # of what an alert set off, how many it lists before its case


def alert_view(r: Row, case: Row | None = None) -> RenderableType:
    """An alert in full: what it is about, what it set off, and the case it is on, as its owner has it."""
    about: list[tuple[str, RenderableType]] = [
        (k, x if isinstance(x, Text) else str(x))
        for k, x in (
            ("about", r.get("name")), ("reading", r.get("reading")), ("state", cell("state", r.get("state"))),
            ("priority", cell("priority", r.get("priority"))), ("opened", cell("time", r.get("time"))),
            ("cleared", cell("ended", r.get("ended"))), ("set off by", r.get("set_off_by")), ("do", r.get("response")),
            ("why it matters", r.get("consequence")), ("likely cause", r.get("cause")), ("site", r.get("site")),
        )
        if x
    ]  # fmt: skip
    out: list[RenderableType] = [Text(str(r.get("summary")), style=f"bold {INK}"), grid(*about)]
    if under := r.get("knock_ons"):
        out += [Text(""), heading(f"Set off by it ({r['set_off']})")]
        apart = [x for x in under if x.get("case_id") and x["case_id"] != r.get("case_id")]
        if apart:  # such as when somebody said the cause is a false alarm, and what it set off still needs someone
            out.append(Text(f"{len(apart)} of them {'is' if len(apart) == 1 else 'are'} on another case", style=WARN))
        shown = sorted(under, key=lambda x: x not in apart)[:FEW]
        out.append(grid(*((str(x.get("state")), Text.assemble(
            str(x.get("summary")), (f"  {x.get('name') or ''}", DIM), (f"  {x['reading']}" if x.get("reading") else "", DIM),
            ("  on another case" if x in apart else "", WARN))) for x in shown)))  # fmt: skip
        out += [dim(f"and {len(under) - FEW} more: enter lists them all")] if len(under) > FEW else []
    if case:
        out += [Text(""), heading("Its case"), case_view(case)]
    return Group(*out)


def place_view(r: Row) -> RenderableType:
    """A thing in the hierarchy in full: each of its values, when it came and why it may no longer hold."""
    facts: list[tuple[str, RenderableType]] = [("kind", str(r.get("kind") or "")), ("id", str(r.get("id") or ""))]
    if r.get("counts"):
        facts.append(("holds", str(r["value"]) if r.get("quality") is None else f"{sum(r['counts'].values())} things"))
    if r.get("quality") == "none":
        facts.append(("last value", dim(NO_VALUE)))
    out: list[RenderableType] = [Text(str(r.get("name")), style=f"bold {INK}"), grid(*(f for f in facts if f[1]))]
    for v in r.get("values") or []:
        stale = v.get("quality") == "stale"
        said = Text(str(v.get("value")), style=f"bold {DIM if stale else STATE.get(str(v.get('quality')), DIM)}")
        when = f"{'no news since then, ' if stale else ''}{span(v.get('age_s') or 0)} ago"
        rows: list[tuple[str, RenderableType]] = [("value", said), ("arrived", f"{clock(v.get('time'))}  ({when})")]
        rows += [(k, str(x)) for k, x in (("why", v.get("why")), ("from", v.get("name"))) if x]
        out += [Text(""), heading(str(v.get("component"))), grid(*rows)]
    return Group(*out)


def aged(state: list[Row], seconds: float) -> list[Row]:
    """Values that were read a while ago, each as old as it is by now."""
    return [v | {"age_s": v["age_s"] + seconds} if v.get("age_s") is not None else v for v in state]


def _now(state: list[Row]) -> list[RenderableType]:
    if not state:
        return []
    rows: list[tuple[str, RenderableType]] = []
    for v in state:
        why = f"  {v['why']}" if v.get("why") else ""
        color = STATE.get(str(v.get("quality")), DIM)
        about = f"  {v.get('name')}, {span(v.get('age_s') or 0)} old{why}"
        said = Text.assemble((str(v.get("value")), f"bold {color}"), (about, DIM))
        rows.append((str(v.get("component")), said))
    return [Text(""), heading("Now"), grid(*rows)]


def _noted(notes: list[Row] | None) -> list[RenderableType]:
    """What people wrote down on a case, by whom and when, and when somebody is reminded of it."""
    if not notes:
        return []
    out: list[RenderableType] = [Text(""), heading("Notes")]
    for n in notes:
        said = f"  {n['by']}, {clock(n['at'])}"
        if n.get("done"):
            said += f", done {clock(n['done'])}"
        elif n.get("remind") and not n.get("reminded"):
            said += f", reminds {n['holder']} {clock(n['remind'])}"
        out.append(Text.assemble((str(n["text"]), DIM if n.get("done") else INK), (said, DIM)))
    return out


def _happened(timeline: list[Row]) -> list[RenderableType]:
    if not timeline:
        return []
    rows: list[tuple[str, RenderableType]] = []
    for m in timeline:
        by = f"  {m['by']}" if m.get("by") else ""
        kind, what = str(m.get("says") or m.get("kind") or ""), str(m.get("what") or "")
        rows.append((clock(m.get("time")), Text.assemble((what or kind, INK), (f"{f'  {kind}' if what else ''}{by}", DIM))))
    return [Text(""), heading("What happened"), grid(*rows)]


def _errors(errors: dict[str, str]) -> list[RenderableType]:
    return [Text(""), *(Text(f"{k}: {v}", style=BAD) for k, v in errors.items())] if errors else []


def steps_now(c: Row, yours: list[str] | None = None) -> list[Row]:
    """The steps a case is on, the viewer's first: several while teams work it side by side."""
    now, mine = [t for t in c.get("tasks") or [] if t.get("state") not in ("done", "cancelled")], yours or []
    return sorted(now, key=lambda t: mine.index(t["id"]) if t.get("id") in mine else len(mine))


VERDICTS = {"validated": ("supported", GOOD), "invalidated": ("ruled out", DIM), "inconclusive": ("possible", WARN)}


def _looked_into(v: Row | None) -> list[RenderableType]:
    """What Seer found about a case: its advice, and the facts each cause rests on, or all of them when there is no cause."""
    if not v:
        return []
    facts = {e["key"]: str(e.get("text")) for e in v.get("evidence") or []}
    out: list[RenderableType] = [Text(""), heading("What could have caused it"), Text("Seer's advice. You decide.", style=DIM)]
    for h in v.get("hypotheses") or []:
        word, look = VERDICTS.get(str(h.get("verdict")), (str(h.get("verdict")), DIM))
        out.append(Text.assemble((f"{word}  ", look), (str(h.get("cause")), INK)))
        if h.get("why"):
            out.append(Text(f"  {h['why']}"))
        out += [Text(f"  · {facts[k]}", style=DIM) for k in h.get("evidence") or [] if k in facts]
        if h.get("check"):
            out.append(Text(f"  to settle it: {h['check']}"))
    if not v.get("hypotheses"):
        out.append(Text(str(v.get("note") or "Seer found nothing that points to a cause.")))
        out += [Text(f"  · {x}", style=DIM) for x in facts.values()]
    return out + [Text(f"not looked at: {what} ({why})", style=BAD) for what, why in (v.get("unread") or {}).items()]


def says_measured(r: Row) -> str:
    """What was wrong, in the numbers of the page about it: ``0 rpm at 17:00, below 300 since 14:50``."""
    said = str(r["value"]) + (f" at {clock(r['at'])}" if r.get("at") else "")
    past = [f"{r['side']} {r['limit']}"] if r.get("side") else []
    since = [f"since {clock(r['since'])}"] if r.get("since") else []
    return ", ".join([said, " ".join(past + since)] if past or since else [said])


def _there(t: Row | None, state: str) -> list[Text]:
    """Who said that they are where the case is. That nobody did doesn't say that nobody is."""
    if not t or not (t.get("visits") or state == "open"):
        return []
    if t.get("visits") is None:
        return [Text(f"It isn't known who is there: {t.get('unsure')}", style=BAD)]
    out = [Text("Nobody has said they are there", style=DIM)] if not t["visits"] else []
    for x in t.get("visits") or []:
        heard = "not heard from since " if x.get("late") else "last heard "
        said = f"{x['person']} said they are at {x['place_name']} until {clock(x['until'])}, {heard}{clock(x['heard'])}"
        out.append(Text(said, style=BAD if x.get("late") else WARN))
    return out + ([Text(f"There may be others: {t['unsure']}", style=BAD)] if t.get("unsure") else [])


def case_view(v: Row) -> RenderableType:
    c = v["case"]
    d = c.get("data") or {}
    now = steps_now(c, v.get("yours"))
    out: list[RenderableType] = [Text(str(c.get("title")), style=f"bold {INK}")]
    if v.get("no_news"):
        quiet = v["no_news"]
        since = f" since {clock(quiet['since'])}" if quiet["since"] else ""
        if quiet.get("cut_off"):
            says = f"{quiet['site']} can't be reached{since}, so this may have changed and can only be answered there"
        else:
            says = f"No news from {quiet['site']}{since}, so this may have changed"
        out.append(Text(says, style=BAD))
    out += _there(v.get("visits"), str(c.get("state")))
    for x in c.get("retired") or []:  # Lattice no longer has it: a person says what that means for the case
        by, why = f" by {x['by']}" if x.get("by") else "", f": {x['why']}" if x.get("why") else ""
        out.append(Text(f"{x.get('name') or x['id']} was retired in Lattice {clock(x.get('at'))}{by}{why}", style=WARN))
    out += [Text(x, style=WARN) for x in [*how_far_back(c.get("recovery")), *_closed_with_it_on(c)]]
    out += [Text(str(t["mark"]), style=WARN) for t in now if t.get("mark")]
    if v.get("asked"):
        out.append(Text(says_asked(v["asked"]), style=WARN))
    if v.get("reading"):
        out.append(Text(says_measured(v["reading"])))
    facts: list[tuple[str, RenderableType]] = [
        (k, str(x))
        for k, x in (
            ("do", d.get("response")),
            ("why it matters", d.get("consequence")),
            ("likely cause", d.get("cause")),
            ("respond within", _minutes(d.get("respond_within_s"))),
        )
        if x
    ]
    if facts:
        out += [Text(""), grid(*facts)]
    before = _learned(v.get("lessons") or [])  # to act on while it is open; after that, what this one taught comes first
    out += before if c.get("state") == "open" else [*_looked_back(c), *_drafted(v.get("lesson_draft")), *before]
    out += _options(next((t for t in now if options_of(t, v.get("options"))), None), v.get("options"))
    out += _steps(c)
    about: list[tuple[str, RenderableType]] = [
        ("state", Text(str(v.get("says") or c.get("state")), style=WARN if c.get("triage") == "pending" else "")),
        ("priority", cell("priority", c.get("priority"))),
        ("site", str(c.get("site"))),
        ("opened", cell("opened", c.get("opened"))),
        ("id", str(c.get("id"))),
    ]
    if c.get("outcome"):
        about.insert(1, ("outcome", str(c["outcome"])))
    for i, t in enumerate(now):
        whose = Text.assemble((str(t.get("title")), INK), (f"  {holder(t)}  ", DIM), due(t.get("due")))
        about.insert(1 + i, ("step" if not i else "and", whose))
    if c.get("area") and (area := says_area(c["area"])):
        about.append(("area", area))
    if c.get("loss"):
        about.append(("losing", says_loss(c["loss"])))
    if c.get("impact"):
        names = [str(x.get("name") or x.get("id")) for x in c["impact"]]
        cut = c.get("impact_truncated")  # Lattice stopped counting, so there are more than it lists
        about.append(("affects", (f"{len(names)} or more, such as " if cut else "") + ", ".join(names[:5] if cut else names)))
    out += [Text(""), grid(*about), *_noted(c.get("notes")), *_decided(c), *_looked_into(v.get("investigation"))]
    joined = [a for a in c.get("alerts") or [] if a.get("joined") != "opened"]
    again = [a for a in joined if a.get("joined") == "same"]  # an alarm that is here already, raised by another system too
    for says, some in (("Set off with it", [a for a in joined if a not in again]), ("Seen a second way", again)):
        if some:
            out += [Text(""), heading(f"{says} ({len(some)})")]
            out.append(grid(*((str(a.get("state")), str(a.get("title") or a.get("id"))) for a in some)))
    return Group(*out, *_now(v.get("state") or []), *_happened(v.get("timeline") or []), *_errors(v.get("errors") or {}))


HELM_HAS_IT = {
    "new": "Dispatch hasn't heard back about it yet.",
    "pending": "It waits for approval, in Approvals.",
    "running": "It is running.",
    "confirming": "It was sent, and Helm is checking that it worked.",
}


# what to say of a step that the case closed on, by how its command went
CAME_OF = {"confirmed": "done", "succeeded": "done", "running": "sent", "confirming": "sent"}


def says_asked(a: Row) -> str:
    """What a step asked Helm for, and how far that is."""
    params = ", ".join(f"{k.replace('_', ' ')} {x}" for k, x in (a.get("params") or {}).items())
    what = f"{a.get('action')} on {a.get('name') or a.get('target')}" + (f", {params}" if params else "")
    if a.get("state") == "triage":
        return f"Accepting this case asks Helm for {what}."
    return f"This step asked Helm for {what}. {HELM_HAS_IT.get(str(a.get('state')), '')}".rstrip()


def leaves_on(left: Row | None) -> list[str]:
    """What finishing a step leaves on, when that closes its case, and what comes of it."""
    if not left:
        return []
    after = left.get("again_after_s")
    then = f"If it still is {_minutes(after)} from now, a new case opens and rings." if after else "Nobody hears of it again."
    names = [str(a.get("title") or a.get("id")) for a in left.get("alarms") or []]
    more = f" and {len(names) - 3} more" if len(names) > 3 else ""
    on = ", ".join(names[:3]) + more
    return [f"This closes the case. Still on: {on}", then, "To shelve it instead, open the case on the phone page."]


def _some(names: list[str], shown: int = 3) -> str:
    return ", ".join(names[:shown]) + (f" and {len(names) - shown} more" if len(names) > shown else "")


def not_back(missing: list[str] | None) -> list[str]:
    """What finishing the last step of a case leaves down, and what comes of it."""
    return [f"Not back yet: {_some(missing)}", "The case stays open until they are, unless you say why not."] if missing else []


def how_far_back(r: Row | None) -> list[str]:
    """How much of what a case took down is back, what isn't, and what becomes of the case."""
    if not r or not (r.get("of") or r.get("waiting") or r.get("trouble")):
        return []
    names = [str(m.get("name") or m["id"]) + (" (silent)" if m.get("state") == "silent" else "") for m in r.get("missing") or []]
    out = [f"{r['back']} of {r['of']} back" + (f". Not yet: {_some(names, 8)}" if names else "")] if r.get("of") else []
    if r.get("trouble"):
        out.append(f"Can't tell now what is back: {r['trouble']}")
    elif r.get("closes"):
        out.append(f"It closes by itself {clock(r['closes'])}, if everything stays back")
    elif r.get("waiting") and names:
        out.append("It stays open until they are back")
    return out


def _closed_with_it_on(c: Row) -> list[str]:
    """How a case hangs together with one that was closed while its alarm was still on."""
    out = [f"Its alarm was still on after {c['again_of']} was closed"] if c.get("again_of") else []
    if c.get("again_as"):
        out.append(f"Its alarm was still on, so {c['again_as']} opened")
    elif c.get("opens_again"):
        out.append(f"Closed with its alarm on. If it still is, a case opens again {clock(c['opens_again'])}")
    if stays := c.get("stay_closed"):
        out.append(f"{stays['by']} closed it for good with its alarm on: {stays['reason']}")
    if anyway := c.get("close_anyway"):
        names = [str(m.get("name") or m["id"]) for m in anyway["missing"]]
        were = "was" if len(names) == 1 else "were"
        out.append(f"{anyway['by']} closed it before {_some(names)} {were} back: {anyway['reason']}")
    return out


def says_area(area: Row) -> str:
    """The area that sent a case to who has it, or why its own people weren't asked. Nothing when it is in none."""
    place = area.get("name") or area.get("id")
    if why := area.get("why"):
        return f"{place}. Its own people weren't asked: {why}" if place else ""
    return f"{place}, which {area.get('role')} has"


def _steps(c: Row) -> list[RenderableType]:
    """Every step a case goes through, in order: who did it and when, the one it is on, and what is still to come."""
    steps = c.get("steps") or []
    if len(steps) < 2:  # there is only the one it is on
        return []
    latest = {t.get("step"): t for t in c.get("tasks") or []}  # a step that is worked again has a task for each time
    ends = ("work.task.completed", "work.task.cancelled")
    ended = {(m.get("data") or {}).get("task_id"): m.get("actor") for m in c.get("history") or [] if m.get("kind") in ends}
    answered = c.get("triage") if c.get("triage") in ("declined", "merged") else None  # its first step ended with it, unfinished
    out: list[RenderableType] = [Text(""), heading("Steps")]
    if c.get("about"):
        out.append(dim(c["about"]))
    rows = Table.grid(padding=(0, 1))
    rows.add_column(no_wrap=True)
    rows.add_column(overflow="fold")
    for i, s in enumerate(steps):
        if s.get("branch") and (not i or not steps[i - 1].get("branch")):
            rows.add_row("", dim("At the same time:"))
        t = latest.get(s.get("name")) or {}
        title = str(s.get("title") or str(s.get("name")).replace("_", " ").replace("-", " ").capitalize())
        when = clock(t.get("updated"))
        by = ended.get(t.get("id")) or t.get("assignee")  # whoever ended it may not be who took it
        if t.get("state") == "done":
            mark, says, style = Text("✓", style=GOOD), ", ".join(x for x in (by, when) if x), DIM
        elif t.get("state") == "cancelled" and answered and s is steps[0]:  # a later one was only dropped
            who = ended.get(t.get("id"))
            says = ", ".join(x for x in (f"{answered} by {who}" if who else answered, when) if x)
            mark, style = Text("✓", style=GOOD), DIM
        elif t.get("state") == "cancelled" and (came := CAME_OF.get(str((t.get("command") or {}).get("state")))):
            # what Helm did cleared the alarm, which closed the case before Dispatch heard that it worked
            mark, says, style = Text("✓", style=GOOD) if came == "done" else Text("›", style=ACCENT), came, DIM
        elif t.get("state") == "cancelled":
            mark, says, style = Text("–", style=DIM), "not done", DIM
        elif t:
            mark, says, style = Text("›", style=f"bold {ACCENT}"), f"now, {holder(t)}", f"bold {INK}"
        else:
            mark, says, style = Text("·", style=DIM), "", INK if c.get("state") == "open" else DIM
        inside = "  " if s.get("branch") else ""
        rows.add_row(mark, Text.assemble(inside, (title, style), (f"  {says}" if says else "", DIM)))
    return [*out, rows]


def _decided(c: Row) -> list[RenderableType]:
    """What was decided on a case, by whom and why, with what it rests on; and who still has to say."""
    owed = c.get("decision_owed_by")
    if not c.get("decisions") and not owed:
        return []
    out: list[RenderableType] = [Text(""), heading("Decided")]
    for d in c.get("decisions") or []:
        out.append(Text.assemble((str(d["decided"]), f"bold {INK}"), (f"  {d['by']}, {clock(d['at'])}", DIM)))
        facts: list[tuple[str, RenderableType]] = [("why", str(d["why"]))] if d.get("why") else []
        if rule := d.get("rule"):
            how = "followed" if rule["followed"] else "not followed"
            facts.append(("steps", f"{rule['process']}, {rule['title']!r}: {how}"))
        if others := [o for o in d.get("options") or [] if o != d["decided"]]:
            facts.append(("instead of", ", ".join(others)))
        facts += [("going by", f"{e['text']}  ({e['source']})") for e in d.get("evidence") or []]
        if facts:
            out.append(grid(*facts))
    if owed:
        out.append(Text(f"It closed before {owed} said what they decided", style=WARN))
    return out


def in_money(x: float, unit: str) -> str:
    x = float(f"{x:.3g}")
    says = f"{x:,.0f}" if abs(x) >= 100 or x == int(x) else f"{x:g}"
    return f"{unit}{says}" if len(unit) == 1 else f"{says} {unit}".strip()


def in_time(hours: float) -> str:
    if hours < 1.5:
        return f"{max(1, round(hours * 60))} min"
    return f"{hours:.2g} h" if hours < 48 else f"{hours / 24:.2g} days"


def options_of(step: Row | None, compared: Row | None) -> list[Row]:
    """The options of a step, as Seer compared them, or as Dispatch has them. Without estimates,
    only those that aren't safe now."""
    d = (step or {}).get("decision") or {}
    if not step or not d.get("estimates"):
        return [{"name": o, "unsafe": why} for o, why in ((step or {}).get("unsafe") or {}).items()]
    if compared and compared.get("task_id") == step.get("id"):
        return list(compared["options"])
    unsafe = step.get("unsafe") or {}
    out = [{"name": o, "estimate": d["estimates"].get(o), "unsafe": unsafe.get(o) or []} for o in d.get("options") or []]
    return [o | {"falls_back_on": falls_back_on(o["name"], d, unsafe)} for o in out]


def falls_back_on(name: str, decision: Row, unsafe: Row) -> str | None:
    """The unsafe option that a safe one can end in, when what follows it fails: it has no price without Seer either."""
    if name in unsafe:
        return None
    while then := (decision["estimates"].get(name) or {}).get("otherwise"):
        if then in unsafe:
            return str(then)
        name = then
    return None


def says_option(o: Row, money: str) -> str:
    """What one option would cost, in a line."""
    e = o.get("estimate")
    if why := " ".join(f"{x['title']}. {x['why']}." for x in o.get("unsafe") or []):
        return f"not safe now: {why} Whoever does it all the same says why"
    if then := o.get("falls_back_on"):
        return f"no price now: when it fails, what follows isn't safe: {then}"
    if not e:
        return "no estimate"
    works = "always works" if e["works"] == 1 else f"works {e['works']:.0%} of the time, or else: {e['otherwise']}"
    if o.get("expected") is None:
        return f"{in_money(e['costs'], money)} to do, takes {e['takes']}, {works}"
    low, high = in_money(o["low"], money), in_money(o["high"], money)
    return f"about {in_money(o['expected'], money)} ({low} to {high}), over in about {in_time(o['hours'])}, {works}"


def went_by(step: Row, compared: Row | None, decided: str) -> list[Row]:
    """What a decision went by, to be kept with it: the loss and Seer's numbers change later."""
    if decided in (step.get("unsafe") or {}):  # Dispatch keeps itself what made it unsafe, and no price goes with that
        return []
    if not compared or compared.get("task_id") != step.get("id") or compared["result"].get("refused"):
        return []
    money = str((compared.get("worth") or {}).get("money") or "")
    own = next((o for o in compared["options"] if o["name"] == decided and o.get("expected") is not None), None)
    said = ""
    if own:
        low, high = in_money(own["low"], money), in_money(own["high"], money)
        said = f"{decided} was expected to cost {in_money(own['expected'], money)}, from {low} to {high}. "
    if lost := compared.get("losing"):
        how = "expected to be" if compared.get("losing_said_by") == "site" else "being"
        said += f"{lost['value']:g} {lost['unit']} was {how} lost. "
    return [{"kind": "comparison", "source": "seer", "text": said + compared["result"]["says"]}]


def _options(step: Row | None, compared: Row | None) -> list[RenderableType]:
    """What each way to respond would cost, side by side, while a person has to choose."""
    if not (rows := options_of(step, compared)):
        return []
    money = str((((step or {}).get("decision") or {}).get("worth") or {}).get("money") or "")
    said = compared["result"]["says"] if compared else "Seer hasn't compared these, so there are no totals."
    out: list[RenderableType] = [Text(""), heading("What each would cost"), Text(said)]
    if not ((step or {}).get("decision") or {}).get("estimates"):
        out = [Text(""), heading("Not safe now")]
    for o in rows:  # its name on a line of its own: a phone is narrow
        held = bool(o.get("unsafe") or o.get("falls_back_on"))
        e = {} if held else o.get("estimate") or {}
        out += [Text(str(o["name"]), style=f"bold {INK}")]
        out += [Text(f"  {e['risk']}", style=WARN)] if e.get("risk") else []
        out += [Text(f"  {says_option(o, money)}", style=WARN if held else "")]
        out += [Text(f"  needs {', '.join(e['needs'])}", style=DIM)] if e.get("needs") else []
    return out


def _learned(lessons: list[Row]) -> list[RenderableType]:
    """What earlier cases like this one taught, in the words of whoever worked them."""
    if not lessons:
        return []
    out: list[RenderableType] = [Text(""), heading("Learned before")]
    for x in lessons:
        first, _, rest = str(x.get("body")).partition("\n\n")
        out.append(Text(first, style=f"bold {INK}"))
        out += [Text(f"  {line}") for line in rest.splitlines() if line]
        out.append(Text(f"  {x.get('title')}, {clock(x.get('created'))}: {x.get('why')}", style=DIM))
    return out


def what_happened(facts: list[Row]) -> str:
    """What Dispatch knows of a case that is over, a line each."""
    return "\n".join(f"{f'{at}  ' if (at := clock(f.get('at'))) else ''}{f['text']}" for f in facts)


def _looked_back(c: Row) -> list[RenderableType]:
    """What was learned from a case, or who is asked."""
    r, owed = c.get("retrospective"), c.get("retrospective_owed_by")
    if not r and not owed:
        return []
    out: list[RenderableType] = [Text(""), heading("Looking back")]
    if r:
        out.append(Text.assemble((str(r["lesson"]), f"bold {INK}"), (f"  {r['by']}, {clock(r['at'])}", DIM)))
        if r.get("why"):
            out.append(grid(("why it happened", str(r["why"]))))
        if left := r.get("follow_ups"):
            out.append(grid(*(("left to do", str(f["title"])) for f in left)))
    if owed:
        because = f": {', '.join(b)}" if (b := c.get("retrospective_because")) else ""
        out.append(Text(f"{owed} is asked to look back on it{because}", style=WARN))
    if facts := c.get("facts"):
        out.append(Text(what_happened(facts), style=DIM))
    return out


def _drafted(d: Row | None) -> list[RenderableType]:
    """The lesson Seer drafted from a case, which waits for a person."""
    if not d:
        return []
    out: list[RenderableType] = [Text(""), heading("Is this a lesson?"), Text(str(d.get("next_time")), style=f"bold {INK}")]
    out += [Text(f"  {d[k]}") for k in ("happened", "why") if d.get(k)]
    return [*out, Text("Seer drafted it. Accept or decline it on this case's page on the phone, or in Seer", style=WARN)]


def took_effect(c: Row) -> Text | None:
    """Whether Helm saw that a command worked, once it ran. None when it isn't looking."""
    says = {"waiting": ("checking that it worked", DIM), "confirmed": ("it worked: seen by its last value", GOOD),
            "unconfirmed": ("not seen to work", BAD)}.get(str(c.get("state")))  # fmt: skip
    return Text(f"{says[0]}{': ' + str(c['why']) if c.get('why') else ''}", style=says[1]) if says else None


def _approvals(c: Row) -> str:
    """How many it needs, from which roles, and who gave one."""
    said = str(c.get("approvals_needed", ""))
    if c.get("approvers"):
        said += f" from {' or '.join(c['approvers'])}"
    return said + (f", has {' and '.join(str(a.get('by')) for a in c['approvals'])}'s" if c.get("approvals") else "")


def command_view(v: Row) -> RenderableType:
    c = v["command"]
    rows: list[tuple[str, RenderableType]] = [
        ("target", str(c.get("target"))),
        ("state", cell("state", c.get("state"))),
        ("asked by", str(c.get("requested_by"))),
        ("why", str(c.get("reason") or "-")),
        ("approvals needed", _approvals(c)),
        ("id", str(c.get("id"))),
    ]
    waits, checks = c.get("state") == "pending", c.get("checks") or {}
    if waits and checks and (checks.get("looks_at") or not checks.get("stops")):
        rows.insert(-1, ("checked", "; ".join(checks.get("looks_at") or []) or "that a policy allows it"))
    if waits and c.get("expires"):
        rows.insert(-1, ("runs out", clock(c["expires"])))
    if v.get("case"):
        rows.insert(-1, ("for", str(v["case"].get("title") or v["case"]["id"])))
    if c.get("acts_on"):  # what Helm found the target to be, such as a Home Assistant entity
        rows.insert(1, ("acts on", str(c["acts_on"])))
    out: list[RenderableType] = [Text(f"{v.get('name') or c.get('target')}: {c.get('action')}", style=f"bold {INK}")]
    out += [Text(str(r), style=WARN) for r in c.get("reasons") or []]
    if said := took_effect(c.get("confirmation") or {}):
        out.append(said)
    for h in c.get("holds") or []:
        it = "this thing" if h.get("target") == c.get("target") else h.get("name") or h.get("target")
        site = f"everything at {h['site']}" if h.get("site") else "everything to this thing"
        on = "" if h.get("command_id") else " with " + (f"{it} and its parts" if h.get("for_work") else site)
        out.append(Text(on_hold(h, on), style=WARN))
        if first := asked_to_lift(h):
            out.append(Text(first, style=WARN))
    if waits and c.get("restart"):
        out.append(Text(starts_again(c["restart"]), style=WARN))
    if waits:
        out += [Text(str(s), style=WARN) for s in checks.get("stops") or []]
        if why := (c.get("refuses") or {}).get("approve"):
            out.append(Text(f"You can't approve this: {why}.", style=WARN))
    out += [Text(""), grid(*rows)]
    if c.get("params"):
        out += [Text(""), heading("With"), as_json(c["params"])]
    return Group(*out, *_now(v.get("state") or []), *_happened(v.get("timeline") or []), *_errors(v.get("errors") or {}))


# -- the first page --
def attention(panels: dict[str, Row], on_call: list[Row]) -> list[tuple[str, Text]]:
    """What needs a person, worst first, each with the panel it is on. Empty when nothing does. ``on_call`` is who holds each
    role now, which Home reads whether or not there is a panel for it."""

    def rows(name: str) -> list[Row]:
        return list((panels.get(name) or {}).get("rows") or [])

    def many(n: int, one: str, more: str) -> str:
        return f"{n} {one if n == 1 else more}"

    lost = {p: why for r in on_call for p, why in (r.get("unreached") or {}).items()}
    out = [("on_call", Text(f"pages don't reach {p}: {why}", style=BAD)) for p, why in lost.items()]
    out += [("sites", Text(f"site {s['site']} is quiet: {s.get('reason') or 'no heartbeat'}", style=BAD))
           for s in rows("sites") if s.get("status") == "quiet"]  # fmt: skip
    out += [("health", Text(f"{h['piece']} is down: {h.get('detail') or 'not ok'}", style=BAD))
            for h in rows("health") if h.get("ok") is False]  # fmt: skip
    out += [("sources", Text(f"source {s['source']} at {s['site']} is offline: {s.get('reason') or 'no reason'}", style=BAD))
            for s in rows("sources") if s.get("status") == "offline"]  # fmt: skip
    # The step to accept or decline a case is the case that waits, so it isn't one of your tasks as well.
    waits = {c.get("id") for c in rows("triage")}
    first = [t for t in rows("work") if t.get("case_id") in waits]
    yours = [t for t in rows("work") if t not in first]

    def late(tasks: list[Row]) -> str:
        n = sum(1 for t in tasks if (m := moment(t.get("due"))) and m < datetime.now(UTC))
        return f", {n} late" if n else ""

    if n := len(waits):
        out.append(("triage", Text(many(n, "case waits for triage", "cases wait for triage") + late(first), style=WARN)))
    if n := len(rows("undecided")):
        says = many(n, "case closed before you said what you decided", "cases closed before you said what you decided")
        out.append(("undecided", Text(says, style=WARN)))
    if n := len(rows("retrospectives")):
        says = many(n, "big case is over: say what you learned", "big cases are over: say what you learned")
        out.append(("retrospectives", Text(says, style=WARN)))
    if n := len(rows("commands")):
        out.append(("commands", Text(many(n, "command waits for approval", "commands wait for approval"), style=WARN)))
    if n := len(rows("changes")):
        says = many(n, "change waits for a second person", "changes wait for a second person")
        out.append(("changes", Text(says, style=WARN)))
    if n := len(rows("holds")):
        out.append(("holds", Text(many(n, "thing is on hold", "things are on hold"), style=WARN)))
    if n := len(yours):
        out.append(("work", Text(many(n, "task for you", "tasks for you") + late(yours), style=WARN)))
    unsure: dict[str, list[str]] = {}  # by why: when Relay doesn't answer it is everybody, for one reason
    for p, why in {p: why for r in on_call for p, why in (r.get("doubts") or {}).items() if p not in lost}.items():
        unsure.setdefault(why, []).append(p)
    out += [("on_call", Text(f"pages might not reach {', '.join(who)}: {why}", style=WARN)) for why, who in unsure.items()]
    return out


def pieces_view(rows: list[Row]) -> RenderableType:
    """Every piece, how it is, and its name as a link where there is one to open."""
    t = Table.grid(padding=(0, 2))
    t.add_column(no_wrap=True)
    t.add_column(overflow="fold")
    for r in rows:
        name, ok = str(r["piece"]), r.get("ok")
        link = Style(color=ACCENT, underline=True, meta={"@click": f"app.open_piece({name!r})"}) if r.get("url") else Style()
        dot = ("○ ", DIM) if ok is None else ("● ", GOOD if ok else BAD)
        says = "you are here" if name == "conn" else SAYS.get(name, "") if ok else "not read here: open it to see how it is"
        t.add_row(Text.assemble(dot, (name.capitalize(), Style() if name == "conn" else link)),
                  Text(str(r.get("detail") or "not ok"), style=BAD) if ok is False else dim(says))
    return t
