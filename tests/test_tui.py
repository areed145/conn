"""The terminal console, on a whole Conn whose neighbors are fakes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from typing import Any
from unittest.mock import ANY

import httpx
import pytest
from rich.console import Console
from textual import events
from textual.pilot import Pilot
from textual.widgets import DataTable, Input, OptionList, Static

from conn import cli
from conn.app import Conn, create_app
from conn.console import Server, Unreachable, answer_view, attention, clean, command_view, liveness_view
from conn.settings import Config
from conn.story import Which
from conn.tabs import MOVED
from conn.tui import HOME, Ask, ConnConsole, Help, _form, _typed

from . import conftest
from . import test_options as options
from .conftest import CASE, Fake
from .test_alarms import NOTE
from .test_alarms_tab import until

ALL = ["triage", "work", "handovers", "commands", "answers", "cases", "alerts", "state", "sources", "sites", "on_call", "health"]


@pytest.fixture
def console(cfg: Config, conn: Conn, fake: Fake) -> Iterator[Any]:
    fake.cases = [conftest.FREEZER]

    def make(panels: list[str] = ALL, token: str | None = None, **kw: Any) -> ConnConsole:
        cfg.panels, cfg.live.enabled = panels, False
        app = create_app(cfg, Conn(cfg, conn.neighbors))
        server = Server("http://conn", token, kw.pop("viewer", None), httpx.ASGITransport(app=app))
        return ConnConsole(server, splash=False, **kw)

    yield make


def shown(app: ConnConsole, selector: str) -> str:
    """The text a Static holds, as drawn 100 columns wide."""
    from rich.console import Console

    con = Console(width=100)
    with con.capture() as got:
        con.print(app.screen_stack[0].query_one(selector, Static).content)
    return got.get()


async def settle(app: ConnConsole, p: Pilot[Any]) -> None:
    """Let what a key or the start set off finish, on a slow machine too."""
    await p.pause(0.2)
    for _ in range(200):
        busy = any(w.group in ("detail", "act") and not w.is_finished for w in app.workers)
        if app.info and len(app.query("TabPane")) == len(app.tabs) and not busy:
            break
        await p.pause(0.05)
    await p.pause(0.2)


async def test_home_says_what_needs_a_person(console: Any, fake: Fake) -> None:
    fake.sites = [conftest.SITES[0] | {"status": "quiet", "reason": "no heartbeat for 90s"}]
    fake.down = {"seer"}
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        home = shown(app, "#home-view")
        for words in ("site hewie is quiet: no heartbeat for 90s", "seer is down", "1 case waits for triage",
                      "1 command waits for approval", "Chest Freezer is warm"):
            assert words in home, words


def test_a_case_that_waits_for_triage_isnt_counted_as_a_task_too() -> None:
    """#206: the step to accept or decline a new case is the case itself."""

    def said(work: list[dict[str, Any]], cases: list[str]) -> list[str]:
        return [str(x) for _, x in attention({"triage": {"rows": [{"id": c} for c in cases]}, "work": {"rows": work}}, [])]

    late, later = "2026-01-01T00:00:00Z", "2099-01-01T00:00:00Z"
    new = {"id": "tsk_1", "case_id": "case_1", "due": late}
    assert said([new], ["case_1"]) == ["1 case waits for triage, 1 late"]
    assert said([new | {"due": later}], ["case_1", "case_2"]) == ["2 cases wait for triage"]
    other = {"id": "tsk_2", "case_id": "case_3", "due": later}
    assert said([new, other], ["case_1"]) == ["1 case waits for triage, 1 late", "1 task for you"]
    assert said([new, other], []) == ["2 tasks for you, 1 late"]


@pytest.mark.parametrize("panels", [ALL, ["triage"]])
async def test_home_says_when_pages_dont_reach_who_is_on_call(console: Any, fake: Fake, panels: list[str]) -> None:
    fake.cases = []
    fake.reach = [{"person": "adam", "reached": "failing", "problem": "ntfy can't be reached; email didn't take it"}]
    app = console(panels)
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        assert "pages don't reach adam: ntfy can't be reached; email didn't take it" in shown(app, "#home-view")
        assert "nothing needs you" not in shown(app, "#status")
        fake.reach = [{"person": "adam", "reached": "untested", "problem": None}]
        await p.press("r")
        await settle(app, p)
        assert "pages don't reach" not in shown(app, "#home-view")


TABS = ["cases", "alerts", "alarms", "places", "approvals", "system", "answers"]


@pytest.mark.parametrize("size", [(140, 45), (48, 34)])
async def test_every_tab_has_its_rows_and_the_first_in_full(console: Any, fake: Fake, size: tuple[int, int]) -> None:
    fake.text["dispatch", "/api/standing-rules"] = json.dumps([NOTE])
    app = console()
    async with app.run_test(size=size) as p:
        await settle(app, p)
        assert app.tabs == [HOME, *TABS]
        for i, name in enumerate(TABS, 2):
            await p.press(str(i))
            await settle(app, p)
            table = app.query_one(f"#{name}-rows", DataTable)
            assert app.tab == name and table.row_count == len(app.lines[name]) > 0, name
            assert table.max_scroll_x == 0 or size[0] < 70 or name == "answers", name
            assert len(shown(app, f"#{name}-detail")) > 40, name


def cells(app: ConnConsole, name: str) -> list[list[str]]:
    table = app.query_one(f"#{name}-rows", DataTable)
    return [[str(c) for c in table.get_row_at(i)] for i in range(table.row_count)]


def keys(app: ConnConsole) -> set[str]:
    """What the footer offers for the highlighted row."""
    return {b.binding.description for b in app.screen.active_bindings.values() if b.binding.show}


async def test_a_case_is_listed_once_with_yours_first_and_each_row_takes_its_own_keys(console: Any, fake: Fake) -> None:
    fake.cases = [conftest.FREEZER, CASE, CASE | {"id": "case_3", "title": "Filter is due", "triage": None, "opened": None}]
    app = console(tab="cases")
    async with app.run_test(size=(140, 45)) as p:
        await settle(app, p)
        assert [r[:2] for r in cells(app, "cases")] == [
            ["Boiler pressure low", "to claim: Check the boiler"],
            ["The freezer is filling with frost", "handover by kate to adam"],
            ["Chest Freezer is warm", ANY],
            ["Filter is due", "open, 2 times"],
            ["On call: on-call", ANY],
        ]
        found = []
        for _ in range(5):
            found.append(keys(app) & {"claim", "done", "accept", "false alarm", "decline", "withdraw", "hand off"})
            await p.press("down")
            await settle(app, p)
        assert found == [
            {"claim", "done", "hand off"}, {"accept", "decline", "withdraw"}, {"accept", "false alarm", "hand off"},
            {"hand off"}, set(),
        ]  # fmt: skip


async def test_the_highlight_stays_on_a_case_that_becomes_yours(console: Any, fake: Fake) -> None:
    fake.cases = [conftest.FREEZER | {"id": f"case_{i}", "title": f"Case {i}"} for i in range(2, 5)] + [CASE]
    app = console(["cases", "work"], tab="cases")
    real = app.server.get

    async def nothing_yet(path: str, **kw: Any) -> Any:
        got = await real(path, **kw)
        for p in got if path == "/api/overview" else [got]:
            if isinstance(p, dict) and p.get("name") == "work":
                p["rows"] = []
        return got

    app.server.get = nothing_yet
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        table = app.query_one("#cases-rows", DataTable)
        table.move_cursor(row=[r[0] for r in cells(app, "cases")].index("Boiler pressure low"))
        await settle(app, p)
        app.server.get = real
        await p.press("r")
        await settle(app, p)
        assert table.cursor_row == 0 and "claim" in keys(app)
        await p.press("c")
        assert "Boiler pressure low: Check the boiler" in str(app.screen.query_one("#what", Static).render())


async def test_a_key_while_the_tabs_are_added_does_no_harm(console: Any, monkeypatch: Any) -> None:
    from textual.widgets import TabbedContent

    app, add = console(), TabbedContent.add_pane

    async def add_and_press(self: Any, *a: Any, **kw: Any) -> None:
        await add(self, *a, **kw)
        app.action_tab_at(2)
        app.refresh_bindings()
        assert app.check_action("act", ("claim_task",)) is not None

    monkeypatch.setattr(TabbedContent, "add_pane", add_and_press)
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        assert app.info and len(app.tabs) == 8


async def test_what_is_still_under_way_as_the_console_closes_does_no_harm(console: Any, monkeypatch: Any) -> None:
    """A tab change that waited, or an answer that came late, found no screen, and the console ended in an error (#215, #222)."""
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
    app._tab_changed()
    app._redraw()

    async def away(*_: Any, **__: Any) -> Any:
        raise Unreachable("no answer")

    monkeypatch.setattr(app.server, "get", away)
    await ConnConsole._fetch.__wrapped__(app, "work", "k", "/api/case/c", str)  # type: ignore[attr-defined]
    app.info = {}
    await asyncio.wait_for(ConnConsole.start.__wrapped__(app), 2)  # type: ignore[attr-defined]


async def test_one_panel_that_cant_be_read_doesnt_hold_up_the_others(console: Any, fake: Fake) -> None:
    fake.holds = [{"id": "hold_1", "site": "lake", "by": "kate", "reason": ""}]
    app = console(["commands", "holds"], tab="approvals")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        real = app.server.get

        async def broken(path: str, **kw: Any) -> Any:
            if path == "/api/panels/holds":
                raise Unreachable("boom")
            got = await real(path, **kw)
            return got | {"rows": []} if path == "/api/panels/commands" else got

        app.server.get = broken
        await p.press("r")
        await settle(app, p)
        assert [r[0] for r in cells(app, "approvals")] == ["everything at lake"] and "boom" in shown(app, "#status")


async def test_system_puts_what_doesnt_work_first(console: Any, fake: Fake) -> None:
    fake.sites = [conftest.SITES[0], conftest.SITES[0] | {"site": "barn", "status": "quiet", "reason": "no heartbeat"}]
    fake.reach = [{"person": "adam", "reached": "failing", "problem": "ntfy can't be reached"}]
    fake.down = {"seer"}
    app = console(tab="system")
    async with app.run_test(size=(140, 45)) as p:
        await settle(app, p)
        got = cells(app, "system")
        first = [["pages", "adam", "don't arrive"], ["site", "barn", "quiet"], ["piece", "seer", "down"]]
        assert [r[:3] for r in got[:3]] == first
        assert ["source", "homeassistant", "online"] in [r[:3] for r in got] and "open" not in keys(app)


async def test_a_look_at_home_opens_the_tab(console: Any) -> None:
    app = console()
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        lines = ["".join(s.text for s in strip) for strip in app.screen._compositor.render_strips()]
        row = next(i for i, line in enumerate(lines) if "waits for approval" in line)
        app.filters["approvals"] = "no such command"
        await p.click(offset=(lines[row].index("command") + 1, row))
        await settle(app, p)
        assert app.tab == "approvals" and app._visible("approvals")  # the filter that hid them is gone


async def test_every_last_value_is_under_places(console: Any) -> None:
    app = console(["state"], tab="state")  # with no hierarchy they are the whole tab
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        assert app.tab == "places" and cells(app, "places")[0][0].startswith("sensor.chest_freezer_temperature")


@pytest.mark.parametrize("panel", ALL)
async def test_a_panels_name_opens_the_tab_that_has_it(console: Any, panel: str) -> None:
    app = console(tab=panel)
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        assert app.tab == MOVED[panel]


async def test_help_names_only_the_keys_that_work_here(console: Any) -> None:
    for read_only in (True, False):
        app = console(read_only=read_only)
        async with app.run_test(size=(120, 60)) as p:
            await settle(app, p)
            await p.press("question_mark")
            says = str(app.screen.query_one(Static).render())
            assert ("approve" not in says) is read_only and "open its own console" in says


async def test_a_case_shows_what_every_piece_knows_about_it(console: Any) -> None:
    app = console(["triage"], tab="triage")
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        detail = shown(app, "#cases-detail")
        for words in ("Check the door", "The food spoils", "2 h", "-4.5 °C", "alert opened", "What happened"):
            assert words in detail, words


async def test_the_latest_readings_join_the_case_and_stay_when_sigint_is_slow(console: Any, monkeypatch: Any) -> None:
    row = {"component": "coil temperature", "name": "Chest Freezer", "value": "12.5 °F", "quality": "bad", "age_s": 5,
           "from": "sigint"}  # fmt: skip
    door = {"component": "door", "name": "Chest Freezer", "value": "wide open", "quality": "good", "age_s": 5}
    answers = [{"state": [row], "errors": {}}, {"state": [door], "errors": {"sigint": "too slow"}}]

    async def latest(n: Any, entities: list[str]) -> dict[str, Any]:
        assert entities == ["lt-538b57c98d"]
        return answers[0]

    async def says(p: Any, words: str) -> str:
        for _ in range(30):
            if words in shown(app, "#cases-detail"):
                break
            await p.pause(0.1)
        return shown(app, "#cases-detail")

    monkeypatch.setattr("conn.app.views.latest", latest)
    app = console(["triage"], tab="triage")
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        detail = await says(p, "coil temperature")
        assert "12.5 °F" in detail and "Check the door" in detail
        del answers[0]
        name = next(iter(app.shown))
        app._detail(name, app.shown[name])
        detail = await says(p, "too slow")
        assert "12.5 °F" in detail and "wide open" in detail  # what Relay says is new


def test_what_happened_is_in_words() -> None:
    def said(**m: Any) -> str:
        with (rich := Console(width=100)).capture() as got:
            rich.print(command_view({"command": {}, "timeline": [m]}))
        return got.get()

    asked = said(kind="control.command.requested", says="command requested", what="start", by="kate")
    assert "start  command requested  kate" in asked
    closed = said(kind="work.case.closed", says="case closed", what="", by="")
    assert "case closed" in closed and "work.case" not in closed


def test_details_read_as_words_not_as_fields() -> None:
    """#208: what a row holds, without the names of its fields and without JSON."""

    def said(x: Any) -> str:
        with (rich := Console(width=140)).capture() as got:
            rich.print(x)
        return got.get()

    site = said(liveness_view(conftest.SITES[0]))
    assert "heartbeat  every 20 s, quiet after 2 missed" in " ".join(site.split("  ")).replace("heartbeat ", "heartbeat  ")
    assert "interval" not in site and "grace" not in site
    assert "every 30 s" in (source := said(liveness_view(conftest.SOURCES[0]))) and "missed" not in source
    recalled = [{"id": "les_1", "title": "Check the coil", "why": "same freezer", "applies": True},
                {"id": "les_2", "title": "Reset the pump", "why": "shares words", "applies": False}]  # fmt: skip
    steps = [{"tool": "latest_values", "args": {}, "ok": True, "seconds": 1}]
    more = {"text": "It leaks.", "recalled": recalled, "steps": steps, "usage": {"input_tokens": 9}, "asked_by": "adam"}
    answer = said(answer_view(conftest.ANSWER | more))
    for words in ("Why does pressure drop?", "It leaks.", "Check the coil  cited: same freezer", "latest values", "adam",
                  "Reset the pump  may not apply here: shares words"):  # fmt: skip
        assert words in answer, words
    assert "{" not in answer and "input" not in answer
    assert "les_1" in said(answer_view(conftest.ANSWER))  # an older Seer says no more of its lessons
    for seconds, says in ((90, "every 90 s"), (0.5, "every 0.5 s"), (120, "every 2 min"), (5400, "every 90 min")):
        assert says in said(liveness_view({"site": "lake", "interval_s": seconds}))


async def test_an_action_asks_first_and_goes_to_the_owner(console: Any, fake: Fake) -> None:
    app = console(["triage"], tab="triage")
    async with app.run_test(size=(48, 34)) as p:
        await settle(app, p)
        posts = lambda: [c for c in fake.calls if c[1] == "POST"]  # noqa: E731
        await p.press("a")
        assert isinstance(app.screen, Ask) and not posts()
        await p.press("escape")
        assert not isinstance(app.screen, Ask) and not posts()
        await p.press("x")
        await p.press(*"door", "enter")
        await settle(app, p)
        assert posts() == [("dispatch", "POST", "/cases/case_9/decline", {"by": "adam", "reason": "door"})]
        fake.cases = [conftest.FREEZER, CASE | {"id": "case_2", "opened": "2026-12-20T08:01:00Z"}]
        await p.press("m")
        await until(p, lambda: isinstance(app.screen, Which))
        assert app.screen.query_one(OptionList).option_count == 1  # not itself
        await p.press("enter")
        await until(p, lambda: isinstance(app.screen, Ask))
        assert "Boiler pressure low" in str(app.screen.query_one("#what", Static).content) and len(posts()) == 1
        await p.press("enter")
        await settle(app, p)
        assert posts()[-1][3] == {"by": "adam", "into": "case_2"}


def step(**kw: Any) -> dict[str, Any]:
    return {"id": "tsk_1", "title": "Check the door", "state": "claimed", "assignee": "kate", "queue": "ops"} | kw


async def test_a_step_someone_else_has_is_freed_from_its_case(console: Any, fake: Fake) -> None:
    fake.cases = [conftest.FREEZER | {"tasks": [step(id="tsk_0", state="done"), step()]}]
    app = console(["cases"], tab="cases")
    async with app.run_test(size=(120, 40), notifications=True) as p:
        await settle(app, p)
        posts = lambda: [c for c in fake.calls if c[1] == "POST"]  # noqa: E731
        await p.press("o")
        await settle(app, p)
        assert isinstance(app.screen, Ask) and "Check the door (kate)" in str(app.screen.query_one("#what", Static).render())
        hint = app.screen.query_one("#field-0", Input).placeholder
        assert hint.startswith("queue:on-call")  # it is kate's, so Dispatch lets nobody else offer it to a person
        await p.press(*"queue:ops", "tab", *"ill", "enter")
        await settle(app, p)
        assert posts() == [("dispatch", "POST", "/tasks/tsk_1/handoff", {"by": "adam", "queue": "ops", "note": "ill"})]
        await p.press("o")
        await settle(app, p)
        fake.cases = [conftest.FREEZER | {"tasks": [step(assignee="bob")]}]  # bob takes it while the question is open
        await p.press(*"queue:ops", "enter")
        await settle(app, p)
        assert len(posts()) == 1 and "now bob" in list(app._notifications)[-1].message
        fake.cases = [conftest.FREEZER | {"tasks": [step(), step(id="tsk_2", assignee=None)]}]
        for typed in ("3", "1"):  # two are open: which one?
            await p.press("o")
            await settle(app, p)
            assert app.screen.query_one("#field-1", Input).placeholder.startswith("kate, queue:on-call")
            await p.press(typed, "tab", *"kim", "enter")
            await settle(app, p)
        assert len(posts()) == 2 and posts()[-1][3] == {"by": "adam", "person": "kim", "note": ""}
        fake.cases = [conftest.FREEZER | {"tasks": [step(state="done")]}]
        await p.press("o")
        await settle(app, p)
        assert not isinstance(app.screen, Ask) and "no open step" in list(app._notifications)[-1].message


async def test_a_rejection_needs_its_reason(console: Any, fake: Fake) -> None:
    app = console(tab="commands", viewer="sam")
    async with app.run_test(size=(120, 40), notifications=True) as p:
        await settle(app, p)
        await p.press("x", "enter")
        await settle(app, p)
        assert isinstance(app.screen, Ask) and not [c for c in fake.calls if c[1] == "POST"]
        await p.press(*"stuck", "enter")
        await settle(app, p)
        assert ("helm", "POST", "/commands/cmd_1/reject", {"by": "sam", "note": "stuck"}) in fake.calls


async def test_the_owners_refusal_is_shown_in_its_own_words(console: Any, fake: Fake) -> None:
    said = "a requester can't approve [/their] own command"
    fake.answer = httpx.Response(409, json={"detail": said})
    app = console(tab="commands", viewer="sam")
    async with app.run_test(size=(120, 40), notifications=True) as p:
        await settle(app, p)
        await p.press("a", "enter")
        await settle(app, p)
        assert ("helm", "POST", "/commands/cmd_1/approve", {"by": "sam", "note": ""}) in fake.calls
        assert said in [n.message for n in app._notifications]


CUT_OFF = {"copied": {"site": "hewie", "heard": "2026-12-20T08:00:00Z", "reachable": False}}
ANSWERS = {"accept", "false alarm", "part of another", "hand off", "claim", "done"}


async def test_a_case_whose_site_cant_be_reached_takes_no_answer(console: Any, fake: Fake) -> None:
    """relay#356: Dispatch would refuse it, so no key is offered, and the case says why."""
    fake.cases = [conftest.FREEZER | CUT_OFF]
    fake.task = conftest.TASK | CUT_OFF
    app = console(tab="cases")
    async with app.run_test(size=(140, 45)) as p:
        await settle(app, p)
        for says in ("to claim", "to triage"):
            assert says in " ".join(cells(app, "cases")[app.query_one("#cases-rows", DataTable).cursor_row])
            assert not keys(app) & ANSWERS
            await p.press("down", "down")  # past the handover
            await settle(app, p)
        await p.press("up")
        await settle(app, p)
        assert "hewie can't be reached since" in shown(app, "#cases-detail")


async def test_dispatch_saying_a_site_cant_be_reached_is_a_refusal(console: Any, fake: Fake) -> None:
    """It went away after the row was drawn: nothing was changed, and Dispatch's own words say so."""
    said = "hewie can't be reached, so nothing was changed."
    app = console(tab="work")
    async with app.run_test(size=(120, 40), notifications=True) as p:
        await settle(app, p)
        for status, title in ((503, "not done: claim"), (504, "no answer: claim")):
            fake.answer = httpx.Response(status, json={"detail": said})
            await p.press("c", "enter")
            await settle(app, p)
            told = list(app._notifications)[-1]
            assert told.title == title and said in told.message
            assert (told.message == said) is (status == 503)


async def test_a_task_is_completed_with_what_its_form_asks_for(console: Any, fake: Fake, monkeypatch: Any) -> None:
    form = {"type": "object", "required": ["note"], "properties": {"note": {"type": "string"}, "hours": {"type": "number"}}}
    monkeypatch.setitem(conftest.TASK, "form", form)
    app = console(tab="work")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        await p.press("d")
        await p.press("enter")
        assert isinstance(app.screen, Ask)
        await p.press(*"fixed", "tab", *"1.5", "enter")
        await settle(app, p)
        assert ("dispatch", "POST", "/tasks/tsk_1/complete",
                {"by": "adam", "result": {"note": "fixed", "hours": 1.5}}) in fake.calls


async def test_a_console_nobody_signed_in_to_offers_no_approvals(console: Any, fake: Fake) -> None:
    fake.holds = [{"id": "hold_1", "site": "lake", "by": "kate", "reason": ""}]
    app = console(["commands", "holds"], tab="commands", approvals=False)
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        await p.press("a", "x", "p", "w")
        await p.press("down")
        await settle(app, p)
        await p.press("l")
        assert not isinstance(app.screen, Ask) and not [c for c in fake.calls if c[1] == "POST"]


def test_a_forms_fields_can_be_loose() -> None:
    form = {"any": True, "s": {"type": ["string", "null"]}, "i": {"type": ["integer", "null"]}, "pick": {"enum": [1, 2]}}
    task = {"form": {"properties": form}}
    assert [name for name, _, _ in _form(task)] == list(form)
    got = _typed(task, {"any": "a", "s": "12", "i": "3", "pick": "2"})
    assert got == {"any": "a", "s": "12", "i": 3, "pick": 2}


def test_terminal_commands_in_other_peoples_text_do_nothing() -> None:
    got = clean({"k\x1b": ["P\x1b[2J\x1b]52;c;aGk=\x07ump\x9b\n\tok", 1, None]})
    assert got == {"k": ["P[2J]52;c;aGk=ump\n\tok", 1, None]}


async def test_a_read_only_console_offers_no_actions(console: Any, fake: Fake) -> None:
    app = console(tab="triage", read_only=True)
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        for key in "axm":
            await p.press(key)
        await p.press("3", "c", "d")
        fake.cases = [conftest.FREEZER | {"tasks": [step()]}]
        app.action_tab("cases")
        await settle(app, p)
        await p.press("o")
        await settle(app, p)  # a case's steps are read before its question
        assert not isinstance(app.screen, Ask) and not [c for c in fake.calls if c[1] == "POST"]
        assert "read only" in shown(app, "#status")


async def test_the_selection_stays_while_rows_change_and_the_screen_turns(console: Any, fake: Fake) -> None:
    fake.cases = [conftest.FREEZER | {"id": f"case_{i}", "title": f"Case {i}"} for i in range(6)]
    app = console(["triage"], tab="triage")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        await p.press("down", "down")
        assert app.shown["cases"] == "case_2"
        fake.cases = [conftest.FREEZER | {"id": "new", "title": "New"}, *fake.cases]
        await p.press("r")
        await settle(app, p)
        table = app.query_one("#cases-rows", DataTable)
        assert app.shown["cases"] == "case_2" and table.cursor_row == 3
        await p.resize_terminal(48, 34)
        await settle(app, p)
        assert len(table.columns) == 2 and app.shown["cases"] == "case_2" and table.cursor_row == 3
        await p.press("slash", *"case 4", "enter")
        assert table.row_count == 1 and app.shown["cases"] == "case_4"
        await p.press("escape")
        assert table.row_count == 7


async def test_a_second_key_waiting_behind_the_first_does_no_harm(console: Any, fake: Fake) -> None:
    app = console(["triage"], tab="triage")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        for opened, twice in (("x", "enter"), ("a", "escape"), ("question_mark", "j")):
            await p.press(opened)
            for _ in range(2):
                app.post_message(events.Key(twice, None))
            await settle(app, p)
            assert len(app.screen_stack) == 1, opened
        assert len([c for c in fake.calls if c[1] == "POST"]) == 1


async def test_an_action_is_about_the_highlighted_row_even_mid_move(console: Any, fake: Fake) -> None:
    fake.cases = [conftest.FREEZER | {"id": f"case_{i}", "title": f"Case {i}"} for i in range(4)]
    app = console(["triage"], tab="triage")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        table = app.query_one("#cases-rows", DataTable)
        table.move_cursor(row=2)
        app.action_act("accept_case")  # before the message that the row moved
        await p.pause(0.1)
        assert "Case 2" in str(app.screen.query_one("#what", Static).render())
        await p.press("escape")
        table.move_cursor(row=3)
        app._draw("cases")
        await p.pause(0.1)
        assert table.cursor_row == 3 and app.shown["cases"] == "case_3"
        fake.down = {"dispatch"}  # and it is still there after its owner was away
        await p.press("r")
        await settle(app, p)
        assert table.row_count == 0
        fake.down = set()
        await p.press("r")
        await settle(app, p)
        assert table.cursor_row == 3


async def test_whoever_approves_sees_what_the_command_acts_on(console: Any, fake: Fake, monkeypatch: Any) -> None:
    monkeypatch.setitem(conftest.COMMAND, "acts_on", "valve.main_loop")
    monkeypatch.setitem(conftest.COMMAND, "params", {"position": 40, "zones": ["a"]})
    app = console(tab="commands")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        await p.press("a")
        asks = str(app.screen.query_one("#what").render())
        assert 'ent_VALVE (valve.main_loop): valve.set_position (position 40, zones ["a"])' in asks


async def test_no_answer_is_not_a_refusal(console: Any, fake: Fake) -> None:
    app = console(tab="commands")
    async with app.run_test(size=(120, 40), notifications=True) as p:
        await settle(app, p)
        fake.down = {"helm"}
        await p.press("a", "enter")
        await settle(app, p)
        said = list(app._notifications)[-1]
        assert said.title == "no answer: approve" and "may have been done" in said.message


async def test_panels_may_have_any_name_and_can_go_away(console: Any, conn: Conn, monkeypatch: Any) -> None:
    from conn import panels

    class Odd(panels.Sites):
        name = "my.panel"

    class Home(panels.Sites):
        name = "home"

    monkeypatch.setattr(panels, "BUILTIN", panels.BUILTIN | {"my.panel": Odd, "home": Home})
    app = console(["home", "my.panel", "sites", "sites"], tab="my.panel")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        assert app.tabs == [HOME, "alarms", "system", "my.panel"] and app.tab == "my.panel"
        assert app.query_one("#my-panel-rows", DataTable).row_count == 1
        await p.press("left_square_bracket")
        assert app.tab == "system" and app.focused is app.query_one("#system-rows")
        await p.press("1")
        real = app.server.get

        async def fewer(path: str) -> Any:
            got = await real(path)
            return [x for x in got if x["name"] != "sites"] if path == "/api/overview" else got

        monkeypatch.setattr(app.server, "get", fewer)
        await p.press("r")
        await settle(app, p)
        await p.press("3")
        assert app.tab == "system"


@pytest.mark.parametrize("answer", [
    httpx.Response(302, headers={"location": "https://conn"}), httpx.Response(200, text="<html>"), httpx.Response(200, json={}),
])
async def test_something_else_at_the_address_is_said_not_a_crash(answer: httpx.Response) -> None:
    app = ConnConsole(Server("http://conn", transport=httpx.MockTransport(lambda r: answer)), splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(0.3)
        assert "http://conn" in shown(app, "#status") and not app.info


def test_form_values_take_the_type_the_form_names() -> None:
    types = {"n": "number", "b": "boolean", "s": ["string", "null"], "x": "number"}
    task = {"form": {"properties": {k: {"type": t} for k, t in types.items()}}}
    assert _typed(task, {"n": "1.5", "b": "True", "s": "123", "x": "NaN"}) == {"n": 1.5, "b": True, "s": "123", "x": "NaN"}
    assert _typed(task, {"x": "1e999"}) == {"x": "1e999"}  # can't be sent as a number


async def test_brackets_in_other_peoples_text_are_only_text(console: Any, fake: Fake) -> None:
    odd = "[/x] pump [red]"
    fake.cases = [conftest.FREEZER | {"title": odd, "data": {"response": odd}}]
    app = console(["triage"], tab="triage")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        assert odd in shown(app, "#cases-detail")
        await p.press("a")
        assert odd in str(app.screen.query_one("#what", Static).render())


async def test_a_conn_that_is_away_says_so_and_comes_back() -> None:
    away = True

    def answer(r: httpx.Request) -> httpx.Response:
        if away:
            raise httpx.ConnectError("refused", request=r)
        return httpx.Response(401, json={"detail": "a valid bearer token is required"})

    app = ConnConsole(Server("http://conn", transport=httpx.MockTransport(answer)), splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(0.3)
        assert "no answer from http://conn" in shown(app, "#status")
        away = False
        await p.press("r")
        await p.pause(0.3)
        assert "set CONN_TOKEN" in shown(app, "#status")
        await p.press("question_mark")
        assert isinstance(app.screen, Help) and "[ ]    the tab before" in str(app.screen.query_one(Static).render())
        await p.press("x")
        assert not isinstance(app.screen, Help) and app.query_one("#filter", Input)


def test_conn_with_no_command_opens_the_console(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ConnConsole] = []
    monkeypatch.setattr(ConnConsole, "run", lambda self: seen.append(self))
    monkeypatch.setenv("CONN_URL", "http://lake:8110")
    monkeypatch.setenv("CONN_TOKEN", "t")
    with pytest.raises(SystemExit) as ended:
        cli.main(["--tab", "triage", "--viewer", "sam", "--no-approvals", "--no-splash"])
    assert ended.value.code == 0
    app = seen[0]
    assert (app.server.url, app.server.viewer, app.first_tab, app.approvals) == ("http://lake:8110", "sam", "triage", False)
    assert app.server.http.headers["authorization"] == "Bearer t"


async def test_home_opens_every_piece(console: Any, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPS_OS_LINKS", "conn=:8110,relay=:8096,sigint=:8098,seer=:8104")
    fake.down = {"seer"}
    opened: list[str] = []
    monkeypatch.setattr(ConnConsole, "open_url", lambda self, url, new_tab=True: opened.append(url))
    app = console()
    async with app.run_test(size=(48, 50)) as p:
        await settle(app, p)
        lines = ["".join(s.text for s in strip) for strip in app.screen._compositor.render_strips()]
        assert not any("sigint is down" in line for line in lines)  # Conn doesn't read it, which isn't the same
        assert any("○ Sigint" in line and "not read here" in line for line in lines)
        row = next(i for i, line in enumerate(lines) if "● Relay" in line)
        await p.click(offset=(lines[row].index("Relay") + 1, row))
        assert opened == ["http://conn:8096"]
        await p.press("0", "4")
        await p.pause()
        assert opened[1:] == ["http://conn:8104"]
        app.action_tab("system")
        await settle(app, p)
        table = app.query_one("#system-rows", DataTable)
        for piece in ("conn", "relay"):
            table.move_cursor(row=[x.row.get("piece") for x in app.lines["system"].values()].index(piece))
            await settle(app, p)
            await p.press("o", "enter")
        await p.pause()
        assert opened[2:] == ["http://conn:8096"] * 2


async def test_a_command_is_paused_and_the_hold_lifted_with_why(console: Any, fake: Fake) -> None:
    fake.holds = [{"id": "hold_1", "command_id": None, "target": None, "site": "lake", "by": "kate", "reason": "wait"}]
    app = console(["commands", "holds"], tab="commands", viewer="sam")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        await p.press("p", "enter")  # why is optional: stopping should take one second
        await settle(app, p)
        assert ("helm", "POST", "/holds", {"command_id": "cmd_1", "by": "sam", "reason": ""}) in fake.calls
    app = console(["commands", "holds"], tab="holds", viewer="sam")
    async with app.run_test(size=(120, 40)) as p:
        await settle(app, p)
        assert "lift" not in keys(app)  # that is for the hold, under the command
        await p.press("down")
        await settle(app, p)
        await p.press("l", "enter")
        await settle(app, p)
        assert isinstance(app.screen, Ask)  # it needs a reason
        await p.press(*"clear", "enter")
        await settle(app, p)
        assert ("helm", "POST", "/holds/hold_1/lift", {"by": "sam", "reason": "clear"}) in fake.calls


@pytest.mark.parametrize("width", [120, 48])
async def test_my_work_names_the_problem_on_a_desk_and_a_phone(console: Any, fake: Fake, width: int) -> None:
    fake.cases = [CASE]
    app = console(tab="work")
    async with app.run_test(size=(width, 40)) as p:
        await settle(app, p)
        says = ["Boiler pressure low", "to claim: Check the boiler"] if width == 120 else ["", "to claim", "Boiler pressure low"]
        assert cells(app, "cases")[0][: len(says)] == says


async def test_a_step_that_decides_takes_an_option_by_its_number(console: Any, fake: Fake, monkeypatch: Any) -> None:
    monkeypatch.setitem(conftest.TASK, "decision", {"options": ["Drive out", "Stay home"]})
    monkeypatch.setitem(conftest.TASK, "form", {"type": "object", "properties": {"hours": {"type": "number"}}})
    app = console(tab="cases")
    async with app.run_test(size=(120, 45)) as p:
        await settle(app, p)
        await p.press("d")
        assert isinstance(app.screen, Ask) and app.screen.about.endswith("\n1 Drive out\n2 Stay home")
        await p.press("2", "tab", "tab", "3", "enter")
        await settle(app, p)
        await p.press("d")
        await p.press(*"Call Kate", "tab", *"She is near", "enter")
        await settle(app, p)
    sent = [body for host, _, path, body in fake.calls if path == "/tasks/tsk_1/complete"]
    assert sent == [
        {"by": "adam", "result": {"hours": 3}, "decision": {"decided": "Stay home", "why": ""}},
        {"by": "adam", "result": {}, "decision": {"decided": "Call Kate", "why": "She is near"}},
    ]


async def test_a_step_shows_what_each_option_costs_and_keeps_it(console: Any, fake: Fake, monkeypatch: Any) -> None:
    monkeypatch.setitem(conftest.TASK, "decision", options.STEP["decision"])
    fake.cases = [conftest.FREEZER | {"tasks": [options.STEP]}]
    monkeypatch.setitem(conftest.TASK, "case_id", "case_9")
    fake.options = options.COMPARED | {"task_id": conftest.TASK["id"]}
    app = console(tab="cases")
    async with app.run_test(size=(120, 45)) as p:
        await settle(app, p)
        await p.press("d")
        await settle(app, p)
        assert isinstance(app.screen, Ask) and "2 Send a mechanic\n   about $4,900" in app.screen.about
        await p.press("2", "enter")
        await settle(app, p)
        fake.options = None  # without Seer nobody waits to decide
        await p.press("d")
        await settle(app, p)
        assert isinstance(app.screen, Ask) and "$900 to do" in app.screen.about
        await p.press("2", "enter")
        await settle(app, p)
    first, second = (body["decision"] for _, _, path, body in fake.calls if path == "/tasks/tsk_1/complete")
    assert first["decided"] == "Send a mechanic" and first["evidence"][0]["source"] == "seer" and "evidence" not in second


async def test_a_case_that_closed_before_its_decision_asks_for_it(console: Any, fake: Fake, cfg: Any) -> None:
    owed = CASE | {"id": "case_5", "title": "Kitchen is cold", "state": "closed", "decision_owed_by": "adam"}
    fake.owed = [owed]
    app = console(tab="cases", panels=[*ALL, "undecided"])
    async with app.run_test(size=(140, 45)) as p:
        await settle(app, p)
        assert ["Kitchen is cold", "say what you decided"] in [r[:2] for r in cells(app, "cases")]
        await p.press("down", "down")
        await settle(app, p)
        assert "decide" in keys(app) and "hand off" not in keys(app)
        assert "It closed before adam said what they decided" in shown(app, "#cases-detail")
        await p.press("v", "enter")
        assert isinstance(app.screen, Ask)  # both are needed: there are no options to choose from
        await p.press(*"Nothing", "tab", *"It warmed up", "enter")
        await settle(app, p)
        assert ("dispatch", "POST", "/cases/case_5/decisions",
                {"by": "adam", "decided": "Nothing", "why": "It warmed up"}) in fake.calls
        await p.press("1")
        await settle(app, p)
        assert "1 case closed before you said what you decided" in shown(app, "#home-view")


async def test_a_page_opens_the_tab_in_its_address(console: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A page starts without the focus. Given it back, Textual went to where it was, on Home, and Home opened over the tab."""
    monkeypatch.setattr(ConnConsole, "is_web", True)
    monkeypatch.setattr(ConnConsole, "open_url", lambda self, url, new_tab=True: None)
    app = console(tab="cases")
    get, blurred = app.server.get, asyncio.Event()

    async def after_the_blur(path: str, **kw: Any) -> Any:
        await blurred.wait()
        return await get(path, **kw)

    monkeypatch.setattr(app.server, "get", after_the_blur)
    async with app.run_test(size=(140, 45)) as p:
        app.post_message(events.AppBlur())
        await p.pause(0.1)
        blurred.set()
        await settle(app, p)
        assert app.tab == "cases" and app.app_focus


BIG = CASE | {"id": "case_5", "title": "Kitchen is cold", "state": "closed", "closed": "2026-12-20T10:00:00Z",
              "retrospective_owed_by": "adam", "retrospective_because": ["it was high priority and lasted 2 h"],
              "facts": [{"at": None, "text": "adam accepted it after 4 min"}]}  # fmt: skip


async def test_a_big_case_isnt_looked_back_on_while_its_site_cant_be_reached(console: Any, fake: Fake) -> None:
    fake.big = [BIG | CUT_OFF]
    app = console(tab="cases", panels=["retrospectives"])
    async with app.run_test(size=(140, 55)) as p:
        await settle(app, p)
        assert "look back on it" in cells(app, "cases")[0][1]
        assert not {"look back", "nothing to learn"} & keys(app)
        assert "hewie can't be reached since" in shown(app, "#cases-detail")


async def test_a_big_case_that_is_over_asks_what_was_learned(console: Any, fake: Fake) -> None:
    fake.big = [BIG]
    app = console(tab="cases", panels=[*ALL, "undecided", "retrospectives"])
    async with app.run_test(size=(140, 55)) as p:
        await settle(app, p)
        assert ["Kitchen is cold", "look back on it"] in [[c.split("  ")[0] for c in r[:2]] for r in cells(app, "cases")]
        assert "look back" not in keys(app) and "big cases" in keys(app)
        await p.press("down", "down")
        await settle(app, p)
        assert {"look back", "nothing to learn"} <= set(keys(app)) and "decide" not in keys(app)
        page = shown(app, "#cases-detail")
        assert page.index("Looking back") < page.index("case_5"), "before the plain facts"
        assert "adam is asked to look back on it: it was high priority and lasted 2 h" in page
        await p.press("b")
        await settle(app, p)
        assert "adam accepted it after 4 min" in str(app.screen.query_one("#what", Static).content)
        await p.press("enter")
        assert isinstance(app.screen, Ask), "the lesson is needed"
        await p.press(*"Check the breaker", "tab", "tab", *"Label it; ;Buy one", "enter")
        await settle(app, p)
        sent = {"by": "adam", "lesson": "Check the breaker", "follow_ups": ["Label it", "Buy one"]}
        assert ("dispatch", "POST", "/cases/case_5/retrospective", sent) in fake.calls
        await p.press("n", "enter")
        await settle(app, p)
        assert ("dispatch", "POST", "/cases/case_5/retrospective/skip", {"by": "adam", "reason": ""}) in fake.calls
        await p.press("1")
        await settle(app, p)
        assert "1 big case is over: say what you learned" in shown(app, "#home-view")


async def test_a_case_that_waits_for_both_is_one_row(console: Any, fake: Fake) -> None:
    fake.big = fake.owed = [BIG | {"decision_owed_by": "adam"}]
    app = console(tab="cases", panels=[*ALL, "undecided", "retrospectives"])
    async with app.run_test(size=(140, 45)) as p:
        await settle(app, p)
        assert [r[0] for r in cells(app, "cases")].count("Kitchen is cold") == 1
        await p.press("down", "down")
        await settle(app, p)
        assert {"look back", "decide"} <= set(keys(app))


async def test_a_person_says_which_cases_are_big(console: Any, fake: Fake) -> None:
    own = {"priority": "high", "lasted": "1h", "alerts": None, "unconfirmed": True}
    app = console(tab="cases", panels=[*ALL, "retrospectives"])
    async with app.run_test(size=(140, 45)) as p:
        await settle(app, p)
        await p.press("g")
        await settle(app, p)
        assert not isinstance(app.screen, Ask), "an older Dispatch doesn't say"
        fake.rule = {"rule": own | {"alerts": 3}, "own": own, "changed": True, "version": 2}
        await p.press("g")
        await settle(app, p)
        assert "high priority or above, for 1h or more; or a command that wasn't seen to work" in str(
            app.screen.query_one("#what", Static).content)  # fmt: skip
        assert [i.value for i in app.screen.query(Input)] == ["high", "1h", "3", "yes"]
        app.screen.query_one("#field-0", Input).value = ""
        app.screen.query_one("#field-1", Input).value = ""
        app.screen.query_one("#field-2", Input).value = "5"
        await p.press("enter")
        await settle(app, p)
        sent = {"priority": None, "lasted": None, "alerts": 5, "unconfirmed": True}
        assert ("dispatch", "PUT", "/api/retrospective-rule", sent) in fake.calls
        await p.press("g")
        await settle(app, p)
        app.screen.query_one("#field-2", Input).value = ""
        await p.press("enter")
        await settle(app, p)
        assert ("dispatch", "DELETE", "/api/retrospective-rule", {}) in fake.calls, "as the file says, so the file has it again"


async def test_a_case_shows_what_the_last_one_like_it_taught(console: Any, fake: Fake) -> None:
    fake.lessons = [{"id": "lsn_1", "title": "Freezer was warm", "body": "Shut the lid hard\n\nWhy it happened: Frost",
                     "created": "2026-12-01T08:00:00Z", "why": "it is from the same alarm"}]  # fmt: skip
    app = console(tab="cases")
    async with app.run_test(size=(140, 60)) as p:
        await settle(app, p)
        await p.press("down", "down")
        await settle(app, p)
        page = shown(app, "#cases-detail")
        assert page.index("Learned before") < page.index("Shut the lid hard") < page.index("Why it happened: Frost")
        assert "it is from the same alarm" in page and page.index("Shut the lid hard") < page.index("priority")


async def test_a_reading_that_is_due_while_the_console_closes_does_nothing(console: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The widgets go before the reading stops, and it looked for them once more."""
    app = console(tab="cases")
    async with app.run_test(size=(140, 60)) as p:
        await settle(app, p)
        with monkeypatch.context() as closing:
            closing.setattr(app, "_running", False)
            await app.query_one("#tabs").remove()
            await app.poll(now=True).wait()  # it raised NoMatches


async def test_the_terminal_says_so_and_sends_the_reason(console: Any, fake: Fake) -> None:
    from .test_still_on import LEFT

    fake.task = conftest.TASK | {"still_on": LEFT, "form": None}
    app = console(tab="work")
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        await p.press("d")
        await settle(app, p)
        assert isinstance(app.screen, Ask)
        assert "Still on: Kitchen <cold>\nIf it still is 1 h from now, a new case opens and rings." in app.screen.about
        app.screen.query("Input").last(Input).value = "Shut for the winter"
        await p.press("enter")
        await settle(app, p)
    sent = [b for _, _, path, b in fake.calls if path == "/tasks/tsk_1/complete"]
    assert [b["stay_closed"] for b in sent] == ["Shut for the winter"]


async def test_what_is_typed_first_is_the_steps_own_answer(console: Any, fake: Fake) -> None:
    """A note typed where the terminal starts must never close a case for good."""
    from .test_still_on import LEFT

    note = {"type": "object", "properties": {"note": {"type": "string"}}}
    fake.task = conftest.TASK | {"still_on": LEFT, "form": note}
    app = console(tab="work")
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        await p.press("d")
        await settle(app, p)
        await p.press(*"fine", "enter")
        await settle(app, p)
    sent = [b for _, _, path, b in fake.calls if path == "/tasks/tsk_1/complete"]
    assert [(b["result"], b.get("stay_closed")) for b in sent] == [({"note": "fine"}, None)]


async def test_the_terminal_asks_no_reason_when_nothing_opens_again(console: Any, fake: Fake) -> None:
    from .test_still_on import LEFT

    fake.task = conftest.TASK | {"still_on": LEFT | {"again_after_s": None}, "form": None}
    app = console(tab="work")
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        await p.press("d")
        await settle(app, p)
        assert "Nobody hears of it again." in app.screen.about
        assert not app.screen.query("Input")
