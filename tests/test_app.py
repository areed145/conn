from __future__ import annotations

from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.settings import Config

from .conftest import Fake


def client(cfg: Config, conn: Conn) -> TestClient:
    return TestClient(create_app(cfg, conn))


def test_console_and_health_are_open(cfg: Config, conn: Conn) -> None:
    cfg.http.token = "t"
    c = client(cfg, conn)
    assert c.get("/healthz").json() == {"ok": True, "site": "home"}
    assert "Conn" in c.get("/").text
    assert c.get("/static/logo.svg").status_code == 200
    assert c.get("/api/overview").status_code == 401
    assert c.get("/api/overview", headers={"Authorization": "Bearer t"}).status_code == 200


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


def test_the_owners_refusal_comes_back(cfg: Config, conn: Conn) -> None:
    c = client(cfg, conn)
    r = c.post("/api/act", json={"action": "approve_command", "target": "cmd_2"})
    assert r.status_code == 502 and "409" in r.json()["detail"]
    assert c.post("/api/act", json={"action": "open_valve", "target": "x"}).status_code == 404
    assert c.post("/api/act", json={"action": "claim_task"}).status_code == 422
    assert c.post("/api/act", json={"action": "ask"}).status_code == 422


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


def test_command_view_and_phone_page(cfg: Config, conn: Conn) -> None:
    c = client(cfg, conn)
    v = c.get("/api/command/cmd_1").json()
    assert v["command"]["state"] == "pending" and len(v["timeline"]) == 2
    page = c.get("/m/")
    assert page.status_code == 200 and "#/case/" in page.text and "accept_case" in page.text
