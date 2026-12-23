"""How cases are worked: what is read from Dispatch to draw a process, and what goes back to it (areed145/relay#224)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

ALARM = {"name": "alarm", "can_change": True, "version": 2, "steps": [{"name": "triage", "role": "on-call"}], "draft": None}
TASK = {"name": "task", "can_change": False, "version": 0, "steps": [{"name": "do"}], "draft": None}
HELD = [{"role": "on-call", "people": ["adam"]}]


class Dispatch:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, list[tuple[str, str]], Any]] = []
        self.down: dict[str, httpx.Response] = {}

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path = r.url.raw_path.decode().split("?")[0]
        self.calls.append((r.method, path, list(r.url.params.multi_items()), json.loads(r.content) if r.content else None))
        if path in self.down:
            return self.down[path]
        if r.method != "GET":
            return httpx.Response(200, json={"process": "alarm", "changed": True, "version": 3})
        found = {"/api/processes": [ALARM, TASK], "/api/on-call": HELD, "/api/processes/alarm": ALARM}
        return httpx.Response(200, json=found[path]) if path in found else httpx.Response(404, json={"detail": "no process"})


def start(dispatch: Dispatch) -> TestClient:
    raw = {"viewer": "adam", "panels": [], "neighbors": {"dispatch": {"url": "http://dispatch"}}, "http": {"console": False}}
    cfg = Config.model_validate(raw)
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, httpx.MockTransport(dispatch)))))


def act(c: TestClient, action: str, fields: dict[str, Any]) -> httpx.Response:
    return c.post("/api/act", json={"action": action, "target": "alarm", "fields": fields})


def test_only_the_processes_a_person_may_change_are_listed() -> None:
    assert start(Dispatch()).get("/api/processes").json() == [ALARM]


def test_an_older_dispatch_is_named_as_the_reason() -> None:
    d = Dispatch()
    d.down["/api/processes"] = httpx.Response(200, json=[{"name": "alarm", "steps": []}])
    r = start(d).get("/api/processes")
    assert r.status_code == 502 and "older" in r.json()["detail"]


def test_a_process_comes_with_who_a_step_can_go_to() -> None:
    d = Dispatch()
    c = start(d)
    assert c.get("/api/processes/alarm").json() == {"process": ALARM, "roles": HELD, "errors": {}}
    assert c.get("/api/processes/nope").status_code == 404
    d.down["/api/on-call"] = httpx.Response(500, text="oops")
    got = c.get("/api/processes/alarm").json()
    assert got["process"] == ALARM and got["roles"] == [] and "dispatch" in got["errors"]


def test_a_change_goes_to_dispatch_whole_and_its_refusal_comes_back() -> None:
    d = Dispatch()
    c = start(d)
    change = {"steps": ALARM["steps"], "stage": "draft"}
    assert act(c, "save_process", {"process": change, "version": 2}).json()["version"] == 3
    assert act(c, "restore_process", {"version": 3, "draft": True}).status_code == 200
    assert d.calls == [
        ("PUT", "/api/processes/alarm", [("version", "2"), ("by", "adam")], change),
        ("DELETE", "/api/processes/alarm", [("version", "3"), ("draft", "true"), ("by", "adam")], None),
    ]
    d.down["/api/processes/alarm"] = httpx.Response(422, json={"detail": "nobody holds 'opps'"})
    refused = act(c, "save_process", {"process": change | {"stage": "on"}, "version": 3})
    assert refused.status_code == 422 and refused.json()["detail"] == "nobody holds 'opps'"


@pytest.mark.parametrize(("action", "fields"), [("save_process", {"version": 1}), ("restore_process", {})])
def test_a_change_says_what_and_which_version(action: str, fields: dict[str, Any]) -> None:
    d = Dispatch()
    assert act(start(d), action, fields).status_code == 422 and not d.calls


def test_the_phone_gets_the_script() -> None:
    c = start(Dispatch())
    assert "/static/processes.js" in c.get("/m/").text
    assert "stepForm" in c.get("/static/forms.js").text
    assert "stepView" in c.get("/static/processes.js").text
