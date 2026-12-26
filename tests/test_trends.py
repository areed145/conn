"""The Trends tab: a chart of each reading a person picked, and a layout that is theirs."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest
from textual.events import DescendantFocus
from textual.pilot import Pilot
from textual.widgets import OptionList, Static

from conn.app import Conn, create_app
from conn.chart import chart, exact, number, onoff, past
from conn.console import Server
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.trends import KEPT, MOST, Large, Layout, Pick, Reading, Trend, TrendsPane
from conn.tui import ConnConsole

NOW = datetime(2026, 12, 26, 20, tzinfo=UTC)
SINCE = NOW - timedelta(days=1)
WARM = {"alarm": "freezer-warm", "kind": "limits", "low": None, "high": 15.0, "summary": "The freezer is warm", "held": None}


def drawn(values: dict[float, float], wide: float = 0.0) -> list[list[Any]]:
    """Readings by the hour they came at."""
    return [[(SINCE + timedelta(hours=h)).isoformat(), v - wide, v + wide, v] for h, v in values.items()]


def row(tag: str, **kw: Any) -> dict[str, Any]:
    return {"tag": tag, "unit": "°F", "now": 2.0, "at": NOW.isoformat(), "before": None, "limits": [],
            "drawn": drawn({h / 4: 2.0 + h % 5 for h in range(96)})} | kw  # fmt: skip


FREEZER, ROOM, DOOR = "lake/sensor.freezer", "lake/sensor.room", "lake/binary_sensor.door"
PAST = {
    FREEZER: row(FREEZER, now=20.0, limits=[WARM]),
    ROOM: row(ROOM, now=70.5),
    DOOR: row(DOOR, unit=None, now=0.0, before={"value": 0.0, "at": "2026-12-17T08:00:00+00:00"}, drawn=drawn({3: 1.0, 5: 0.0})),
}
READINGS = {
    "lt-1": {"name": "lake/Chest Freezer", "site": "lake", "readings": [
        {"role": "temperature", "tag": FREEZER, "unit": "°F", "now": 20.0}]},
    "lt-2": {"name": "lake/Bedroom", "site": "lake", "readings": [
        {"role": "door", "tag": DOOR, "unit": None, "now": 0.0},
        {"role": "temperature", "tag": ROOM, "unit": "°F", "now": 70.5}]},
    "lt-3": {"name": "lake/Garage", "site": "lake", "readings": []},
}  # fmt: skip


class House:
    """Sigint and Lattice with a freezer, a room and its door."""

    def __init__(self) -> None:
        self.asked: list[httpx.QueryParams] = []
        self.history: httpx.Response | None = None

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path, q = req.url.host, req.url.path, req.url.params
        if path == "/healthz":
            return httpx.Response(200, json={"ok": True})
        if (host, path) == ("sigint", "/ops/history"):
            self.asked.append(q)
            return self.history or httpx.Response(200, json={
                "since": SINCE.isoformat(), "until": NOW.isoformat(), "note": None,
                "tags": [PAST.get(t, row(t)) for t in q.get_list("tag")]})  # fmt: skip
        if (host, path) == ("sigint", "/ops/readings"):
            return httpx.Response(200, json=READINGS[q["entity"]])
        if (host, path) == ("lattice", "/api"):
            return httpx.Response(200, json={"namespaces": [{"name": "home"}]})
        if (host, path) == ("lattice", "/api/ns/home/entities"):
            return httpx.Response(
                200,
                json={
                    "entities": [
                        {"id": i, "name": x["name"], "kind": "device"}
                        for i, x in READINGS.items()
                        if q["q"].lower() in str(x["name"]).lower()
                    ]
                },
            )
        if (host, path) == ("lattice", "/api/ns/home/hierarchies/-/tree"):
            return httpx.Response(
                200, json={"roots": [{"id": "lt-1", "name": "lake/Chest Freezer", "kind": "device"}], "kind_info": {}}
            )
        return httpx.Response(200, json=[])


@pytest.fixture
def house() -> House:
    return House()


@pytest.fixture
def console(house: House, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Any]:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv(KEPT, raising=False)

    def make(
        neighbors: tuple[str, ...] = ("sigint", "lattice", "relay"), trends: Any = (), tab: str = "trends", **kw: Any
    ) -> ConnConsole:
        cfg = Config.model_validate({
            "site": "lake", "neighbors": {n: {"url": f"http://{n}"} for n in neighbors}, "trends": list(trends),
            "panels": ["hierarchy", "sites", "health"], "live": {"enabled": False}})  # fmt: skip
        app = create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(house))))
        return ConnConsole(Server("http://conn", transport=httpx.ASGITransport(app=app)), splash=False, tab=tab, **kw)

    yield make


ALL = [{"tag": FREEZER, "name": "Chest Freezer temperature"}, {"tag": ROOM, "name": "Bedroom temperature"},
       {"tag": DOOR, "name": "Bedroom door"}]  # fmt: skip


async def until(p: Pilot[Any], what: Any) -> None:
    for _ in range(400):
        if what():
            return
        await p.pause(0.03)
    raise AssertionError("it never came to be")


def names(app: ConnConsole) -> list[str]:
    return [t.reading.name for t in app.screen_stack[0].query(Trend)]


def ready(app: ConnConsole, n: int) -> Any:
    def is_so() -> bool:
        found = list(app.screen_stack[0].query(Trend))
        return len(found) == n and all(t.row is not None and "reading its past" not in says(t) for t in found)

    return is_so


def says(w: Static) -> str:
    from rich.console import Console

    con = Console(width=max(w.content_size.width, 20), color_system=None)
    with con.capture() as got:
        con.print(w.content)
    return got.get()


@pytest.mark.parametrize("size", [(140, 45), (48, 34)])
async def test_each_reading_has_its_value_its_chart_and_its_limit(console: Any, house: House, size: tuple[int, int]) -> None:
    app = console(trends=ALL)
    async with app.run_test(size=size) as p:
        await until(p, ready(app, 3))
        await until(p, lambda: "1 past its limit" in says(app.query_one("#status", Static)))
        assert len(house.asked) == 1 and house.asked[0].get_list("tag") == [FREEZER, ROOM, DOOR]
        freezer, room, door = app.query(Trend)
        assert "20 °F" in says(freezer) and "alarm above 15 °F" in says(freezer)
        assert "70.5 °F" in says(room) and "no alarm on it" in says(room)
        assert says(door).startswith("off") and " on" in says(door)
        assert all(any("\u2801" <= c <= "\u28ff" for c in says(t)) for t in app.query(Trend))
        assert all(t.region.right <= size[0] for t in app.query(Trend))
        await until(p, lambda: (freezer.region.y == room.region.y) is (size[0] > 100))  # side by side where they fit


async def test_a_reading_is_found_by_its_things_name(console: Any, tmp_path: Path) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await until(p, lambda: app.tab == "trends")
        assert "No panels yet" in says(app.query_one("#trends-empty", Static))
        await p.press("a")
        await p.press(*"bedroom")
        await until(p, lambda: isinstance(app.screen, Pick) and app.screen.query_one(OptionList).option_count == 1)
        await p.press("enter")
        await until(p, lambda: isinstance(app.focused, OptionList))
        await p.press("enter")
        await until(p, lambda: app.screen.query_one(OptionList).option_count == 2)
        await p.press("down", "enter")
        await until(p, ready(app, 1))
        assert names(app) == ["Bedroom temperature"]
        # a thing with one reading needs no second choice
        await p.press("a", *"freezer")
        await until(p, lambda: isinstance(app.screen, Pick) and app.screen.query_one(OptionList).option_count == 1)
        await p.press("down", "enter")
        await until(p, ready(app, 2))
        assert names(app)[1] == "Chest Freezer temperature"
    kept = json.loads((tmp_path / "conn" / "trends.json").read_text())["http://conn"]
    assert kept["panels"] == [[ROOM, "Bedroom temperature", "°F"], [FREEZER, "Chest Freezer temperature", "°F"]]


async def test_a_thing_with_no_reading_leaves_the_others_to_pick(console: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await until(p, lambda: app.tab == "trends")
        await p.press("a", *"garage")
        await until(p, lambda: isinstance(app.screen, Pick) and app.screen.query_one(OptionList).option_count == 1)
        await p.press("enter", "enter")
        await until(p, lambda: "Garage has no reading of its own" in says(app.screen.query_one("#says", Static)))
        assert app.screen.query_one(OptionList).option_count == 1


async def test_the_layout_is_still_there_the_next_time(console: Any) -> None:
    app = console(trends=ALL)
    async with app.run_test(size=(140, 45)) as p:
        await until(p, ready(app, 3))
        await p.press("greater_than_sign")
        await until(p, lambda: names(app)[0] == "Bedroom temperature" and ready(app, 3)())
        assert app.focused is list(app.query(Trend))[1]  # it goes with what was moved
        await p.press("right", "x")
        await until(p, ready(app, 2))
        await p.press("t")
        await until(p, lambda: app.trends.got and app.trends.chosen.span == "7D" and ready(app, 2)())
    again = console(trends=ALL)
    async with again.run_test(size=(140, 45)) as p:
        await until(p, ready(again, 2))
        assert names(again) == ["Bedroom temperature", "Chest Freezer temperature"] and again.trends.chosen.span == "7D"
        await p.press("x", "x")
        await until(p, lambda: names(again) == [])
    last = console(trends=ALL)
    async with last.run_test(size=(140, 45)) as p:
        await until(p, lambda: last.tab == "trends")
        assert names(last) == []  # taking them all away is an arrangement too


async def test_in_a_browser_the_page_keeps_it(console: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(KEPT, Layout([Reading(ROOM, "Röom, 100%")]).text())
    monkeypatch.setattr(ConnConsole, "is_web", True)
    told: list[str] = []
    monkeypatch.setattr(ConnConsole, "open_url", lambda self, url, *, new_tab=True: told.append(url))
    app = console(trends=ALL)
    async with app.run_test(size=(140, 45)) as p:
        await until(p, ready(app, 1))
        assert names(app) == ["Röom, 100%"]
        await p.press("t")
        await until(p, lambda: any(u.startswith("#keep:") for u in told))
        [kept] = [u for u in told if u.startswith("#keep:")]
        assert Layout.read(unquote(kept[6:])) == Layout([Reading(ROOM, "Röom, 100%")], "7D")
    assert not (tmp_path / "conn").exists()


async def test_a_thing_in_places_goes_to_trends(console: Any) -> None:
    app = console(tab="places")
    async with app.run_test(size=(140, 45)) as p:
        await until(p, lambda: app.tab == "places" and app.query_one("#places-rows").row_count)  # type: ignore[attr-defined]
        await p.press("c")
        await until(p, ready(app, 1))
        assert app.tab == "trends" and names(app) == ["Chest Freezer temperature"]


async def test_the_one_added_from_places_has_the_focus(console: Any) -> None:
    app = console(tab="places", trends=ALL[1:])
    async with app.run_test(size=(140, 45)) as p:
        await until(p, lambda: app.tab == "places" and app.query_one("#places-rows").row_count)  # type: ignore[attr-defined]
        await p.press("c")
        await until(p, ready(app, 3))
        await until(p, lambda: app.trends.current and app.trends.current.reading.tag == FREEZER)
        await p.pause(0.3)  # and it stays there
        assert app.trends.current.reading.tag == FREEZER


async def test_the_new_one_gets_the_focus_whatever_comes_late(console: Any, monkeypatch: Any) -> None:
    """The message that another panel had the focus can come after the new one was chosen, and then the tab is shown and asks for
    the one that has it (areed145/conn#136)."""
    fill = TrendsPane._fill

    async def late(self: TrendsPane, at: int | None = None) -> None:
        await fill(self, at)
        self.on_descendant_focus(DescendantFocus(self.panels[0]))
        self.focus_one()

    app = console(tab="places", trends=ALL[1:])
    async with app.run_test(size=(140, 45)) as p:
        await until(p, lambda: app.tab == "places" and app.query_one("#places-rows").row_count)  # type: ignore[attr-defined]
        monkeypatch.setattr(TrendsPane, "_fill", late)
        await p.press("c")
        await until(p, ready(app, 3))
        await p.pause(0.3)
        assert app.trends.current and app.trends.current.reading.tag == FREEZER


async def test_tab_moves_on_after_the_tab_was_shown_again(console: Any) -> None:
    app = console(trends=ALL)
    async with app.run_test(size=(140, 45)) as p:
        await until(p, ready(app, 3))
        app.trends.focus_one(0)
        await p.pause(0.1)
        app.trends.focus_one()  # it has it already
        await p.press("tab")
        await p.pause(0.1)
        assert app.trends.at == 1


async def test_one_large_names_the_alarm(console: Any) -> None:
    app = console(trends=ALL)
    async with app.run_test(size=(100, 40)) as p:
        await until(p, ready(app, 3))
        await p.press("enter")
        await until(p, lambda: isinstance(app.screen, Large) and "tag" in says(app.screen.query_one("#large", Static)))
        shown = says(app.screen.query_one("#large", Static))
        assert "alarm above 15 °F" in shown and "The freezer is warm" in shown and FREEZER in shown
        await p.press("q")  # any key closes it, and does nothing else
        await until(p, lambda: not isinstance(app.screen, Large))
        assert app.is_running


@pytest.mark.parametrize(("answer", "why"), [
    (httpx.Response(404, json={"detail": "Not Found"}), "too old to show the past"),
    (httpx.Response(500, text="oh no"), "sigint answered 500"),
    (httpx.Response(422, json={"detail": "24 tags over 31 days is too much"}), "24 tags over 31 days is too much"),
])  # fmt: skip
async def test_a_sigint_that_cant_say_only_empties_this_tab(console: Any, house: House, answer: httpx.Response, why: str) -> None:
    house.history = answer
    app = console(trends=ALL)
    async with app.run_test(size=(140, 45)) as p:
        await until(p, ready(app, 3))
        assert why in says(app.query_one("#status", Static))
        await p.press("1", "3")
        await until(p, lambda: app.tab == "places" and "places" in says(app.query_one("#status", Static)))
        house.history = None
        await p.press("4", "r")
        await until(p, lambda: "20 °F" in says(app.query(Trend).first()))


async def test_no_tab_without_sigint(console: Any) -> None:
    app = console(neighbors=("relay", "lattice"), tab="home")
    async with app.run_test(size=(140, 45)) as p:
        await until(
            p, lambda: bool(app.info) and len(app.tabs) == 3 and "nothing needs" in says(app.query_one("#status", Static))
        )
        assert "trends" not in app.tabs


def test_a_kept_layout_that_isnt_one_is_nothing() -> None:
    for wrong in (None, "", "[]", "7", '{"panels": 3}', '{"panels": [3]}', '{"span": "1D"}'):
        assert Layout.read(wrong) is None, wrong
    many = json.dumps({"span": ["x"], "panels": [[f"t{i}", "n"] for i in range(99)] + [["t1", "again"]]})
    got = Layout.read(many)
    assert got and len(got.panels) == MOST and got.span == "1D"


def lines(r: dict[str, Any], width: int = 60, height: int = 8) -> list[str]:
    return [x.plain for x in chart(r, SINCE.isoformat(), NOW.isoformat(), width, height)]


def test_a_gap_in_the_readings_is_a_faint_line_not_readings() -> None:
    r = row("t", drawn=drawn({h / 4: 2.0 + (h % 3) for h in range(96) if not 32 <= h < 64}))
    drawing = chart(r, SINCE.isoformat(), NOW.isoformat(), 60, 8)
    middle = {
        span.style for line in drawing[:-1] for span in line.spans if 27 <= span.start < 37 and line.plain[span.start].strip()
    }
    from conn.console import ACCENT, DIM

    assert DIM in middle and ACCENT not in middle


def test_a_door_is_on_or_off_until_it_says_otherwise() -> None:
    assert onoff(PAST[DOOR]) and not onoff(PAST[ROOM])
    drawing = lines(PAST[DOOR])
    assert drawing[0].startswith(" on") and drawing[-2].startswith("off")
    assert " " not in drawing[-2][4:12].strip()  # shut since long before


def test_a_far_limit_doesnt_flatten_the_line() -> None:
    near, far = ({**WARM, "high": high} for high in (9.0, 500.0))
    assert not any("500" in x for x in lines(row("t", limits=[far])))
    assert lines(row("t", limits=[near])) != lines(row("t"))


def test_only_an_alarm_that_applies_makes_a_value_stand_out() -> None:
    for x, is_past in (
        (WARM, True),
        (WARM | {"held": "home"}, False),
        (WARM | {"kind": "forecast"}, False),
        (WARM | {"high": 30}, False),
    ):
        assert past(row("t", limits=[x]), 20.0) is is_past


@pytest.mark.parametrize("r", [
    row("t", drawn=[], before={"value": 4.0, "at": "2026-12-01T00:00:00Z"}), row("t", drawn=drawn({0: 5.0})),
    row("t", drawn=drawn({1: 0.0, 2: 0.0}), now=0.0), row("t", drawn=drawn({h: 1e9 * h for h in range(24)})),
])  # fmt: skip
@pytest.mark.parametrize("size", [(12, 3), (60, 8), (300, 40)])
def test_a_chart_is_as_big_as_asked(r: dict[str, Any], size: tuple[int, int]) -> None:
    got = lines(r, *size)
    assert len(got) == size[1] and all(len(x) <= max(size[0], 20) for x in got)


def test_nothing_to_draw_is_no_chart() -> None:
    assert lines(row("t", now=None, drawn=[])) == []


def test_numbers_are_short() -> None:
    got = [number(x) for x in (0, -0.0, 70.456, 7.456, 0.1234, 1234.5, 2.5e9, None, float("nan"))]
    assert got == ["0", "0", "70.5", "7.46", "0.123", "1,234.5", "2.5e+09", "–", "–"]


@pytest.mark.parametrize("left", [0.0, 1.0])
def test_a_door_that_opened_and_shut_in_one_stretch_is_drawn_as_it_was_left(left: float) -> None:
    at = (SINCE + timedelta(hours=12)).isoformat()
    got = lines(row(DOOR, unit=None, now=left, before={"value": 0.0, "at": at}, drawn=[[at, 0.0, 1.0, left]]), 60, 8)
    on, off = (next(x for x in got if x.strip().startswith(name)) for name in ("on", "off"))
    assert (on[-1] != " ") is bool(left) and (off[-1] != " ") is not bool(left)


def hues(r: dict[str, Any], width: int = 60) -> list[str]:
    """What color each column of a chart is in, a letter each: a reading, one past its limit, a gap, or nothing."""
    from conn.console import ACCENT, BAD, DIM

    drawing, out = chart(r, SINCE.isoformat(), NOW.isoformat(), width, 8), []
    for x in range(4, width):
        seen = {
            str(s.style) for line in drawing[:-1] for s in line.spans if s.start <= x < s.end and line.plain[x : x + 1].strip()
        }
        out.append("P" if BAD in seen else "R" if ACCENT in seen else "g" if DIM in seen else " ")
    return out


@pytest.mark.parametrize("hours", [(0.2, 22.0), (0.2, 1.0, 22.0)])
def test_a_gap_between_two_or_three_readings_is_still_a_gap(hours: tuple[float, ...]) -> None:
    got = hues(row("t", now=20.0, limits=[WARM], drawn=drawn({h: 20.0 if h > 20 else 4.0 for h in hours})))
    middle = "".join(got[8:48])
    assert "g" in middle and "R" not in middle and "P" not in middle


def test_a_measurement_at_0_is_not_a_switch() -> None:
    still = drawn({h: 0.0 for h in range(24)})
    assert onoff(row("t", unit=None, now=0.0, drawn=still))
    assert not onoff(row("t", unit=None, now=0.0, drawn=still, limits=[WARM | {"high": 5.0}]))
    panel = Trend(Reading("t", "Pump power", "W"))
    panel.draw = lambda: None  # type: ignore[method-assign]
    panel.show(row("t", unit=None, now=0.0, drawn=still), SINCE.isoformat(), NOW.isoformat())
    assert panel.row and not onoff(panel.row)


def test_a_limit_has_all_its_digits() -> None:
    assert [exact(x) for x in (1013.5, 29.25, 0.0, -10.0, 100000.0, 0.05)] == ["1,013.5", "29.25", "0", "-10", "100,000", "0.05"]


def test_the_times_are_the_clocks_when_it_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "America/Chicago")
    time.tzset()
    try:
        spring = ["2026-03-07T20:00:00+00:00", "2026-03-08T20:00:00+00:00"]  # 14:00 to 15:00, 23 hours of clock in 24
        drawing = chart(row("t", drawn=[[spring[0], 1.0, 1.0, 1.0]]), *spring, 100, 8)
        noon = drawing[-1].plain.index("12:00") + 2
        width = len(drawing[0].plain)
        assert abs(noon - (width - 3 / 24 * (width - 4))) <= 2  # three hours before the end
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_reading_every_five_minutes_has_no_gaps_in_an_hour() -> None:
    from conn.console import DIM

    each = [[(NOW - timedelta(minutes=m)).isoformat(), 4.0, 4.0, 4.0] for m in range(58, -1, -5)]
    for width in range(40, 120, 7):
        drawing = chart(row("t", drawn=each), (NOW - timedelta(hours=1)).isoformat(), NOW.isoformat(), width, 8)
        dots = [line.plain[s.start] for line in drawing[:-1] for s in line.spans if str(s.style) == DIM and s.start > 4]
        assert not any("\u2800" < c < "\u2900" for c in dots)


async def test_a_key_that_comes_twice_at_once(console: Any) -> None:
    app = console(trends=ALL)
    async with app.run_test(size=(140, 45)) as p:
        await until(p, ready(app, 3))
        first = app.query(Trend).first()
        for _ in range(2):  # before anything is drawn again
            app.trends.action_shift(1)
        await until(p, lambda: names(app)[2] == "Chest Freezer temperature" and ready(app, 3)())
        assert not first.is_attached
        for _ in range(2):
            app.trends.action_remove()
        await until(p, ready(app, 2))
        assert len(app.trends.chosen.panels) == 2


async def test_what_a_change_cut_short_is_still_read(console: Any, house: House) -> None:
    app = console(trends=ALL)
    async with app.run_test(size=(140, 45)) as p:
        await until(p, ready(app, 3))
        app.trends.action_span()
        app.trends.action_shift(1)
        assert "reading the last week" in app.trends.says()[0]
        await until(p, lambda: app.trends.asked[1] == "7D" and ready(app, 3)())
        assert house.asked[-1]["since"] == "7D"


async def test_an_answer_that_is_none_is_said(console: Any, house: House) -> None:
    app = console(trends=ALL)
    for odd in (
        [],
        {},
        {"tags": [{"tag": FREEZER, "now": 1.0, "drawn": [["2026-12-26T00:00:00Z", 1.0, 1.0]]}]},
        {"tags": [{"now": "x"}]},
        {"tags": [{"tag": FREEZER, "drawn": [["2026-12-26T00:00:00Z", None, None, None]]}]},
    ):
        house.history = httpx.Response(200, json=odd)
        app = console(trends=ALL)
        async with app.run_test(size=(140, 45)) as p:
            await until(p, lambda app=app: bool(app.trends and app.trends.error))
            assert "makes no sense" in app.trends.error
            asked = len(house.asked)
            await app.trends.read()  # not again at once
            assert len(house.asked) == asked


async def test_a_name_with_brackets_or_odd_spaces_is_kept_and_shown(console: Any) -> None:
    app = console(trends=[{"tag": ROOM, "name": "Tank [A]\u00a0[/b]"}])
    async with app.run_test(size=(140, 45)) as p:
        await until(p, ready(app, 1))
        assert app.query_one(Trend)._border_title.plain == "Tank [A]\u00a0[/b]"
        assert app.trends.chosen.text().isprintable()
        assert Layout.read(app.trends.chosen.text()) == app.trends.chosen
