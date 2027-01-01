"""The deployment's own menu of sites: only for someone who is let in, and nothing where there is none."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.settings import Config, load_config


def test_only_who_is_let_in_gets_the_menu(tmp_path: Path, cfg: Config, conn: Conn) -> None:
    script = tmp_path / "menu.js"
    cfg.http.token, cfg.menu = "secret", str(script)
    c, mine = TestClient(create_app(cfg, conn)), {"Authorization": "Bearer secret"}
    assert c.get("/api/menu").status_code == 401
    assert c.get("/api/menu", headers=mine).status_code == 204  # named, and not there yet
    script.write_text("window.KKSwitcher = {};")
    got = c.get("/api/menu", headers=mine)
    assert (got.status_code, got.text) == (200, "window.KKSwitcher = {};")
    assert got.headers["content-type"].startswith("text/javascript")
    assert "no-store" in got.headers["cache-control"]


def test_without_a_menu_there_is_none(cfg: Config, conn: Conn) -> None:
    assert TestClient(create_app(cfg, conn)).get("/api/menu").status_code == 204


def test_the_environment_names_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CONN_CONFIG", raising=False)
    monkeypatch.setenv("CONN_MENU", "/etc/menu/switcher.js")
    assert load_config().menu == "/etc/menu/switcher.js"


@pytest.mark.parametrize("page", ["/panels", "/map", "/m/"])
def test_every_page_asks_for_it(cfg: Config, conn: Conn, page: str) -> None:
    c = TestClient(create_app(cfg, conn))
    assert "siteMenu(" in c.get(page).text
    assert "/api/menu" in c.get("/static/menu.js").text


@pytest.mark.parametrize("page", ["/panels", "/m/"])
def test_conn_has_a_menu_of_its_own(cfg: Config, conn: Conn, page: str) -> None:
    c = TestClient(create_app(cfg, conn))
    text = c.get(page).text
    assert "connMenu(" in text
    assert text.index("/static/site-menu.js") < text.index("/static/menu.js")
    assert 'action="/logout"' in text  # what its Sign out submits
    assert "KKSiteMenu" in c.get("/static/site-menu.js").text


def test_the_version_is_the_commit_the_image_was_built_from(cfg: Config, conn: Conn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONN_COMMIT", "")
    assert "commit" not in TestClient(create_app(cfg, conn)).get("/healthz").json()
    monkeypatch.setenv("CONN_COMMIT", "0123abc")
    assert TestClient(create_app(cfg, conn)).get("/healthz").json()["commit"] == "0123abc"
