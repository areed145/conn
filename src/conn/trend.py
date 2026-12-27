"""One reading as a panel: its value now, a chart of its past, and the limits its alarms have."""

from __future__ import annotations

import math
from typing import Any

from rich.console import Group, RenderableType
from rich.text import Text
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static

from .chart import chart, exact, number, onoff, past
from .console import ACCENT, BAD, CANVAS, DIM, INK, LINE, PANEL, WARN, Row, clock, dim, grid, moment
from .layout import Reading


def value_of(r: Reading, row: Row) -> Text:
    """What it is now."""
    if row.get("now") is None:
        return dim("no reading")
    says = ("on" if row["now"] else "off") if onoff(row) else f"{number(row['now'])} {row.get('unit') or r.unit or ''}".strip()
    return Text(says, style=f"bold {BAD if past(row, row['now']) else INK}")


def limits_say(r: Reading, row: Row) -> Text:
    """Its limits in words, each once. One that the mode its site is in holds back is faint."""
    said: dict[str, str] = {}
    unit = row.get("unit") or r.unit or ""
    for x in sorted(row.get("limits") or [], key=lambda x: (x.get("kind") != "limits", bool(x.get("held")))):
        for k, word in (("low", "below"), ("high", "above")):
            if x.get(k) is None:
                continue
            what = {"forecast": "warns before it is", "conditions": "part of an alarm"}.get(str(x.get("kind")), "alarm")
            at = ("on" if word == "above" else "off") if onoff(row) else f"{word} {exact(x[k])} {unit}".strip()
            held = f", not in {x['held']}" if x.get("held") else ""
            said.setdefault(at, f"{what} {at}{held}")
    out = Text(" · ".join(said.values()), style=WARN if said else DIM, no_wrap=True, overflow="ellipsis")
    return out if said else dim("no alarm on it")


class Trend(Static, can_focus=True):
    """A reading's panel. ``Enter`` or a double click shows it large."""

    DEFAULT_CSS = f"""
    Trend {{ height: 100%; border: round {LINE}; border-title-color: {INK}; border-subtitle-color: {DIM}; padding: 0 1; }}
    Trend:focus {{ border: round {ACCENT}; }}
    """

    def __init__(self, reading: Reading) -> None:
        super().__init__()
        self.reading = reading
        self.border_title = Text(reading.name)
        self.row: Row | None = None
        self.times = ("", "")

    @property
    def key(self) -> str:
        return self.reading.key

    @property
    def tag(self) -> str | None:
        """What it needs the past of."""
        return self.reading.tag

    def needs(self) -> str | None:
        """``past`` when it is past its limit."""
        return "past" if self.row and past(self.row, self.row.get("now")) else None

    def show(self, row: Row | None, since: str, until: str) -> None:
        unit = (row or {}).get("unit") or self.reading.unit  # Sigint has none for a reading no alarm is about
        self.row, self.times = row and row | {"unit": unit}, (since, until)
        self.draw()

    def on_resize(self) -> None:
        self.draw()

    def draw(self) -> None:
        w, h = self.content_size
        if self.row is None:
            self.update(dim("reading its past"))
            return
        if w < 10 or h < 4:
            return
        head = Text.assemble(value_of(self.reading, self.row), "   ", limits_say(self.reading, self.row), no_wrap=True)
        head.truncate(w, overflow="ellipsis")
        self.border_subtitle = f"since {clock(self.row['at'])}" if self._quiet() else ""
        self.update(Group(head, *(chart(self.row, *self.times, w, h - 1) or [dim("nothing in this time")])))

    def _quiet(self) -> bool:
        """Whether its last reading is a while ago, for the time the chart shows: more than a sixth of it."""
        at, since, until = (moment(x) for x in ((self.row or {}).get("at"), *self.times))
        return bool(at and since and until and until - at > (until - since) / 6)


class Large(ModalScreen[None]):
    """One reading over the whole screen, with every limit and the alarm it is from."""

    DEFAULT_CSS = f"""
    Large {{ align: center middle; background: {CANVAS} 60%; }}
    Large > Static {{ width: 96%; height: 92%; padding: 1 2; background: {PANEL}; border: round {ACCENT}; }}
    """

    def __init__(self, panel: Trend) -> None:
        super().__init__()
        self.of = panel

    def compose(self) -> ComposeResult:
        yield Static(id="large")

    def on_resize(self) -> None:
        self.call_after_refresh(self.draw)

    def draw(self) -> None:
        view, row, r = self.query_one("#large", Static), self.of.row or {}, self.of.reading
        w, h = view.content_size
        seen = [x for _, lo, hi, _ in row.get("drawn") or [] for x in (lo, hi)]
        facts: list[tuple[str, RenderableType]] = [("now", value_of(r, row)), ("arrived", clock(row.get("at")) or "never")]
        if seen and not onoff(row):
            unit = row.get("unit") or r.unit or ""
            facts.append(("from", f"{number(min(seen))} to {number(max(seen))} {unit}".strip()))
        for x in row.get("limits") or []:
            says = str(x.get("summary") or x.get("alarm"))
            facts.append((limits_say(r, row | {"limits": [x]}).plain, says))
        facts.append(("tag", r.tag))
        tall = max(h - len(facts) - 3, 6)
        drawn = chart(row, *self.of.times, w, tall) or [dim("nothing in this time")]
        view.update(Group(Text(r.name, style=f"bold {INK}"), Text(""), *drawn, Text(""), grid(*facts)))

    def on_key(self, event: Any) -> None:
        event.stop()
        self.on_click()

    def on_click(self) -> None:
        if self.is_current:
            self.dismiss()


def sound(got: Any) -> Row:
    """Sigint's answer, when it is one that can be drawn. Raises when it isn't."""
    for r in got["tags"]:
        numbers = [r.get("now"), *(x.get(k) for x in r.get("limits") or [] for k in ("low", "high"))]
        if before := r.get("before"):
            numbers.append(before["value"])
        for _, low, high, last in r.get("drawn") or []:
            numbers += [math.nan if x is None else x for x in (low, high, last)]
        if not isinstance(r["tag"], str) or not all(x is None or isinstance(x, (int, float)) and abs(x) < 1e100 for x in numbers):
            raise TypeError("not readings")
    return dict(got)
