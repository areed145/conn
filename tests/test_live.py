from __future__ import annotations

import asyncio
from typing import Any

import httpx
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.live import matches
from conn.neighbors import Neighbors
from conn.settings import Config

from .conftest import Fake


def make(cfg: Config, fake: Fake, **live: Any) -> Conn:
    cfg.live = cfg.live.model_copy(update={"retry": 0.01} | live)
    return Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(fake)))


async def collect(conn: Conn, until: Any, limit: int = 200) -> list[dict[str, Any]]:
    got: list[dict[str, Any]] = []
    feed = conn.live.follow()
    try:
        async with asyncio.timeout(5):
            async for e in feed:
                got.append(e)
                if until(got) or len(got) >= limit:
                    break
    finally:
        await feed.aclose()
    return got


def test_subject_patterns() -> None:
    assert matches("sigint.*.alert.>", "sigint.lake.alert.opened")
    assert not matches("sigint.*.alert.>", "sigint.lake.alert")
    assert matches("work.*.task.>", "work.ioc.task.claimed")
    assert not matches("work.*.task.>", "work.ioc.case.opened")
    assert matches("control.lake.command.approved", "control.lake.command.approved")


def test_each_message_names_only_the_panels_it_touches(cfg: Config, fake: Fake) -> None:
    conn = make(cfg, fake)
    assert conn.live.touched("work.home.task.claimed") == ["work"]
    assert conn.live.touched("work.home.case.opened") == ["alerts", "cases"]  # an alert says which case it is on
    assert conn.live.touched("control.home.command.approved") == ["commands"]
    assert conn.live.touched("sigint.lake.alert.opened") == ["alerts"]
    assert conn.live.touched("agents.home.answer.given") == ["answers"]
    assert conn.live.touched("ha.hewie.state.changed") == []
    assert "health" not in conn.live.status()["watch"]


async def test_relays_tail_becomes_refresh_events(cfg: Config, fake: Fake) -> None:
    fake.tail = {"work.*.task.>": ["work.home.task.claimed"], "control.*.command.>": ["control.home.command.approved"]}
    conn = make(cfg, fake)

    def seen(got: list[dict[str, Any]]) -> bool:
        refreshed = {p for e in got if e["type"] == "refresh" for p in e["panels"]}
        return {"work", "commands"} <= refreshed and any(e.get("live") for e in got)

    got = await collect(conn, seen)
    assert got[0]["type"] == "status"
    assert seen(got)
    assert all(e["subject"] in {"work.home.task.claimed", "control.home.command.approved"}
               for e in got if e["type"] == "refresh")
    tails = [c for c in fake.calls if c[2] == "/api/tail"]
    assert {c[0] for c in tails} == {"relay"}
    assert conn.live._tails == []  # the last console left, so the tails stopped
    await conn.neighbors.close()


async def test_relay_down_says_so_and_keeps_trying(cfg: Config, fake: Fake) -> None:
    fake.down = {"relay"}
    conn = make(cfg, fake)
    got = await collect(conn, lambda g: sum(c[2] == "/api/tail" for c in fake.calls) >= 10, limit=1)
    assert got == [conn.live.status()] and got[0]["live"] is False
    await conn.neighbors.close()


def test_config_replaces_a_panels_subjects(cfg: Config, fake: Fake) -> None:
    conn = make(cfg, fake, watch={"work": [], "health": ["relay.*.node.>"]})
    assert "work" not in conn.live.status()["watch"]
    assert conn.live.touched("relay.home.node.up") == ["health"]


def test_panels_without_their_neighbor_are_not_watched(cfg: Config, fake: Fake) -> None:
    del cfg.neighbors["helm"]
    assert "commands" not in make(cfg, fake).live.status()["watch"]


def test_live_is_off_without_relay(cfg: Config, fake: Fake) -> None:
    del cfg.neighbors["relay"]
    conn = make(cfg, fake)
    c = TestClient(create_app(cfg, conn))
    assert c.get("/api/info").json()["live"] is False
    assert c.get("/api/live").status_code == 404
    cfg2 = Config.model_validate({"neighbors": {"relay": {"url": "http://relay"}}, "live": {"enabled": False}})
    assert TestClient(create_app(cfg2)).get("/api/info").json()["live"] is False
