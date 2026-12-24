"""How people are reached: what goes to Relay for the viewer, and who on call can't be reached (areed145/relay#223)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

HELD = {"on-call": ["adam", "kate"], "plumber": ["kate"], "nobody": []}
ROLES = [{"role": role, "people": people} for role, people in HELD.items()]
ADAM = {"person": "adam", "reached": "confirmed", "channels": ["ntfy"], "set_by": "self", "problem": None}
KATE = {"person": "kate", "reached": "none", "channels": [], "set_by": "nobody", "problem": "no way to be reached"}


class Pieces:
    """Relay and Dispatch, as far as reaching people goes."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, list[tuple[str, str]], Any]] = []
        self.timeout: dict[str, Any] = {}
        self.relay: httpx.Response | None = None  # what Relay answers everything with

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path = f"{r.url.host}{r.url.raw_path.decode().split('?')[0]}"
        self.calls.append((r.method, path, list(r.url.params.multi_items()), json.loads(r.content) if r.content else None))
        self.timeout[path] = r.extensions["timeout"]["read"]
        if r.url.host == "dispatch":
            return httpx.Response(200, json=ROLES)
        if self.relay is not None:
            return self.relay
        return httpx.Response(200, json=[ADAM, KATE] if path == "relay/api/reach" else {"person": "adam", "version": 3})


def start(pieces: Pieces, **more: Any) -> TestClient:
    urls = {"relay": {"url": "http://relay"}, "dispatch": {"url": "http://dispatch"}}
    cfg = Config.model_validate({"viewer": "adam", "panels": ["on_call"], "neighbors": urls, "http": {"console": False}} | more)
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, httpx.MockTransport(pieces)))))


def act(c: TestClient, action: str, **more: Any) -> httpx.Response:
    return c.post("/api/act", json={"action": action} | more)


def test_every_change_is_the_viewers_own_whatever_the_target() -> None:
    p = Pieces()
    c = start(p)
    ways = {"ways": [{"channel": "ntfy", "address": "adams", "when": "always"}]}
    assert act(c, "save_reach", target="kate", fields={"reach": ways, "version": 2}).json()["version"] == 3
    assert act(c, "clear_reach", fields={"version": 3}).status_code == 200
    assert act(c, "test_reach", fields={"channel": "ntfy", "address": "adams"}).status_code == 200
    assert act(c, "confirm_reach", fields={"test": "abc"}, viewer="kate/x").status_code == 200
    assert p.calls == [
        ("PUT", "relay/api/reach/adam", [("version", "2"), ("by", "adam")], ways),
        ("DELETE", "relay/api/reach/adam", [("version", "3"), ("by", "adam")], None),
        ("POST", "relay/api/reach/adam/test", [], {"by": "adam", "channel": "ntfy", "address": "adams"}),
        ("POST", "relay/api/reach/kate%2Fx/arrived", [], {"by": "kate/x", "test": "abc"}),
    ]
    assert p.timeout["relay/api/reach/adam/test"] > 20  # Relay waits that long for a channel


@pytest.mark.parametrize(
    ("action", "fields"),
    [("save_reach", {}), ("clear_reach", {}), ("test_reach", {"channel": "ntfy"}), ("confirm_reach", {})],
)
def test_half_a_change_is_not_sent(action: str, fields: dict[str, Any]) -> None:
    p = Pieces()
    assert act(start(p), action, fields=fields).status_code == 422 and not p.calls


def test_relays_refusal_comes_back_as_it_is() -> None:
    p = Pieces()
    p.relay = httpx.Response(429, json={"detail": "a test page went out just now: wait 10 seconds"})
    r = act(start(p), "test_reach", fields={"channel": "ntfy", "address": "adams"})
    assert r.status_code == 429 and r.json()["detail"].startswith("a test page went out just now")


def test_the_viewers_own_ways() -> None:
    p = Pieces()
    c = start(p)
    assert c.get("/api/reach").json()["version"] == 3 and p.calls[-1][1] == "relay/api/reach/adam"
    assert c.get("/api/reach", params={"viewer": "kate"}).status_code == 200 and p.calls[-1][1] == "relay/api/reach/kate"


def test_a_role_nobody_may_be_reached_for_has_a_warning() -> None:
    p = Pieces()
    c = start(p)
    rows = c.get("/api/on-call").json()
    assert [r["warning"] for r in rows] == ["kate: no way to be reached", "kate: no way to be reached", None]
    assert [r["unreached"] for r in rows] == [{"kate": "no way to be reached"}, {"kate": "no way to be reached"}, {}]
    assert p.calls[-1] == ("GET", "relay/api/reach", [("person", "adam"), ("person", "kate")], None)
    assert p.timeout["relay/api/reach"] < 5  # who is on call doesn't wait long for it
    assert c.get("/api/panels/on_call").json()["rows"] == rows


def test_a_way_nobody_tested_is_a_warning_too() -> None:
    p = Pieces()
    p.relay = httpx.Response(200, json=[ADAM | {"reached": "untested"}, KATE | {"reached": "confirmed", "problem": None}])
    rows = start(p).get("/api/on-call").json()
    assert [r["warning"] for r in rows] == ["adam: no test page has arrived yet", None, None]
    assert not any(r["unreached"] for r in rows)  # it may well arrive


@pytest.mark.parametrize("status", [500, 503, 401])
def test_a_relay_that_cant_say_is_a_warning_not_a_silence(status: int) -> None:
    p = Pieces()
    p.relay = httpx.Response(status, json={"detail": "the store is gone"})
    rows = start(p).get("/api/on-call").json()
    assert rows[1]["warning"] == "kate: Relay can't say if pages arrive" and rows[2]["warning"] is None


def test_a_relay_that_delivers_no_pages_leaves_who_is_on_call() -> None:
    p = Pieces()
    p.relay = httpx.Response(404, json={"detail": "this Relay delivers no pages"})
    rows = start(p).get("/api/on-call").json()
    assert [r["role"] for r in rows] == ["on-call", "plumber", "nobody"] and not any(r["warning"] for r in rows)
    assert start(Pieces(), neighbors={"dispatch": {"url": "http://dispatch"}}).get("/api/on-call").status_code == 200
