"""Conn's own Grafana at /charts/: who gets there, and what goes along."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from conn.app import Conn, create_app
from conn.settings import Caller, Config, GrafanaConfig, SignInConfig, Widget, load_config

DEPLOY = Path(__file__).parent.parent / "deploy/grafana"
Ask = Callable[[Config, Conn], TestClient]


class Grafana:
    def __init__(self) -> None:
        self.asked: list[httpx.Request] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        self.asked.append(request)
        headers = {"Content-Type": "text/html", "X-Frame-Options": "deny", "Set-Cookie": "grafana_session=x", "X-Kept": "1"}
        return httpx.Response(200, headers=headers, stream=httpx.ByteStream(b"<p>views</p>"))


@pytest.fixture
def grafana() -> Grafana:
    return Grafana()


@pytest.fixture
def ask(grafana: Grafana) -> Ask:
    def make(cfg: Config, conn: Conn) -> TestClient:
        cfg.grafana = GrafanaConfig(url="http://grafana:3000")
        return TestClient(create_app(cfg, conn, transport=httpx.MockTransport(grafana)), follow_redirects=False)

    return make


def test_it_passes_a_request_on_as_it_came_but_not_the_sign_in(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    cfg.http.token = "secret"
    c = ask(cfg, conn)
    mine = {"Authorization": "Bearer secret", "Cookie": "conn_session=mine", "Cf-Access-Jwt-Assertion": "me", "X-Mine": "1"}
    got = c.get("/charts/d/a%2Fb/x?var=1%202&theme=dark", headers=mine)
    assert (got.status_code, got.text, got.headers["x-kept"]) == (200, "<p>views</p>", "1")
    went = grafana.asked[0]
    assert str(went.url) == "http://grafana:3000/charts/d/a%2Fb/x?var=1%202&theme=dark"
    assert went.headers["x-mine"] == "1"
    assert not {"authorization", "cookie", "cf-access-jwt-assertion"} & set(went.headers)
    assert "set-cookie" not in got.headers and "x-frame-options" not in got.headers
    assert got.headers["content-security-policy"] == "frame-ancestors 'self'"


def test_a_view_can_ask_with_a_body(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    c = ask(cfg, conn)
    assert c.post("/charts/api/ds/query", json={"q": 1}).status_code == 200
    assert grafana.asked[0].content == b'{"q":1}'
    assert c.post("/charts/api/ds/query", content=b"x" * 1_000_001).status_code == 413
    assert c.delete("/charts/api/dashboards/uid/x").status_code == 405
    assert len(grafana.asked) == 1


def test_only_who_is_let_in_gets_there(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    cfg.http.token = "secret"
    cfg.http.callers = [Caller(name="test-kim", token="kims", exercises=["drill"])]
    c = ask(cfg, conn)
    assert c.get("/charts/").status_code == 401
    assert c.get("/charts/", headers={"Authorization": "Bearer kims"}).status_code == 403
    assert not grafana.asked


def test_a_page_goes_to_the_sign_in_and_comes_back(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    cfg.sign_in = SignInConfig(issuer="https://id", client_id="conn", url="https://conn")
    c = ask(cfg, conn)
    got = c.get("/charts/d/rooms?from=now-7d", headers={"Sec-Fetch-Dest": "document"})
    assert (got.status_code, got.headers["location"]) == (303, "/login?next=%2Fcharts%2Fd%2Frooms%3Ffrom%3Dnow-7d")
    assert c.get("/charts/d/rooms", headers={"Sec-Fetch-Dest": "iframe"}).status_code == 401  # a sign-in can't be in a frame
    assert not grafana.asked


def test_without_grafana_the_rest_works(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    plain = TestClient(create_app(cfg, conn))
    assert plain.get("/charts/").status_code == 404
    assert plain.get("/api/info").json()["charts"] is None
    c = ask(cfg, conn)
    grafana.down = True
    got = c.get("/charts/")
    assert got.status_code == 502 and "doesn't answer" in got.json()["detail"]
    assert c.get("/api/info").json()["charts"] == "/charts/"
    assert c.get("/charts").headers["location"] == "/charts/"


@pytest.mark.parametrize("url", ["grafana:3000", "http://grafana/charts", "ftp://grafana", "http://"])
def test_its_address_has_no_path(url: str) -> None:
    with pytest.raises(ValidationError):
        GrafanaConfig(url=url)


def test_the_environment_names_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CONN_CONFIG", raising=False)
    monkeypatch.setenv("CONN_GRAFANA", "http://grafana:3000")
    assert load_config().grafana == GrafanaConfig(url="http://grafana:3000")
    monkeypatch.setenv("CONN_GRAFANA", "")
    assert load_config().grafana is None


def test_the_view_it_starts_with_reads_from_conn() -> None:
    plugin = json.loads((DEPLOY / "plugins/opsos-conn-datasource/plugin.json").read_text())["id"]
    source = yaml.safe_load((DEPLOY / "provisioning/datasources/conn.yaml").read_text())["datasources"][0]
    view = json.loads((DEPLOY / "views/readings.json").read_text())
    used = [x["datasource"] for x in [*view["templating"]["list"], *view["panels"]]]
    assert source["type"] == plugin and used == [{"uid": source["uid"], "type": plugin}] * 3
    assert f"GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS={plugin} " in (DEPLOY / "Dockerfile").read_text()


def test_a_widget_can_be_one_of_its_charts() -> None:
    own: Any = Widget(title="Rooms", url="/charts/d-solo/rooms/?panelId=1")
    assert own.url.startswith("/charts/")
    with pytest.raises(ValidationError):
        Widget(title="Rooms", url="/api/info")
