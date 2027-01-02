"""Pausing: putting a command, a thing or a site on hold, lifting it, and seeing which commands are held."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from io import StringIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from rich.console import Console

import conn
from conn.app import Conn, create_app
from conn.console import command_view
from conn.holding import until
from conn.neighbors import Neighbors
from conn.settings import Config

from . import conftest
from .conftest import Fake

HOLD = {"id": "hold_1", "command_id": None, "target": None, "site": None, "by": "kate", "reason": "People on the dock",
        "at": "2026-12-20T08:00:00Z"}


@pytest.fixture
def phone(cfg: Config, fake: Fake) -> TestClient:
    cfg.panels = ["commands", "holds"]
    cfg.neighbors["lattice"] = cfg.neighbors["helm"].model_copy(update={"url": "http://lattice"})
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(fake)))))


def act(c: TestClient, action: str, target: str, /, **fields: Any) -> httpx.Response:
    return c.post("/api/act", json={"action": action, "target": target, "fields": fields})


@pytest.mark.parametrize(("fields", "key"), [({}, "command_id"), ({"on": "thing"}, "target"), ({"on": "site"}, "site")])
def test_anyone_pauses_a_command_a_thing_or_a_site(phone: TestClient, fake: Fake, fields: dict[str, str], key: str) -> None:
    assert act(phone, "hold", "x", reason="wait", **fields).status_code == 200
    assert fake.calls[-1] == ("helm", "POST", "/holds", {key: "x", "by": "adam", "reason": "wait"})


def test_a_person_holds_a_thing_they_work_on(phone: TestClient, monkeypatch: Any, fake: Fake) -> None:
    placed = act(phone, "hold", "ent_PUMP", on="thing", for_work=True, reason="new seals")
    assert placed.status_code == 422 and "its parts can still run" in placed.json()["detail"]  # an older Helm's answer
    assert fake.calls[-1] == (
        "helm", "POST", "/holds", {"target": "ent_PUMP", "for_work": True, "by": "adam", "reason": "new seals"})  # fmt: skip
    answers = fake.__class__.__call__

    def newer(self: Fake, req: httpx.Request) -> httpx.Response:
        out = answers(self, req)
        return httpx.Response(200, json={"id": "hold_1", "for_work": True}) if req.url.path == "/holds" else out

    monkeypatch.setattr(fake.__class__, "__call__", newer)
    assert act(phone, "hold", "ent_PUMP", on="thing", for_work=True).json()["for_work"]
    asked = len(fake.calls)
    assert act(phone, "hold", "lake", on="site", for_work=True).status_code == 422 and len(fake.calls) == asked


def test_a_part_says_by_name_what_is_worked_on(phone: TestClient, fake: Fake, monkeypatch: Any) -> None:
    fake.holds = [HOLD | {"target": "ent_VALVE", "for_work": True}]
    said = "ent_VALVE is on hold by kate for work on it (ent_BOLT is part of it)"
    whole = fake.__class__.__call__

    def helm(self: Fake, req: httpx.Request) -> httpx.Response:
        out = whole(self, req)
        offer = {"action": "x.open", "allowed": False, "reasons": [said]}
        return httpx.Response(200, json=[offer]) if req.url.path == "/actions" else out

    monkeypatch.setattr(fake.__class__, "__call__", helm)
    v = phone.get("/api/thing/ent_BOLT").json()
    assert v["actions"][0]["reasons"] == ["Main loop valve is on hold by kate for work on it (ent_BOLT is part of it)"]
    assert v["holds"] == []


def test_what_was_checked_before_a_restart_goes_to_helm(phone: TestClient, fake: Fake) -> None:
    assert act(phone, "approve_command", "cmd_1", checked=["clear", "cause"]).status_code == 200
    assert fake.calls[-1][3] == {"by": "adam", "note": "", "checked": ["clear", "cause"]}
    act(phone, "request_command", "ent_PUMP", action="pump.start", reason="reset", checked=["clear"], key="k1")
    assert (fake.calls[-1][3]["checked"], fake.calls[-1][3]["key"]) == (["clear"], "k1")
    act(phone, "reject_command", "cmd_1", note="no", checked=["clear"])
    assert "checked" not in fake.calls[-1][3]
    assert act(phone, "approve_command", "cmd_1", checked="clear").status_code == 422


def test_the_phone_says_who_is_still_needed_to_lift_a_hold() -> None:
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    const esc = String, two = {id: "h", target: "t", by: "kate", for_work: true, two_to_override: true};
    const first = {...two, override_asked: {by: "bob", reason: "kate left"}};
    console.log(JSON.stringify([needsTwo({...two, two_to_override: undefined}, "adam"), needsTwo(two, "kate"),
      needsTwo(two, "adam"), needsTwo(first, "adam"), needsTwo(first, "bob"),
      needsTwo(first, "kate")].map(x => x.replace(/<[^>]*>/g, ""))));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [
        "", "", "It takes two people to lift this for kate.",
        "bob says nobody is there: kate left. If you say so too, it comes off.",
        "You say nobody is there: kate left. It stays on until somebody else who may says so too.",
        "bob says nobody is there: kate left. Tell them if you are."]  # fmt: skip


def test_the_phone_sends_a_restart_only_with_every_check() -> None:
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    const esc = String, upperFirst = s => s[0].toUpperCase() + s.slice(1), said = [], toast = x => said.push(x);
    const r = {because: "Helm isn't what stopped it", people: 2,
      checks: [{id: "clear", says: "All clear"}, {id: "cause", says: "Known"}]};
    let boxes = [{checked: true, dataset: {check: "clear"}}, {checked: false, dataset: {check: "cause"}}];
    const document = {querySelectorAll: () => boxes};
    const some = ticked(r, "ask"); boxes[1].checked = true;
    console.log(JSON.stringify([some, ticked(r, "ask"), said, restartWords(r).includes("a yes from two people who may"),
      alone({own_approval: true, approvals_needed: 1, restart: r})]));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [None, ["clear", "cause"], ["First be sure: Known"], True, False]


def test_what_can_be_asked_from_a_case_is_asked_with_the_case(phone: TestClient, monkeypatch: Any, fake: Fake) -> None:
    asked, answers = [], fake.__class__.__call__

    def seen(self: Fake, req: httpx.Request) -> httpx.Response:
        asked.extend([dict(req.url.params)] if req.url.path == "/actions" else [])
        return answers(self, req)

    monkeypatch.setattr(fake.__class__, "__call__", seen)
    phone.get("/api/thing/ent_PUMP", params={"case": "case_1"})
    phone.get("/api/thing/ent_PUMP")
    assert [a.get("case_id") for a in asked] == ["case_1", None]


def test_a_restart_that_was_not_sent_keeps_what_was_typed() -> None:
    page = (Path(conn.__file__).parent / "static" / "mobile.html").read_text()
    typing = next(line for line in page.splitlines() if line.startswith("const typing = "))
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    let acting = false, turn = 0, drawn = 0, fields = [];
    const buttons = [{disabled: false}, {disabled: true}], toast = () => {}, route = () => { drawn++; };
    const document = {activeElement: null, querySelectorAll: q => q === ".actions button" ? buttons : fields};
    const api = async () => { throw new Error("helm did not answer"); };
    const box = checked => ({type: "checkbox", value: "on", defaultValue: "", checked, defaultChecked: false, dataset: {}});
    """ + typing + """
    (async () => {
      await ask("t", {action: "x.start", restart: {}}, "why", {}, "", ["clear"]);
      const kept = [drawn, buttons.map(b => b.disabled)];
      await ask("t", {action: "x.start"}, "");
      const plain = typing(); fields = [box(false)]; const none = typing(); fields = [box(true)];
      console.log(JSON.stringify([kept, drawn, plain, none, typing()]));
    })();"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [[0, [False, True]], 1, False, False, True]


def test_a_hold_for_work_is_lifted_by_its_person_or_said_to_be_overridden(phone: TestClient, fake: Fake) -> None:
    assert act(phone, "lift_hold", "hold_1", reason="clear", override=True).status_code == 200
    assert fake.calls[-1][3] == {"by": "adam", "reason": "clear", "override": True}
    assert act(phone, "lift_hold", "hold_1", reason="clear", override="yes").status_code == 200
    assert "override" not in fake.calls[-1][3]
    fake.holds = [HOLD | {"target": "ent_VALVE", "for_work": True}]
    [hold] = phone.get("/api/panels/holds").json()["rows"]
    assert hold["what"] == "Main loop valve and its parts, for work"
    assert phone.get("/api/commands").json()["viewer"] == phone.get("/api/thing/ent_VALVE").json()["viewer"] == "adam"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_who_is_asked_what_before_a_hold_for_work_is_lifted() -> None:
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    const esc = String, sent = [], put = {"why-lift-0": "", "why-lift-1": "", "why-lift-2": "I saw them leave"};
    const els = {}, el = id => els[id] ??= {id, querySelector: q => q === "textarea"
      ? {value: put[id], focus() {}} : (els[id + " send"] ??= {})};
    const document = {getElementById: el}, toast = m => sent.push(m), act = (...a) => sent.push(a);
    const work = {id: "h", target: "t", by: "kate", for_work: true};
    askLift([{...work, by: "adam"}, work, work], "adam");
    [0, 1, 2].forEach(i => els[`why-lift-${i} send`].onclick());
    const no = [["l.turn_on", "held"], ["l.turn_off", "held"], ["l.turn_off", "late"]];
    console.log(JSON.stringify([sent, holdScope(work, "t") + holdWords(work),
      refusals(no.map(([action, r]) => ({action, allowed: false, reasons: [r]})))]));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [[
        ["lift_hold", "h", {"reason": "I'm clear of it"}],
        "Say how you know that nobody is at t",
        ["lift_hold", "h", {"reason": "I saw them leave", "override": True}],
    ], "This thing and its parts are on hold by kate, who is working on it",
        ["Turn on, Turn off: held", "Turn off: late"]]  # fmt: skip


WORK = HOLD | {"target": "ent_VALVE", "for_work": True}


def test_a_command_says_by_name_what_is_worked_on(phone: TestClient, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    """Helm has a command wait for a hold on what its thing is part of, and for any hold for work when it can't tell."""
    monkeypatch.setitem(conftest.COMMAND, "target", "ent_BOLT")
    monkeypatch.setitem(conftest.COMMAND, "holds", [WORK])
    v = phone.get("/api/command/cmd_1").json()
    assert v["command"]["target"] == "ent_BOLT" and v["command"]["holds"][0]["name"] == "Main loop valve"
    [c] = phone.get("/api/commands").json()["waiting"]
    assert c["holds"][0]["name"] == "Main loop valve"
    fake.holds = [WORK]
    assert phone.get("/api/commands").json()["holds"][0]["name"] == "Main loop valve"
    assert phone.get("/api/thing/ent_VALVE").json()["holds"][0]["name"] == "Main loop valve"
    out = StringIO()
    Console(file=out, width=100).print(command_view(v))
    assert "on hold with Main loop valve and its parts by kate" in out.getvalue() and "this thing" not in out.getvalue()


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_lifting_a_hold_for_work_says_what_it_frees() -> None:
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    const esc = String, when = String, work = {id: "h", target: "ent_COMP", name: "Compressor 2", by: "kate", for_work: true};
    const row = commandRow({id: "c", target: "ent_FAN", action: "x", holds: [work]}, "Fan");
    console.log(JSON.stringify([holdScope(work, "ent_FAN"), holdScope(work, "ent_COMP"),
      holdScope({...work, name: null}, "ent_FAN"), lifts(work, "adam"), lifts(work, "kate"),
      elsewhere(work, "ent_FAN"), elsewhere(work, "ent_COMP"), row]));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    fan, comp, unnamed, other, own, note, none, row = json.loads(out.stdout)
    assert (fan, comp) == ("Compressor 2 and its parts are ", "This thing and its parts are ")
    assert unnamed == "ent_COMP and its parts are "
    assert all("Compressor 2" in x for x in (*other, *own[::2], note)) and own[3] == ""
    assert "frees all of Compressor 2" in note and none == ""
    assert "Compressor 2 and its parts are on hold by kate" in row


def test_a_thing_says_how_much_a_hold_for_work_on_it_stops(phone: TestClient, fake: Fake, cfg: Config) -> None:
    assert phone.get("/api/thing/ent_VALVE").json()["inside"] is None  # this Lattice can't say
    leaf = {"kind": "device", "children": [], "more": 0}
    room = {"id": "r", "kind": "room", "children": [leaf | {"id": "a"}, leaf | {"id": "b"}], "more": 0}
    twice = {"id": "a", "kind": "device", "seen": True}
    tree = {"roots": [{"id": "ent_VALVE", "kind": "site", "children": [room, twice], "more": 0}]}
    fake.text["lattice", "/api/ns/lake/entities/ent_VALVE/tree"] = json.dumps(tree)
    v = phone.get("/api/thing/ent_VALVE").json()
    assert v["inside"] == 3 and v["errors"] == {}  # each once
    cfg.hierarchies = ["location", "network"]
    asked: dict[str, Any] = {"location": tree}

    def lattice(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/hierarchies"):
            return httpx.Response(200, json={"hierarchies": [{"name": "routes"}, {"name": "equipment", "physical": True}]})
        if not req.url.path.endswith("/tree"):
            return fake(req)
        if "own" not in asked and "equipment" in asked and "hierarchy" not in req.url.params:
            return httpx.Response(400, json={"error": "which hierarchy?"})
        got = asked.get(req.url.params.get("hierarchy", "own"))
        return httpx.Response(200, json=got) if got else httpx.Response(404, json={"detail": "no hierarchy"})

    both = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(lattice)))))
    assert both.get("/api/thing/ent_VALVE").json()["inside"] == 3  # the namespace doesn't have the other one
    asked["own"] = asked.pop("location")  # it has neither, and one of its own
    assert both.get("/api/thing/ent_VALVE").json()["inside"] == 3
    asked["equipment"] = asked.pop("own")  # it has several of its own, and Lattice says which is the physical one
    assert both.get("/api/thing/ent_VALVE").json()["inside"] == 3
    asked["location"] = asked.pop("equipment")
    asked["network"] = {"roots": [{"id": "ent_VALVE", "kind": "site", "children": [], "more": 0}]}
    assert both.get("/api/thing/ent_VALVE").json()["inside"] is None  # Helm goes by one of them
    asked["network"] = tree
    room["more"] = 3
    assert both.get("/api/thing/ent_VALVE").json()["inside"] is None  # not all of them are listed
    fake.down = {"lattice"}
    assert phone.get("/api/thing/ent_VALVE").json()["inside"] is None


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_page_says_what_a_hold_for_work_stops_before_and_after() -> None:
    script = "".join((Path(conn.__file__).parent / "static" / x).read_text() for x in ("commands.js", "cards.js")) + """
    drawCards = () => {};
    const esc = String, main = {}, errors = () => "", knownHere = () => "", values = () => "";
    const wireKnown = () => {}, putTyped = () => {}, drawNotes = () => {}, drawSecond = () => {}, drawPapers = () => {};
    const chartsPlace = () => "", drawCharts = () => {}, spotPlace = () => "", drawSpot = () => {};
    const timeOf = () => null, chartsKey = (x) => x;
    const document = {getElementById: () => ({querySelector: () => ({})})}; let turn = 0, given_;
    helmHere = async () => true; const api = async () => given_;
    const v = {id: "s", name: "Lake", viewer: "adam", errors: {}, holds: [], actions: [], commands: [], inside: 214, state: []};
    const by = who => ({id: "h", target: "s", name: "Lake", by: who, for_work: true, reason: "batteries"});
    (async () => { const out = [];
      for (const x of [v, {...v, inside: null}, {...v, inside: 0}, {...v, holds: [by("adam")]}, {...v, holds: [by("kate")]},
                       {...v, holds: [by("adam"), by("kate")]}])
        { given_ = x; await thingView("s"); out.push(main.innerHTML); }
      console.log(JSON.stringify(out)); })();"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    before, unknown, alone, own, other, two = json.loads(out.stdout)
    assert "switches Lake or any of the 214 things in it until you say you're done" in before
    assert "Alarms and pages go on as before" in before and "not for remembering something" in before
    assert "Hold it and the 214 things in it" in before
    assert "switches Lake or anything in it until" in unknown and "switches Lake until" in alone and ">Hold it<" in alone
    assert "I'm done: lift the hold on Lake" in own and "any of the 214 things in it until you say you're done. Alarms" in own
    assert "until kate is done. Alarms" in other
    assert two.count("until you and kate are done. Alarms") == 2 and "until you say you're done. Alarms" not in two
    mine, hers = WORK | {"by": "adam"}, WORK
    assert [until(h, "adam") for h in ([mine], [hers], [mine, hers])] == [
        "you say you're done", "kate is done", "you and kate are done"]  # fmt: skip


def test_a_hold_says_what_it_is_on(phone: TestClient, fake: Fake) -> None:
    assert act(phone, "hold", "x", on="house").status_code == 422
    assert act(phone, "hold", "").status_code == 422
    assert not [c for c in fake.calls if c[1] == "POST"]


def test_lifting_says_why(phone: TestClient, fake: Fake) -> None:
    assert act(phone, "lift_hold", "hold_1", reason=" ").status_code == 422
    assert not [c for c in fake.calls if c[1] == "POST"]
    assert act(phone, "lift_hold", "hold_1", reason="they left").status_code == 200
    assert fake.calls[-1] == ("helm", "POST", "/holds/hold_1/lift", {"by": "adam", "reason": "they left"})


def test_the_panels_name_the_thing_and_who_paused_it(phone: TestClient, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    fake.holds = [HOLD | {"command_id": "cmd_1"}, HOLD | {"target": "ent_VALVE"}, HOLD | {"site": "lake"},
                  HOLD | {"target": "ent_X"}]
    monkeypatch.setitem(conftest.COMMAND, "holds", fake.holds[:1])
    commands, _, holds = phone.get("/api/overview").json()  # between them, what waits for a second person
    assert (commands["rows"][0]["name"], commands["rows"][0]["on_hold"]) == ("Main loop valve", "by kate")
    assert [h["what"] for h in holds["rows"]] == ["Main loop valve: valve.set_position", "Main loop valve", "everything at lake",
                                                  "ent_X"]


def test_without_lattice_the_id_is_the_name(phone: TestClient, fake: Fake) -> None:
    fake.down.add("lattice")
    [row] = phone.get("/api/panels/commands").json()["rows"]
    assert row["name"] == "ent_VALVE" and row["on_hold"] is None


def test_a_slow_lattice_holds_nobody_up(phone: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(self: Neighbors, name: str, path: str, **params: Any) -> Any:
        if name == "lattice":
            await asyncio.sleep(30)
        return await get(self, name, path, **params)

    get = Neighbors.get
    monkeypatch.setattr(Neighbors, "get", slow)
    monkeypatch.setattr("conn.names.WAIT", 0.05)
    assert phone.get("/api/panels/commands").json()["rows"][0]["name"] == "ent_VALVE"


def test_an_older_helm_has_nothing_on_hold(phone: TestClient, fake: Fake) -> None:
    fake.holds = None  # type: ignore[assignment]
    assert phone.get("/api/commands").json()["sites"] == []  # so nobody is offered a stop that isn't there
    assert phone.get("/api/panels/holds").json() | {"rows": [], "error": None} == phone.get("/api/panels/holds").json()


def test_the_commands_page_has_what_waits_what_is_held_and_what_ran(phone: TestClient, fake: Fake, monkeypatch: Any) -> None:
    fake.holds = [HOLD | {"site": "hewie"}]
    v = phone.get("/api/commands").json()
    assert [c["name"] for c in v["waiting"]] == ["Main loop valve"] and v["sites"] == ["hewie", "home"] and v["errors"] == {}
    assert [h["what"] for h in v["holds"]] == ["everything at hewie"]
    fake.down.add("relay")  # which only names the sites
    v = phone.get("/api/commands").json()
    assert v["sites"] == ["home"] and "relay" in v["errors"] and v["waiting"]
    fake.down.add("helm")
    assert phone.get("/api/commands").status_code == 502


def test_one_command_has_its_things_name(phone: TestClient) -> None:
    assert phone.get("/api/command/cmd_1").json()["name"] == "Main loop valve"


def test_a_person_withdraws_their_own_command(phone: TestClient, fake: Fake) -> None:
    assert phone.get("/api/command/cmd_1").json()["viewer"] == "adam"  # who the page offers it to
    assert act(phone, "cancel_command", "cmd_1").status_code == 200
    assert fake.calls[-1] == ("helm", "POST", "/commands/cmd_1/cancel", {"by": "adam", "note": ""})


def test_one_thing_with_what_can_be_asked_of_it(phone: TestClient, fake: Fake) -> None:
    fake.holds = [HOLD | {"target": "ent_VALVE"}, HOLD | {"target": "ent_X"}, HOLD | {"site": "lake"}]
    v = phone.get("/api/thing/ent_VALVE").json()
    assert (v["name"], [a["action"] for a in v["actions"]], len(v["commands"])) == ("Main loop valve", ["valve.open_valve"], 1)
    assert [h["target"] for h in v["holds"]] == ["ent_VALVE"] and v["errors"] == {}
    assert v["actions"][0]["own_approval"]  # Helm was told who is looking
    fake.down.add("helm")
    v = phone.get("/api/thing/ent_VALVE").json()
    assert v["actions"] == [] and "helm" in v["errors"]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_one_tap_approves_only_what_the_page_said_it_would() -> None:
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    const esc = String, location = {}, document = {querySelectorAll: () => []}, route = () => log.push("drawn again");
    let log, answer, refuses, acting = false, turn = 0;
    const toast = m => log.push(m);
    const api = async (path, {body}) => {
      const {action} = JSON.parse(body);
      log.push(action);
      if (action === refuses) throw new Error("Helm said no");
      return answer;
    };
    const mine = {own_approval: true, approvals_needed: 1}, theirs = {own_approval: false, approvals_needed: 1};
    const tap = async (shown, now, no) => {
      log = []; location.hash = ""; refuses = no; answer = {id: "cmd_1", state: "pending", ...now};
      await ask("ent_LAMP", {action: "light.turn_on", ...shown}, "");
      return [...log, location.hash].join("|");
    };
    (async () => console.log(JSON.stringify([
      await tap(mine, mine), await tap(theirs, theirs), await tap(theirs, mine), await tap(mine, theirs),
      await tap(mine, {...mine, approvals_needed: 2}), await tap(mine, {...mine, state: "blocked"}),
      await tap(mine, mine, "request_command"), await tap(mine, mine, "approve_command"),
      takes(mine), takes(theirs), takes({...mine, approvals_needed: 2}), takes({approvals_needed: 0})])))();"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    asked = "request_command|#/command/cmd_1"
    assert json.loads(out.stdout) == [
        "request_command|approve_command|#/command/cmd_1", asked,
        asked,  # the policy changed since the page said it waits for someone else
        asked, asked, asked, "request_command|Helm said no|drawn again|",
        "request_command|approve_command|Helm said no|#/command/cmd_1",
        "It runs when you tap, as asked for and approved by you.", "It waits for someone else's approval.",
        "It waits for 2 approvals.", "It runs at once."]  # fmt: skip


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_a_value_is_asked_for_within_what_helm_said() -> None:
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    const esc = String;
    const heat = {name: "temperature", min: 60, max: 82, step: 0.5, unit: "°F", allowed: null, now: 79},
      free = {name: "fan_mode", now: null};
    const put = (p, said) => { try { return paramValue(p, said); } catch (e) { return e.message; } };
    console.log(JSON.stringify([put(heat, "72.5"), put(heat, "0"), put(heat, "82.5"), put(heat, ""), put(heat, "1e999"),
      put(free, "0"), put({name: "fan_mode", allowed: ["auto", "on"]}, "1"), paramHint(heat), paramHint(free),
      paramHint({min: 0}), given({temperature: 72, list: ["a"]}), given({}), given(undefined),
      given({target_temp_high: 76, target_temp_low: 65}), wants({attributes: {temperature: 72}}), wants({value: "on"})]));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    within = "Temperature: from 60 to 82 °F"
    assert json.loads(out.stdout) == [
        72.5, within, within, "Temperature: put in a number", "Temperature: put in a number", 0, "on",
        "now 79 °F, from 60 to 82 °F", "", "at least 0", 'Temperature <b>72</b>, list <b>["a"]</b>', "", "",
        "Heat to <b>65</b>, Cool to <b>76</b>", "Temperature <b>72</b>", "<b>on</b>"]  # fmt: skip


def test_a_command_asked_for_from_a_case_carries_the_case(phone: TestClient, fake: Fake) -> None:
    v = phone.get("/api/case/case_9").json()
    assert [t["id"] for t in v["things"]] == v["case"]["entities"]
    assert v["things"][0]["actions"][0]["action"] == "valve.open_valve", "as Helm offers it, to ask for it by name"
    ask = {"action": "valve.open_valve", "case_id": "case_9"}
    assert act(phone, "request_command", "ent_VALVE", **ask).status_code == 200
    assert fake.calls[-1][:3] == ("helm", "POST", "/commands")
    assert {k: fake.calls[-1][3][k] for k in ("case_id", "correlation")} == {"case_id": "case_9", "correlation": "m_open"}
    sent = [c for c in fake.calls if c[1] == "POST"]
    assert act(phone, "request_command", "ent_VALVE", **ask | {"case_id": "nope"}).status_code == 404
    assert [c for c in fake.calls if c[1] == "POST"] == sent  # nobody knows that case
    fake.down.add("dispatch")
    assert act(phone, "request_command", "ent_VALVE", **ask).status_code == 200  # an open case's valve can't wait for Dispatch
    assert fake.calls[-1][3]["case_id"] == "case_9" and "correlation" not in fake.calls[-1][3]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_a_case_links_to_what_can_be_asked_and_the_command_says_which_case() -> None:
    script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + """
    const esc = String, bare = s => String(s).split("/").pop(), document = {querySelectorAll: () => []}, location = {}, sent = [];
    let acting = false, turn = 0;
    const api = async (path, {body}) => { sent.push(JSON.parse(body).fields); return {id: "cmd_1", state: "pending"}; };
    (async () => {
      await ask("lt-1", {action: "light.turn_on"}, "", {}, "case_9");
      await ask("lt-1", {action: "light.turn_on"}, "");
      console.log(JSON.stringify([toAsk([], "case_9"), toAsk(undefined, "case_9"), toAsk([{id: "lt-1", name: null}], "case 9"),
        toAsk([{id: "lt-1", name: "field/DH", actions: [
          {action: "sim.relight", allowed: true}, {action: "sim.stop", allowed: true},
          {action: "sim.vent", allowed: false, reasons: ["someone is there"]}]}], "case 9", {target: "lt-1", action: "sim.stop"}),
        sent.map(x => x.case_id ?? null)]));
    })();"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    none, missing, one, some, cases = json.loads(out.stdout)
    assert '<button class="wide" data-ask="#/thing/lt-1/case%209/sim.relight">Relight: DH</button>' in some
    assert 'sim.vent" disabled>Vent: DH</button>' in some and "Vent: someone is there" in some
    assert "sim.stop" not in some, "its step asks for that one, with a button of its own"
    assert (none, missing, cases) == ("", "", ["case_9", None])
    assert 'href="#/thing/lt-1/case%209">Everything about lt-1</a>' in one


def test_a_person_asks_for_a_command(phone: TestClient, fake: Fake) -> None:
    assert act(phone, "request_command", "ent_VALVE").status_code == 422
    assert act(phone, "request_command", "", action="valve.open_valve").status_code == 422
    assert act(phone, "request_command", "ent_VALVE", action="valve.open_valve", params="all").status_code == 422
    assert not [c for c in fake.calls if c[1] == "POST"]
    assert act(phone, "request_command", "ent_VALVE", action="valve.open_valve", reason="dry").status_code == 200
    assert fake.calls[-1] == ("helm", "POST", "/commands", {"target": "ent_VALVE", "action": "valve.open_valve", "params": {},
                                                            "requested_by": "adam", "reason": "dry"})
