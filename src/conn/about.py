"""A panel about a thing in Lattice: its readings with what each is now and what watches it, and a chart of the one that matters
(areed145/conn#137).

Sigint says what is in a thing, how each reading is watched and whether it stands out (``GET /api/trends/things``). The order, and
which is charted, is chosen here: what has an alert or is past its limit, then what moved, then what is watched. A person can
chart another, or pin some, and then the panel shows only those and says when another needs a look.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from rich.console import Group, RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from .alarm_words import upper
from .chart import chart, exact, number
from .console import ACCENT, BAD, CANVAS, DIM, GOOD, INK, PANEL, WARN, Row, Server, Unreachable, clock, dim, grid
from .layout import About, Reading
from .trend import Trend, sound

BY = {"silent": "silence", "forecast": "trend", "conditions": "part of an alarm", "detector": "detector"}
LEAST_CHART = 5  # lines, with the times
MOST_ROWS = 8  # that the panel lists above its chart
HOW = 11  # with less room than this, only the mark says whether it is watched
NOBODY = "nothing watches it"


# -- what a reading says, from Sigint's answer --
def urgent(r: Row) -> bool:
    """An alert is open about it, or it is past its limit."""
    return r.get("stands") in ("alert", "past")


def watched(r: Row) -> bool | None:
    """Whether an alarm that applies now goes by it. None when Sigint can't say."""
    by = r.get("watched")
    return None if by is None else any(not x.get("held") for x in by)


def rank(r: Row) -> int:
    return 0 if urgent(r) else 1 if r.get("stands") else 2 if watched(r) else 3


def value_text(r: Row) -> Text:
    """What it is now."""
    now = r.get("now")
    if now is None:
        return dim("no reading")
    if r.get("states"):
        says = str(r["states"][1 if now else 0])
    else:
        says = f"{number(now)} {r.get('unit') or ''}".strip()
    return Text(says, style=f"bold {BAD if urgent(r) else WARN if r.get('stands') else INK}")


def mark(r: Row) -> Text:
    """Red needs a look, yellow moved, green is watched and fine, hollow isn't watched."""
    if urgent(r) or r.get("stands"):
        return Text("●" if urgent(r) else "◆", style=BAD if urgent(r) else WARN)
    return {True: Text("●", style=GOOD), False: Text("○", style=DIM), None: Text("·", style=DIM)}[watched(r)]


def how(r: Row) -> Text:
    """How it is watched, in a few words."""
    by = r.get("watched")
    if by is None:
        return Text("")
    if not by:
        return dim("not watched")
    said: dict[str, None] = {}
    for x in by:
        late = f", not in {x['held']}" if x.get("held") else ""
        if x["by"] != "limits":
            said[BY.get(x["by"], str(x["by"])) + late] = None
            continue
        for lim in r.get("limits") or []:
            if lim.get("kind") == "limits" and lim.get("held") == x.get("held"):
                for k, word in (("low", "below"), ("high", "above")):
                    if lim.get(k) is not None and not r.get("states"):
                        said[f"{word} {exact(lim[k])}{late}"] = None
                    elif lim.get(k) is not None:
                        said[f"{r['states'][word == 'above']}{late}"] = None
    return Text(" · ".join(said), style=DIM)


def listed(about: About, rows: list[Row]) -> list[Row]:
    """The readings the panel shows, in order."""
    if not about.pins:
        return sorted(rows, key=rank)
    have = {r["tag"]: r for r in rows}
    return [have.get(t) or {"tag": t, "label": t.rpartition("/")[2], "now": None, "watched": None} for t in about.pins]


def charted(rows: list[Row], look: str | None) -> Row | None:
    """The one of :func:`listed` to draw: ``look``, which a person chose, else the first that needs a look, else the first with a
    reading."""
    first = min(rows, key=lambda r: (not urgent(r), r.get("now") is None), default=None)
    return next((r for r in rows if r["tag"] == look), first)


def lines_of(rows: list[Row], width: int, at: str | None = None) -> list[Text]:
    """Each reading as a line: its mark, name, value and how it is watched."""
    values = [value_text(r) for r in rows]
    wide = max((len(v) for v in values), default=0)
    name = min(max((len(r["label"]) for r in rows), default=0), max(10, width - wide - 5))
    says = width - wide - name - 7 >= HOW
    out = []
    for r, v in zip(rows, values, strict=True):
        here = r["tag"] == at
        label = Text(upper(r["label"]), style=INK if here else DIM, no_wrap=True)
        label.truncate(name, overflow="ellipsis", pad=True)
        line = Text.assemble(("▸" if here else " ", ACCENT), mark(r), " ", label, "  ", " " * (wide - len(v)), v)
        if says:
            line.append("  ").append_text(how(r))
        line.no_wrap = True
        line.truncate(width, overflow="ellipsis")
        out.append(line)
    return out


def state_of(thing: Row) -> str:
    """How much of a thing is watched. Of one that is too large, Sigint gives a part, and its note says so."""
    rows = thing.get("readings") or []
    if not rows or watched(rows[0]) is None:
        return ""
    n = sum(bool(watched(r)) for r in rows)
    if thing.get("note"):
        return f"{n} of the first {len(rows)} watched"
    return NOBODY if not n else "all watched" if n == len(rows) else f"{n} of {len(rows)} watched"


class AboutPanel(Trend):
    """A thing's panel. ``space`` charts its next reading and ``p`` pins the one that is charted."""

    def __init__(self, about: About) -> None:
        super().__init__(Reading("", about.name))
        self.about = about
        self.thing: Row | None = None
        self.look: str | None = None  # what a person chose to chart
        self.past: dict[str, Row] = {}  # by tag

    @property
    def key(self) -> str:
        return self.about.key

    @property
    def rows(self) -> list[Row]:
        """The pinned ones and the one a person went to, or all of them."""
        about, rows = self.about, (self.thing or {}).get("readings") or []
        if about.pins and self.look not in about.pins and any(r["tag"] == self.look for r in rows):
            about = with_pins(about, [*about.pins, self.look])
        return listed(about, rows)

    @property
    def tag(self) -> str | None:
        """What it needs the past of."""
        row = charted(self.rows, self.look)
        return str(row["tag"]) if row else None

    def take(self, thing: Row | None) -> None:
        """What Sigint says of the thing now. A reading that needs a look since is charted, whatever was before."""
        was = {r["tag"] for r in (self.thing or {}).get("readings") or [] if urgent(r)}
        self.thing = thing
        if {r["tag"] for r in self.rows if urgent(r)} - was - {self.look}:
            self.look = None

    def next(self) -> None:
        """Chart the reading after this one."""
        tags = [str(r["tag"]) for r in self.rows]
        if tags:
            self.look = tags[(tags.index(self.tag) + 1) % len(tags)] if self.tag in tags else tags[0]

    def elsewhere(self) -> list[Row]:
        """The thing's readings that need a look and aren't shown, since others are pinned."""
        shown = {r["tag"] for r in self.rows}
        return [r for r in (self.thing or {}).get("readings") or [] if urgent(r) and r["tag"] not in shown]

    def needs(self) -> str | None:
        """``alert`` or ``past`` when one of the thing's readings needs a look."""
        stands = {r.get("stands") for r in (self.thing or {}).get("readings") or []}
        return "alert" if "alert" in stands else "past" if "past" in stands else None

    def draw(self) -> None:
        w, h = self.content_size
        if self.thing is None:
            self.update(dim("reading what is in it"))
            return
        if w < 10 or h < 4:
            return
        rows, row = self.rows, charted(self.rows, self.look)
        self.border_subtitle = self._foot(row)
        if row is None:
            self.update(dim(self.thing.get("note") or "nothing in it has a reading that Sigint knows"))
            return
        out: list[RenderableType] = []
        if more := self.elsewhere():
            names = more[0]["label"] if len(more) == 1 else f"{more[0]['label']} and {len(more) - 1} more"
            says = Text(f"{upper(names)} {'needs' if len(more) == 1 else 'need'} a look", style=BAD, no_wrap=True)
            says.truncate(w, overflow="ellipsis")
            out.append(says)
        room = min(max(h - LEAST_CHART - len(out), 1), MOST_ROWS)
        shown = rows if len(rows) <= room else rows[: max(room - 1, 1)]
        if row not in shown:  # the one that is drawn is always there
            shown = [*shown[:-1], row]
        out += lines_of(shown, w, str(row["tag"]))
        if len(shown) < len(rows) and room > 1:
            out.append(dim(f"  {len(rows) - len(shown)} more"))
        out += self._chart(row, w, h - len(out))
        self.update(Group(*out))

    def _chart(self, row: Row, w: int, h: int) -> list[Text]:
        past = self.past.get(str(row["tag"]))
        if past is None:
            return [dim("reading its past")]
        known = {k: row.get(k) or past.get(k) for k in ("unit", "states")}
        return chart(past | known, *self.times, w, h) or [dim("nothing in this time")]

    def _foot(self, row: Row | None) -> Text:
        """The line under the panel: the alert on what is charted, else when it was last heard, else what is watched."""
        if row and (alert := row.get("alert")):
            return Text(f"{alert.get('summary') or 'in alarm'}, since {clock(alert.get('start'))}", style=BAD)
        self.row = row and self.past.get(str(row["tag"]))
        if row and self.row and self._quiet():
            return Text(f"since {clock(row.get('at'))}")
        pinned = "pinned, " if self.about.pins else ""
        return Text(pinned + state_of(self.thing or {}))


# -- one of them large --
@dataclass(frozen=True)
class Left:
    """What a person did in :class:`AboutLarge`."""

    pins: tuple[str, ...]
    look: str | None = None
    watch: Row | None = None


class AboutLarge(ModalScreen[Left]):
    """All of a thing's readings, with the past of the one that is highlighted."""

    DEFAULT_CSS = f"""
    AboutLarge {{ align: center middle; background: {CANVAS} 60%; }}
    AboutLarge > Vertical {{ width: 96%; height: 94%; padding: 1 2; background: {PANEL}; border: round {ACCENT};
                             border-subtitle-color: {DIM}; }}
    AboutLarge OptionList {{ height: auto; max-height: 45%; margin: 1 0; }}
    AboutLarge OptionList, AboutLarge OptionList:focus {{ padding: 0; border: none; background: {PANEL};
                                                             background-tint: transparent; }}
    AboutLarge #about-one {{ height: 1fr; }}
    """
    BINDINGS = [
        Binding("escape,q", "close", "close"),
        Binding("p,space", "pin", "pin"),
        Binding("w", "watch", "watch"),
        Binding("tab,shift+tab", "none", show=False),
    ]

    def __init__(self, server: Server, panel: AboutPanel, since: str, can_watch: bool) -> None:
        super().__init__()
        self.server, self.of, self.since, self.can_watch = server, panel, since, can_watch
        self.pins = list(panel.about.pins)
        readings = (panel.thing or {}).get("readings") or []
        known = {r["tag"] for r in readings}
        gone = [r for r in listed(panel.about, readings) if r["tag"] not in known]  # pinned, and not in the thing any more
        self.rows = [*sorted(readings, key=rank), *gone]
        self.past, self.times = {t: r for t, r in panel.past.items() if "tag" in r}, panel.times  # not one that couldn't be read
        self.why = ""  # there is no past to draw

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(Text(self.of.about.name, style=f"bold {INK}"), id="about-name")
            yield OptionList()
            yield Static(id="about-one")

    def on_mount(self) -> None:
        self._fill(next((i for i, r in enumerate(self.rows) if r["tag"] == self.of.tag), 0))
        self.query_one(OptionList).focus()

    def on_resize(self) -> None:
        self.call_after_refresh(self._fill)

    @property
    def one(self) -> Row | None:
        at = self.query_one(OptionList).highlighted
        return self.rows[at] if at is not None and at < len(self.rows) else None

    def _fill(self, at: int | None = None) -> None:
        options = self.query_one(OptionList)
        at = options.highlighted if at is None else at
        lines = lines_of(self.rows, max(self.size.width * 96 // 100 - 12, 20))
        room = "    " if any(r["tag"] in self.pins for r in self.rows) else ""
        options.clear_options()
        options.add_options([
            Option(Text.assemble(("pin " if r["tag"] in self.pins else room, ACCENT), line))
            for r, line in zip(self.rows, lines, strict=True)
        ])  # fmt: skip
        options.highlighted = at if self.rows else None
        self.draw()

    @on(OptionList.OptionHighlighted)
    def _went(self) -> None:
        self.draw()
        if (one := self.one) and one["tag"] not in self.past:
            self.read(str(one["tag"]))

    @work(exclusive=True, group="large")
    async def read(self, tag: str) -> None:
        try:
            got = sound(await self.server.get("/api/trends", tag=[tag], since=self.since))
        except Unreachable as e:
            self.why = str(e)
        except (TypeError, ValueError, KeyError, AttributeError):
            self.why = "Sigint's answer about its past makes no sense"
        else:
            self.past |= {r["tag"]: r for r in got["tags"]}
            self.times, self.why = (str(got["since"]), str(got["until"])), str(got.get("note") or "")
        self.draw()

    def draw(self) -> None:
        view, r = self.query_one("#about-one", Static), self.one
        self.query_one(Vertical).border_subtitle = self._keys()
        if r is None:
            return view.update(dim((self.of.thing or {}).get("note") or "nothing in it has a reading that Sigint knows"))
        w, h = view.content_size
        facts: list[tuple[str, RenderableType]] = [("now", value_text(r)), ("arrived", clock(r.get("at")) or "never")]
        if alert := r.get("alert"):
            says = f"{alert.get('summary') or 'in alarm'}, since {clock(alert.get('start'))}"
            facts.append(("alert", Text(says, style=BAD)))
        if move := r.get("moved"):
            facts.append(("moved", Text(f"{move['did']} at {clock(move['at'])}", style=WARN)))
        if watched(r) is not None:
            facts.append(("watched", how(r) if r["watched"] else dim("nothing watches it")))
        facts += [("alarm", str(x["summary"])) for x in r.get("limits") or [] if x.get("summary")]
        if note := (self.of.thing or {}).get("note"):
            facts.append(("more", dim(str(note))))
        facts.append(("tag", str(r["tag"])))
        past = self.past.get(str(r["tag"]))
        tall = h - len(facts) - 1
        drawn: list[Text] = []
        if past is None:
            drawn = [dim(self.why or "reading its past")]
        elif tall >= 4:
            known = {k: r.get(k) or past.get(k) for k in ("unit", "states")}
            drawn = chart(past | known, *self.times, w, tall) or [dim(self.why or "nothing in this time")]
        view.update(Group(*drawn, Text(""), grid(*facts)))

    def _keys(self) -> str:
        r = self.one
        if r is None:
            return "esc close"
        pin = "unpin" if r["tag"] in self.pins else "pin"
        watch = " · w watch it" if self._unwatched(r) else ""
        return f"enter chart it · p {pin}{watch} · esc close"

    def _unwatched(self, r: Row) -> bool:
        return self.can_watch and r.get("watched") == [] and bool(r.get("entity"))

    def _leave(self, **kw: Any) -> None:
        if self.is_current:
            self.dismiss(Left(tuple(self.pins), **kw))

    def action_close(self) -> None:
        self._leave()

    def action_none(self) -> None:
        """There is nothing else to go to."""

    @on(OptionList.OptionSelected)
    def _picked(self) -> None:
        self._leave(look=self.one and self.one["tag"])

    def action_pin(self) -> None:
        if (r := self.one) is not None:
            self.pins = pinned(self.pins, str(r["tag"]))
            self._fill()

    def action_watch(self) -> None:
        if (r := self.one) is not None and self._unwatched(r):
            space = self.of.about.namespace
            where = {"entity": r["entity"]} | ({"namespace": space} if space else {})
            self._leave(watch=r | {"where": where})


def pinned(pins: Any, tag: str) -> list[str]:
    """The pins with ``tag`` added, or taken away when it was there."""
    return [t for t in pins if t != tag] if tag in pins else [*pins, tag]


def with_pins(about: About, pins: Any) -> About:
    return replace(about, pins=tuple(pins))
