from __future__ import annotations

import pytest

from conn.app import Conn
from conn.panels import build_panels
from conn.settings import Config

from .conftest import Fake


async def test_overview_draws_every_panel(conn: Conn, fake: Fake) -> None:
    panels = {p["name"]: p for p in await conn.overview()}
    assert list(panels) == ["health", "alerts", "work", "cases", "commands", "answers"]
    assert all(p["error"] is None for p in panels.values())
    assert [r["piece"] for r in panels["health"]["rows"]] == ["dispatch", "helm", "relay", "seer"]
    assert panels["alerts"]["rows"][0]["summary"] == "Boiler pressure low"
    assert panels["alerts"]["rows"][0]["site"] == "home"
    assert panels["work"]["rows"][0]["id"] == "tsk_1"
    assert panels["commands"]["rows"][0]["approvals_needed"] == 1


async def test_rows_are_the_owners_own(conn: Conn, fake: Fake) -> None:
    await conn.panel("work", viewer="sam")
    host, method, path, _ = next(c for c in fake.calls if c[2] == "/work")
    assert (host, method) == ("dispatch", "GET")
    await conn.panel("commands")
    assert any(c[0] == "helm" and c[2] == "/commands" for c in fake.calls)


async def test_a_neighbor_that_is_down_only_empties_its_panels(conn: Conn, fake: Fake) -> None:
    fake.down.add("helm")
    panels = {p["name"]: p for p in await conn.overview()}
    assert panels["commands"]["rows"] == []
    assert "helm did not answer" in panels["commands"]["error"]
    assert next(r for r in panels["health"]["rows"] if r["piece"] == "helm")["ok"] is False
    assert panels["work"]["error"] is None and panels["work"]["rows"]


async def test_a_neighbor_that_is_not_configured_says_so(fake: Fake) -> None:
    import httpx

    from conn.neighbors import Neighbors

    cfg = Config.model_validate({"neighbors": {"dispatch": {"url": "http://dispatch"}}})
    c = Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(fake)))
    panels = {p["name"]: p for p in await c.overview()}
    assert panels["answers"]["error"] == "add seer under neighbors to see this"
    assert panels["cases"]["rows"]


def test_unknown_panels_are_refused() -> None:
    with pytest.raises(LookupError, match="unknown panels"):
        build_panels(["health", "weather"])


def test_tokens_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HELM_TOKEN", "s3cret")
    cfg = Config.model_validate({"neighbors": {"helm": {"url": "http://helm", "token": "${HELM_TOKEN}"}}})
    assert cfg.neighbors["helm"].token == "s3cret"
