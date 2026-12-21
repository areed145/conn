"""Fake neighbors: one httpx MockTransport that answers as Relay, Dispatch, Helm and Seer would."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from conn.app import Conn
from conn.neighbors import Neighbors
from conn.settings import Config

ALERT = {"id": "m1", "kind": "sigint.alert.opened", "time": "2026-12-20T08:00:00Z",
         "source": {"service": "sigint", "site": "home"}, "entities": ["ent_BOILER"],
         "data": {"summary": "Boiler pressure low"}}
TASK = {"id": "tsk_1", "case_id": "case_1", "title": "Check the boiler", "queue": "ops", "priority": "high",
        "due": None, "state": "ready"}
CASE = {"id": "case_1", "process": "alert_response", "title": "Boiler pressure low", "priority": "high", "due": None,
        "occurrences": 2}
COMMAND = {"id": "cmd_1", "action": "valve.set_position", "target": "ent_VALVE", "requested_by": "seer",
           "reason": "Refill to 1.2 bar", "approvals_needed": 1}
ANSWER = {"id": "ans_1", "question": "Why does pressure drop?", "model": "echo", "lessons": ["les_1"],
          "at": "2026-12-20T08:05:00Z"}


class Tail(httpx.AsyncByteStream):
    """Relay's tail: the messages, then an open connection that stays quiet until Conn hangs up."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.body
        await asyncio.Event().wait()


class Fake:
    """Records every request; ``down`` names neighbors that refuse to answer."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str, dict[str, Any]]] = []
        self.down: set[str] = set()
        self.tail: dict[str, list[str]] = {}  # subject pattern -> subjects Relay's tail sends, then it ends

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host = req.url.host
        body = json.loads(req.content) if req.content else {}
        self.calls.append((host, req.method, req.url.path, body))
        if host in self.down:
            raise httpx.ConnectError("refused", request=req)
        if (host, req.url.path) == ("relay", "/api/tail"):
            subjects = self.tail.get(req.url.params["subject"], [])
            sse = ": connected\n\n" + "".join(f"data: {json.dumps({'subject': x, 'id': 'm'})}\n\n" for x in subjects)
            return httpx.Response(200, stream=Tail(sse.encode()), headers={"content-type": "text/event-stream"})
        if req.url.path == "/healthz":
            return httpx.Response(200, json={"ok": True, "site": "home"})
        routes: dict[tuple[str, str, str], Any] = {
            ("relay", "GET", "/api/messages"): [ALERT],
            ("dispatch", "GET", "/work"): [TASK],
            ("dispatch", "GET", "/cases"): [CASE],
            ("dispatch", "POST", "/tasks/tsk_1/claim"): TASK | {"state": "claimed", "assignee": body.get("person")},
            ("helm", "GET", "/commands"): [COMMAND],
            ("helm", "POST", "/commands/cmd_1/approve"): COMMAND | {"state": "running"},
            ("seer", "GET", "/answers"): [ANSWER],
        }
        key = (host, req.method, req.url.path)
        if key in routes:
            return httpx.Response(200, json=routes[key])
        if key == ("helm", "POST", "/commands/cmd_2/approve"):
            return httpx.Response(409, json={"detail": "a requester can't approve their own command"})
        return httpx.Response(404, json={"detail": "not found"})


@pytest.fixture
def fake() -> Fake:
    return Fake()


@pytest.fixture
def cfg() -> Config:
    return Config.model_validate({
        "site": "home", "viewer": "adam",
        "neighbors": {n: {"url": f"http://{n}"} for n in ("relay", "dispatch", "helm", "seer")},
    })


@pytest.fixture
def conn(cfg: Config, fake: Fake) -> Conn:
    return Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(fake)))
