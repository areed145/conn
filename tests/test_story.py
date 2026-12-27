"""The screen that explains an alarm: what moved, and what moved first (areed145/conn#147)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from textual.pilot import Pilot
from textual.widgets import OptionList, Static

from conn.app import Conn, create_app
from conn.chart import chart, gutter_of
from conn.console import Server, moment
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.story import Story, Which, band, drawing, head_of, marks, rooms, spell
from conn.trends import Pick
from conn.tui import Ask, ConnConsole

NOW = datetime(2026, 12, 26, 16, tzinfo=UTC)
SINCE = NOW - timedelta(hours=8)
TEMP, POWER, DOOR, HUMID = "lake/sensor.temp", "lake/sensor.power", "lake/binary_sensor.door", "lake/sensor.humidity"


def at(h: float) -> str:
    return (SINCE + timedelta(hours=h)).isoformat()


def track(tag: str, label: str, values: Callable[[float], float], why: str = "same", because: str = "same thing", **kw: Any
          ) -> dict[str, Any]:  # fmt: skip
    hours = [i / 10 for i in range(81)]
    return {"kind": "reading", "tag": tag, "label": label, "entity": "lt-1", "thing": "Freezer", "role": label, "unit": "°F",
            "why": why, "because": because, "watched": False, "states": None, "limits": [], "before": None, "moved": None,
            "now": values(8), "at": at(8), "drawn": [[at(h), values(h), values(h), values(h)] for h in hours]} | kw  # fmt: skip


def event(n: int, h: float, what: str, until: float | None = None) -> dict[str, Any]:
    end = None if until is None else at(until)
    return {"n": n, "at": at(h), "until": end, "kind": "moved", "what": what, "tag": None, "event": None}


def moved(h: float) -> dict[str, Any]:
    return {"at": at(h), "until": None, "way": "down", "did": "went to 0"}


LIMIT = {"alarm": "freezer-warm", "kind": "limits", "low": None, "high": 15.0, "summary": "It is warm", "held": None}
STORY: dict[str, Any] = {
    "event": "ev1", "asset": "freezer", "entity": "lt-1", "name": "Freezer", "namespace": "home",
    "place": "Garage", "state": "open", "start": at(6.6), "end": None, "since": SINCE.isoformat(), "until": NOW.isoformat(),
    "says": "The power went to 0 first. The temperature followed.",
    "tracks": [
        track(TEMP, "temperature", lambda h: 0.0 if h < 3 else (h - 3) * 4.2, "alarm", "in alarm", limits=[LIMIT], watched=True),
        track(POWER, "power", lambda h: 0.0 if h > 2.6 else 118.0, unit="W", moved=moved(2.6)),
        track(DOOR, "Garage Door", lambda h: float(1.9 < h < 2.2), "place", "also in Garage", unit=None, states=["shut", "open"],
              entity="lt-2", moved=moved(2)),
    ],
    "events": [event(1, 2, "Garage Door opened", 2.2), event(2, 2.6, "the power went to 0"), event(3, 6.6, "this alarm began")],
    "others": [{"tag": HUMID, "label": "Garage Humidity", "because": "also in Garage", "unit": "%", "watched": False,
                "moved": None, "readings": True}],
    "notes": [],
}  # fmt: skip
WELLS = {
    "kind": "band", "label": "6 × casing p", "role": "casing_p", "unit": "psi", "why": "dependent", "because": "depends on GLC-B",
    "rows": [track(f"GL-{i}.p", f"GL-{i} casing p", lambda h, i=i: 970.0 if h < 3 + i / 2 else 900.0, "dependent",  # type: ignore[misc]
                   "depends on GLC-B", thing=f"GL-{i}", limits=[LIMIT | {"low": 920.0, "high": None}], moved=moved(3 + i / 2))
             for i in range(6)],
}  # fmt: skip


def lines(texts: list[Any]) -> str:
    return "\n".join(t.plain for t in texts)


# -- drawing --
def test_every_track_is_on_the_same_time_axis():
    got = drawing(STORY, 60, 30)
    text = lines(got)
    assert 28 <= len(got) <= 30 and "▲ Temperature  33.6" not in text and "▲ Temperature  21 °F  alarm above 15 °F" in text
    assert "Power  0 W  not watched" in text and "Garage Door  shut  also in Garage  not watched" in text
    assert "\nopen" in text and "\nshut" in text and all(t.cell_len <= 60 for t in got)
    # the power's fall and the 2 above it are in the same column
    gutter = max(gutter_of(t, h) for t, h in zip(STORY["tracks"], rooms(STORY["tracks"], 28), strict=True))
    fall = gutter + int(2.6 / 8 * (60 - gutter))
    assert got[0].plain[fall] == "2"
    power = next(i for i, t in enumerate(got) if t.plain.startswith("  Power"))
    assert max(len(t.plain.rstrip()) for t in got[power + 1 : power + 4]) - 1 in range(fall - 1, fall + 2)


def test_a_chart_without_times_is_as_tall_as_it_is_asked_to_be():
    t = STORY["tracks"][0]
    assert len(chart(t, STORY["since"], STORY["until"], 40, 6, 8, times=False)) == 6
    assert len(chart(t, STORY["since"], STORY["until"], 40, 6)) == 6


def test_moments_that_are_close_share_a_mark():
    since, until = moment(STORY["since"]), moment(STORY["until"])
    assert since and until
    got = marks([event(i, h, "x") for i, h in enumerate((1, 4, 4.05, 4.1, 7.99), 1)], since, until, 5, 40)
    assert got.plain == " " * 5 + " " * 5 + "1" + " " * 14 + "2-4" + " " * 16 + "5"


def test_a_band_has_a_row_for_each_and_says_how_many_more():
    since, until = moment(STORY["since"]), moment(STORY["until"])
    assert since and until
    got = [t.plain for t in band(WELLS, since, until, 6, 16, 4)]
    assert got[0].startswith("GL-0  ·····")
    assert [x[:4] for x in got[:4]] == ["GL-0", "GL-1", "GL-2", "GL-3"] and got[4].strip() == "2 more" and len(got) == 5
    assert all(a.index("█") <= b.index("█") for a, b in zip(got[:3], got[1:4], strict=True))  # they fell one after another
    story = STORY | {"tracks": [STORY["tracks"][0], WELLS]}
    assert "more" not in lines(drawing(story, 60, 40)) and "more" in lines(drawing(story, 60, 14))


def test_one_with_nothing_to_draw_says_so():
    none = STORY["tracks"][0] | {"drawn": [], "now": None, "at": None}
    text = lines(drawing(STORY | {"tracks": [none]}, 50, 20))
    assert "no reading" in text and "no readings" in text
    assert drawing(STORY | {"tracks": []}, 50, 20) == []


def test_how_long_it_lasted():
    assert spell(event(1, 2, "x", 2.2)) == "for 12 min" and spell(event(1, 2, "x", 4)) == "for 2 h"
    assert spell(event(1, 2, "x", 4.5)) == "for 2 h 30 min" and spell(event(1, 2, "x")) == ""


def test_a_band_says_what_its_marks_mean():
    assert lines(head_of(WELLS, 90)) == "  6 × casing p  depends on GLC-B  ▒ moved  █ past its limit"
    pumps = WELLS | {"rows": [r | {"limits": []} for r in WELLS["rows"]]}
    assert lines(head_of(pumps, 90)) == "  6 × casing p  depends on GLC-B"


def test_what_does_not_fit_over_a_track_goes_on_a_line_under_it():
    assert lines(head_of(STORY["tracks"][2], 43)) == "  Garage Door  shut  also in Garage\n  not watched"
    assert lines(head_of(WELLS, 43)) == "  6 × casing p  depends on GLC-B\n  ▒ moved  █ past its limit"
    assert 24 <= len(drawing(STORY, 43, 30)) <= 30


def test_marks_at_the_right_edge_do_not_run_together():
    since, until = moment(STORY["since"]), moment(STORY["until"])
    assert since and until
    got = marks([event(i, h, "x") for i, h in enumerate((7.21, 7.61, 7.62), 1)], since, until, 0, 40)
    assert got.plain.strip() == "1-3" and len(got.plain) <= 40
    got = marks([event(i, h, "x") for i, h in ((9, 7.6), (10, 7.99))], since, until, 0, 40)
    assert got.plain.strip() == "9-10"


# -- on the screen --
ALERT: dict[str, Any] = {
    "id": "m1", "kind": "sigint.alert.opened", "time": at(6.7), "source": {"site": "lake"}, "entities": ["lt-1"],
    "data": {"alert_id": "ev1", "summary": "Freezer is warm", "started": at(6.6), "priority": "high"}}  # fmt: skip


class Pieces:
    """Sigint with a story, and Dispatch with the case it opened."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, list[str]]] = []
        self.story: httpx.Response | None = None
        self.looked: dict[str, str] = {}
        self.messages: list[dict[str, Any]] = [ALERT]
        self.broken = False
        self.more: list[dict[str, Any]] = []  # other open cases
        self.alerts: list[dict[str, Any]] = [
            {"id": "ev0", "joined": "grouped", "state": "open"}, {"id": "ev1", "joined": "opened", "state": "open"}]  # fmt: skip
        self.case = {"id": "case_1", "title": "Freezer is warm", "state": "open", "triage": "pending", "priority": "high",
                     "tasks": [], "opened": at(6.6)}  # fmt: skip

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if path == "/healthz":
            return httpx.Response(200, json={"ok": True})
        if host == "sigint" and path.endswith("/story"):
            self.asked.append((path, req.url.params.get_list("add")))
            return self.story or httpx.Response(200, json=STORY)
        if (host, path) == ("sigint", "/ops/readings"):
            self.looked = dict(req.url.params)
            r = {"role": "power", "tag": POWER, "unit": "W", "now": 0.0, "steps": False}
            return httpx.Response(200, json={
                "entity": req.url.params["entity"], "name": "lake/Freezer", "namespace": "home", "tag_scheme": "ha_entity",
                "role_attribute": "device_class", "site": "lake", "readings": [r], "note": None})  # fmt: skip
        if (host, path) == ("relay", "/api/messages"):
            return httpx.Response(200, json=self.messages)
        if host == "dispatch" and path == "/cases":
            triage = req.url.params.get("triage")
            return httpx.Response(200, json=[*self.more, self.case] if triage in (None, "pending") else [])
        if host == "dispatch" and path == "/cases/case_1" and self.broken:
            return httpx.Response(500)
        if host == "dispatch" and path == "/cases/case_1":
            return httpx.Response(200, json=self.case | {"alerts": self.alerts, "facts": [], "steps": []})
        return httpx.Response(200, json=[])


@pytest.fixture
def pieces() -> Pieces:
    return Pieces()


@pytest.fixture
def console(pieces: Pieces) -> Callable[..., ConnConsole]:
    def make(tab: str = "alerts", neighbors: tuple[str, ...] = ("relay", "sigint", "dispatch")) -> ConnConsole:
        cfg = Config.model_validate({
            "site": "lake", "viewer": "adam", "neighbors": {n: {"url": f"http://{n}"} for n in neighbors},
            "panels": ["alerts", "triage", "cases"], "live": {"enabled": False}})  # fmt: skip
        app = create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(pieces))))
        return ConnConsole(Server("http://conn", transport=httpx.ASGITransport(app=app)), splash=False, tab=tab)

    return make


async def until(p: Pilot[Any], ready: Callable[[], Any]) -> None:
    for _ in range(100):
        await p.pause(0.02)
        if ready():
            return
    raise AssertionError("it never came")


def shown(app: ConnConsole) -> str:
    from rich.console import Console

    screen = app.screen
    assert isinstance(screen, Story)
    c = Console(width=screen.query_one("#story", Static).content_size.width or 80, record=True, file=open("/dev/null", "w"))
    c.print(screen.query_one("#story", Static).content)
    return c.export_text()


def detail(app: ConnConsole, name: str) -> str:
    from rich.console import Console

    c = Console(width=100, record=True, file=open("/dev/null", "w"))
    c.print(app.query_one(f"#{name}-detail", Static).content)
    return c.export_text()


async def opened(p: Pilot[Any], app: ConnConsole) -> Story:
    await until(p, lambda: app._line() is not None)
    await p.press("y")
    await until(p, lambda: isinstance(app.screen, Story) and (app.screen.story or app.screen.wrong))
    assert isinstance(app.screen, Story)
    await p.pause(0.05)
    return app.screen


@pytest.mark.parametrize("size", [(48, 44), (120, 40)])
async def test_y_on_an_alert_explains_it(console, pieces, size):
    app = console()
    async with app.run_test(size=size) as p:
        story = await opened(p, app)
        text = shown(app)
        assert "▲ Freezer is warm" in text and "The power went to 0 first." in text and "2  " in text
        assert "for 12 min" in " ".join(text.split())  # the day is beside the time from the next day on, and the line can wrap
        assert pieces.asked == [("/ops/events/ev1/story", [])]
        assert story.check_action("accept", ()) is False  # an alert isn't accepted: its case is
        await p.press("escape")
        await p.pause()
        assert not isinstance(app.screen, Story)


async def test_an_alert_shows_its_case_and_o_goes_to_it(console, pieces):
    pieces.case |= {"site": "lake", "data": {"_alerts": {"ev1": "open"}}}
    other = pieces.case | {"id": "case_0", "title": "Another", "data": {}}
    pieces.more = [other]
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        await until(p, lambda: app._line() is not None and app._case_line())
        await until(p, lambda: "Its case" in detail(app, "alerts"))
        await p.press("o")
        await until(p, lambda: app.tab == "cases")
        await p.pause(0.1)
        assert app._line().row["id"] == "case_1"


async def test_what_an_alert_set_off_unfolds_and_leads_to_a_case_of_its_own(console, pieces):
    """Somebody declined the trip: Dispatch opened a new case for the wells, and the old one still lists them."""
    trip = {"id": "m0", "kind": "sigint.alert.opened", "time": at(6.8), "source": {"site": "lake"}, "entities": ["lt-0"],
            "data": {"alert_id": "ev0", "summary": "Compressor tripped", "started": at(6.8)}}  # fmt: skip
    well = {"consequence_of": "ev0", "response": "Close the well"}
    pieces.messages = [trip, ALERT | {"data": ALERT["data"] | well}]
    pieces.case |= {"site": "lake", "data": {"_alerts": {"ev1": "open"}}}
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        await until(p, lambda: app._line() is not None and app._case_line())
        await until(p, lambda: "on another case" in detail(app, "alerts"))
        assert app._table("alerts").row_count == 1
        assert app.check_action("fold", (False,)) and not app.check_action("fold", (True,))
        await p.press("right", "down")
        await until(p, lambda: app._line().row.get("under") and "Its case" in detail(app, "alerts"))
        assert "Close the well" in detail(app, "alerts")
        assert str(app._table("alerts").get_row_at(1)[0]) == "    Freezer is warm"  # what is under it is seen to be
        assert app.check_action("fold", (True,)) and not app.check_action("fold", (False,))
        await p.press("y")
        await until(p, lambda: isinstance(app.screen, Story) and app.screen.story)
        assert pieces.asked[-1][0] == "/ops/events/ev1/story"
        await p.press("escape")
        await p.pause()
        await p.press("left")
        await p.pause(0.05)
        assert app._table("alerts").row_count == 1 and app._line().row["alert_id"] == "ev0"
        await p.press("enter")
        await p.pause(0.05)
        assert app._table("alerts").row_count == 2


async def test_an_alert_that_cleared_says_so_though_its_case_cant_be_read(console, pieces):
    pieces.case |= {"site": "lake", "data": {"_alerts": {"ev1": "open"}}}
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        await until(p, lambda: app._line() is not None and "Its case" in detail(app, "alerts"))
        assert not app.check_action("fold", (False,))  # it set nothing off
        pieces.broken = True
        pieces.messages = [ALERT, ALERT | {"id": "m2", "kind": "sigint.alert.closed", "time": at(6.9),
                                           "data": {"alert_id": "ev1", "ended": at(6.9)}}]  # fmt: skip
        await p.press("r")
        await until(p, lambda: "cleared" in detail(app, "alerts"))


async def test_a_second_key_does_not_close_what_is_under_it(console, pieces):
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        story = await opened(p, app)
        await p.press("plus", "plus", "w")
        await until(p, lambda: isinstance(app.screen, Which))
        await p.pause(0.1)
        assert len(app.screen_stack) == 3
        which = app.screen
        which.action_cancel(), which.action_cancel()
        await p.pause(0.1)
        assert app.screen is story
        story.action_back(), story.action_back()
        await p.pause(0.1)
        assert len(app.screen_stack) == 1


async def test_an_alert_of_a_site_that_went_quiet_may_be_over(console, pieces):
    pieces.story = httpx.Response(200, json=STORY | {"state": "stale"})
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        await opened(p, app)
        assert "its readings stopped, so it may be over" in shown(app)


async def test_a_case_goes_by_the_alarm_that_opened_it_and_can_be_accepted(console, pieces):
    app = console("cases")
    async with app.run_test(size=(120, 40)) as p:
        story = await opened(p, app)
        assert pieces.asked[0][0] == "/ops/events/ev1/story" and story.check_action("accept", ())
        await p.press("a")
        await until(p, lambda: isinstance(app.screen, Ask))
        assert "Accept this case" in app.screen.question


async def test_a_case_that_no_alarm_opened_says_so(console, pieces):
    pieces.alerts = []
    app = console("cases")
    async with app.run_test(size=(120, 40)) as p:
        story = await opened(p, app)
        assert "no alarm of Sigint's opened this" in story.wrong and pieces.asked == []


async def test_a_reading_is_added_and_taken_out(console, pieces):
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        await opened(p, app)
        await p.press("plus")
        await until(p, lambda: isinstance(app.screen, Which))
        assert app.screen.query_one(OptionList).option_count == 2
        await p.press("enter")
        await until(p, lambda: len(pieces.asked) == 2)
        assert pieces.asked[-1][1] == [HUMID]
        await until(p, lambda: isinstance(app.screen, Story))
        await p.press("minus")
        await until(p, lambda: len(pieces.asked) == 3)
        assert pieces.asked[-1][1] == []
        await p.press("plus")
        await until(p, lambda: isinstance(app.screen, Which))
        await p.press("end", "enter")
        await until(p, lambda: isinstance(app.screen, Pick))


async def test_w_starts_an_alarm_on_a_reading_that_nothing_watches(console, pieces, monkeypatch):
    seen: list[Any] = []

    async def new_draft(server: Any, tag: str, where: dict[str, Any]) -> Any:
        from conn.console import Unreachable

        seen.append((tag, where["entity"], pieces.looked))
        raise Unreachable("enough")

    monkeypatch.setattr("conn.alarm_maker.new_draft", new_draft)
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        await opened(p, app)
        await p.press("w")
        await until(p, lambda: isinstance(app.screen, Which))  # the power, or the door
        await p.press("enter")
        await until(p, lambda: seen)
        assert seen == [(POWER, "lt-1", {"entity": "lt-1", "namespace": "home"})]


async def test_what_was_drawn_stays_when_sigint_goes_away(console, pieces):
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        story = await opened(p, app)
        pieces.story = httpx.Response(503, json={"detail": "others are reading the past just now: try again in a minute"})
        await p.press("r")
        await until(p, lambda: story.wrong)
        await p.pause(0.05)
        assert "others are reading" in shown(app) and "The power went to 0 first." in shown(app)


@pytest.mark.parametrize(
    ("detail", "says"), [("Not Found", "too old to explain an alarm"), ("no event 'ev1'", "doesn't know this alarm")]
)
async def test_an_older_sigint_or_another_sites_alarm(console, pieces, detail, says):
    pieces.story = httpx.Response(404, json={"detail": detail})
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        assert says in (await opened(p, app)).wrong


async def test_without_sigint_there_is_no_such_key(console):
    app = console(neighbors=("relay", "dispatch"))
    async with app.run_test(size=(120, 40)) as p:
        await until(p, lambda: app._line() is not None)
        assert app.check_action("explain", ()) is False
        await p.press("question_mark")
        await p.pause()
        assert "what moved around the alarm" not in str(app.screen.query_one(Static).content)


async def test_an_alarm_left_half_filled_in_outlives_one_made_from_here(console, pieces, monkeypatch):
    async def new_draft(server: Any, tag: str, where: dict[str, Any]) -> Any:
        return {"tag": tag}

    async def modes_for(server: Any, draft: Any) -> Any:
        return {"own": [], "site": []}

    class Maker(Which):
        def __init__(self, server: Any, draft: Any, hears: Any, modes: Any) -> None:
            super().__init__("the form", [])

    monkeypatch.setattr("conn.alarm_maker.new_draft", new_draft)
    monkeypatch.setattr("conn.alarm_maker.modes_for", modes_for)
    monkeypatch.setattr("conn.alarm_maker.Maker", Maker)
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        for before in ([], [{"tag": "mine"}]):  # what was left half made before is there still
            app.making = list(before)
            await opened(p, app)
            await p.press("w")
            await until(p, lambda: isinstance(app.screen, Which))
            await p.press("enter")
            await until(p, lambda: isinstance(app.screen, Maker))
            await p.press("escape")
            await until(p, lambda: len(app.screen_stack) == 1)
            await p.pause(0.05)
            assert [d["tag"] for d in app.making] == [*(d["tag"] for d in before), POWER]
