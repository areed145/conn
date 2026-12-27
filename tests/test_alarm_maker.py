"""The terminal's form to make an alarm or change one, on the screen (areed145/conn#119). What it saves, and in what order, is in
test_alarm_draft.py."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from textual.pilot import Pilot
from textual.widgets import Button, Input, Label, OptionList, Select, SelectionList, Static

from conn import alarm_draft as D
from conn.actions import DRAFTING
from conn.alarm_draft import Unsaved
from conn.alarm_maker import Maker, Tried, modes_for, tried_view
from conn.alarm_parts import Condition, steps_of
from conn.alarm_seer import Describe, from_seer
from conn.app import Conn, create_app
from conn.console import Server, Unreachable
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.trends import Pick
from conn.tui import ConnConsole

from .test_alarm_draft import same
from .test_alarms import JOINED, KEPT, RULE, needs_node, row, seers
from .test_alarms_tab import Pieces, go_to, says, until

FREEZER = {
    "entity": "lt-7", "name": "lake/Chest Freezer", "site": "lake", "namespace": "home", "tag_scheme": "ha",
    "role_attribute": "role",
    "readings": [{"tag": "sensor.freezer", "role": "temperature", "unit": "°F", "now": 3.2, "steps": False},
                 {"tag": "binary_sensor.lid", "role": "lid", "unit": None, "now": 0, "steps": True}],
}  # fmt: skip
WEEK = {
    "since": "2026-12-19T00:00:00+00:00", "until": "2026-12-26T00:00:00+00:00", "priority": "high",
    "times": [{"start": "2026-12-21T03:00:00+00:00", "end": "2026-12-21T04:00:00+00:00"}],
    "readings": {"unit": "°F", "count": 90,
                 "drawn": [["2026-12-20T00:00:00+00:00", 1, 4, 2], ["2026-12-21T03:00:00+00:00", 9, 14, 11]]},
}  # fmt: skip


class Making(Pieces):
    """The pieces, with a freezer to watch. ``week`` is what an alarm would have done, ``saved`` what Sigint has of one."""

    def __init__(self) -> None:
        super().__init__()
        self.week: Any = WEEK
        self.tried: list[Any] = []
        self.has: Any = KEPT  # what Sigint has as door-open
        self.things: list[dict[str, Any]] = []
        self.seer: Any = None  # what Seer answers to a sentence

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path = f"{r.url.host}{r.url.path}"
        if path == "sigint/ops/alarms/try":
            self.tried.append(httpx.Response(200, content=r.content).json())
            return self.week if isinstance(self.week, httpx.Response) else httpx.Response(200, json=self.week)
        if path == "seer/drafts/alarm":
            self.asked = httpx.Response(200, content=r.content).json()
            return self.seer if isinstance(self.seer, httpx.Response) else httpx.Response(200, json=self.seer)
        if path == "sigint/ops/readings":
            tag = r.url.params["entity"].removeprefix("ha=").removeprefix("lt-")
            some = [x for x in FREEZER["readings"] if x["tag"] == tag]  # type: ignore[index]
            of_one = {"entity": f"lt-{tag}", "name": "lake/Chest Freezer", "readings": some}
            return httpx.Response(200, json=FREEZER | (of_one if some else {}))
        if r.method == "GET":
            one = {
                "lattice/api": {"namespaces": [{"name": "home"}]},
                "lattice/api/ns/home/entities": {"entities": [{"id": "lt-7", "name": "lake/Chest Freezer", "kind": "device"}]},
                "dispatch/api/triggers": [{"name": "sigint-alarms", "process": "alarm", "to": "on-call",
                                           "when": {"kind": "alarm"}}],
                "dispatch/api/on-call": [{"role": "on-call", "people": ["kate"]}, {"role": "ops", "people": ["sam"]},
                                         {"role": "gone", "people": []}],
                "sigint/ops/modes": [{"site": "lake", "mode": "home", "modes": ["home", "away"]}],
                "sigint/ops/modes/things": self.things,
                "sigint/ops/alarms/door-open": self.has, "dispatch/api/recipients/door-open": RULE,
            }  # fmt: skip
            if path in one:
                return httpx.Response(200, json=one[path])
            if path.startswith(("sigint/ops/alarms/", "dispatch/api/recipients/")):
                return httpx.Response(404, json={"detail": "no such alarm"})
        return super().__call__(r)

    @property
    def kept(self) -> list[tuple[str, str]]:
        return [(m, path) for m, path, q, _ in self.calls if "dry_run" not in q]


@pytest.fixture
def pieces() -> Making:
    return Making()


@pytest.fixture
def console(pieces: Making) -> Iterator[Any]:
    def make(seer: bool = False, **kw: Any) -> ConnConsole:
        there = ("lattice", "sigint", "dispatch", "relay", *(["seer"] if seer else []))
        cfg = Config.model_validate({
            "site": "lake", "viewer": "adam", "panels": ["alerts", "health"], "live": {"enabled": False},
            "neighbors": {n: {"url": f"http://{n}"} for n in there},
        })  # fmt: skip
        app = create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(pieces))))
        return ConnConsole(Server("http://conn", transport=httpx.ASGITransport(app=app)), splash=False, tab="alarms", **kw)

    yield make


async def start(p: Pilot[Any], app: ConnConsole, reading: int = 0) -> Maker:
    """From the list to the form of a new alarm on one of the freezer's readings."""
    await until(p, lambda: app.screen_stack[0].query("#alarms-rows"))
    await until(p, lambda: app.check_action("new_alarm", ()))
    await p.press("n")
    await until(p, lambda: isinstance(app.screen, Pick))
    await p.press(*"freezer")
    await until(p, lambda: app.screen.query_one(OptionList).option_count == 1)
    await p.press("enter", "enter")  # to the list, and the first in it
    await until(p, lambda: app.screen.query_one(OptionList).option_count == 2)
    app.screen.query_one(OptionList).highlighted = reading
    await p.press("enter")
    return await the_form(p, app)


async def the_form(p: Pilot[Any], app: ConnConsole) -> Maker:
    await until(p, lambda: isinstance(app.screen, Maker) and app.screen.is_mounted)
    await p.pause(0.05)
    assert isinstance(app.screen, Maker)
    return app.screen


async def above_ten(p: Pilot[Any], form: Maker) -> None:
    form.query_one("#kind", Select).value = "above"
    form.query_one("#limit", Input).value = "10"
    form.query_one("#response", Input).value = "Shut the lid"
    await p.pause(0.05)


def told(app: ConnConsole) -> list[str]:
    return [str(n.message) for n in app._notifications]


@pytest.mark.parametrize("size", [(120, 45), (48, 34)])
async def test_one_is_made_tried_and_turned_on(console: Any, pieces: Making, size: tuple[int, int]) -> None:
    app = console()
    async with app.run_test(size=size) as p:
        form = await start(p, app)
        assert "3.2 °F now" in says(app, ".title")
        await above_ten(p, form)
        words = "Chest Freezer temperature: above 10 °F for 10 minutes"  # the form's own, until a person has theirs
        assert form.query_one("#summary", Input).value == words
        form.query_one("#modes", SelectionList).select("away")
        form.query_one("#to", Select).value = "ops"
        await p.pause(0.05)
        form.query_one("#limit").focus()
        await p.press("enter")
        await until(p, lambda: isinstance(app.screen, Tried) and "week" in says(app, "#tried"))
        page = says(app, "#tried")
        for x in ("Above 10 °F for 10 minutes", "Pages ops", "gone off once this week", "it will only go off in away"):
            assert x in page, x
        assert pieces.kept == []  # nothing is saved before it was seen
        for b in app.screen.query(Button):  # none is cut off on a phone
            b.scroll_visible(animate=False)
            await p.pause(0.02)
            assert app.screen.region.contains_region(b.region), b.id
        assert app.focused and app.focused.id == "on"
        await p.press("enter")
        await until(p, lambda: "it's on" in told(app))
    assert pieces.tried[0]["limit"] == {"high": 10.0, "on_delay": "10min"} and pieces.tried[0]["modes"] == ["away"]
    sent = [(path.split("/")[0], body) for _, path, q, body in pieces.calls if "dry_run" not in q]
    assert [who for who, _ in sent] == ["dispatch", "sigint"]  # who hears is there before it can go off
    assert sent[0][1]["to"] == "ops" and "stage" not in sent[1][1] and sent[1][1]["entity"] == "lt-sensor.freezer"
    assert not app.making


async def test_what_is_missing_is_asked_for_and_nothing_is_sent(console: Any, pieces: Making) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await start(p, app)
        assert not form.query_one("#quiet-row").display and "One quiet page" in says(app, "#how")  # nothing says what to do
        for wrong in ("", "cold", "5,5"):
            form.query_one("#why").scroll_visible()
            form.why("")
            form.query_one("#limit", Input).value = wrong
            form.query_one("#limit").focus()
            await p.press("enter")
            await until(p, lambda: "Give it as a number" in says(app, "#why"))
    assert pieces.calls == [] and pieces.tried == []


async def test_a_lid_has_no_limit(console: Any, pieces: Making) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await start(p, app, reading=1)
        assert [x for _, x in form.query_one("#kind", Select)._options] == ["on", "off", "silent"]
        assert form.query_one("#kind", Select).value == "on" and not form.query_one("#limit-row").display
        assert "off or shut now" in says(app, ".title")
        form.query_one("#kind", Select).value = "silent"
        await until(p, lambda: "For at least" in str(form.query_one("#lasting-says").render()))  # type: ignore[attr-defined]
        assert form.draft["lasting"] == "6h"  # how long it may say nothing isn't how long it may be open


@pytest.mark.parametrize("week", [httpx.Response(503, json={"detail": "no past here"}), WEEK | {"times": WEEK["times"] * 9}])
async def test_enter_starts_a_trial_when_the_past_says_no_yes(console: Any, pieces: Making, week: Any) -> None:
    pieces.week = week
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await above_ten(p, await start(p, app))
        await p.press("enter") if isinstance(app.focused, Input) else app.screen.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried) and says(app, "#tried").strip())
        assert ("couldn't be tried: " in says(app, "#tried")) or ("more than once a day" in says(app, "#tried"))
        await until(p, lambda: app.focused is not None and app.focused.id == "trial")
        await p.press("enter")
        await until(p, lambda: "on trial: nobody is told" in told(app))
    last = pieces.calls[-1][3]
    assert last["stage"] == "trial" and last["trial_until"]


async def test_a_refusal_keeps_what_was_filled_in(console: Any, pieces: Making) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await start(p, app)
        await above_ten(p, form)
        form.query_one("#later", Button).press()
        await until(p, lambda: "draft saved" in told(app))
        path, draft = next((path, body) for _, path, _, body in pieces.calls if path.startswith("sigint"))
        assert draft["stage"] == "draft" and draft["limit"]["high"] == 10
        pieces.calls.clear()
        form = await start(p, app)
        await above_ten(p, form)
        pieces.no[path] = httpx.Response(422, json={"detail": "no such role"})
        form.query_one("#later", Button).press()
        await until(p, lambda: "no such role" in says(app, "#why"))
        assert app.screen is form and form.query_one("#response", Input).value == "Shut the lid"
        pieces.no.clear()
        form.query_one("#later", Button).press()
        await until(p, lambda: app.screen is not form)


async def test_one_left_half_made_goes_on_where_it_was(console: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await above_ten(p, await start(p, app))
        await p.press("escape")
        await until(p, lambda: "n in Alarms goes on where you left it" in told(app))
        await p.press("n")
        form = await the_form(p, app)
        assert [form.query_one(x, Input).value for x in ("#limit", "#response")] == ["10", "Shut the lid"]
        assert form.query_one("#kind", Select).value == "above"


async def test_one_that_is_on_is_changed(console: Any, pieces: Making) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Front door open")
        await p.press("e")
        form = await the_form(p, app)
        assert "Change alarm" in says(app, ".title") and not form.query("#later")  # as a draft it would fall silent
        assert form.query_one("#to", Select).value == "owner"  # nobody holds it now, and it stays
        form.query_one("#lasting", Select).value = "30min"
        await p.pause(0.05)
        form.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried))
        await until(p, lambda: [b.id for b in app.screen.query(Button)] == ["on", "back"])
        await p.press("escape")  # to change some more
        await until(p, lambda: app.screen is form)
        form.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried))
        await until(p, lambda: app.focused is not None and app.focused.id == "on")
        await p.press("enter")
        await until(p, lambda: "saved" in told(app))
    sent = [(path, q, body) for _, path, q, body in pieces.calls if path == "sigint/ops/alarms/door-open"]
    assert sent[-1][1]["version"] == "2" and sent[-1][2]["limit"] == {"high": 0.5, "holds": True, "on_delay": "30min"}


DRAFT = {
    "id": "door-open", "version": 4, "stage": "draft", "status": "draft", "name": None, "unit": None,
    "entity": None, "site": None,
    "alarm": {"entity": "lt-sensor.freezer", "namespace": "home", "role": "temperature", "stage": "draft", "severity": "major",
              "limit": {"high": 10, "on_delay": "10min"}, "summary": "Chest Freezer temperature: above 10 °F for 10 minutes"},
}  # fmt: skip


async def change(p: Pilot[Any], app: ConnConsole) -> Maker:
    await go_to(p, app, "Front door open")
    await p.press("e")
    return await the_form(p, app)


async def test_a_kind_there_and_back_gives_the_time_it_had(console: Any, pieces: Making) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await start(p, app)
        kind, lasting = form.query_one("#kind", Select), form.query_one("#lasting", Select)
        for pick, time in (("falling", "2D"), ("silent", "1D")):
            kind.value = pick
            await p.pause(0.05)
            lasting.value = time
            await p.pause(0.05)
        for pick, time in (("falling", "2D"), ("above", "10min"), ("silent", "1D"), ("rising", "2D")):
            kind.value = pick
            await p.pause(0.05)
            assert (lasting.value, form.draft["lasting"]) == (time, time), pick


async def test_a_things_own_modes_are_offered_apart_from_its_sites(console: Any, pieces: Making) -> None:
    pieces.things = [{"entity": "lt-sensor.freezer", "site": "lake", "mode": "defrost", "modes": ["cold", "defrost"]}]
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await start(p, app)
        own, site = form.query_one("#own-modes", SelectionList), form.query_one("#modes", SelectionList)
        site.select("away")
        await p.pause(0.05)
        assert form.draft["modes"] == ["away"]
        own.select("cold")  # both at once would hold nothing back
        await p.pause(0.05)
        assert form.draft["modes"] == ["cold"] and site.selected == []
        own.select("defrost")
        await p.pause(0.05)
        assert form.draft["modes"] == ["cold", "defrost"]
        own.deselect_all()
        await p.pause(0.05)
        assert form.draft["modes"] == []


async def test_a_sensor_is_offered_the_modes_of_what_it_is_part_of(console: Any, pieces: Making) -> None:
    pieces.things = [{"entity": "lt-gl12", "name": "lake/GL-12", "mode": "workover", "modes": ["producing", "workover"]}]
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await start(p, app)
        assert form.query_one("#own-modes", SelectionList).option_count == 2
        assert any("Only in these modes of GL-12" in str(x.render()) for x in form.query(Label))


async def test_an_alarm_on_a_place_is_offered_the_places_modes() -> None:
    asked: list[dict[str, Any]] = []

    class Asked:
        async def get(self, path: str, **q: Any) -> Any:
            asked.append(q)
            own = {"entity": "lt-nursery", "name": "lake/Nursery", "modes": ["nap", "awake"]}
            return [own] if path == "/api/modes/things" else [{"site": "lake", "modes": ["home", "away"]}]

    room = {"place": "ha_area=lake/nursery"}
    d = {"site": "lake", "watch": room, "was": room | {"namespace": "home", "role": "temperature"}}
    got = await modes_for(Asked(), d)  # type: ignore[arg-type]
    assert got == {"own": ["nap", "awake"], "whose": "lake/Nursery", "site": ["home", "away"]}
    assert asked[-1] == {"entity": "ha_area=lake/nursery", "namespace": "home"}


async def test_a_draft_is_finished_with_its_name_unit_and_modes(console: Any, pieces: Making) -> None:
    """Sigint doesn't say what a draft watches. Its words still follow the limit, or the page would tell of the old one."""
    pieces.has = DRAFT
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await change(p, app)
        assert "Finish alarm" in says(app, ".title") and "Chest Freezer" in says(app, ".title")
        assert form.draft["site"] == "lake" and form.query("#modes") and not form.query("#own-modes")
        assert "°F" in str(form.query_one("#limit-says").render())  # type: ignore[attr-defined]
        form.query_one("#limit", Input).value = "20"
        await p.pause(0.05)
        assert form.query_one("#summary", Input).value == "Chest Freezer temperature: above 20 °F for 10 minutes"


@pytest.mark.parametrize("odd", [{"limit": 5}, {"summary": 5}, {"limit": {"high": [1]}}, {"limit": {"high": 1, "on_delay": 5}}])
async def test_a_draft_that_makes_no_sense_is_refused(console: Any, pieces: Making, odd: dict[str, Any]) -> None:
    pieces.has = DRAFT | {"alarm": DRAFT["alarm"] | odd}  # type: ignore[operator]
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Front door open")
        await p.press("e")
        await until(p, lambda: any("more than this form" in x for x in told(app)))


async def test_a_draft_without_a_limit_counts_after_ten_minutes(console: Any, pieces: Making) -> None:
    pieces.has = DRAFT | {"alarm": {k: x for k, x in DRAFT["alarm"].items() if k != "limit"}}  # type: ignore[attr-defined]
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await change(p, app)
        form.query_one("#kind", Select).value = "above"
        await p.pause(0.05)
        assert form.query_one("#lasting", Select).value == "10min" == form.draft["lasting"]


async def test_nothing_changes_while_it_is_tried_or_saved(console: Any, pieces: Making, monkeypatch: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await change(p, app)
        go, act = asyncio.Event(), app.server.act

        async def slow(action: str, target: str | None, fields: Any) -> Any:
            await go.wait()
            return await act(action, target, fields)

        monkeypatch.setattr(app.server, "act", slow)
        form.query_one("#response").focus()
        await p.press("enter")
        await until(p, lambda: "trying it" in says(app, "#why"))
        await p.press("x", "enter", "escape")
        assert app.screen is form and form.draft["response"] == "Close it" and len(pieces.tried) == 1
        go.set()
        await until(p, lambda: isinstance(app.screen, Tried) and app.focused is not None)
        go.clear()
        await p.press("enter")
        await until(p, lambda: "saving" in says(app, "#why"))
        await p.press("x", "enter", "escape", "enter")  # a second one would stop the first half way
        go.set()
        await until(p, lambda: "saved" in told(app))
    assert sorted(path for _, path in pieces.kept) == ["dispatch/api/recipients/door-open", "sigint/ops/alarms/door-open"]


async def test_a_change_saved_in_part_can_go_on(console: Any, pieces: Making) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await change(p, app)
        form.query_one("#to", Select).value = "ops"
        form.query_one("#response", Input).value = "Close it now"
        await p.pause(0.05)
        form.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried) and app.focused is not None)
        pieces.no["sigint/ops/alarms/door-open"] = httpx.Response(503, json={"detail": "busy"})
        await p.press("enter")
        await until(p, lambda: app.screen is form and not form.busy and says(app, "#why").strip())
        assert form.draft["tries"]
        await p.press("escape")
        await until(p, lambda: any("only in part" in x for x in told(app)))
        await p.press("e")
        again = await the_form(p, app)
        assert again.query_one("#response", Input).value == "Close it now" and again.draft is form.draft


async def test_a_change_that_someone_overtook_is_read_again(console: Any, pieces: Making, monkeypatch: Any) -> None:
    app = console()

    async def overtaken(*_: Any) -> Any:
        raise Unsaved("Someone else changed this alarm since", moved=True)

    async with app.run_test(size=(120, 45)) as p:
        form = await change(p, app)
        form.draft["tries"] = [{"open": True}]
        monkeypatch.setattr("conn.alarm_maker.D.turn_on", overtaken)
        form.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried) and app.focused is not None)
        await p.press("enter")
        await until(p, lambda: app.screen is form and "Someone else" in says(app, "#why") and not form.busy)
        await p.press("escape")
        await until(p, lambda: len(app.screen_stack) == 1)
        assert app.partly == {}  # or e would only ever open the one that can't be saved
        await p.press("e")
        assert not (await the_form(p, app)).draft.get("tries")


async def test_an_untried_change_is_not_saved_by_enter(console: Any, pieces: Making) -> None:
    pieces.week = httpx.Response(503, json={"detail": "no past here"})
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        form = await change(p, app)
        form.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried) and app.focused is not None and app.focused.id == "back")


async def test_one_that_says_more_than_the_form_is_left_alone(console: Any, monkeypatch: Any) -> None:
    app = console()
    more = KEPT | {"alarm": JOINED | {"conditions": {"not": JOINED["conditions"]["all"][0]}}}  # type: ignore[index]
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Front door open")
        get = app.server.get

        async def other(path: str, **kw: Any) -> Any:
            return {"alarm": more, "rule": RULE, "errors": {}} if path.endswith("door-open") else await get(path, **kw)

        monkeypatch.setattr(app.server, "get", other)
        await p.press("e")
        await until(p, lambda: any("more than this form" in x for x in told(app)))
        assert len(app.screen_stack) == 1


async def test_a_console_that_only_looks_makes_none(console: Any) -> None:
    app = console(read_only=True)
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Front door open")
        await p.press("n")
        await p.pause(0.1)
        assert len(app.screen_stack) == 1 and not app.check_action("new_alarm", ())


# -- several conditions (areed145/conn#140) --
LID = {"entity": "lt-binary_sensor.lid", "role": "lid"}


def drawn(app: ConnConsole, form: Maker, at: str) -> bool:
    """Whether the form is all there again after a change to its conditions: the last thing it does is to go to a line."""
    return app.screen is form and not form.redrawing and app.focused is not None and app.focused.id == at


async def add_the_lid(p: Pilot[Any], app: ConnConsole, form: Maker) -> Condition:
    form.query_one("#also", Button).press()
    await until(p, lambda: isinstance(app.screen, Pick))
    await p.press(*"freezer")
    await until(p, lambda: app.screen.query_one(OptionList).option_count == 1)
    await p.press("enter", "enter")
    await until(p, lambda: app.screen.query_one(OptionList).option_count == 2)
    app.screen.query_one(OptionList).highlighted = 1
    await p.press("enter")
    await until(p, lambda: isinstance(app.screen, Condition) and app.screen.query("#lasting #label"))
    await p.pause(0.05)
    assert isinstance(app.screen, Condition)
    return app.screen


@pytest.mark.parametrize("size", [(120, 50), (46, 40)])
async def test_a_condition_is_added_changed_and_left_out(console: Any, pieces: Making, size: tuple[int, int]) -> None:
    app = console()
    async with app.run_test(size=size) as p:
        form = await start(p, app)
        await above_ten(p, form)
        one = await add_the_lid(p, app, form)
        assert not one.query_one("#limit-row").display and one.m["kind"] == "on"  # a lid has no limit
        one.query_one("#not", Select).value = True
        await p.pause(0.05)
        one.query_one("#done", Button).press()
        await until(p, lambda: drawn(app, form, "also"))
        assert str(form.query_one("#more-0", Button).label) == "Unless Chest Freezer lid on or open ›"
        above = {"entity": "lt-sensor.freezer", "role": "temperature", "high": 10, "on_delay": "10min"}
        lid = LID | {"high": 0.5, "holds": True}
        assert D.alarm_of(form.draft)["conditions"] == {"all": [above, {"not": lid}]}
        assert "A number counts for 2" in says(app, "#joined")  # hours; on its own it stands until the next
        assert form.query_one("#limit", Input).value == "10" and form.query_one("#response", Input).value == "Shut the lid"
        assert not {"silent", "rising"} & {v for _, v in form.query_one("#kind", Select)._options}  # alone only
        # any of them, and for a while
        form.query_one("#join", Select).value = "any"
        await until(p, lambda: "Or not" in str(form.query_one("#more-0", Button).label))
        form.query_one("#more-0", Button).press()
        await until(p, lambda: isinstance(app.screen, Condition) and app.screen.query("#lasting #label"))
        await p.pause(0.05)
        app.screen.query_one("#not", Select).value = False
        app.screen.query_one("#lasting", Select).value = "30min"
        await p.pause(0.05)
        app.screen.query_one("#done", Button).press()
        await until(p, lambda: drawn(app, form, "more-0"))
        assert "30 min" in str(form.query_one("#more-0", Button).label)
        assert D.alarm_of(form.draft)["conditions"] == {"any": [above, lid | {"on_delay": "30min"}]}
        # it is tried and turned on as that
        form.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried))
        assert pieces.tried[-1]["conditions"]["any"][1] == lid | {"on_delay": "30min"}
        await p.press("escape")
        await until(p, lambda: app.screen is form)
        # and left out, it is one on the reading again
        form.query_one("#more-0", Button).press()
        await until(p, lambda: isinstance(app.screen, Condition) and app.screen.query("#drop"))
        app.screen.query_one("#drop", Button).press()
        await until(p, lambda: drawn(app, form, "also"))
        assert not form.query("#more-0")
        alarm = D.alarm_of(form.draft)
        assert "conditions" not in alarm
        assert alarm["limit"] == {"high": 10, "on_delay": "10min"} and alarm["role"] == "temperature"


async def test_a_condition_without_its_limit_isnt_taken_and_a_cancelled_one_changes_nothing(console: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        form = await start(p, app)
        await above_ten(p, form)
        before = json.dumps(form.draft)
        one = await add_the_lid(p, app, form)
        one.m |= {"kind": "below"}
        one.query_one("#done", Button).press()
        await p.pause(0.05)
        assert app.screen is one and "What is the limit?" in str(one.query_one("#why", Static).content)
        await p.press("escape")
        await until(p, lambda: app.screen is form)
        assert json.dumps(form.draft) == before


# -- Seer's draft --
async def described(p: Pilot[Any], app: ConnConsole) -> None:
    await until(p, lambda: app.screen_stack[0].query("#alarms-rows"))
    await until(p, lambda: app.check_action("describe_alarm", ()))
    await p.press("d")
    await until(p, lambda: isinstance(app.screen, Describe))
    await p.press(*"too warm", "enter")


SEERS = {
    "id": "door-open", "text": "too warm", "alarm": {"summary": "Porch warm", "response": "Open a window"},
    "left_out": "after dark",
    "conditions": [row("above", None, "45min", "limit") | {"reading": {
        "entity": "lt-7", "namespace": "home", "role": "temperature", "name": "lake/Porch", "unit": "°F", "steps": False}}],
    "missing": ["limit", "severity", "modes"], "guessed": ["response"],
}  # fmt: skip


@pytest.mark.parametrize("level", ["severity", "consequence_level"])  # what Seer calls how bad it is, now and later
async def test_seers_draft_opens_in_the_form_with_its_marks(console: Any, pieces: Making, level: str) -> None:
    pieces.seer = SEERS | {"missing": ["limit", level, "modes"]}
    app = console(seer=True)
    async with app.run_test(size=(120, 60)) as p:
        await described(p, app)
        form = await the_form(p, app)
        assert pieces.asked == {"text": "too warm"}

        def marks() -> dict[str, str]:
            return {str(x.id): str(x.content) for x in form.query(Static) if str(x.id).endswith("-mark") and x.display}

        unsaid = dict.fromkeys(("limit-mark", "modes-mark", "severity-mark"), "not said")
        assert marks() == unsaid | {"response-mark": "Seer's guess"}
        everything = " ".join(str(x.content) for x in form.query(Static))
        assert "Seer filled this in" in everything and "Not in the alarm: after dark" in everything
        form.query_one("#limit", Input).value = "90"
        form.query_one("#severity", Select).value = "minor"
        form.query_one("#response", Input).value = "Open two windows"
        await p.pause(0.05)
        assert marks() == {"modes-mark": "not said"}
        form.query_one("#modes", SelectionList).select("home")
        await p.pause(0.05)
        assert marks() == {} and D.alarm_of(form.draft)["limit"] == {"high": 90, "on_delay": "45min"}
        form.query_one("#try", Button).press()
        await until(p, lambda: isinstance(app.screen, Tried) and app.screen.query("#on"))
        await p.pause(0.1)
        assert isinstance(app.screen, Tried)
        shown = tried_view(app.screen.draft, app.screen.got, app.screen.no, app.screen.mind, 80)
        assert "Not in the alarm: after dark" in "".join(str(x) for x in shown.renderables)  # type: ignore[attr-defined]
        app.screen.query_one("#on", Button).press()
        await until(p, lambda: ("PUT", "sigint/ops/alarms/door-open") in pieces.kept)  # the same draft, finished
        await until(p, lambda: len(app.screen_stack) == 1 and told(app))


async def test_what_seer_found_nothing_to_watch_for_is_picked(console: Any, pieces: Making) -> None:
    one = row("above", 200, None, "reading", "minutes") | {"reading": None}
    pieces.seer = SEERS | {"id": None, "conditions": [one]}
    app = console(seer=True)
    async with app.run_test(size=(120, 60)) as p:
        await described(p, app)
        await until(p, lambda: isinstance(app.screen, Pick))
        await p.press("escape")  # and it is still there
        await until(p, lambda: app.making)
        form = await start(p, app)
        d = form.draft
        assert (d["kind"], d["limit"], d["lasting"], d["role"]) == ("above", "200", "0min", "temperature")
        assert D.mark_of(d, "limit") == "Seer's guess" and D.mark_of(d, "kind") == ""  # Seer didn't know the unit


async def test_a_seer_that_is_away_says_so_and_keeps_the_sentence(console: Any, pieces: Making) -> None:
    pieces.seer = httpx.Response(503, json={"detail": "no model"})
    app = console(seer=True)
    async with app.run_test(size=(120, 50)) as p:
        await described(p, app)
        await until(p, lambda: "no model" in str(app.screen.query_one("#why", Static).content))
        assert app.screen.query_one("#text", Input).value == "too warm"
        pieces.seer = {"id": "door-open", "alarm": []}
        await p.press("enter")
        await until(p, lambda: "in the list of alarms" in str(app.screen.query_one("#why", Static).content))


async def test_without_seer_there_is_nothing_to_describe_it_to(console: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        await until(p, lambda: app.check_action("new_alarm", ()))
        assert not app.check_action("describe_alarm", ())


@needs_node
@pytest.mark.parametrize("said", [
    SEERS,
    SEERS | {"conditions": [row("on", None, "10min"), row("above", None, "30min", "limit"), row("above", 5, None, "minutes")],
             "missing": ["limit", "minutes", "modes"], "alarm": {"conditions": {"any": []}, "modes": ["away"]}},
    SEERS | {"id": None, "conditions": [row("silent", None, None, "reading") | {"reading": None}]},
])  # fmt: skip
async def test_seers_draft_is_the_one_the_phone_has(said: dict[str, Any]) -> None:
    class Page:
        async def get(self, path: str, **_: Any) -> Any:
            return {"alarm": {"id": "a", "version": 1}} if path.startswith("/api/alarms/") else {"site": "lake"}

    ours, theirs = await from_seer(Page(), said), seers(said)["d"]  # type: ignore[arg-type]

    def plain(d: Any) -> Any:  # whether it is on or off is worked out later there
        d = same(d)
        for x in (d, *d["more"]):
            x.pop("steps", None)
        return d

    assert plain(ours) == plain(theirs)


async def test_a_draft_of_seers_is_kept_beside_one_that_was_left_until_it_is_over(console: Any, pieces: Making) -> None:
    pieces.seer = SEERS
    app = console(seer=True)
    async with app.run_test(size=(120, 60)) as p:
        mine = await start(p, app)
        mine.query_one("#response", Input).value = "Mine"
        await p.pause(0.05)
        await p.press("escape")
        await until(p, lambda: len(app.screen_stack) == 1 and app.making)
        pieces.has = KEPT | {"version": 3}
        await described(p, app)
        form = await the_form(p, app)
        form.query_one("#limit", Input).value = "90"
        await p.pause(0.05)
        await p.press("escape")
        await until(p, lambda: len(app.screen_stack) == 1 and len(app.making) == 2)
        await p.press("n")
        again = await the_form(p, app)
        assert again.draft["limit"] == "90" and again.draft["seer"]
        await p.press("escape")
        await until(p, lambda: len(app.screen_stack) == 1)
        # somebody finished it in the list
        pieces.has = KEPT | {"version": 4}
        await p.press("n")
        assert (await the_form(p, app)).query_one("#response", Input).value == "Mine"


async def test_seers_draft_outlives_a_form_that_couldnt_open(console: Any, pieces: Making, monkeypatch: Any) -> None:
    pieces.seer = SEERS

    async def away(*_: Any) -> Any:
        raise Unreachable("Sigint is away")

    app = console(seer=True)
    async with app.run_test(size=(120, 60)) as p:
        with monkeypatch.context() as m:
            m.setattr("conn.alarm_maker.modes_for", away)
            await described(p, app)
            await until(p, lambda: "Sigint is away" in told(app))
        await p.press("n")
        assert (await the_form(p, app)).draft["seer"]["text"] == "too warm"


async def test_a_screen_over_it_doesnt_lose_what_seer_answers(console: Any, pieces: Making, monkeypatch: Any) -> None:
    pieces.seer = SEERS
    app, answers = console(seer=True), asyncio.Event()

    async def slow(server: Any, v: Any) -> Any:
        await answers.wait()
        return await from_seer(server, v)

    monkeypatch.setattr("conn.alarm_seer.from_seer", slow)
    async with app.run_test(size=(120, 60)) as p:
        await described(p, app)
        app.action_help()
        await until(p, lambda: len(app.screen_stack) == 3)
        answers.set()
        await p.pause(0.2)
        await p.press("escape")
        assert (await the_form(p, app)).draft["seer"]


async def test_seer_has_as_long_as_conn_gives_it(monkeypatch: Any) -> None:
    given = {}

    async def call(self: Any, method: str, path: str, *, json: Any, timeout: float) -> Any:
        given[json["action"]] = timeout

    monkeypatch.setattr(Server, "_call", call)
    for action in ("draft_alarm", "save_alarm"):
        await Server("http://conn").act(action, None, {})
    assert given["draft_alarm"] > DRAFTING > given["save_alarm"]


def test_a_condition_that_is_perhaps_on_or_off_offers_both() -> None:
    assert steps_of({"kind": "above", "steps": None}) is None  # Seer called a door a number
    assert steps_of({"kind": "above"}) is False and steps_of({"kind": "on"}) is True  # an alarm that Sigint has doesn't say
