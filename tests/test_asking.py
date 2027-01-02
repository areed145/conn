"""Asking for a command from the terminal: what is offered, what is read before it is sent, how it ended (areed145/conn#121)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from rich.console import Console
from textual.pilot import Pilot
from textual.widgets import Button, Checkbox, Input, OptionList, Static

from conn.app import Conn, create_app
from conn.asking import SETTLE, Asking, EntityCommands, Followed, hint, offered, takes, value_of, verb_of, wants
from conn.console import Server
from conn.forms import Ask, Check
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.signin import Viewer
from conn.tui import ConnConsole, help_for

LIGHT = {
    "action": "homeassistant.turn_on", "params": [], "allowed": True, "reasons": [], "policy": "lights", "approvals_needed": 1,
    "own_approval": True, "expected": {"component": "switch", "value": "on"},
}  # fmt: skip
OFF = LIGHT | {"action": "homeassistant.turn_off", "allowed": False, "reasons": ["it is off already"]}
HEAT = {
    "action": "climate.set_temperature", "allowed": True, "reasons": [], "policy": "heat", "approvals_needed": 0,
    "own_approval": False, "expected": None,
    "params": [{"name": "temperature", "now": 64, "min": 55, "max": 75, "unit": "°F", "allowed": None}],
}  # fmt: skip


class Pieces:
    """A Helm with a light and a thermostat, and Relay and Lattice with where they are."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.answers: dict[str, httpx.Response] = {}
        self.offers = [LIGHT, OFF, HEAT]
        self.command: dict[str, Any] = {}
        self.holds: list[dict[str, Any]] = []
        self.waiting: list[dict[str, Any]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if path == "/healthz":
            return httpx.Response(200, json={"ok": True, "site": "lake"})
        if (host, path) == ("relay", "/api/state"):
            return httpx.Response(200, json=[{
                "entity": "lt-1", "refs": ["Kitchen lights"], "site": "lake", "components": {
                    "switch": {"value": "off", "quality": "good", "time": "2026-12-26T16:00:00Z", "age_s": 5}}}])  # fmt: skip
        if host == "helm" and req.method == "POST":
            body = json.loads(req.content or b"{}")
            self.sent.append((path, body))
            if path in self.answers:
                return self.answers[path]
            if path == "/holds":
                self.holds.append({"id": f"hold_{len(self.holds) + 1}", "at": "2026-12-26T16:00:00Z", "for_work": False} | body)
                return httpx.Response(201, json=self.holds[-1])
            if path.startswith("/holds/"):
                self.holds = [h for h in self.holds if h["id"] != path.split("/")[2]]
                return httpx.Response(200, json={})
            if path == "/commands/preview":
                return httpx.Response(200, json={
                    "allowed": True, "reasons": [], "approvals_needed": 0, "own_approval": False, "adapter": "ha",
                    "would": {"url": "http://10.0.0.9:8123"}, "expected": {"attributes": body["params"]}})  # fmt: skip
            if path == "/commands":
                needs = 1 if "turn" in body["action"] else 0
                self.command = {
                    "id": "cmd_1", "target": body["target"], "action": body["action"], "params": body["params"],
                    "requested_by": "adam", "owner": "adam", "reason": body["reason"], "approvals_needed": needs,
                    "own_approval": bool(needs),
                    "state": "pending" if needs else "succeeded", "confirmation": None if needs else {"state": "confirmed"},
                    "created": "2026-12-26T16:00:00Z", "correlation": None, "holds": []}  # fmt: skip
                return httpx.Response(201, json=self.command)
            if path == "/commands/cmd_1/approve":
                self.command |= {"state": "succeeded", "confirmation": {"state": "confirmed"}}
            if path == "/commands/cmd_1/cancel":
                self.command |= {"state": "cancelled"}
            return httpx.Response(200, json=self.command)
        if (host, path) == ("helm", "/actions"):
            return httpx.Response(200, json=self.offers)
        if (host, path) == ("helm", "/commands") and self.waiting:
            return httpx.Response(200, json=self.waiting if req.url.params.get("state") == "pending" else [])
        if (host, path) == ("helm", "/holds"):
            return httpx.Response(200, json=self.holds)
        if (host, path) == ("helm", "/commands/cmd_1"):
            return httpx.Response(200, json=self.command)
        return httpx.Response(200, json=[])


@pytest.fixture
def pieces() -> Pieces:
    return Pieces()


@pytest.fixture
def console(pieces: Pieces) -> Callable[..., ConnConsole]:
    def make(person: str | None = "adam", panels: Any = ("state", "commands"), tab: str = "places", **kw: Any) -> ConnConsole:
        cfg = Config.model_validate({
            "site": "lake", "viewer": "adam", "neighbors": {n: {"url": f"http://{n}"} for n in ("relay", "helm")},
            "panels": list(panels), "live": {"enabled": False}})  # fmt: skip
        app = create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(pieces))))

        async def who() -> Viewer:
            return Viewer(person)

        looking = next(d.call for r in app.routes if getattr(r, "path", "") == "/api/info" for d in r.dependant.dependencies)
        app.dependency_overrides[looking] = who
        return ConnConsole(Server("http://conn", transport=httpx.ASGITransport(app=app)), splash=False, tab=tab, **kw)

    return make


async def until(p: Pilot[Any], ready: Callable[[], Any]) -> None:
    for _ in range(150):
        await p.pause(0.02)
        if ready():
            return
    raise AssertionError("it never came")


def said(app: ConnConsole, at: str) -> str:
    c = Console(width=100, record=True, quiet=False, file=open("/dev/null", "w"))
    c.print(app.screen.query_one(at, Static).content)
    return c.export_text()


async def form(p: Pilot[Any], app: ConnConsole, down: int = 1) -> Asking:
    await until(p, lambda: app.tab == "places" and app._line() is not None)
    await p.press("a")
    await until(p, lambda: isinstance(app.screen, EntityCommands) and app.screen.row)
    await p.pause(0.05)
    await p.press(*["down"] * down, "enter")
    await until(p, lambda: isinstance(app.screen, Asking))
    await p.pause(0.05)
    assert isinstance(app.screen, Asking)
    return app.screen


# -- words --
def test_what_is_said_of_an_offer():
    assert verb_of("homeassistant.turn_on") == "Turn on" and verb_of("fan.oscillate_it") == "Oscillate it"
    assert "your own approval" in takes(LIGHT) and takes(HEAT) == "It runs at once."
    assert takes(LIGHT | {"own_approval": False}) == "It waits for someone else's approval."
    assert takes({"approvals_needed": 2, "own_approval": True}) == "It waits for 2 approvals."
    assert wants(LIGHT["expected"]) == "switch on" and wants(None) == ""
    assert wants({"attributes": {"temperature": 68}}) == "temperature 68"
    p = HEAT["params"][0]
    assert hint(p) == "now 64 °F, 55 to 75 °F" and value_of(p, "68") == 68 and value_of(p, "68.5") == 68.5
    for wrong, why in (("", "put in a number"), ("nan", "put in a number"), ("80", "55 to 75"), ("inf", "put in a number")):
        with pytest.raises(ValueError, match=why):
            value_of(p, wrong)


def test_only_a_person_who_signed_in_is_offered_it():
    info, row = {"person": "adam", "neighbors": ["helm"]}, {"id": "lt-1"}
    assert offered(info, {"request_command"}, row) == "lt-1" and offered(info, {"request_command"}, {"entity": "lt-2"}) == "lt-2"
    assert offered(info | {"person": None}, {"request_command"}, row) is None
    assert offered(info | {"neighbors": []}, {"request_command"}, row) is None
    assert offered(info, set(), row) is None and offered(info, {"request_command"}, {"id": None}) is None
    assert "ask for a command" not in help_for(["places"], lambda _: [], set(), asks=False)


# -- on the screen --
@pytest.mark.parametrize("size", [(48, 40), (120, 40)])
async def test_a_light_is_asked_for_then_approved_and_followed(console, pieces, size):
    app = console()
    async with app.run_test(size=size) as p:
        await form(p, app)
        assert "Turn on: " in str(app.screen.query(Static).first().content) and pieces.sent == []
        assert "worked: switch on" in said(app, "#says")
        await p.press("enter")  # held too long: it lands on "Don't"
        await until(p, lambda: isinstance(app.screen, EntityCommands))
        assert pieces.sent == []
        await p.pause(0.1)
        await p.press("enter")
        await until(p, lambda: isinstance(app.screen, Asking))
        app.screen.query_one("#reason", Input).value = "dark"
        app.screen.query_one("#yes", Button).press()
        await until(p, lambda: isinstance(app.screen, Followed) and app.screen.row)
        want = {"target": "lt-1", "action": "homeassistant.turn_on", "params": {}, "requested_by": "adam", "reason": "dark"}
        assert pieces.sent == [("/commands", want)]
        await p.pause(0.05)
        assert "a approves it" in said(app, "#command")
        await p.press("a", "a")
        await until(p, lambda: app.screen.over)
        await p.pause(0.05)
        assert [x for x, _ in pieces.sent] == ["/commands", "/commands/cmd_1/approve"]
        assert "it worked" in said(app, "#command") and not app.screen.can("withdraw")


async def test_what_helm_does_not_allow_now_says_why_and_cannot_be_picked(console, pieces):
    pieces.offers = [OFF]
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        await until(p, lambda: app.tab == "places" and app._line() is not None)
        await p.press("a")
        await until(p, lambda: isinstance(app.screen, EntityCommands) and app.screen.row)
        await p.pause(0.05)
        option = app.screen.query_one(OptionList).get_option_at_index(0)
        assert option.disabled and "it is off already" in str(option.prompt)
        await p.press("down", "enter")
        await p.pause(0.1)
        assert isinstance(app.screen, EntityCommands)


async def test_values_are_looked_at_by_helm_before_they_are_sent(console, pieces):
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        screen = await form(p, app, down=2)
        box, yes = screen.query_one("#param-0", Input), screen.query_one("#yes", Button)
        assert str(yes.label) == "Look at what it does"
        box.value = "80"
        yes.press()
        await until(p, lambda: "55 to 75" in said(app, "#why"))
        assert pieces.sent == []
        box.value = "68"
        yes.press()
        await until(p, lambda: "Nothing is sent yet" in said(app, "#why"))
        assert [x for x, _ in pieces.sent] == ["/commands/preview"] and pieces.sent[0][1]["params"] == {"temperature": 68}
        assert str(yes.label) == "Set the temperature" and "worked: temperature 68" in said(app, "#says")
        yes.press()  # pressed twice in a row: nobody has read it yet
        await p.pause(0.1)
        assert app.focused and app.focused.id == "no" and [x for x, _ in pieces.sent] == ["/commands/preview"]
        box.value = "70"  # not what Helm looked at
        await until(p, lambda: str(yes.label) == "Look at what it does")
        assert "that it worked" not in said(app, "#says")
        yes.press()
        await until(p, lambda: str(yes.label) == "Set the temperature" and not screen.busy)
        await p.pause(SETTLE + 0.05)
        yes.press()
        await until(p, lambda: isinstance(app.screen, Followed))
        assert pieces.sent[-1][0] == "/commands" and pieces.sent[-1][1]["params"] == {"temperature": 70}


async def test_what_helm_would_refuse_is_not_sent(console, pieces):
    pieces.answers["/commands/preview"] = httpx.Response(200, json={"allowed": False, "reasons": ["the furnace is locked out"]})
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        screen = await form(p, app, down=2)
        screen.query_one("#yes", Button).press()
        await until(p, lambda: "the furnace is locked out" in said(app, "#why"))
        assert screen.ready is None and [x for x, _ in pieces.sent] == ["/commands/preview"]


@pytest.mark.parametrize(
    ("answer", "says", "again"),
    [
        (httpx.Response(502, text="bad gateway"), "isn't sent again", False),
        (httpx.Response(200, text="<html>"), "isn't sent again", False),
        (httpx.Response(409, json={"detail": "it is on hold by Sam"}), "Nothing was done: it is on hold by Sam", True),
        (httpx.Response(401, json={"detail": "expired"}), "Nothing was done", True),
    ],
)
async def test_an_unclear_answer_is_never_sent_twice(console, pieces, answer, says, again):
    pieces.answers["/commands"] = answer
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        screen = await form(p, app)
        yes = screen.query_one("#yes", Button)
        yes.press()
        await until(p, lambda: says in " ".join(said(app, "#why").split()))
        screen._yes()  # a person who presses it once more
        await p.pause(0.2)
        assert len(pieces.sent) == (2 if again else 1) and yes.disabled is not again


async def test_an_approval_without_a_clear_answer_is_not_given_again(console, pieces):
    pieces.answers["/commands/cmd_1/approve"] = httpx.Response(502, text="bad gateway")
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        screen = await form(p, app)
        screen.query_one("#yes", Button).press()
        await until(p, lambda: isinstance(app.screen, Followed) and app.screen.can("approve"))
        await p.press("a")
        await until(p, lambda: "No clear answer" in said(app, "#command"))
        await p.press("a")
        await p.pause(0.1)
        assert [x for x, _ in pieces.sent] == ["/commands", "/commands/cmd_1/approve"]
        assert not app.screen.can("approve") and app.screen.can("withdraw")
        await p.press("x")
        await until(p, lambda: app.screen.over)


async def test_keys_that_arrive_together_send_one_thing(console, pieces):
    app = console()
    async with app.run_test(size=(120, 40)) as p:
        screen = await form(p, app)
        screen.query_one("#yes", Button).press()
        await until(p, lambda: isinstance(app.screen, Followed) and app.screen.can("approve"))
        app.screen.action_approve(), app.screen.action_approve(), app.screen.action_withdraw()
        await until(p, lambda: app.screen.over)
        assert [x for x, _ in pieces.sent] == ["/commands", "/commands/cmd_1/approve"]


async def test_a_slow_answer_is_waited_for(console, pieces, monkeypatch):
    monkeypatch.setattr("conn.asking.EVERY", 0.05)
    app, asked = console(), []
    get = app.server.get

    async def slow(path: str, **kw: Any) -> Any:
        if path.startswith("/api/command/"):
            asked.append(path)
            await asyncio.sleep(0.4)
            assert len(asked) == 1, "asked again before it answered"
            asked.clear()
        return await get(path, **kw)

    monkeypatch.setattr(app.server, "get", slow)
    async with app.run_test(size=(120, 40)) as p:
        screen = await form(p, app)
        screen.query_one("#yes", Button).press()
        await until(p, lambda: isinstance(app.screen, Followed) and app.screen.row)


@pytest.mark.parametrize(("person", "kw"), [(None, {}), ("adam", {"read_only": True}), ("adam", {"approvals": False})])
async def test_nobody_else_is_offered_a_command(console, person, kw):
    app = console(person, **kw)
    async with app.run_test(size=(120, 40)) as p:
        await until(p, lambda: app.tab == "places" and app._line() is not None)
        assert app.check_action("command", ()) is False
        await p.press("a")
        await p.pause(0.1)
        assert len(app.screen_stack) == 1


async def test_a_preview_keeps_what_is_inside_the_house(console, pieces):
    app = console()
    got = await app.server.preview("lt-1", "climate.set_temperature", {"temperature": 68})
    assert got["allowed"] and not {"would", "adapter"} & set(got) and pieces.sent[0][1]["requested_by"] == "adam"


# -- holds --
async def its_screen(p: Pilot[Any], app: ConnConsole) -> EntityCommands:
    await until(p, lambda: app.tab == "places" and app._line() is not None)
    await p.press("a")
    await until(p, lambda: isinstance(app.screen, EntityCommands) and app.screen.row)
    assert isinstance(app.screen, EntityCommands)
    return app.screen


KATE = {"id": "hold_7", "target": "lt-1", "site": None, "for_work": True, "by": "kate", "reason": "new breaker"}


async def test_saying_that_one_works_on_it_and_is_done(console, pieces):
    app = console()
    async with app.run_test(size=(110, 40)) as p:
        s = await its_screen(p, app)
        assert s._may() == {"work", "pause"}
        await p.press("w")
        await until(p, lambda: isinstance(app.screen, Ask))
        assert "isolate it first" in said(app, "#what") and pieces.sent == []
        told = " ".join(said(app, "#what").split())
        assert "or anything in it until you say you're done" in told and "Alarms and pages go on" in told
        await p.press(*"filter", "enter")
        await until(p, lambda: app.screen is s and "working on it: filter" in said(app, "#thing"))
        assert pieces.sent == [("/holds", {"target": "lt-1", "for_work": True, "by": "adam", "reason": "filter"})]
        assert "in it until you say you're done. Alarms and pages go on" in " ".join(said(app, "#thing").split())
        assert "This thing and its parts are on hold by adam" in said(app, "#thing") and s._may() == {"lift"}
        await p.press("l")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")  # one's own needs no reason
        await until(p, lambda: app.screen is s and "on hold" not in said(app, "#thing"))
        assert pieces.sent[-1] == ("/holds/hold_1/lift", {"by": "adam", "reason": "I'm clear of it"})


async def test_lifting_it_for_someone_else_asks_how_one_knows(console, pieces):
    pieces.holds = [KATE]
    app = console()
    async with app.run_test(size=(110, 40)) as p:
        s = await its_screen(p, app)
        assert s._may() == {"work", "lift"}
        await p.press("l")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")
        await p.pause(0.05)
        assert "fill in" in said(app, "#missing") and pieces.sent == []
        pieces.answers["/holds/hold_7/lift"] = httpx.Response(403, json={"detail": "adam may not approve this"})
        await p.press(*"asked", "enter")
        await until(p, lambda: app.screen is s and "adam may not approve this" in said(app, "#thing"))
        assert "kate" in said(app, "#thing")
        assert pieces.sent == [("/holds/hold_7/lift", {"by": "adam", "reason": "asked", "override": True})]


async def test_a_pause_is_lifted_with_why(console, pieces):
    app = console()
    async with app.run_test(size=(110, 40)) as p:
        s = await its_screen(p, app)
        await p.press("p")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")
        await until(p, lambda: app.screen is s and "Everything to this thing is on hold by adam" in said(app, "#thing"))
        assert pieces.sent == [("/holds", {"target": "lt-1", "by": "adam", "reason": ""})] and s._may() == {"work", "lift"}
        await p.press("l")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press(*"dry", "enter")
        await until(p, lambda: len(pieces.sent) == 2)
        assert pieces.sent[1] == ("/holds/hold_1/lift", {"by": "adam", "reason": "dry"})


async def test_a_hold_without_a_clear_answer_says_so_and_isnt_sent_again(console, pieces):
    pieces.answers["/holds"] = httpx.Response(504, json={"detail": "too slow"})
    app = console()
    async with app.run_test(size=(110, 40)) as p:
        s = await its_screen(p, app)
        await p.press("w")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")
        await until(p, lambda: app.screen is s and "No clear answer" in said(app, "#thing"))
        assert "Not done" not in said(app, "#thing")
        assert len(pieces.sent) == 1


async def test_lifting_from_approvals_says_it_is_meant(console, pieces):
    pieces.holds = [KATE]
    app = console(panels=["commands", "holds"], tab="holds")
    async with app.run_test(size=(110, 40)) as p:
        await until(p, lambda: app.tab == "approvals" and (line := app._line()) and line.panel == "holds")
        await p.press("l")
        await until(p, lambda: isinstance(app.screen, Ask))
        assert "who is working on it: new breaker" in said(app, "#what")
        await p.press(*"asked", "enter")
        await until(p, lambda: pieces.sent)
        assert pieces.sent == [("/holds/hold_7/lift", {"by": "adam", "reason": "asked", "override": True})]


async def test_one_cant_leave_before_it_is_known_whether_it_is_on_hold(console, pieces, monkeypatch):
    app, go = console(), asyncio.Event()
    async with app.run_test(size=(110, 40)) as p:
        s = await its_screen(p, app)
        act = app.server.act

        async def slow(*a: Any) -> Any:
            await go.wait()
            return await act(*a)

        monkeypatch.setattr(app.server, "act", slow)
        await p.press("w")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")
        await until(p, lambda: app.screen is s and "sending" in said(app, "#thing"))
        await p.press("escape", "w", "p", "r")
        await p.pause(0.05)
        assert app.screen is s and s._may() == set()
        go.set()
        await until(p, lambda: "on hold by adam" in said(app, "#thing") and "sending" not in said(app, "#thing"))
        await p.press("escape")
        await until(p, lambda: app.screen is not s)


async def test_an_older_helm_that_only_paused_it_is_not_said_to_have_done_nothing(console, pieces):
    pause = {"id": "hold_1", "target": "lt-1", "by": "adam", "reason": "", "at": "2026-12-26T16:00:00Z"}
    pieces.answers["/holds"] = httpx.Response(201, json=pause)
    pieces.holds = []
    app = console()
    async with app.run_test(size=(110, 40)) as p:
        s = await its_screen(p, app)
        await p.press("w")
        await until(p, lambda: isinstance(app.screen, Ask))
        pieces.holds = [pause]
        await p.press("enter")
        await until(p, lambda: app.screen is s and "paused this thing alone" in " ".join(said(app, "#thing").split()))
        text = " ".join(said(app, "#thing").split())
        assert "Not done" not in text and "Nothing" not in text and "Everything to this thing is on hold by adam" in text


# -- starting equipment again --
AGAIN = {"because": "Helm isn't what stopped it", "people": 1, "checks": [
    {"id": "clear", "says": "Everybody is clear of it"},
    {"id": "cause", "says": "Why it stopped is known, and what stopped it is dealt with"}]}  # fmt: skip


async def test_starting_it_again_takes_every_check_and_why(console, pieces):
    pieces.offers = [pieces.offers[0] | {"restart": AGAIN}]
    app = console()
    async with app.run_test(size=(48, 40)) as p:
        s = await form(p, app)
        assert "starts it again" in said(app, "#says") and "somebody else who may" in " ".join(said(app, "#says").split())
        yes = s.query_one("#yes", Button)
        assert "[ ]" in str(s.query_one("#check-0", Checkbox).render())
        words = s.query(Check).last().query(Static).last()
        assert words.size.height > 1 and words.region.right <= 44 and words.size.width > 25  # all can be read on a phone
        await p.click(words)
        assert s.query_one("#check-1", Checkbox).value
        s.query_one("#check-1", Checkbox).value = False
        s.query_one("#check-0", Checkbox).value = True
        yes.press()
        await until(p, lambda: "First be sure: Why it stopped" in said(app, "#why"))
        s.query_one("#check-1", Checkbox).value = True
        yes.press()
        await until(p, lambda: "Say why it stopped" in said(app, "#why"))
        assert pieces.sent == []
        s.query_one("#reason", Input).value = "a stuck drain, freed"
        yes.press()
        await until(p, lambda: pieces.sent)
        assert pieces.sent[0][1]["checked"] == ["clear", "cause"] and pieces.sent[0][1]["reason"] == "a stuck drain, freed"


async def test_approving_it_says_what_was_checked(console, pieces):
    pieces.command = {"id": "cmd_1", "target": "lt-1", "action": "unit.start", "params": {}, "requested_by": "kate",
                      "state": "pending", "reason": "reset", "approvals_needed": 1, "restart": AGAIN, "holds": []}  # fmt: skip
    pieces.waiting = [pieces.command]
    app = console(panels=["commands"], tab="approvals")
    async with app.run_test(size=(110, 40)) as p:
        await until(p, lambda: app.tab == "approvals" and (line := app._line()) and line.panel == "commands")
        await p.press("a")
        await until(p, lambda: isinstance(app.screen, Ask))
        app.screen.query_one("#send", Button).press()
        await until(p, lambda: "first be sure: Everybody is clear of it" in said(app, "#missing"))
        assert pieces.sent == []
        for box in app.screen.query(Checkbox):
            box.value = True
        app.screen.query_one("#send", Button).press()
        await until(p, lambda: pieces.sent)
        assert pieces.sent == [("/commands/cmd_1/approve", {"by": "adam", "note": "", "checked": ["clear", "cause"]})]


async def test_the_first_of_two_to_lift_a_hold_is_told_that_it_stays_on(console, pieces):
    pieces.holds = [KATE | {"two_to_override": True}]
    pieces.answers["/holds/hold_7/lift"] = httpx.Response(
        202, json=KATE | {"lifted_at": None, "override_asked": {"by": "adam", "reason": "she left"}})  # fmt: skip
    app = console()
    async with app.run_test(size=(110, 40)) as p:
        s = await its_screen(p, app)
        await p.press("l")
        await until(p, lambda: isinstance(app.screen, Ask))
        assert "It takes two people" in said(app, "#what")
        await p.press(*"left", "enter")
        await until(p, lambda: app.screen is s and "stays on until somebody else" in said(app, "#thing"))
