"""Widgets: pages of other services, which Conn names and never reads."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from conn.app import Conn, create_app
from conn.console import Server
from conn.settings import Config, GrafanaConfig, Widget
from conn.story import Which
from conn.tui import ConnConsole

from .conftest import Fake
from .test_alarms_tab import until

ROOMS = Widget(
    title="Room temperatures", url="https://charts/d-solo/climate/?panelId=2&theme={theme}", link="https://charts/d/climate"
)
WIND = Widget(title="Wind rose", url="https://charts/d-solo/weather/?panelId=11&theme={theme}")


def test_the_pages_are_told_which_there_are(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    assert c.get("/api/info").json()["widgets"] == []
    cfg.widgets = [ROOMS, WIND]
    before = len(fake.calls)
    assert c.get("/api/info").json()["widgets"] == [ROOMS.model_dump(), WIND.model_dump()]
    assert len(fake.calls) == before


def test_only_who_is_let_in_is_told(cfg: Config, conn: Conn) -> None:
    cfg.http.token, cfg.widgets = "secret", [ROOMS]
    assert TestClient(create_app(cfg, conn)).get("/api/info").status_code == 401


@pytest.mark.parametrize("url", ["javascript:alert(1)", "//charts/d", "charts/d", "https://", "data:text/html,x"])
def test_an_address_is_a_web_address(url: str) -> None:
    with pytest.raises(ValidationError):
        Widget(title="Rooms", url=url)
    with pytest.raises(ValidationError):
        Widget(title="Rooms", url=WIND.url, link=url)


@pytest.mark.parametrize("page", ["/panels", "/m/"])
def test_both_pages_draw_them(cfg: Config, conn: Conn, page: str) -> None:
    c = TestClient(create_app(cfg, conn))
    assert "drawWidgets(" in c.get(page).text
    assert "function drawWidgets(" in c.get("/static/widgets.js").text


async def test_the_terminal_opens_one_in_a_browser(cfg: Config, conn: Conn, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg.widgets, cfg.live.enabled = [ROOMS, WIND], False
    went: list[str] = []
    app = terminal(cfg, conn)
    monkeypatch.setattr(app, "open_url", lambda url, **_: went.append(url))
    async with app.run_test(size=(120, 40)) as p:
        await until(p, lambda: app.info)
        for keys in (["enter"], ["down", "enter"]):
            await p.press("W")
            await until(p, lambda: isinstance(app.screen, Which))
            await p.press(*keys)
            await until(p, lambda: not isinstance(app.screen, Which))
        assert went == ["https://charts/d/climate", "https://charts/d-solo/weather/?panelId=11&theme=dark"]


async def test_the_terminal_opens_conns_charts_in_full(cfg: Config, conn: Conn, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg.grafana, cfg.live.enabled = GrafanaConfig(url="http://grafana:3000"), False
    went: list[str] = []
    app = terminal(cfg, conn)
    monkeypatch.setattr(app, "open_url", lambda url, **_: went.append(url))
    async with app.run_test(size=(120, 40)) as p:
        await until(p, lambda: app.info)
        await p.press("W")
        await until(p, lambda: isinstance(app.screen, Which))
        await p.press("enter")
        await until(p, lambda: went)
        assert went == ["http://conn/charts/"]


async def test_the_terminal_has_no_key_for_none(cfg: Config, conn: Conn) -> None:
    cfg.live.enabled = False
    app = terminal(cfg, conn)
    async with app.run_test(size=(120, 40)) as p:
        await until(p, lambda: app.info)
        assert app.check_action("widgets", ()) is False


def terminal(cfg: Config, conn: Conn) -> ConnConsole:
    server: Any = Server("http://conn", None, None, httpx.ASGITransport(app=create_app(cfg, Conn(cfg, conn.neighbors))))
    return ConnConsole(server, splash=False)
