"""The handover screen and the actions behind it: Dispatch's own answers, and what it is sent (relay#50)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.neighbors import NeighborError, Neighbors
from conn.settings import Config
from conn.views import takers

from .conftest import HANDOVER, TASK, Fake


def test_the_screen_is_dispatchs_draft_and_offers(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    v = c.get("/api/handover").json()
    assert v["viewer"] == "adam" and v["draft"]["by"] == "adam" and v["draft"]["next"] == ["kate"]
    assert v["offers"] == [HANDOVER] and v["people"] == ["kate"] and v["roles"] == ["on-call"]
    assert c.get("/api/handover/handover_1").json() == {"viewer": "adam", "handover": HANDOVER}
    assert c.get("/api/handover/nope").status_code == 404
    assert c.get("/api/handovers").json() == {"viewer": "adam", "offers": [HANDOVER]}
    fake.down.add("dispatch")
    assert c.get("/api/handover").status_code == 502


def test_offers_show_when_the_draft_cannot_be_had(cfg: Config, conn: Conn, monkeypatch: pytest.MonkeyPatch) -> None:
    """The draft waits on Helm; accepting what is offered doesn't (relay#50)."""
    get = Neighbors.get

    async def slow(self: Neighbors, name: str, path: str, **params: Any) -> Any:
        if path == "/handovers/draft":
            raise NeighborError("dispatch did not answer")
        return await get(self, name, path, **params)

    monkeypatch.setattr(Neighbors, "get", slow)
    v = TestClient(create_app(cfg, conn)).get("/api/handover").json()
    assert v["offers"] == [HANDOVER] and v["draft"] is None and v["errors"] == {"dispatch": "dispatch did not answer"}


@pytest.mark.parametrize(
    ("action", "target", "fields", "path", "body"),
    [
        ("offer_handover", None, {"person": "kate", "note": {"summary": "x"}}, "/handovers",
         {"by": "adam", "person": "kate", "note": {"summary": "x"}}),
        ("offer_handover", None, {"role": "on-call", "scope": {"cases": ["case_1"]}}, "/handovers",
         {"by": "adam", "role": "on-call", "note": {}, "scope": {"cases": ["case_1"]}}),
        ("accept_handover", "handover_1", {}, "/handovers/handover_1/accept", {"person": "adam"}),
        ("decline_handover", "handover_1", {"reason": "away"}, "/handovers/handover_1/decline", {"by": "adam", "reason": "away"}),
        ("withdraw_handover", "handover_1", {}, "/handovers/handover_1/withdraw", {"person": "adam"}),
        ("handoff_task", "tsk_1", {"person": "kate", "note": "call first"}, "/tasks/tsk_1/handoff",
         {"by": "adam", "person": "kate", "note": "call first"}),
    ],
)
def test_actions(cfg: Config, conn: Conn, fake: Fake, action: str, target: str | None, fields: dict[str, Any], path: str,
                 body: dict[str, Any]) -> None:
    r = TestClient(create_app(cfg, conn)).post("/api/act", json={"action": action, "target": target, "fields": fields})
    assert r.status_code == 200, r.text
    assert fake.calls[-1] == ("dispatch", "POST", path, body)


def test_an_action_needs_to_say_who_to(cfg: Config, conn: Conn) -> None:
    c = TestClient(create_app(cfg, conn))
    for action, fields in (("offer_handover", {}), ("offer_handover", {"person": "a", "role": "b"}), ("handoff_task", {})):
        assert c.post("/api/act", json={"action": action, "target": "tsk_1", "fields": fields}).status_code == 422


def test_a_question_goes_on_its_case(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    c.post("/api/act", json={"action": "ask", "fields": {"question": "What happened?", "case_id": "case_1"}})
    assert fake.calls[-1][3]["case_id"] == "case_1"


async def test_panels(cfg: Config, fake: Fake, conn: Conn, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg.panels = ["handovers", "work"]
    monkeypatch.setitem(TASK, "offer", {"handover_id": "handover_1", "by": "adam", "person": None, "role": "on-call"})
    handovers, work = await Conn(cfg, conn.neighbors).overview()
    assert handovers["rows"][0]["offered"] == "by kate to adam"
    assert handovers["rows"][0]["summary"] == "The freezer is filling with frost"
    assert work["rows"][0]["offered"] == "by adam to whoever is on-call"


def test_who_is_on_call_comes_before_who_is_next() -> None:
    """#205: whoever is on for any role first, each once, and never whoever is handing over."""
    rota = [{"role": "a", "people": ["kim"], "next": ["lee", "adam"]}, {"role": "b", "people": ["kate", "kim"], "next": None}]
    assert takers(rota, "adam") == ["kim", "kate", "lee"]
    assert takers([{"role": "a", "people": ["adam"]}], "adam") == []
