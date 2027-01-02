from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from rich.console import Console

import conn.app as conn_app
from conn.app import Conn, create_app
from conn.console import case_view, command_view
from conn.neighbors import NeighborError
from conn.settings import Config, SignInConfig
from conn.views import _line

from .conftest import ANSWER, FREEZER, INVESTIGATION, Fake

NODE = shutil.which("node")


def client(cfg: Config, conn: Conn) -> TestClient:
    return TestClient(create_app(cfg, conn))


def test_console_and_health_are_open(cfg: Config, conn: Conn) -> None:
    cfg.http.token = "t"
    c = client(cfg, conn)
    assert c.get("/healthz").json() == {"ok": True, "site": "home"}
    assert "<title>conn</title>" in c.get("/").text  # the terminal console
    assert "<title>Conn</title>" in c.get("/panels").text and c.get("/m/").status_code == 200
    assert c.get("/static/logo.svg").status_code == 200
    assert c.get("/api/overview").status_code == 401
    assert c.get("/api/overview", headers={"Authorization": "Bearer t"}).status_code == 200


def test_the_terminal_console_can_be_off_open_or_signed_in(cfg: Config, conn: Conn, monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    monkeypatch.setattr("conn.terminal.mount", lambda app, **kw: commands.append(kw["command"]))
    client(cfg, conn)
    cfg.http.token = "t"
    client(cfg, conn)
    cfg.http.console_sign_in = False
    client(cfg, conn)
    cfg.http.console_act = True
    client(cfg, conn)
    # Nobody says who they are in an open console, so it changes nothing unless told to, and never approves commands.
    assert [x[-1] for x in commands][2:] == ["--read-only", "--no-approvals"]
    assert commands[0][-1] == "--read-only" and not commands[1][-1].startswith("--")  # with no token there's nobody to ask either
    cfg.http.console = False
    r = client(cfg, conn).get("/", follow_redirects=False)
    assert r.is_redirect and r.headers["location"] == "web" and len(commands) == 4
    cfg.http.console, cfg.http.token = True, None
    cfg.sign_in = SignInConfig(issuer="https://id", client_id="conn", url="https://conn")
    cfg.http.console_sign_in = False  # open to anyone, with nothing for it to read with
    assert client(cfg, conn).get("/", follow_redirects=False).is_redirect and len(commands) == 4


def test_info_and_panels(cfg: Config, conn: Conn) -> None:
    c = client(cfg, conn)
    info = c.get("/api/info").json()
    assert info["neighbors"] == ["dispatch", "helm", "relay", "seer"]
    assert "approve_command" in info["actions"]
    assert c.get("/api/panels/cases").json()["rows"][0]["id"] == "case_1"
    assert c.get("/api/panels/weather").status_code == 404


def test_actions_go_to_the_owner_with_who_is_asking(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = client(cfg, conn)
    r = c.post("/api/act", json={"action": "claim_task", "target": "tsk_1"})
    assert r.status_code == 200 and r.json()["assignee"] == "adam"
    r = c.post("/api/act", json={"action": "approve_command", "target": "cmd_1", "fields": {"note": "ok"}, "viewer": "sam"})
    assert r.json()["state"] == "running"
    assert ("helm", "POST", "/commands/cmd_1/approve", {"by": "sam", "note": "ok"}) in fake.calls


def test_a_site_that_cant_be_reached_is_the_owners_refusal(cfg: Config, conn: Conn, fake: Fake) -> None:
    c, asked = client(cfg, conn), {"action": "claim_task", "target": "tsk_1"}
    said = "hewie can't be reached, so nothing was changed."
    fake.answer = httpx.Response(503, json={"detail": said})
    r = c.post("/api/act", json=asked)
    assert (r.status_code, r.json()) == (503, {"detail": said})
    assert fake.waits[-1] > 10  # Dispatch waits that long for the site before it says so
    fake.answer = httpx.Response(503, text="<html>no server</html>")  # what stands before a Dispatch that is down
    assert c.post("/api/act", json=asked).status_code == 502
    fake.answer = httpx.Response(504, json={"detail": said})  # the site may have done it
    r = c.post("/api/act", json=asked)
    assert r.status_code == 502 and said in r.json()["detail"]


def test_the_owners_refusal_comes_back(cfg: Config, conn: Conn) -> None:
    c = client(cfg, conn)
    r = c.post("/api/act", json={"action": "reject_command", "target": "cmd_1", "fields": {"note": " "}})
    assert r.status_code == 422 and "why" in r.json()["detail"]
    r = c.post("/api/act", json={"action": "approve_command", "target": "cmd_2"})
    assert r.status_code == 409 and r.json() == {"detail": "a requester can't approve their own command"}
    r = c.post("/api/act", json={"action": "claim_task", "target": "gone"})
    assert r.status_code == 404 and r.json() == {"detail": "not found"}
    assert c.post("/api/act", json={"action": "open_valve", "target": "x"}).status_code == 404
    assert c.post("/api/act", json={"action": "claim_task"}).status_code == 422
    assert c.post("/api/act", json={"action": "ask"}).status_code == 422


def test_only_an_owner_that_could_not_answer_is_a_502(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = client(cfg, conn)
    approve = {"action": "approve_command", "target": "cmd_1"}
    for status in (401, 500, 503):  # Conn's own token is wrong, or Helm is broken: not a refusal of this person
        fake.answer = httpx.Response(status, json={"detail": "x"})
        r = c.post("/api/act", json=approve)
        assert r.status_code == 502 and f"helm answered {status}" in r.json()["detail"]
    fake.answer = httpx.Response(403, text="not JSON")
    assert c.post("/api/act", json=approve).json() == {"detail": "not JSON"}
    fake.answer = None
    fake.down.add("helm")
    assert c.post("/api/act", json=approve).status_code == 502


def test_triage_actions_go_to_dispatch(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = client(cfg, conn)
    assert c.post("/api/act", json={"action": "accept_case", "target": "case_9"}).json()["triage"] == "accepted"
    assert ("dispatch", "POST", "/cases/case_9/accept", {"person": "adam"}) in fake.calls
    r = c.post("/api/act", json={"action": "decline_case", "target": "case_9", "fields": {"reason": "door was open"}})
    assert r.json()["triage"] == "declined"
    assert ("dispatch", "POST", "/cases/case_9/decline", {"by": "adam", "reason": "door was open"}) in fake.calls
    assert c.post("/api/act", json={"action": "merge_case", "target": "case_9"}).status_code == 422
    r = c.post("/api/act", json={"action": "merge_case", "target": "case_9", "fields": {"into": "case_1"}})
    assert r.json()["triage"] == "merged"


def test_triage_state_and_sources_panels(cfg: Config, conn: Conn, fake: Fake) -> None:
    cfg.panels = ["triage", "state", "sources"]
    c = client(cfg, Conn(cfg, conn.neighbors))
    assert c.get("/api/panels/triage").json()["error"] is None
    assert any(call[2] == "/cases" for call in fake.calls)
    row = c.get("/api/panels/state").json()["rows"][0]
    assert (row["name"], row["component"], row["value"], row["quality"]) == (
        "sensor.chest_freezer_temperature", "temperature", "-4.5 °C", "good")
    assert c.get("/api/panels/sources").json()["rows"][0]["status"] == "online"


def test_case_view_brings_what_seer_found(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    v = c.get("/api/case/case_9").json()
    assert v["investigation"] is None and "seer" not in v["errors"]  # an older Seer has no such list
    fake.investigations = [INVESTIGATION]
    v = c.get("/api/case/case_9").json()
    assert v["investigation"] == INVESTIGATION
    drawn = Console(width=110, record=True, file=io.StringIO())
    drawn.print(case_view(v))
    said = drawn.export_text()
    assert "supported  The compressor stopped" in said and "· Plug, which this depends on, has an open case" in said
    assert "  Its plug is off." in said
    assert "ruled out  Someone turned it off" in said and "not looked at: mode changes (Relay didn't answer)" in said
    drawn.print(case_view(v | {"investigation": INVESTIGATION | {"hypotheses": [], "note": "Nobody weighed them."}}))
    said = drawn.export_text()
    assert "Nobody weighed them." in said and "· Nobody asked for a command" in said


def test_a_case_lists_its_steps_with_who_did_each(cfg: Config, conn: Conn, fake: Fake) -> None:
    v = client(cfg, conn).get("/api/case/case_9").json()
    names = ["triage", "check_the_heat", "call", "write-up"]
    v["case"] |= {"about": "Keep the pipes from freezing", "state": "open", "steps": [{"name": n} for n in names[:3]] + [
        {"name": "write-up", "title": "Say what it was"}], "tasks": [
        {"step": "triage", "state": "cancelled", "title": "Triage"},
        {"step": "triage", "state": "done", "title": "Triage", "assignee": "adam", "updated": "2026-01-02T12:00:00Z"},
        {"step": "check_the_heat", "state": "ready", "title": "Check the heat", "queue": "on-call"}]}  # fmt: skip

    def said() -> str:
        page = Console(width=110, record=True, file=io.StringIO())
        page.print(case_view(v))
        return page.export_text()

    lines = [x.rstrip() for x in said().splitlines()]
    at = lines.index("Steps")
    assert lines[at + 1] == "Keep the pipes from freezing"
    assert re.fullmatch(r"✓ Triage  adam, Jan 02 \d\d:00", lines[at + 2])
    assert lines[at + 3 : at + 6] == ["› Check the heat  now, queue on-call", "· Call", "· Say what it was"]
    # kim took it and adam finished it: Dispatch keeps who took it, and its history says who finished
    v["case"]["tasks"][1] |= {"id": "t2", "assignee": "kim"}
    v["case"]["history"] = [
        {"kind": "work.task.claimed", "actor": "kim", "data": {"task_id": "t2"}},
        {"kind": "work.task.completed", "actor": "adam", "data": {"task_id": "t2"}},
    ]
    assert re.search(r"✓ Triage  adam, Jan 02", said()) and "kim" not in said()
    tasks = v["case"]["tasks"]
    v["case"]["tasks"] = [tasks[1] | {"state": "cancelled"}]
    v["case"]["history"][1]["kind"] = "work.task.cancelled"
    assert "– Triage  not done" in said()  # the alarm cleared, or somebody closed the case
    v["case"]["triage"] = "declined"
    assert re.search(r"✓ Triage  declined by adam, Jan 02", said())
    v["case"] |= {"triage": "merged", "history": []}
    assert re.search(r"✓ Triage  merged, Jan 02", said())  # nothing says by whom, and kim only took it
    v["case"]["tasks"] = [tasks[1], tasks[2] | {"state": "cancelled"}]
    assert "– Check the heat  not done" in said()
    for state, line in (("confirmed", "✓ Check the heat  done"), ("confirming", "› Check the heat  sent"),
                        ("rejected", "– Check the heat  not done"), ("unconfirmed", "– Check the heat  not done")):  # fmt: skip
        v["case"]["tasks"][1]["command"] = {"state": state}  # it cleared the alarm, or it didn't
        assert line in said()
    del v["case"]["tasks"][1]["command"]
    v["case"]["steps"] = v["case"]["steps"][:1]
    assert "Steps" not in said()  # the only step is the one above
    del v["case"]["steps"]
    assert "Steps" not in said()  # an older Dispatch


STORM = [{"name": "look"}, {"name": "count", "branch": "ramp"}, {"name": "standby", "branch": "power"}, {"name": "respond"}]


def test_a_case_several_teams_work_shows_each_teams_step(cfg: Config, conn: Conn, fake: Fake) -> None:
    """areed145/relay#579."""
    asked = {"action": "power.start", "id": "cmd_7", "state": "pending", "params": {}, "target": "ent_1"}
    standby = {"id": "t2", "step": "standby", "state": "ready", "title": "Try it", "queue": "techops", "command": asked}
    tasks = [{"id": "t0", "step": "look", "state": "done", "title": "Look"},
             {"id": "t1", "step": "count", "state": "ready", "title": "Count", "queue": "tow", "mark": "Nobody came"},
             standby]  # fmt: skip
    fake.cases = [FREEZER | {"triage": "accepted", "tasks": tasks, "steps": STORM}]
    fake.task = {"id": "t2", "state": "ready", "queue": "techops"}
    v = client(cfg, conn).get("/api/case/case_9").json()
    assert v["yours"] == ["t2"] and v["asked"]["task_id"] == "t2"  # not only the first open step can ask Helm
    page = Console(width=110, record=True, file=io.StringIO())
    page.print(case_view(v))
    said = page.export_text()
    lines = [x.strip() for x in said.splitlines()]
    at = lines.index("Steps")
    assert lines[at + 1 : at + 6] == [
        "✓ Look", "At the same time:", "›   Count  now, queue tow", "›   Standby  now, queue techops", "· Respond"]  # fmt: skip
    assert "Nobody came" in said and re.search(r"step\s+Try it.*\n\s*and\s+Count", said)  # the viewer's own first
    fake.task = {"id": "elsewhere", "state": "ready"}
    assert client(cfg, conn).get("/api/case/case_9").json()["yours"] == []
    fake.cases = [FREEZER | {"tasks": tasks[:2], "steps": STORM}]
    fake.calls.clear()
    assert client(cfg, conn).get("/api/case/case_9").json()["yours"] == []
    assert "/work" not in [x[2] for x in fake.calls]  # with one step there is nothing to choose


HEAT = {"id": "cmd_7", "state": "pending", "action": "climate.set_temperature", "params": {"temperature": 68},
        "target": "ent_THERMOSTAT", "otherwise": "visit"}  # fmt: skip


def test_a_case_shows_the_command_its_step_asked_for(cfg: Config, conn: Conn, fake: Fake) -> None:
    c, step = client(cfg, conn), {"id": "tsk_1", "step": "heat", "title": "Turn up the heat", "state": "ready", "command": HEAT}

    def got(state: str = "pending", task: str = "ready") -> Any:
        fake.cases = [FREEZER | {"triage": "accepted", "tasks": [step | {"state": task, "command": HEAT | {"state": state}}]}]
        return c.get("/api/case/case_9").json()

    v = got()
    want = {k: HEAT[k] for k in ("id", "state", "action", "params", "target")}
    assert v["asked"] == want | {"task_id": "tsk_1", "name": None}
    page = Console(width=160, record=True, file=io.StringIO())
    page.print(case_view(v))
    said = "This step asked Helm for climate.set_temperature on ent_THERMOSTAT, temperature 68. It waits for approval,"
    assert said in page.export_text()
    assert got("confirming")["asked"]["state"] == "confirming"
    steps = [{"name": "triage"}, {"name": "heat", "command": {"action": "light.turn_off"}}]
    first = {"id": "tsk_1", "step": "triage", "state": "ready"}
    fake.cases = [FREEZER | {"entities": ["ent_THERMOSTAT"], "tasks": [first], "steps": steps}]
    v = c.get("/api/case/case_9").json()  # accepting it opens that step, so the person should know before they do
    assert (v["asked"]["state"], v["asked"]["id"], v["asked"]["target"]) == ("triage", None, "ent_THERMOSTAT")
    page = Console(width=160, record=True, file=io.StringIO())
    page.print(case_view(v))
    assert "Accepting this case asks Helm for light.turn_off on ent_THERMOSTAT." in page.export_text()
    assert got("blocked")["asked"] is None and got("confirmed", "done")["asked"] is None


def test_case_view_brings_the_chain_and_live_values(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = client(cfg, conn)
    v = c.get("/api/case/case_9").json()
    assert v["case"]["title"] == "Chest Freezer is warm" and v["errors"] == {}
    assert [m["kind"] for m in v["timeline"]] == ["sigint.alert.opened", "work.case.opened"]
    assert v["state"][0]["value"] == "-4.5 °C"
    assert c.get("/api/case/nope").status_code == 404
    fake.down.add("relay")
    v = c.get("/api/case/case_9").json()
    assert v["timeline"] == [] and "relay" in v["errors"]  # a neighbor that is down empties only its part
    fake.down.add("dispatch")
    assert c.get("/api/case/case_9").status_code == 502


def test_a_case_names_the_open_cases_it_can_be_part_of(
    cfg: Config, conn: Conn, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    def other(n: int, at: str, **more: Any) -> dict[str, Any]:
        return FREEZER | {"id": f"case_{n}", "title": f"Case {n}", "opened": at} | more

    fake.cases = [
        FREEZER,
        other(1, "2026-12-19T08:00:00Z"),
        other(2, "2026-12-20T08:05:00Z"),
        other(3, "2026-12-20T07:58:00Z"),
        other(4, "2026-12-20T08:00:00Z", copied={"site": "hewie", "reachable": True}),  # worked at another site
        other(5, "soon"),
    ]
    c = client(cfg, conn)
    got = c.get("/api/case/case_9").json()["others"]
    assert [x["id"] for x in got] == ["case_3", "case_2", "case_1", "case_5"]  # the nearest in time first
    assert got[0] == {"id": "case_3", "title": "Case 3", "opened": "2026-12-20T07:58:00Z"}
    get = conn.neighbors.get

    async def fails(name: str, path: str, **q: Any) -> Any:
        if path == "/cases":
            raise NeighborError("dispatch: 503")
        return await get(name, path, **q)

    monkeypatch.setattr(conn.neighbors, "get", fails)
    v = c.get("/api/case/case_9").json()
    assert v["others"] is None and "503" in v["errors"]["dispatch"]  # which isn't the same as none


def test_a_case_names_the_queues_its_step_can_go_to(cfg: Config, conn: Conn) -> None:
    c = client(cfg, conn)  # without an on_call panel, as by default
    assert "on_call" not in cfg.panels and c.get("/api/case/case_9").json()["queues"] == ["on-call"]
    assert c.get("/api/case/case_9").json()["people"] == ["kate"]  # who looks is adam, who is on call
    assert c.get("/api/case/case_9", params={"viewer": "kate"}).json()["people"] == ["adam"]
    page = c.get("/m/").text
    assert "v.queues" in page and 'act("handoff_task", step.id, {queue, note})' in page


def test_a_waiting_command_shows_what_it_acts_on(cfg: Config, conn: Conn) -> None:
    c = client(cfg, conn)
    [panel] = [p for p in c.get("/api/overview").json() if p["name"] == "commands"]
    assert "with" in panel["columns"]
    assert "row.with" in (Path(conn_app.__file__).parent / "static" / "console.html").read_text()  # asked before a yes
    assert "acts_on" in panel["columns"] and "esc(c.acts_on)" in c.get("/static/commands.js").text
    seen = Console(width=100, record=True, file=io.StringIO())
    for acts_on in ("lock.front_door", None):  # None: a command with no such thing, or an older Helm
        seen.print(command_view({"command": {"action": "lock.unlock", "target": "lt-door", "acts_on": acts_on}}))
        assert ("acts on" in seen.export_text()) == bool(acts_on)


def test_command_view_and_phone_page(cfg: Config, conn: Conn) -> None:
    c = client(cfg, conn)
    v = c.get("/api/command/cmd_1").json()
    assert v["command"]["state"] == "pending" and len(v["timeline"]) == 2
    page = c.get("/m/")
    assert page.status_code == 200 and "#/case/" in page.text and "accept_case" in page.text


def test_a_cascade_is_one_line_and_an_answer_says_something(cfg: Config, conn: Conn, fake: Fake, monkeypatch: Any) -> None:
    """relay#103: a trip that sets off 24 alarms was 24 blank lines, and Seer's answer another."""

    def msg(i: int, kind: str, **data: Any) -> dict[str, Any]:
        return {"id": f"m{i}", "kind": kind, "time": f"2026-12-20T08:00:{i:02d}Z", "source": {"service": "x"}, "data": data}

    flood = [
        msg(0, "work.case.opened", title="Unit B tripped"),
        *(msg(i, "work.case.repeated", title=f"GL-{i:02d} is low") for i in range(1, 25)),
        msg(25, "agents.answer.given", question="What do we know?", answer_id="ans_1"),
        msg(26, "work.case.repeated", title="GL-25 is low"),
    ]
    monkeypatch.setattr("tests.conftest.CHAIN", flood)
    monkeypatch.setitem(ANSWER, "text", "\nCheck the cooler fans [les_1].\nThen restart.")
    c = client(cfg, conn)
    lines = c.get("/api/case/case_9").json()["timeline"]
    assert [(m["kind"], m["what"], m.get("count")) for m in lines] == [
        ("work.case.opened", "Unit B tripped", None), ("work.case.repeated", "24 alarms joined this case", 24),
        ("agents.answer.given", "Check the cooler fans [les_1].", None), ("work.case.repeated", "GL-25 is low", None)]
    assert lines[1]["until"] == "2026-12-20T08:00:24Z"
    fake.down.add("seer")
    v = c.get("/api/case/case_9").json()
    assert "seer" in v["errors"] and len(v["timeline"]) == 4  # the rest of the page still works
    assert "Set off with it" in c.get("/m/").text


# relay#347: the control system and Sigint both raise the trip. The second alert set nothing off.
TWICE = [
    {"id": "a1", "title": "Unit B tripped", "state": "open", "joined": "opened"},
    {"id": "a2", "title": "GL-07 is low", "state": "open", "joined": "grouped"},
    {"id": "a3", "title": "Trip contact on unit B", "state": "cleared", "joined": "same"},
]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_phone_lists_an_alarm_raised_by_two_systems_once() -> None:
    assert NODE
    page = (Path(conn_app.__file__).parent / "static" / "mobile.html").read_text()
    drawn = re.search(r"^function alerts\(rows\) \{.*?^\}", page, re.S | re.M)
    assert drawn
    script = f"const esc = String;\n{drawn[0]}\nconsole.log(alerts({json.dumps(TWICE)}) + '|' + alerts({json.dumps(TWICE[:2])}));"
    got = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    both, one = got.split("|")
    assert "Set off with it (1, 1 still open)" in both and "Seen a second way (1, all cleared)" in both
    assert both.index("GL-07 is low") < both.index("Seen a second way") < both.index("Trip contact on unit B")
    assert "Seen a second way" not in one


# relay#349: Lattice lists 500 at most, and says when there are more.
@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_phone_says_when_a_case_affects_more_than_it_lists() -> None:
    assert NODE
    page = (Path(conn_app.__file__).parent / "static" / "mobile.html").read_text()
    drawn = re.search(r"^function impact\(rows, truncated\) \{.*?^\}", page, re.S | re.M)
    assert drawn
    wells = json.dumps([{"id": f"w{i}", "name": f"GL-{i}"} for i in range(1, 8)])
    script = f"const esc = String;\n{drawn[0]}\nconsole.log(impact({wells}, true) + '|' + impact({wells}, false));"
    cut, whole = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout.split("|")
    assert "7 or more, such as GL-1, GL-2, GL-3, GL-4, GL-5</p>" in cut
    assert "or more" not in whole and "GL-5 and 2 more" in whole


def test_a_case_that_affects_more_than_it_lists_says_so() -> None:
    def drawn(**more: Any) -> str:
        c = Console(file=io.StringIO(), width=100)
        wells = [{"id": f"w{i}", "name": f"GL-{i}"} for i in range(1, 8)]
        c.print(case_view({"case": {"id": "case_9", "title": "Unit B tripped", "impact": wells, **more}}))
        return c.file.getvalue()  # type: ignore[attr-defined]

    cut, whole = drawn(impact_truncated=True), drawn(impact_truncated=False)
    assert "7 or more, such as GL-1, GL-2" in cut and "GL-6" not in cut
    assert "or more" not in whole and "GL-7" in whole


def test_an_alarm_raised_by_two_systems_is_listed_once() -> None:
    drawn = Console(file=io.StringIO(), width=100)
    drawn.print(case_view({"case": {"id": "case_9", "title": "Unit B tripped", "alerts": TWICE}}))
    page = drawn.file.getvalue()  # type: ignore[attr-defined]
    assert "Set off with it (1)" in page and "Seen a second way (1)" in page
    assert page.index("GL-07 is low") < page.index("Seen a second way") < page.index("Trip contact on unit B")


def test_the_timeline_says_who_was_paged_and_what_was_marked(
    cfg: Config, conn: Conn, fake: Fake, monkeypatch: Any
) -> None:
    """relay#113: a command that expired reached nobody; now its step is marked and its holder is paged."""

    def msg(i: int, kind: str, **data: Any) -> dict[str, Any]:
        at = f"2026-12-20T08:00:{i:02d}Z"
        return {"id": f"m{i}", "kind": kind, "time": at, "source": {"service": "dispatch"}, "data": data}

    told = [
        msg(0, "work.task.marked", step="respond", mark="navaid.transfer was not approved in time"),
        msg(1, "work.page.requested", title="Not approved in time: navaid.transfer", to=["ben"], reason="event"),
    ]
    monkeypatch.setattr("tests.conftest.CHAIN", told)
    c = client(cfg, conn)
    assert [(m["what"], m["by"]) for m in c.get("/api/case/case_9").json()["timeline"]] == [
        ("navaid.transfer was not approved in time", "dispatch"), ("Not approved in time: navaid.transfer", "to ben")]
    assert "t.mark" in c.get("/m/").text


@pytest.mark.parametrize("state, triage, says", [
    ("open", "pending", "waits for triage"), ("open", "accepted", "open, accepted"),
    ("cancelled", "declined", "cancelled, a false alarm"), ("cancelled", "merged", "cancelled, part of another case"),
    ("open", None, "open")])  # fmt: skip
def test_a_case_says_where_it_stands_in_words(
    cfg: Config, conn: Conn, fake: Fake, state: str, triage: str | None, says: str
) -> None:
    fake.cases = [FREEZER | {"state": state, "triage": triage}]
    v = client(cfg, conn).get("/api/case/case_9").json()
    assert v["says"] == says
    assert [m["says"] for m in v["timeline"]] == ["alert opened", "case opened"]


def test_who_is_on_call(cfg: Config, conn: Conn) -> None:
    cfg.panels = ["on_call"]
    [row] = client(cfg, Conn(cfg, conn.neighbors)).get("/api/panels/on_call").json()["rows"]
    assert row["people"] == ["adam"] and row["next"] == ["kate"]


def test_a_decision_goes_to_dispatch(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = client(cfg, conn)
    fake.owed = [{"id": "case_5", "title": "Kitchen is cold"}]
    said = {"decided": "Drive out", "why": "It is freezing", "options": ["Wait"], "other": 1}
    assert c.post("/api/act", json={"action": "decide_case", "target": "case_5", "fields": said}).status_code == 200
    said = {"by": "adam", "decided": "Drive out", "why": "It is freezing", "options": ["Wait"]}
    assert ("dispatch", "POST", "/cases/case_5/decisions", said) in fake.calls
    r = c.post("/api/act", json={"action": "decide_case", "target": "case_5", "fields": {"decided": " "}})
    assert r.status_code == 422 and "what was decided" in r.json()["detail"]


def test_the_undecided_panel_has_only_the_viewers_own(cfg: Config, conn: Conn, fake: Fake) -> None:
    cfg.panels = ["undecided"]
    c = client(cfg, Conn(cfg, conn.neighbors))
    fake.owed = [{"id": "case_5", "decision_owed_by": "adam"}, {"id": "case_6"}]  # an older Dispatch gives every case
    assert [r["id"] for r in c.get("/api/panels/undecided").json()["rows"]] == ["case_5"]


def test_a_decision_in_the_chain_says_what_was_decided() -> None:
    m = {"kind": "work.decision.made", "data": {"title": "Kitchen is cold", "decided": "Drive out", "by": "adam"}}
    assert (_line(m)["what"], _line(m)["by"]) == ("Drive out", "adam")


def test_a_line_about_a_step_names_it() -> None:
    """Two steps that end with their case read as the same line, such as "cleared" twice (#38)."""
    ended = [{"step": s, "assignee": "adam", "queue": "ops", "reason": "cleared"} for s in ("look", "tell")]
    assert [_line({"kind": "work.task.cancelled", "data": d})["what"] for d in ended] == ["look: cleared", "tell: cleared"]
    opened = {"step": "look", "title": "Kitchen is cold", "queue": "ops"}
    assert _line({"kind": "work.task.created", "data": opened})["what"] == "look"
    done = {"step": "look", "result": {}}
    assert _line({"kind": "work.task.completed", "data": done})["what"] == "look"
    assert _line({"kind": "work.task.completed", "data": done | {"assignee": "adam"}})["what"] == "look (adam had it)"
    moved = {"to_queue": "ops", "summary": "Adam is away", "assignee": "adam"}
    assert _line({"kind": "work.task.handed_off", "data": moved})["what"] == "Adam is away (adam had it)"


def test_two_steps_that_are_claimed_are_two_different_lines(cfg: Config, conn: Conn, fake: Fake, monkeypatch: Any) -> None:
    """Dispatch doesn't name the step when someone claims it, and the case has its steps (#38)."""

    def claimed(i: int, task: str) -> dict[str, Any]:
        return {"id": f"m{i}", "kind": "work.task.claimed", "time": f"2026-12-20T08:00:{i:02d}Z", "source": {},
                "data": {"case_id": "case_9", "task_id": task, "assignee": "adam"}}

    monkeypatch.setattr("tests.conftest.CHAIN", [claimed(1, "task_1"), claimed(2, "task_gone")])
    fake.cases = [FREEZER | {"tasks": [{"id": "task_1", "step": "look", "title": "Look at it"}]}]
    lines = client(cfg, conn).get("/api/case/case_9").json()["timeline"]
    assert [m["what"] for m in lines] == ["Look at it", ""]


def test_a_person_looks_back_on_a_big_case(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    fake.big = [{"id": "case_5", "retrospective_owed_by": "adam"}, {"id": "case_6"}]
    cfg.panels = ["retrospectives"]
    rows = TestClient(create_app(cfg, Conn(cfg, conn.neighbors))).get("/api/panels/retrospectives").json()["rows"]
    assert [r["id"] for r in rows] == ["case_5"], "an older Dispatch gives every case"
    said = {"lesson": "Check the breaker", "why": "", "follow_ups": ["Label it"], "by": "kate"}
    act = {"action": "write_retrospective", "target": "case_5"}
    assert c.post("/api/act", json=act | {"fields": said}).status_code == 200
    sent = {"by": "adam", "lesson": "Check the breaker", "follow_ups": ["Label it"]}
    assert fake.calls[-1] == ("dispatch", "POST", "/cases/case_5/retrospective", sent)
    r = c.post("/api/act", json=act | {"fields": {"lesson": " "}})
    assert r.status_code == 422 and "fields.lesson" in r.json()["detail"]
    assert c.post("/api/act", json={"action": "skip_retrospective", "target": "case_5"}).status_code == 200
    assert fake.calls[-1] == ("dispatch", "POST", "/cases/case_5/retrospective/skip", {"by": "adam", "reason": ""})


def test_which_cases_are_big_is_dispatchs_to_say(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    assert c.get("/api/retrospective-rule").status_code == 404, "an older Dispatch"
    fake.rule = {"rule": {"alerts": 3}, "own": {}, "changed": True, "version": 2}
    assert c.get("/api/retrospective-rule").json() == fake.rule
    act = {"action": "change_retrospective_rule", "fields": {"rule": {"alerts": 5}, "version": 2}}
    assert c.post("/api/act", json=act).status_code == 200
    assert fake.calls[-1] == ("dispatch", "PUT", "/api/retrospective-rule", {"alerts": 5})
    assert c.post("/api/act", json={"action": "restore_retrospective_rule", "fields": {"version": 2}}).status_code == 200
    assert fake.calls[-1][1:3] == ("DELETE", "/api/retrospective-rule")


def test_a_case_has_what_earlier_ones_taught(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    v = c.get("/api/case/case_9").json()
    assert v["lessons"] == [] and "seer" not in v["errors"], "an older Seer has none to give"
    fake.lessons = [{"id": "lsn_1", "title": "Freezer was warm", "body": "Shut the lid", "why": "it is from the same alarm"}]
    assert c.get("/api/case/case_9").json()["lessons"] == fake.lessons
    fake.down = {"seer"}
    v = c.get("/api/case/case_9").json()
    assert v["lessons"] == [] and v["errors"]["seer"]


def test_a_person_says_what_is_known_about_a_thing(cfg: Config, conn: Conn, fake: Fake) -> None:
    cfg.panels = ["knowledge_drafts"]
    c = TestClient(create_app(cfg, Conn(cfg, conn.neighbors)))
    v = c.get("/api/thing/ent_VALVE").json()
    assert v["known"] is v["knowledge_draft"] is None and "seer" not in v["errors"], "an older Seer keeps none"
    its = c.get("/api/case/case_9").json()
    assert its["known"] == [] and "seer" not in its["errors"]
    [thing] = its["case"]["entities"][:1]
    says = [{"id": "stm_1", "text": "It sticks"}]
    fake.known = {i: {"entity": i, "name": "X", "statements": says} for i in ("ent_VALVE", thing)}
    changes = [{"text": "Oil it", "was": ""}, {"text": "", "was": "It sticks"}]
    fake.changes = [{"id": "knd_1", "entity": "ent_VALVE", "changes": changes}]
    v = c.get("/api/thing/ent_VALVE").json()
    assert v["known"] == fake.known["ent_VALVE"] and v["knowledge_draft"] == fake.changes[0]
    assert c.get("/api/case/case_9").json()["known"] == [fake.known[thing]]
    assert c.get("/api/panels/knowledge_drafts").json()["rows"][0]["change"] == "Oil it; take out: It sticks"

    def act(action: str, target: str, **fields: Any) -> int:
        return c.post("/api/act", json={"action": action, "target": target, "fields": fields}).status_code

    assert act("accept_knowledge", "knd_1", by="kate", words={"c1": "Oil"}, without=["c2"]) == 200
    assert fake.calls[-1] == ("seer", "POST", "/drafts/knowledge/knd_1/accept",
                              {"by": "adam", "words": {"c1": "Oil"}, "without": ["c2"]})  # fmt: skip
    assert act("decline_knowledge", "knd_1", why="No") == 200 and fake.calls[-1][3] == {"by": "adam", "why": "No"}
    assert act("confirm_statement", "ent_VALVE") == 422
    assert act("confirm_statement", "ent_VALVE", statement="stm_1") == 200
    assert fake.calls[-1] == ("seer", "POST", "/knowledge/ent_VALVE/statements/stm_1/confirm", {"by": "adam"})
    fake.down = {"seer"}
    assert c.get("/api/thing/ent_VALVE").json()["errors"]["seer"]


def test_a_person_says_whether_what_seer_drafted_is_a_lesson(cfg: Config, conn: Conn, fake: Fake) -> None:
    cfg.panels = ["lesson_drafts"]
    c = TestClient(create_app(cfg, Conn(cfg, conn.neighbors)))
    fake.big = [{"id": "case_5", "state": "closed"}]
    v = c.get("/api/case/case_5").json()
    assert v["lesson_draft"] is None and "seer" not in v["errors"], "an older Seer drafts none"
    fake.drafts = [{"id": "lsd_1", "case_id": "case_5", "title": "Breaker", "next_time": "Check it"}]
    assert c.get("/api/case/case_5").json()["lesson_draft"] == fake.drafts[0]
    assert c.get("/api/case/case_9").json()["lesson_draft"] is None, "a case that is open has none"
    assert c.get("/api/panels/lesson_drafts").json()["rows"] == fake.drafts
    act = {"action": "accept_lesson", "target": "lsd_1"}
    assert c.post("/api/act", json=act | {"fields": {"by": "kate"}}).status_code == 200
    assert fake.calls[-1] == ("seer", "POST", "/drafts/lessons/lsd_1/accept", {"by": "adam"})
    assert c.post("/api/act", json=act | {"fields": {"title": "Breakers", "body": "Both", "tags": ["x"]}}).status_code == 200
    assert fake.calls[-1][3] == {"by": "adam", "title": "Breakers", "body": "Both"}
    assert c.post("/api/act", json={"action": "decline_lesson", "target": "lsd_1", "fields": {"why": "No"}}).status_code == 200
    assert fake.calls[-1] == ("seer", "POST", "/drafts/lessons/lsd_1/decline", {"by": "adam", "why": "No"})
    fake.down = {"seer"}
    assert c.get("/api/case/case_5").json()["errors"]["seer"]


def test_a_case_says_which_area_sent_it(cfg: Config, conn: Conn) -> None:
    v = TestClient(create_app(cfg, conn)).get("/api/case/case_9").json()

    def said() -> str:
        drawn = Console(width=110, record=True, file=io.StringIO())
        drawn.print(case_view(v))
        return drawn.export_text()

    assert "area" not in said()  # a site without them
    v["case"]["area"] = {"id": "lt-n", "name": "North", "role": "north-pumper", "why": None}
    assert "North, which north-pumper has" in said()
    v["case"]["area"] = {"id": None, "name": None, "role": None, "why": "it is in no area"}
    assert "area" not in said()  # nothing for whoever has the case to do about that
