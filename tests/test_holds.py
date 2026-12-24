"""Pausing: putting a command, a thing or a site on hold, lifting it, and seeing which commands are held."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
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
    commands, holds = phone.get("/api/overview").json()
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
    fake.down.add("helm")
    v = phone.get("/api/thing/ent_VALVE").json()
    assert v["actions"] == [] and "helm" in v["errors"]


def test_a_person_asks_for_a_command(phone: TestClient, fake: Fake) -> None:
    assert act(phone, "request_command", "ent_VALVE").status_code == 422
    assert act(phone, "request_command", "", action="valve.open_valve").status_code == 422
    assert act(phone, "request_command", "ent_VALVE", action="valve.open_valve", params="all").status_code == 422
    assert not [c for c in fake.calls if c[1] == "POST"]
    assert act(phone, "request_command", "ent_VALVE", action="valve.open_valve", reason="dry").status_code == 200
    assert fake.calls[-1] == ("helm", "POST", "/commands", {"target": "ent_VALVE", "action": "valve.open_valve", "params": {},
                                                            "requested_by": "adam", "reason": "dry"})
