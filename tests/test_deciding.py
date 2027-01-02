"""What the page of a command that waits says to whoever approves it (#201), and a thing's latest readings."""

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
from conn.neighbors import Neighbors
from conn.settings import Config

from .conftest import Fake

COMMAND = {
    "id": "cmd_7", "action": "compressor.start", "target": "lt-glcb", "state": "pending", "requested_by": "jo", "owner": "jo",
    "reason": "fans reset", "case_id": "case_9", "approvals_needed": 1, "approvers": ["control-room"], "approvals": [],
    "holds": [], "expires": "2026-12-27T04:37:05Z", "own_approval": False,
    "checks": {"policy": "start", "looks_at": ["at most 2 an hour"], "stops": []},
}  # fmt: skip
REFUSED = "the requester can't approve their own command"


def reading(label: str, now: Any, **more: Any) -> dict[str, Any]:
    return {"tag": label, "role": label, "label": label, "unit": "rpm", "entity": "lt-glcb", "thing": "GLC-B", "now": now,
            "at": "2026-12-27T04:20:00+00:00", "limits": [], "alert": None, "states": None, "stands": None} | more  # fmt: skip


class Field(Fake):
    """The gas field: Helm with one waiting command, Lattice with two namespaces, and Sigint with a compressor's readings."""

    def __init__(self) -> None:
        super().__init__()
        self.command: dict[str, Any] = dict(COMMAND)
        self.only: str | None = None  # whose token Helm got, when it is someone's own
        self.asked: list[httpx.QueryParams] = []
        self.sigint: httpx.Response | None = None
        self.readings = [
            reading("vibration", 2, unit="mm/s"), reading("oil", None), reading("running", 0, states=["stopped", "running"]),
            reading("speed", 0, stands="alert", alert={"summary": "Unit B tripped"}),
            reading("load", 41.0, unit="%", stands="moved"),
        ]  # fmt: skip

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path, q = req.url.host, req.url.path, req.url.params
        if (host, path) == ("helm", "/commands/cmd_7"):
            if self.only and q.get("by") not in (None, self.only):
                return httpx.Response(403, json={"detail": f"this token is {self.only}'s, so it can't act as {q['by']}"})
            says = {"refuses": {"approve": REFUSED} if q["by"] == "jo" else {}} if "by" in q else {}
            return httpx.Response(200, json=self.command | says)
        if host == "lattice":
            if path == "/api":
                return httpx.Response(200, json={"namespaces": [{"name": "home"}, {"name": "field"}]})
            if path == "/api/ns/field/entities/lt-glcb":
                return httpx.Response(200, json={"id": "lt-glcb", "name": "northfield/GLC-B"})
        if (host, path) == ("sigint", "/ops/things"):
            self.asked.append(q)
            return self.sigint or httpx.Response(200, json={"things": [{"entity": "lt-glcb", "readings": self.readings}]})
        return super().__call__(req)


@pytest.fixture
def field() -> Field:
    return Field()


def page(field: Field, viewer: str, *without: str, opened_by: str | None = None) -> dict[str, Any]:
    near = {n: {"url": f"http://{n}"} for n in ("relay", "dispatch", "helm", "lattice", "sigint") if n not in without}
    cfg = Config.model_validate({"site": "home", "viewer": viewer, "neighbors": near})
    c = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(field)))))
    asked = c.get("/api/command/cmd_7", params={"viewer": opened_by} if opened_by else {})
    got: dict[str, Any] = asked.raise_for_status().json()
    return got


def drawn(v: dict[str, Any]) -> str:
    out = StringIO()
    Console(file=out, width=140).print(command_view(v))
    return out.getvalue()


def test_the_page_has_what_the_approver_goes_by(field: Field) -> None:
    v = page(field, "kate")
    assert v["case"] == {"id": "case_9", "title": "Chest Freezer is warm"} and v["command"]["refuses"] == {}
    assert field.asked[0]["namespace"] == "field"
    assert [(x["component"], x["value"], x["quality"], x["why"]) for x in v["state"]] == [
        ("speed", "0 rpm", "bad", "Unit B tripped"), ("load", "41%", "good", None),
        ("vibration", "2 mm/s", "good", None), ("running", "stopped", "good", None)]  # fmt: skip
    said = drawn(v)
    assert "1 from control-room" in said and "at most 2 an hour" in said and "runs out" in said
    assert "Chest Freezer is warm" in said and "You can't approve" not in said


def test_whoever_helm_would_refuse_is_told_so(field: Field) -> None:
    v = page(field, "jo")
    assert v["command"]["refuses"] == {"approve": REFUSED} and f"You can't approve this: {REFUSED}." in drawn(v)
    field.command["checks"] = {"policy": "start", "looks_at": [], "stops": ["more than 2 per hour on lt-glcb"]}
    assert "more than 2 per hour" in drawn(page(field, "jo"))


def test_a_console_opened_by_someone_else_is_told_about_them(field: Field) -> None:
    v = page(field, "jo", opened_by="kate")
    assert v["viewer"] == "kate" and v["command"]["refuses"] == {}


def test_a_reading_in_alarm_comes_before_all_that_moved(field: Field) -> None:
    field.readings = [reading(f"r{i}", i, stands="moved") for i in range(9)] + [reading("temp", 9, stands="past"),
                                                                              reading("trip", 1, stands="alert")]  # fmt: skip
    assert [x["component"] for x in page(field, "kate")["state"]][:3] == ["trip", "temp", "r0"]


def test_a_value_that_relay_has_too_is_there_once(field: Field, monkeypatch: Any) -> None:
    said = [{"entity": "lt-glcb", "components": {"SPEED": {"value": 1, "quality": "good"}}}]
    monkeypatch.setattr("tests.conftest.STATE", said)
    field.command["target"] = "lt-538b57c98d"
    monkeypatch.setattr("conn.readings.spaces", lambda n, ids: asyncio.sleep(0, {"lt-glcb": "field"}))
    field.readings = [reading("speed", 2), reading("load", 41)]
    # by the name that Sigint has for it
    assert [(x["component"], x["value"]) for x in page(field, "kate")["state"]] == [("speed", "1"), ("load", "41 rpm")]
    field.readings[0] |= {"stands": "past"}  # Relay knows nothing of limits: it would say that all is well
    assert [(x["value"], x["quality"]) for x in page(field, "kate")["state"]] == [("2 rpm", "bad"), ("41 rpm", "good")]


def test_a_token_that_is_someones_own_still_shows_the_command(field: Field) -> None:
    field.only = "conn"
    v = page(field, "kate")
    assert v["command"]["id"] == "cmd_7" and "refuses" not in v["command"]


def test_the_rest_of_the_page_does_not_wait_for_the_readings(field: Field, monkeypatch: Any) -> None:
    assert page(field, "kate", "sigint")["state"] == [] == page(field, "kate", "lattice")["state"]
    field.sigint = httpx.Response(404, json={"detail": "Not Found"})  # one too old to say
    assert "sigint" not in page(field, "kate")["errors"]
    field.sigint = httpx.Response(503, json={"detail": "Lattice can't be read"})
    assert "sigint" in page(field, "kate")["errors"]

    async def slow(n: Neighbors, ids: Any) -> dict[str, str]:
        await asyncio.sleep(30)
        return {}

    monkeypatch.setattr("conn.readings.spaces", slow)
    monkeypatch.setattr("conn.readings.WAIT", 0.05)
    v = page(field, "kate")
    assert "in time" in v["errors"]["sigint"] and v["command"]["id"] == "cmd_7"
    field.command["state"] = "running"  # its page is read again every 2 seconds
    assert page(field, "kate")["errors"] == {}


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_phone_hides_what_helm_would_refuse() -> None:
    def shown(viewer: str, **more: Any) -> tuple[str, list[str]]:
        c = COMMAND | {"case_id": "case_9"} | more
        v = {"command": c, "viewer": viewer, "case": {"id": "case_9", "title": "<b>B tripped"}}
        v |= {"state": [], "timeline": [], "errors": {}}
        script = (Path(conn.__file__).parent / "static" / "commands.js").read_text() + f"""
        const esc = s => String(s ?? "").replaceAll("<", "&lt;"), when = String, main = {{}}, turn = 0, els = {{}};
        const values = () => "", timeline = values, errors = values, putTyped = () => {{}};
        const api = async () => ({json.dumps(v)}), el = () => ({{querySelector: () => ({{}})}});
        const document = {{getElementById: id => main.innerHTML.includes(`id="${{id}}"`) ? els[id] ??= el() : null}};
        const taps = () => Object.keys(els).filter(k => els[k].onclick);
        commandView("cmd_7").then(() => console.log(JSON.stringify([main.innerHTML, taps()])));"""
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
        html, buttons = json.loads(out.stdout)
        return html, buttons

    html, buttons = shown("kate", refuses={})
    assert sorted(buttons) == ["approve", "pause", "reject"]
    for says in ("04:37:05Z", "1 approval from control-room", "at most 2 an hour", "Nothing stops it now", "&lt;b>B tripped"):
        assert says in html
    html, buttons = shown("jo", refuses={"approve": REFUSED, "reject": REFUSED})
    assert sorted(buttons) == ["pause", "withdraw"] and f"You can't approve this: {REFUSED}." in html
    html, buttons = shown("sam", refuses={"approve": "no role", "reject": "no role"})
    assert buttons == ["pause"]
    stopped = {"looks_at": [], "stops": ["too hot"]}
    html, buttons = shown("kate", checks=stopped, approvals=[{"by": "lee"}], approvals_needed=2)
    assert "too hot" in html and "Helm checked" not in html and "Nothing stops it now" not in html
    assert "2 approvals from control-room, has lee's" in html
    html, buttons = shown("kate", holds=[{"by": "lee", "command_id": "cmd_7"}])
    assert "approve" not in buttons and "Nothing stops it now" not in html
    old = {k: None for k in ("checks", "expires", "approvers")}  # an older Helm: as before
    assert sorted(shown("jo", **old)[1]) == ["approve", "pause", "withdraw"]
    assert shown("kate", state="succeeded")[1] == []
