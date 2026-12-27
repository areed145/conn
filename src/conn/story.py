"""The screen that explains an alarm (areed145/conn#147): what moved, on one time axis, and what moved first.

Sigint picks the readings and says when each moved (``GET /ops/events/<id>/story``). Conn draws what it gives, in that order, and
adds nothing of its own. A reading in alarm is drawn as in Trends, a door as open or shut, and many alike things as a row each.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from urllib.parse import quote

from rich.console import Group, RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.events import Resize
from textual.screen import ModalScreen
from textual.widgets import Footer, OptionList, Static
from textual.widgets.option_list import Option

from .alarm_words import upper
from .chart import chart, gutter_of, number, onoff, past, times_of
from .console import ACCENT, BAD, CANVAS, DIM, INK, LINE, WARN, Row, Server, Unreachable, clock, moment
from .forms import Paper
from .layout import Reading
from .trend import limits_say
from .trends import Pick

DOOR = 2  # lines a reading that is only on or off takes
LEAST, TALLEST = 4, 12  # and any other
ROWS = 4  # of a band, at least
EVERY = 60.0  # seconds between two looks at an alert that is still open


# -- drawing --
def value_says(t: Row) -> Text:
    now = t.get("now")
    if now is None:
        return Text("no reading", DIM)
    states = t.get("states")
    says = states[int(bool(now))] if states else f"{number(now)} {t.get('unit') or ''}".strip()
    return Text(str(says), f"bold {BAD if past(t, now) else INK}")


def head_of(t: Row, width: int) -> list[Text]:
    """What is over a track: what it is, what it is now, and why it is there. What doesn't fit goes on a line under it."""
    alarm = t.get("why") == "alarm"
    first = Text.assemble(("▲ " if alarm else "  ", BAD), (upper(str(t["label"])), INK))
    if t["kind"] == "band":
        parts = [Text(str(t["because"]), DIM)]
        if any(r.get("limits") for r in t["rows"]):
            parts.append(Text.assemble(("▒", WARN), (" moved  ", DIM), ("█", BAD), (" past its limit", DIM)))
    else:
        parts = [value_says(t)]
        if t.get("limits") and (said := limits_say(Reading(t["tag"], t["label"], t.get("unit")), t)).plain:
            parts.append(said)
        if t.get("why") not in ("alarm", "same"):
            parts.append(Text(str(t["because"]), DIM))
        if not t.get("watched"):
            parts.append(Text("not watched", DIM))
    out = [first]
    for x in parts:
        if out[-1].cell_len + 2 + x.cell_len > width and len(out) == 1 and x is not parts[0]:
            out.append(Text("  ").append_text(x))
        else:
            out[-1].append("  ").append_text(x)
    for line in out:
        line.no_wrap = True
        line.truncate(width, overflow="ellipsis")
    return out


def marks(events: list[Row], since: datetime, until: datetime, gutter: int, w: int) -> Text:
    """The line of numbers over the tracks, each where its moment is. Those too close to tell apart are one mark, such as 2-4."""
    span = (until - since).total_seconds()
    groups: list[tuple[int, int, int]] = []  # where it starts, the first number and the last
    for e in events:
        if (at := moment(e["at"])) is None:
            continue
        x, first, last = max(int((at - since).total_seconds() / span * w), 0), e["n"], e["n"]
        x = min(x, w - len(_span(first, last)))  # one at the very end leans back
        while groups and x <= groups[-1][0] + len(_span(*groups[-1][1:])):
            x, first, _ = groups.pop()
            x = min(x, w - len(_span(first, last)))
        groups.append((x, first, last))
    line = " " * gutter
    for x, first, last in groups:
        line = line.ljust(gutter + x) + _span(first, last)
    return Text(line, f"bold {WARN}", no_wrap=True)


def _span(first: int, last: int) -> str:
    return str(first) if first == last else f"{first}-{last}"


def band(t: Row, since: datetime, until: datetime, gutter: int, w: int, most: int) -> list[Text]:
    """A row for each of many alike things, the first to move on top: as usual, moved, or past its limit."""
    out = []
    span = (until - since).total_seconds()
    for r in t["rows"][:most]:
        line = Text(str(r["thing"])[: gutter - 1].ljust(gutter), DIM, no_wrap=True)
        points = [(at, last) for p, _, _, last in r.get("drawn") or [] if (at := moment(p))]
        value, i = (r.get("before") or {}).get("value"), 0
        usual = value if value is not None else points[0][1] if points else None
        moved = r.get("moved") or {}
        went, back = moment(moved.get("at")), moment(moved.get("until"))
        for x in range(w):
            end = since.timestamp() + span * (x + 1) / w
            while i < len(points) and points[i][0].timestamp() <= end:
                value, i = points[i][1], i + 1
            if value is None or usual is None:
                line.append(" ")
            elif past(r, value):
                line.append("█", BAD)
            elif _near(r, value, usual) or (went and went.timestamp() <= end and not (back and back.timestamp() < end)):
                line.append("▒", WARN)
            else:
                line.append("·", DIM)
        out.append(line)
    if (more := len(t["rows"]) - most) > 0:
        out.append(Text(" " * gutter + f"{more} more", DIM))
    return out


def _near(r: Row, value: float, usual: float) -> bool:
    """Whether a reading is more than halfway from what it was at first to a limit."""
    ends = [x[k] for x in r.get("limits") or [] if not x.get("held") for k in ("low", "high") if x.get(k) is not None]
    return any(e != usual and (value - usual) / (e - usual) > 0.5 for e in ends)


def rooms(tracks: list[Row], height: int, heads: int = 0) -> list[int]:
    """How many lines each track gets under its ``heads``, of ``height`` for all of them. A band takes what the charts leave."""
    out = [min(len(t["rows"]), ROWS + 1) if t["kind"] == "band" else DOOR if _flat(t) else 0 for t in tracks]
    charts, free = out.count(0), height - (heads or len(tracks)) - sum(out)
    each = min(max(free // charts, LEAST), TALLEST) if charts else 0
    left = max(free - each * charts, 0)
    for i, t in enumerate(tracks):
        if t["kind"] == "band":
            more = min(len(t["rows"]) - out[i], left)
            out[i], left = out[i] + more, left - more
    return [x or each for x in out]


def _flat(t: Row) -> bool:
    return bool(t.get("states")) or onoff(t) or not (t.get("drawn") or t.get("before"))


def drawing(s: Row, width: int, height: int) -> list[Text]:
    """The numbers, every track over the same stretch of time, and the times."""
    since, until = moment(s["since"]), moment(s["until"])
    if since is None or until is None or until <= since or not s["tracks"]:
        return []
    heads = [head_of(t, width) for t in s["tracks"]]
    tall = rooms(s["tracks"], height - 2, sum(map(len, heads)))
    gutter = 5
    for t, h in zip(s["tracks"], tall, strict=True):
        if t["kind"] == "band":
            gutter = max(gutter, min(max(len(str(r["thing"])) for r in t["rows"]) + 1, width // 4))
        elif t.get("now") is not None:
            gutter = max(gutter, gutter_of(t, h))
    w = max(8, width - gutter)
    out = [marks(s["events"], since, until, gutter, w)]
    for t, h, head in zip(s["tracks"], tall, heads, strict=True):
        out += head
        if t["kind"] == "band":
            out += band(t, since, until, gutter, w, h - 1 if len(t["rows"]) > h else h)
        else:
            drawn = chart(t, s["since"], s["until"], gutter + w, h, gutter, times=False)
            out += drawn or [Text(" " * gutter + "no readings", DIM)]
    return [*out, times_of(since, until, gutter, w)]


def spell(e: Row) -> str:
    """How long something lasted, when it is over: a door that was open for 11 minutes."""
    a, b = moment(e.get("at")), moment(e.get("until"))
    if a is None or b is None:
        return ""
    minutes = max(round((b - a).total_seconds() / 60), 1)
    hours, minutes = divmod(minutes, 60)
    return "for " + " ".join(x for x in (f"{hours} h" if hours else "", f"{minutes} min" if minutes or not hours else "") if x)


def happened(events: list[Row]) -> list[Text]:
    """What the numbers are."""
    out = []
    for e in events:
        line = Text.assemble((f"{e['n']}  ", f"bold {WARN}"), (f"{clock(e['at'])}  ", DIM), (upper(e["what"]), INK))
        out.append(line.append(f"  {spell(e)}", DIM) if spell(e) else line)
    return out


# -- the screen --
class Story(ModalScreen["tuple[str, Row | None] | None"]):
    """One alarm explained. It closes with what the console should do next: ``("accept", None)`` or ``("watch", track)``."""

    DEFAULT_CSS = f"""
    Story {{ background: {CANVAS}; }}
    Story > VerticalScroll {{ height: 1fr; padding: 1 2 0 2; scrollbar-gutter: stable; }}
    """
    BINDINGS = [
        Binding("a", "accept", "accept"),
        Binding("w", "watch", "watch"),
        Binding("plus", "add", "add a reading", key_display="+"),
        Binding("minus", "take_out", "take it out", key_display="-"),
        Binding("r", "again", "refresh", show=False),
        Binding("escape", "back", "back"),
    ]

    def __init__(self, server: Server, title: str, alert: Callable[[], Awaitable[str | None]], accept: bool, watch: bool) -> None:
        """``alert`` finds which one: a case has to be read first. ``accept`` and ``watch`` say what can be done here."""
        super().__init__()
        self.server, self.called, self.find = server, title, alert
        self.can_accept, self.can_watch = accept, watch
        self.alert: str | None = None
        self.story: Row | None = None
        self.added: list[str] = []
        self.wrong = ""

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="story-page"):
            yield Static(id="story")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.query_one(VerticalScroll).focus()
        self.draw()
        self.read()
        self.set_interval(EVERY, self._due)

    def on_resize(self, ev: Resize) -> None:
        self.call_after_refresh(self.draw)

    def _due(self) -> None:
        if self.is_current and (self.story["state"] != "closed" if self.story else self.wrong and self.alert):
            self.read()

    @work(exclusive=True, group="story")
    async def read(self) -> None:
        """Ask Sigint. What is on the screen stays when it doesn't answer."""
        try:
            if self.alert is None and (found := await self.find()) is None:
                self.wrong = "no alarm of Sigint's opened this, so there is nothing to explain"
                return
            self.alert = self.alert or found
            query: dict[str, Any] = {"add": self.added} if self.added else {}
            self.story, self.wrong = await self.server.get(f"/api/story/{quote(str(self.alert), safe='')}", **query), ""
        except Unreachable as e:
            self.wrong = f"{e} (r asks again)"
        finally:
            if self.is_attached:  # it may have been closed while Sigint was reading
                self.draw()
                self.refresh_bindings()

    def draw(self) -> None:
        width, height = self.query_one("#story", Static).content_size.width, self.query_one(VerticalScroll).content_size.height
        if width < 20:
            return
        s = self.story
        out: list[RenderableType] = [self._title(s)]
        if self.wrong:
            out.append(Text(self.wrong, BAD))
        if s is None:
            self.query_one("#story", Static).update(Group(*out, *([] if self.wrong else [Text("asking Sigint", DIM)])))
            return
        if s.get("says"):
            out.append(Text(s["says"], INK))
        below = [Text(""), *happened(s["events"])]
        if s["notes"]:
            below += [Text(""), *(Text(upper(n), DIM) for n in s["notes"])]
        taken = sum(_lines(x, width) for x in [*out, *below] if isinstance(x, Text)) + 1
        self.query_one("#story", Static).update(Group(*out, Text(""), *drawing(s, width, height - taken), *below))

    def _title(self, s: Row | None) -> Text:
        over = s is not None and s["state"] == "closed"
        out = Text.assemble(("✓ " if over else "▲ ", DIM if over else BAD), (self.called, f"bold {INK if over else BAD}"))
        if s:
            place = f"  {s['place']}" if s.get("place") else ""
            out.append(f"{place}  over since {clock(s['end'])}" if over else place, DIM)
            if s["state"] == "stale":
                out.append("  its readings stopped, so it may be over", WARN)
        return out

    # -- its keys --
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "accept":
            return self.can_accept
        if action == "watch":
            return self.can_watch and bool(self._unwatched())
        if action == "add":
            return self.story is not None
        if action == "take_out":
            return bool(self.added)
        return True

    def _unwatched(self) -> list[Row]:
        """The readings on the screen that no alarm watches, each of a thing that an alarm can be made for."""
        return [t for t in (self.story or {}).get("tracks", [])
                if t["kind"] == "reading" and not t["watched"] and t.get("entity") and t.get("moved")]  # fmt: skip

    def _close(self, what: tuple[str, Row | None] | None) -> None:
        if self.is_current:  # a second key can be waiting behind the one that closed it
            self.dismiss(what)

    def action_accept(self) -> None:
        self._close(("accept", None))

    @work(group="ask")
    async def action_watch(self) -> None:
        some = self._unwatched()
        if not self.is_current or not some:
            return
        if len(some) > 1:
            at = await self.app.push_screen_wait(Which("Watch which of them?", [Text(upper(t["label"])) for t in some]))
            if at is None:
                return
            some = [some[at]]
        space = (self.story or {}).get("namespace")
        self._close(("watch", some[0] | {"where": {"entity": some[0]["entity"]} | ({"namespace": space} if space else {})}))

    @work(group="ask")
    async def action_add(self) -> None:
        """Draw one more: of what Sigint looked at, or any other."""
        if not self.is_current:
            return
        others = (self.story or {}).get("others", [])
        rows = [Text.assemble(upper(x["label"]), (f"  {x['because']}", DIM), ("  moved", WARN) if x.get("moved") else "")
                for x in others]  # fmt: skip
        at = await self.app.push_screen_wait(Which("Add which reading?", [*rows, Text("Another one, by name", ACCENT)]))
        if at is None:
            return
        if at < len(others):
            tag = others[at]["tag"]
        elif isinstance(got := await self.app.push_screen_wait(Pick(self.server)), Reading):
            tag = got.tag
        else:
            return
        self.added = [*(x for x in self.added if x != tag), tag][-MOST:]
        self.read()

    def action_take_out(self) -> None:
        """The one that was added last."""
        self.added = self.added[:-1]
        self.refresh_bindings()
        self.read()

    def action_again(self) -> None:
        self.read()

    def action_back(self) -> None:
        self._close(None)


MOST = 8  # readings a person can add, as Sigint has it


def _lines(t: Text, width: int) -> int:
    return max(-(-t.cell_len // width), 1)


class Which(Paper[int | None]):
    """A short list to choose from."""

    DEFAULT_CSS = f"""
    Which OptionList {{ height: auto; max-height: 14; background: {CANVAS}; border: round {LINE}; }}
    Which OptionList:focus {{ border: round {ACCENT}; }}
    """
    BINDINGS = [Binding("escape", "cancel", "back")]

    def __init__(self, question: str, choices: list[Text]) -> None:
        super().__init__()
        self.question, self.choices = question, choices

    def compose(self) -> ComposeResult:
        with VerticalScroll(can_focus=False):
            yield Static(Text(self.question, f"bold {INK}"))
            yield OptionList(*(Option(x) for x in self.choices))

    def on_mount(self) -> None:
        self.query_one(OptionList).focus()

    @on(OptionList.OptionSelected)
    def _chosen(self, ev: OptionList.OptionSelected) -> None:
        if self.is_current:
            self.dismiss(ev.option_index)

    def action_cancel(self) -> None:
        if self.is_current:
            self.dismiss(None)
