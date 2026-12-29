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


FREEZER = {"id": "case_9", "process": "alarm", "title": "Chest Freezer is warm", "state": "open", "priority": "normal",
           "site": "lake", "entities": ["lt-538b57c98d"], "correlation": "m_open", "triage": "pending",
           "opened": "2026-12-20T08:00:00Z", "tasks": [],
           "data": {"response": "Check the door", "consequence": "The food spoils", "respond_within_s": 7200}}
CHAIN = [
    {"id": "m_open", "kind": "sigint.alert.opened", "time": "2026-12-20T08:00:00Z", "correlation": None,
     "source": {"service": "sigint", "site": "lake"}, "data": {"summary": "Chest Freezer is warm"}},
    {"id": "m_case", "kind": "work.case.opened", "time": "2026-12-20T08:00:01Z", "correlation": "m_open",
     "source": {"service": "dispatch", "site": "lake"}, "data": {"title": "Chest Freezer is warm"}},
]
STATE = [{"site": "lake", "entity": "lt-538b57c98d", "refs": ["sensor.chest_freezer_temperature"], "stale": {},
          "components": {"temperature": {"value": "-4.5", "quality": "good", "age_s": 30.0,
                                         "attributes": {"unit_of_measurement": "°C"}}}}]
SOURCES = [{"site": "lake", "source": "homeassistant", "status": "online", "since": "2026-12-20T07:00:00Z",
            "last_seen": "2026-12-20T08:00:00Z", "interval_s": 30, "reason": None}]

INVESTIGATION = {
    "id": "inv_1", "case_id": "case_9", "at": "2026-12-20T08:00:20Z", "note": "", "model": "model-1",
    "unread": {"mode changes": "Relay didn't answer"},
    "hypotheses": [
        {"cause": "The compressor stopped", "verdict": "validated", "evidence": ["e2"], "why": "Its plug is off.", "check": ""},
        {"cause": "Someone turned it off", "verdict": "invalidated", "evidence": ["e3"], "why": "Nobody asked.", "check": ""},
        {"cause": "The <door> is open", "verdict": "inconclusive", "evidence": ["e1"], "why": "", "check": "Look at the door"}],
    "evidence": [
        {"key": "e1", "kind": "alarm", "source": "dispatch", "ref": "case_9", "at": None, "text": "The case: Freezer is warm"},
        {"key": "e2", "kind": "upstream", "source": "dispatch", "ref": "case_7", "at": "2026-12-20T07:50:00Z",
         "text": "Plug, which this depends on, has an open case"},
        {"key": "e3", "kind": "command", "source": "helm", "ref": None, "at": None, "text": "Nobody asked for a command"}],
}  # fmt: skip

SITES = [{"site": "hewie", "status": "online", "since": "2026-12-20T07:00:00Z", "last_seen": "2026-12-20T08:00:00Z",
          "interval_s": 20, "grace": 2, "reason": None}]


HANDOVER = {"id": "handover_1", "state": "offered", "by": "kate", "person": "adam", "role": None, "task_id": None,
            "note": {"summary": "The freezer is filling with frost", "watch": "", "unusual": ""}, "cases": [], "tasks": [],
            "commands": [], "offered": "2026-12-20T08:00:00Z", "due": "2026-12-20T08:15:00Z", "escalated": False}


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
        self.auth: list[str | None] = []  # the Authorization header of each call
        self.down: set[str] = set()
        self.health: dict[str, dict[str, Any]] = {}  # what a neighbor's /healthz says besides being up
        self.text: dict[tuple[str, str], str] = {}  # (host, path) -> a 200 whose body is this text, not JSON
        self.answer: httpx.Response | None = None  # what every POST gets instead of the route's own answer
        self.sites: list[dict[str, Any]] = SITES
        self.reach: list[dict[str, Any]] = []
        self.alerts: list[dict[str, Any]] = [ALERT]
        self.cases: list[dict[str, Any]] = [CASE]
        self.notes: list[dict[str, Any]] | None = []
        self.owed: list[dict[str, Any]] = []  # closed before somebody said what they decided
        self.big: list[dict[str, Any]] = []  # over, and somebody is asked to look back on them
        self.rule: dict[str, Any] | None = None  # which cases are big; None: this Dispatch is too old to say
        self.lessons: list[dict[str, Any]] | None = None  # what Seer says earlier cases taught
        self.options: dict[str, Any] | None = None  # what Seer makes of a step's options; None: it is too old to compare any
        self.drafts: list[dict[str, Any]] | None = None  # the lessons Seer drafted; None: it is too old to draft any
        self.known: dict[str, Any] = {}  # Seer's pages by the thing they are about
        self.changes: list[dict[str, Any]] | None = None  # what Seer would change on them; None: it is too old
        self.investigations: list[dict[str, Any]] | None = None  # Seer's; None: it is too old to have them
        self.waits: list[float] = []
        self.task: dict[str, Any] = TASK  # the viewer's
        self.holds: list[dict[str, Any]] = []  # Helm's
        self.tail: dict[str, list[str]] = {}  # subject pattern -> subjects Relay's tail sends, then it ends

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host = req.url.host
        body = json.loads(req.content) if req.content else {}
        self.calls.append((host, req.method, req.url.path, body))
        self.auth.append(req.headers.get("authorization"))
        self.waits.append(req.extensions["timeout"]["read"])
        if host in self.down:
            raise httpx.ConnectError("refused", request=req)
        if (host, req.url.path) in self.text:
            return httpx.Response(200, text=self.text[host, req.url.path])
        if self.answer is not None and req.method == "POST":
            return self.answer
        if (host, req.url.path) == ("relay", "/api/tail"):
            subjects = self.tail.get(req.url.params["subject"], [])
            sse = ": connected\n\n" + "".join(f"data: {json.dumps({'subject': x, 'id': 'm'})}\n\n" for x in subjects)
            return httpx.Response(200, stream=Tail(sse.encode()), headers={"content-type": "text/event-stream"})
        if req.url.path == "/healthz":
            return httpx.Response(200, json={"ok": True, "site": "home"} | self.health.get(host, {}))
        routes: dict[tuple[str, str, str], Any] = {
            ("relay", "GET", "/api/messages"): CHAIN if req.url.params.get("correlation") else self.alerts,
            ("relay", "GET", "/api/state"): STATE,
            ("relay", "GET", "/api/state/lt-538b57c98d"): STATE,
            ("relay", "GET", "/api/sources"): SOURCES,
            ("relay", "GET", "/api/sites"): self.sites,
            ("relay", "GET", "/api/reach"): self.reach,
            ("dispatch", "GET", "/cases/case_9"): next((c for c in self.cases if c["id"] == "case_9"), FREEZER),
            ("dispatch", "PATCH", "/cases/case_9"): FREEZER | {"state": "closed"},
            ("dispatch", "POST", "/cases/case_9/accept"): FREEZER | {"triage": "accepted"},
            ("dispatch", "POST", "/cases/case_9/decline"): FREEZER | {"triage": "declined", "state": "closed"},
            ("dispatch", "POST", "/cases/case_9/merge"): FREEZER | {"triage": "merged", "state": "closed"},
            ("helm", "GET", "/commands/cmd_1"): COMMAND | {"state": "pending", "correlation": "m_open"},
            ("dispatch", "GET", "/work"): [self.task],
            ("dispatch", "GET", "/notes"): self.notes and [
                x for x in self.notes if req.url.params.get("entity") in (None, x.get("entity"))],
            ("dispatch", "POST", "/notes"): body | {"id": "note_9"},
            ("dispatch", "POST", "/cases/case_9/notes"): body | {"id": "note_9"},
            ("dispatch", "POST", "/notes/note_1/remind"): body | {"id": "note_1"},
            ("dispatch", "POST", "/notes/note_1/done"): {"id": "note_1", "done_by": body.get("person")},
            ("dispatch", "GET", "/handovers"): [HANDOVER],
            ("dispatch", "GET", "/handovers/draft"): {"by": req.url.params.get("for"), "tasks": [TASK], "next": ["kate"]},
            ("dispatch", "GET", "/handovers/handover_1"): HANDOVER,
            ("dispatch", "POST", "/handovers"): HANDOVER,
            ("dispatch", "POST", "/handovers/handover_1/accept"): HANDOVER | {"state": "accepted"},
            ("dispatch", "POST", "/handovers/handover_1/decline"): HANDOVER | {"state": "declined"},
            ("dispatch", "POST", "/handovers/handover_1/withdraw"): HANDOVER | {"state": "withdrawn"},
            ("dispatch", "POST", "/tasks/tsk_1/handoff"): TASK,
            ("seer", "POST", "/ask"): ANSWER,
            ("dispatch", "GET", "/api/on-call"): [
                {"role": "on-call", "people": ["adam"], "source": "rota", "until": "2026-12-28T15:00:00Z", "next": ["kate"]}
            ],
            ("dispatch", "GET", "/cases/case_5"): next(iter([*self.owed, *self.big]), None),
            ("dispatch", "POST", "/cases/case_5/decisions"): next(iter(self.owed), None),
            ("dispatch", "POST", "/cases/case_5/retrospective"): next(iter(self.big), None),
            ("dispatch", "POST", "/cases/case_5/retrospective/skip"): next(iter(self.big), None),
            ("dispatch", "GET", "/api/retrospective-rule"): self.rule,
            ("dispatch", "PUT", "/api/retrospective-rule"): self.rule,
            ("dispatch", "DELETE", "/api/retrospective-rule"): self.rule,
            ("seer", "GET", "/cases/case_9/lessons"): self.lessons,
            ("seer", "GET", "/cases/case_9/options"): self.options,
            ("seer", "GET", "/drafts/lessons"): self.drafts,
            ("seer", "GET", "/drafts/knowledge"): self.changes and [
                d for d in self.changes if req.url.params.get("entity") in (None, d["entity"])],
            **{("seer", "GET", f"/knowledge/{i}"): p for i, p in self.known.items()},
            ("seer", "POST", "/drafts/knowledge/knd_1/accept"): {"version": 1},
            ("seer", "POST", "/drafts/knowledge/knd_1/decline"): {"state": "declined"},
            ("seer", "POST", "/knowledge/ent_VALVE/statements/stm_1/confirm"): {"version": 2},
            ("seer", "POST", "/drafts/lessons/lsd_1/accept"): {"id": "lsn_1"},
            ("seer", "POST", "/drafts/lessons/lsd_1/decline"): {"id": "lsd_1", "state": "declined"},
            ("dispatch", "GET", "/cases"): (self.owed if req.url.params.get("decision_owed_by") else
            self.big if req.url.params.get("retrospective_owed_by") else [
                c for c in self.cases if req.url.params.get("triage") in (None, c.get("triage", "pending"))
            ])[: int(req.url.params.get("limit", 100))],
            ("dispatch", "POST", "/tasks/tsk_1/claim"): TASK | {"state": "claimed", "assignee": body.get("person")},
            ("helm", "GET", "/commands"): [COMMAND],
            ("helm", "GET", "/holds"): self.holds,
            ("helm", "GET", "/actions"): [{"action": "valve.open_valve", "allowed": True, "approvals_needed": 1,
                                           "own_approval": req.url.params.get("by") == "adam"}],
            ("helm", "POST", "/commands"): COMMAND | {"state": "pending"},
            ("helm", "POST", "/holds"): {"id": "hold_1"},
            ("helm", "POST", "/holds/hold_1/lift"): {"id": "hold_1"},
            ("lattice", "GET", "/api"): {"namespaces": [{"name": "home"}, {"name": "lake"}]},
            ("lattice", "GET", "/api/ns/lake/entities/ent_VALVE"): {"id": "ent_VALVE", "name": "Main loop valve"},
            ("helm", "POST", "/commands/cmd_1/cancel"): COMMAND | {"state": "cancelled"},
            ("helm", "POST", "/commands/cmd_1/approve"): COMMAND | {"state": "running"},
            ("seer", "GET", "/answers"): [ANSWER],
            ("seer", "GET", "/investigations"): self.investigations,
        }
        key = (host, req.method, req.url.path)
        if routes.get(key) is not None:  # None: this one is too old to have it
            return httpx.Response(200, json=routes[key])
        if key == ("helm", "POST", "/commands/cmd_2/approve"):
            return httpx.Response(409, json={"detail": "a requester can't approve their own command"})
        return httpx.Response(404, json={"detail": "not found"})


@pytest.fixture(autouse=True)
def no_links(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where the pieces are is up to each test, not the machine it runs on."""
    monkeypatch.delenv("OPS_OS_LINKS", raising=False)


@pytest.fixture(autouse=True)
def nothing_kept(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """So is what a person's console kept: their panels and their project."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("config")))
    monkeypatch.delenv("CONSOLE_KEPT", raising=False)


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
