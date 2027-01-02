"""How cases are worked, in the terminal (areed145/conn#120): the phone's words, and every change goes into Dispatch's draft."""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from textual.pilot import Pilot
from textual.widgets import DataTable, Input, OptionList, Select

from conn import workflows as F
from conn.app import Conn, create_app
from conn.console import Server, Unreachable
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.tui import Ask, ConnConsole

from .test_alarms import needs_node
from .test_alarms_tab import says, until
from .test_standing import js

LOOK = {"name": "look", "title": "Look at the alert", "role": "ops", "sla": "4h", "escalate_to": "eng"}
FIX = {"name": "fix_it", "agent": "seer", "sla": "45m", "form": {"type": "object"}, "decision": {"options": ["a"]}}
TELL = {"name": "tell", "title": "Tell the owner", "person": "kate", "role": None}
STARTS = {"trigger": "t", "queue": None, "triage": True, "timed": None, "alarms": None}
HOUSE: dict[str, Any] = {
    "name": "house-alarm", "description": "Look, then fix", "close_on": ["cleared"], "steps": [LOOK, FIX, TELL],
    "can_change": True, "version": 1, "started_by": [], "changed": None, "draft": None,
}  # fmt: skip


def draft(steps: list[Any], **kw: Any) -> dict[str, Any]:
    d = {"steps": steps, "at": "2026-12-26T10:00:00+00:00", "by": "agent:seer", "problems": [], "warnings": []}
    return HOUSE | {"draft": d | kw}


NEW = {"name": "check", "title": "Check the house", "sla": "30m"}
PROCESSES = [
    HOUSE, HOUSE | {"started_by": [STARTS]}, HOUSE | {"started_by": [STARTS | {"timed": []}]},
    HOUSE | {"started_by": [STARTS | {"timed": ["tell"], "alarms": ["room-cold", "door_open"]}]},
    HOUSE | {"started_by": [STARTS | {"alarms": ["room-cold"]}, STARTS | {"triage": False}]},
    HOUSE | {"steps": [{"name": "a"}, {"name": "b"}, {"name": "c", "sla": "1h"}], "started_by": [STARTS]},
    draft([FIX, LOOK, TELL]), draft([LOOK, NEW, FIX]), draft([LOOK | {"sla": "1h"}, {"name": "tell", "title": "Tell the owner",
          "person": "kate", "form": None, "sla": ""}]), draft([NEW]), draft([TELL, FIX, LOOK]),
]  # fmt: skip


@needs_node
def test_a_workflow_reads_the_same_on_the_phone() -> None:
    page = """((p) => { const steps = draftSteps(p), was = new Map(p.steps.map(s => [s.name, flat(s)])), now = new Set(steps.map(s => s.name));
      const before = (rows, s, both) => rows.slice(0, rows.findIndex(x => x.name === s.name)).map(x => x.name).filter(n => both.has(n)).sort().join("\\n");
      const fresh = s => !p.draft ? "" : !was.has(s.name) ? "new" : was.get(s.name) !== flat(s) ? "changed" : before(p.steps, s, now) !== before(steps, s, was) ? "moved" : "";
      return [opensIt(p), spoken(p.name), steps.map((s, i) => [titleOf(s), whoSays(p, s, i), timeSays(p, s), lateSays(p, s), fresh(s)])]; })"""  # noqa: E501
    theirs = js(f"{json.dumps(PROCESSES)}.map{page}")
    for p, their in zip(PROCESSES, theirs, strict=True):
        ours = [[F.title_of(s), F.who_says(p, s, i), F.time_says(p, s), F.late_says(p, s), mark]
                for (i, s), mark in zip(enumerate(F.steps_of(p)), F.marks(p), strict=True)]  # fmt: skip
        assert [F.opens_it(p), F.spoken(p["name"]), ours] == their


def test_a_step_that_asks_helm_says_so_and_where_a_no_leads() -> None:
    asks = {"action": "climate.set_temperature", "otherwise": "visit"}
    heat = {"name": "heat", "role": "ops", "command": asks}
    p: dict[str, Any] = {"started_by": [], "steps": [heat, {"name": "visit", "title": "Drive out"}]}
    said = F.step_says(p, 0).plain
    assert "asks Helm for climate.set_temperature" in said and "Refused, or not seen to work: goes to Drive out" in said
    del asks["otherwise"]
    assert "a person does it by hand" in F.step_says(p, 0).plain and "Refused" not in F.step_says(p, 1).plain


def test_a_step_keeps_what_the_form_does_not_show() -> None:
    got = F.filled(HOUSE, FIX, "Fix it", "role:ops", "1h", "")
    assert got == {"name": "fix_it", "form": FIX["form"], "decision": FIX["decision"], "role": "ops", "sla": "1h"}
    assert F.filled(HOUSE, LOOK, "Look again", "", "", "eng") == {"name": "look", "title": "Look again", "escalate_to": "eng"}
    assert F.filled(HOUSE, None, "Tell", "person:sam", "", "") == {"title": "Tell", "person": "sam", "name": "tell-2"}


@needs_node
def test_a_new_step_among_teams_side_by_side_joins_the_one_before_it() -> None:
    """areed145/relay#579: without a branch it would part them, and Dispatch would wait for one team before it asks the other."""
    steps = [LOOK, FIX | {"branch": "heat"}, TELL | {"branch": "owner"}, {"name": "close"}]
    p = HOUSE | {"steps": steps}
    want = ["", "", "heat", "", ""]  # after the last of them, a step waits for all
    assert [F.branch_at(steps, i) for i in range(5)] == want
    assert js(f"[0, 1, 2, 3, 4].map(i => branchAt({json.dumps(steps)}, i))") == want
    assert F.filled(p, None, "Tell", "", "", "", 2)["branch"] == "heat"
    assert "branch" not in F.filled(p, None, "Tell", "", "", "", 3)
    assert F.filled(p, steps[1], "Fix it", "role:ops", "", "", 1)["branch"] == "heat"
    assert "at the same time as others, in “Heat”" in F.step_says(p, 1).plain
    assert "at the same time" not in F.step_says(p, 3).plain
    assert "at the same time as others, in “Heat”" in js(
        f"(processLink => stepCard({json.dumps(p)}, {json.dumps(steps[1])}, 1, ''))(() => '')")


# -- on the screen --
class Dispatch:
    """A Dispatch that keeps one workflow's draft as the real one does."""

    def __init__(self) -> None:
        self.p = copy.deepcopy(HOUSE)
        self.sent: list[tuple[str, dict[str, str], Any]] = []
        self.no: list[Any] = []  # what comes back in place of an answer
        self.lose = False  # whether the next change is kept and its answer lost
        self.problems: list[str] = []
        self.warnings: list[str] = []

    def keep(self, steps: list[Any]) -> None:
        d = draft(steps, by="adam", problems=self.problems, warnings=self.warnings)["draft"]
        self.p |= {"version": self.p["version"] + 1, "draft": d}

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path, q = r.url.path, dict(r.url.params)
        if r.method == "GET":
            case = {"id": "c1", "title": "Kitchen is cold", "process": "house-alarm", "priority": "high", "state": "open",
                    "tasks": []}  # fmt: skip
            rows = {"/api/processes": [self.p, HOUSE | {"name": "other"}], "/api/processes/house-alarm": self.p,
                    "/api/processes/other": HOUSE | {"name": "other"}, "/cases": [case], "/cases/c1": case,
                    "/api/on-call": [{"role": "ops", "people": ["sam"]}, {"role": "eng", "people": []}]}  # fmt: skip
            return httpx.Response(200, json=rows.get(path, []))
        body = json.loads(r.content) if r.content else {}
        self.sent.append((r.method, q, body))
        if self.no:
            no = self.no.pop()
            return no if isinstance(no, httpx.Response) else httpx.Response(*no)
        if int(q.get("version", self.p["version"])) != self.p["version"]:
            return httpx.Response(409, json={"detail": "it is at another version"})
        if r.method == "DELETE":
            self.p |= {"version": self.p["version"] + 1, "draft": None}
        elif body["stage"] == "draft":
            self.keep(body["steps"])
        else:
            self.p |= {"version": self.p["version"] + 1, "steps": body["steps"], "draft": None}
        if self.lose:
            self.lose = False
            raise httpx.ReadTimeout("lost")
        return httpx.Response(200, json=self.p)

    @property
    def names(self) -> list[str]:
        return [s["name"] for s in F.steps_of(self.p)]


@pytest.fixture
def dispatch() -> Dispatch:
    return Dispatch()


@pytest.fixture
def console(dispatch: Dispatch) -> Iterator[Any]:
    def make(**kw: Any) -> ConnConsole:
        cfg = Config.model_validate({"site": "lake", "viewer": "adam", "panels": ["cases"], "live": {"enabled": False},
                                     "neighbors": {"dispatch": {"url": "http://dispatch"}}})  # fmt: skip
        app = create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(dispatch))))
        return ConnConsole(Server("http://conn", transport=httpx.ASGITransport(app=app)), splash=False, tab="cases", **kw)

    yield make


async def steps(p: Pilot[Any], app: ConnConsole) -> F.Workflows:
    """From Cases to the steps of the kind of case that is highlighted there."""
    await until(p, lambda: app.query("#cases-rows") and app.query_one("#cases-rows", DataTable).row_count)
    await p.pause(0.05)
    await p.press("s")
    await until(p, lambda: isinstance(app.screen, F.Workflows) and app.screen.p)
    assert isinstance(app.screen, F.Workflows) and app.screen.p and app.screen.p["name"] == "house-alarm"
    await p.pause(0.05)
    return app.screen


def picture(app: ConnConsole) -> str:
    view = app.screen.query_one(F.Steps)
    return "\n".join(str(view.get_option_at_index(i).prompt) for i in range(view.option_count))


async def form(p: Pilot[Any], app: ConnConsole, key: str) -> F.StepForm:
    await p.press(key)
    await until(p, lambda: isinstance(app.screen, F.StepForm) and app.focused is not None)
    assert isinstance(app.screen, F.StepForm)
    return app.screen


@pytest.mark.parametrize("size", [(120, 45), (48, 34)])
async def test_every_workflow_is_shown_with_its_steps(console: Any, size: tuple[int, int]) -> None:
    app = console()
    async with app.run_test(size=size) as p:
        screen = await steps(p, app)
        shown = picture(app)
        for x in ("Someone starts the case", "1 · Look at the alert", "ops · 4 hours", "goes to eng", "Seer, an agent · 45m",
                  "fills in a form · says what they decided", "The case closes"):  # fmt: skip
            assert x in shown, x
        assert "closes by itself" in says(app, "#flows-state") and app.focused is app.screen.query_one(F.Steps)
        screen.query_one("#flows", OptionList).highlighted = 1
        await until(p, lambda: screen.p and screen.p["name"] == "other")
        await p.press("escape")
        await until(p, lambda: len(app.screen_stack) == 1)


async def test_a_step_is_added_moved_taken_out_and_turned_on(console: Any, dispatch: Dispatch) -> None:
    app = console()
    dispatch.warnings = ["nobody holds eng at this hour"]
    async with app.run_test(size=(120, 45)) as p:
        screen = await steps(p, app)
        assert not screen.check_action("turn_on", ()) and not screen.check_action("undo", ())
        f = await form(p, app, "a")
        assert "after “Look at the alert”" in says(app, ".title")
        await p.press("enter")
        await until(p, lambda: "What is to be done?" in says(app, "#why"))
        f.query_one("#title", Input).value = "Check the house"
        f.query_one("#who", Select).value = "role:ops"
        f.query_one("#sla", Select).value = "30m"
        f.query_one("#late", Select).value = "eng"
        await p.press("enter")
        await until(p, lambda: app.screen is screen and "Check the house  new" in picture(app))
        assert dispatch.names == ["look", "check-the-house", "fix_it", "tell"] and dispatch.p["steps"] == HOUSE["steps"]
        assert dispatch.sent[-1][2]["steps"][1] == {
            "title": "Check the house", "role": "ops", "sla": "30m", "escalate_to": "eng", "name": "check-the-house"}  # fmt: skip
        state = says(app, "#flows-state")
        assert "Nothing follows it yet" in state and "Nobody holds eng" in state  # what Dispatch says of it, before it counts
        assert screen.i == 1  # the new one is highlighted
        await p.press("greater_than_sign")
        await until(p, lambda: dispatch.names == ["look", "fix_it", "check-the-house", "tell"])
        await until(p, lambda: screen.i == 2 and screen.p["version"] == 3)
        await p.press("down")
        await p.pause(0.05)
        assert not screen.check_action("move", (1,)) and screen.check_action("move", (-1,))
        await p.press("x")
        await until(p, lambda: "Taken out: Tell the owner" in says(app, "#flows-state"))
        await p.press("o")
        await until(p, lambda: isinstance(app.screen, Ask))
        asked = says(app, "#what")
        for x in ("Check the house: new", "Tell the owner: taken out", "Nobody holds eng", "Cases that are open keep"):
            assert x in asked, x
        assert dispatch.p["steps"] == HOUSE["steps"]
        await p.press("enter")
        await until(p, lambda: [s["name"] for s in dispatch.p["steps"]] == ["look", "fix_it", "check-the-house"])
        await until(p, lambda: not screen.p.get("draft"))


async def test_one_that_takes_two_people_asks_why_and_says_that_it_waits(console: Any, dispatch: Dispatch) -> None:
    app = console()
    dispatch.p |= {"second_person": True}
    dispatch.keep([LOOK])
    async with app.run_test(size=(120, 45)) as p:
        await steps(p, app)
        dispatch.no = [httpx.Response(202, json={"asked": True})]
        await p.press("o")
        await until(p, lambda: isinstance(app.screen, Ask))
        assert "until somebody else agrees" in says(app, "#what")
        await p.press(*"less", "enter")
        await until(p, lambda: dispatch.sent)
        await until(p, lambda: any("it waits" in str(n.message) for n in app._notifications))
    assert dispatch.sent[-1][1]["why"] == "less" and dispatch.sent[-1][2]["stage"] == "on"


async def test_a_draft_dispatch_refuses_cannot_be_turned_on_and_is_dropped(console: Any, dispatch: Dispatch) -> None:
    dispatch.problems = ["step 1 goes to a role that isn't there"]
    dispatch.keep([TELL])
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        screen = await steps(p, app)
        assert "It can't be turned on yet" in says(app, "#flows-state") and not screen.check_action("turn_on", ())
        assert not screen.check_action("take_out", ())  # the last one
        await p.press("u")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")
        await until(p, lambda: screen.p and not screen.p["draft"])
    assert dispatch.sent[-1][0] == "DELETE" and dispatch.sent[-1][1]["draft"] == "true"


async def test_what_was_typed_goes_on_top_of_someone_elses_change(console: Any, dispatch: Dispatch) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        screen = await steps(p, app)
        await p.press("down")
        f = await form(p, app, "e")
        assert f.query_one("#who", Select).value == "agent:seer" and f.query_one("#sla", Select).value == "45m"
        f.query_one("#title", Input).value = "Fix the cause"
        dispatch.keep([NEW, LOOK, FIX, TELL])  # someone else, in between
        await p.press("enter")
        await until(p, lambda: "add yours to theirs" in says(app, "#why"))
        assert f.query_one("#title", Input).value == "Fix the cause"
        await p.press("enter")
        await until(p, lambda: app.screen is screen and "Fix the cause" in picture(app))
        assert dispatch.names == ["check", "look", "fix_it", "tell"] and F.steps_of(dispatch.p)[2]["form"] == FIX["form"]

        await until(p, lambda: screen.i == 2)
        f = await form(p, app, "e")
        dispatch.keep([LOOK, TELL])  # theirs took it out, and nothing of theirs is replaced by it
        for _ in range(2):
            await p.press("enter")
            await until(p, lambda: "took this step out" in says(app, "#why") and not f.busy)
        assert dispatch.names == ["look", "tell"]
        await p.press("escape")
        await until(p, lambda: app.screen is screen and "Fix the cause" not in picture(app))


async def test_a_step_whose_answer_was_lost_is_added_once(console: Any, dispatch: Dispatch) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        screen = await steps(p, app)
        f = await form(p, app, "a")
        f.query_one("#title", Input).value = "Check the house"
        dispatch.lose = True
        await p.press("enter")
        await until(p, lambda: not f.busy and says(app, "#why").strip())
        await p.press("enter")
        await until(p, lambda: app.screen is screen)
    assert dispatch.names == ["look", "check-the-house", "fix_it", "tell"]


async def test_what_comes_back_is_of_the_highlighted_one(console: Any, dispatch: Dispatch, monkeypatch: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        screen = await steps(p, app)
        go, act = asyncio.Event(), app.server.act

        async def slow(*a: Any) -> Any:
            await go.wait()
            return await act(*a)

        monkeypatch.setattr(app.server, "act", slow)
        await p.press("greater_than_sign", "greater_than_sign", "escape")
        await until(p, lambda: "still sending" in [n.message for n in app._notifications])
        assert app.screen is screen
        screen.query_one("#flows", OptionList).highlighted = 1  # on to another while the first is on its way
        await until(p, lambda: screen.p and screen.p["name"] == "other")
        go.set()
        await until(p, lambda: dispatch.names == ["fix_it", "look", "tell"])
        await p.pause(0.2)
        assert screen.p and screen.p["name"] == "other" and len(dispatch.sent) == 1


async def test_dispatch_away_is_said_and_asked_again(console: Any, dispatch: Dispatch, monkeypatch: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        screen = await steps(p, app)
        get = app.server.get

        async def away(path: str, **kw: Any) -> Any:
            if "processes/" in path:
                raise Unreachable("Dispatch is away")
            return await get(path, **kw)

        monkeypatch.setattr(app.server, "get", away)
        await p.press("r")
        await until(p, lambda: "Dispatch is away. Press r" in says(app, "#flows-state"))
        assert not screen.check_action("add", ())
        monkeypatch.setattr(app.server, "get", get)
        await p.press("r")
        await until(p, lambda: "1 · Look at the alert" in picture(app))


async def test_a_console_that_only_looks_changes_nothing(console: Any, dispatch: Dispatch) -> None:
    dispatch.keep([TELL, LOOK])
    app = console(read_only=True)
    async with app.run_test(size=(120, 45)) as p:
        screen = await steps(p, app)
        await p.press("a", "e", "enter", "x", "o", "u", "greater_than_sign")
        await p.pause(0.1)
        assert app.screen is screen and dispatch.sent == []
