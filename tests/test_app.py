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
