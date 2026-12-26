"""A line chart drawn as text, for the terminal console: braille dots, two across and four down in each character.

It draws what Sigint's ``GET /ops/history`` gives for a tag. A stretch with no readings is a faint dotted line at the last one,
since that is still the last thing known, and never a line that looks like readings.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from rich.text import Text

from .console import ACCENT, BAD, DIM, WARN, Row, moment

BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
HELD, LIMIT, LINE, PAST = range(4)  # what a character shows when several are in it: the last of these
LOOK = {HELD: DIM, LIMIT: WARN, LINE: ACCENT, PAST: BAD}
NEAR = 3.0  # a limit further off than this many times what the readings span would flatten them, so it is only in words


def number(v: Any) -> str:
    """A reading in as few digits as tell it apart."""
    if not isinstance(v, (int, float)) or not math.isfinite(v):
        return "–"
    size = abs(v)
    if size and (size >= 1e6 or size < 0.001):
        return f"{v:.3g}"
    text = f"{v:,.{0 if size >= 10_000 else 1 if size >= 10 else 2 if size >= 1 else 3}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text == "-0" else text


def exact(v: float) -> str:
    """A limit or a mark on the axis, with all the digits it has."""
    return f"{v:.6g}" if v and (abs(v) >= 1e9 or abs(v) < 1e-4) else f"{v:,.6f}".rstrip("0").rstrip(".")


def onoff(row: Row) -> bool:
    """Whether a tag was only 0 or 1 in what there is of it, and has no unit, as a door's is. One with an alarm at 5 counts."""
    if row.get("unit") or any(not 0 <= x <= 1 for x in thresholds(row)):
        return False
    seen = [x for _, lo, hi, _ in row.get("drawn") or [] for x in (lo, hi)] + ([row["now"]] if row.get("now") is not None else [])
    return bool(seen) and all(x in (0, 1) for x in seen)


def past(row: Row, value: Any) -> bool:
    """Whether a value is past a limit of an alarm that goes by that value alone and applies now."""
    return value is not None and any(
        (x.get("low") is not None and value < x["low"]) or (x.get("high") is not None and value > x["high"])
        for x in row.get("limits") or [] if x.get("kind") == "limits" and not x.get("held")
    )  # fmt: skip


def _range(row: Row) -> tuple[float, float]:
    """The lowest and highest the chart shows: the readings, and the limits that are near enough."""
    seen = [float(x) for _, lo, hi, _ in row.get("drawn") or [] for x in (lo, hi)]
    if row.get("now") is not None:
        seen.append(float(row["now"]))
    if onoff(row):
        return -0.1, 1.1
    low, high = min(seen, default=0.0), max(seen, default=1.0)
    span = high - low
    near = [x for x in thresholds(row) if not span or max(low - x, x - high) <= NEAR * span]
    low, high = min([low, *near]), max([high, *near])
    pad = (high - low) * 0.06 or abs(low) * 0.02 or 1.0
    return low - pad, high + pad


def thresholds(row: Row) -> list[float]:
    return sorted({float(x[k]) for x in row.get("limits") or [] for k in ("low", "high") if x.get(k) is not None})


def gutter_of(row: Row, height: int) -> int:
    """How wide the marks at the left of :func:`chart` are, to give several charts under each other the same."""
    return max(len(m) for m in _marks(row, *_range(row), max(2, height)).values()) + 1


def chart(row: Row, since: str, until: str, width: int, height: int, gutter: int = 0, times: bool = True) -> list[Text]:
    """``height`` lines, the last of them the times, each ``width`` characters wide. Empty when there is nothing to draw. The
    marks at the left take ``gutter`` characters or more. Without ``times`` every line is the chart's."""
    start, end = moment(since), moment(until)
    if start is None or end is None or end <= start or row.get("now") is None:
        return []
    low, high = _range(row)
    rows = max(2, height - 1 if times else height)
    marks = _marks(row, low, high, rows)
    gutter = max(gutter, *(len(m) + 1 for m in marks.values()))
    w = max(8, width - gutter)
    dots, layer = [[0] * w for _ in range(rows)], [[-1] * w for _ in range(rows)]

    def y(v: float) -> int:
        return min(max(round((high - v) / (high - low) * (rows * 4 - 1)), 0), rows * 4 - 1)

    def column(x: int, a: int, b: int, what: int) -> None:
        if 0 <= x < w * 2:
            for at in range(min(a, b), max(a, b) + 1):
                dots[at // 4][x // 2] |= BITS[at % 4][x % 2]
                layer[at // 4][x // 2] = max(layer[at // 4][x // 2], what)

    for v in [] if onoff(row) else thresholds(row):
        if low <= v <= high:
            for x in range(0, w * 2, 3):
                column(x, y(v), y(v), LIMIT)

    held = LINE if onoff(row) else HELD  # a door that said nothing for an hour is as shut as it was
    points = _points(row, start, end, w * 2)
    gaps = sorted(b[0] - a[0] for a, b in zip(points, points[1:], strict=False))
    # Columns apart that are still one line: three times the usual, a sixth of the chart at most
    joined = max(min(3 * gaps[(len(gaps) - 1) // 2], w // 3), 2) if gaps else 2
    before = row.get("before")
    was = before["value"] if before else None
    last: tuple[int, float, float, float] | None = None if was is None else (-1, was, was, was)
    for x, lo, hi, end_at in [*points, (w * 2, None, None, None)]:
        if last is not None:
            at, _, _, left = last
            straight = lo is not None and at >= 0 and x - at <= joined and held is not LINE
            for between in range(at + 1, x):
                if straight and lo is not None and hi is not None:
                    v = left + ((lo + hi) / 2 - left) * (between - at) / (x - at)
                    column(between, y(v), y(v), PAST if past(row, v) else LINE)
                elif held is LINE or x - at <= joined or between % 4 == 0:
                    look = PAST if past(row, left) and (held is LINE or x - at <= joined) else LINE
                    column(between, y(left), y(left), look if held is LINE or x - at <= joined else HELD)
        if lo is None or hi is None or end_at is None:
            break
        top, bottom = y(hi), y(lo)
        if last is not None and (x - last[0] <= joined or held is LINE):  # reach the column before
            top, bottom = min(top, y(last[1])), max(bottom, y(last[2]))
        column(x, top, bottom, PAST if past(row, lo) or past(row, hi) else LINE)
        last = (x, lo, hi, end_at)

    out = []
    for i in range(rows):
        line = Text(marks.get(i, "").rjust(gutter - 1) + " ", style=DIM, no_wrap=True)
        for bits, what in zip(dots[i], layer[i], strict=True):
            line.append(chr(0x2800 + bits) if bits else " ", LOOK.get(what, ""))
        out.append(line)
    return [*out, times_of(start, end, gutter, w)] if times else out


def _points(row: Row, start: datetime, end: datetime, wide: int) -> list[tuple[int, Any, Any, Any]]:
    """The readings as the lowest, highest and last of each column of dots that has any."""
    span = (end - start).total_seconds()
    got: dict[int, tuple[float, float, float]] = {}
    for t, lo, hi, last in row.get("drawn") or []:
        if (at := moment(t)) is not None:
            x = min(max(int((at - start).total_seconds() / span * wide), 0), wide - 1)
            was = got.get(x, (lo, hi, last))
            got[x] = (min(lo, was[0]), max(hi, was[1]), last)
    return [(x, *got[x]) for x in sorted(got)]


def _marks(row: Row, low: float, high: float, rows: int) -> dict[int, str]:
    """What the lines at the left say, by line: two round numbers or more, or on and off."""

    def line(v: float) -> int:
        return min(max(round((high - v) / (high - low) * (rows * 4 - 1)), 0), rows * 4 - 1) // 4

    if onoff(row):
        off, on = row.get("states") or ("off", "on")
        return {line(1): on, line(0): off}
    raw = (high - low) / max(2, rows // 2)
    size: float = 10.0 ** math.floor(math.log10(raw))
    step = next(m * size for m in (1, 2, 2.5, 5, 10) if m * size >= raw)
    first = math.ceil(low / step)
    return {line(i * step): exact(round(i * step, 9)) for i in range(first, math.floor(high / step) + 1)} or {0: exact(high)}


HOURS: Sequence[float] = (0.25, 0.5, 1, 2, 3, 6, 12, 24, 48, 168)


def times_of(start: datetime, end: datetime, gutter: int, w: int) -> Text:
    """The line under the chart: round times on the reader's clock, as many as fit."""
    hours = (end - start).total_seconds() / 3600
    days = hours > 36
    size = 6 if days else 5
    step = next((h for h in HOURS if hours / h * (size + 3) <= w), HOURS[-1])
    cells = [" "] * w
    midnight = start.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    free = 0
    for i in range(int((hours + 25) / step) + 1):
        wall = midnight + timedelta(hours=i * step)  # what the clock says: the day it changes has 23 hours, or 25
        at = wall.astimezone()
        text = wall.strftime("%b %d" if days else "%H:%M")
        x = int((at - start).total_seconds() / 3600 / hours * w) - size // 2
        if x >= free and x + len(text) <= w:
            cells[x : x + len(text)] = text
            free = x + len(text) + 1
    return Text(" " * gutter + "".join(cells).rstrip(), style=DIM, no_wrap=True)
