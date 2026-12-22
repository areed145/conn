from __future__ import annotations

import pytest

from conn import views
from conn.app import Conn
from conn.panels import build_panels, watches
from conn.settings import Config

from .conftest import CASE, FREEZER, SITES, Fake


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


async def test_a_neighbor_that_answers_but_isnt_well_says_why(conn: Conn, fake: Fake) -> None:
    fake.health["dispatch"] = {"ok": False, "detail": "1 event refused"}
    rows = (await conn.panel("health"))["rows"]
    row = next(r for r in rows if r["piece"] == "dispatch")
    assert row["ok"] is False and row["detail"] == "1 event refused"


async def test_a_health_answer_of_ok_in_plain_text_is_healthy(conn: Conn, fake: Fake) -> None:
    fake.text["relay", "/healthz"] = "ok\n"  # as Lattice answers
    panels = {p["name"]: p for p in await conn.overview()}
    assert next(r for r in panels["health"]["rows"] if r["piece"] == "relay") == {
        "piece": "relay", "ok": True, "site": None, "detail": "", "url": None}
    assert all(p["error"] is None for p in panels.values())


@pytest.mark.parametrize("body", ["<html>Sign in</html>", "", "[]"])
async def test_a_health_answer_that_says_nothing_of_health_is_not_healthy(conn: Conn, fake: Fake, body: str) -> None:
    fake.text["relay", "/healthz"] = body  # such as a proxy's own page in front of the piece
    rows = {r["piece"]: r for r in (await conn.panel("health"))["rows"]}
    assert rows["relay"]["ok"] is False and rows["relay"]["detail"]
    assert rows["helm"]["ok"] is True


@pytest.mark.parametrize("body", ["<html>Sign in</html>", ""])
async def test_an_answer_that_is_not_json_only_empties_its_own_panel(conn: Conn, fake: Fake, body: str) -> None:
    fake.text["helm", "/commands"] = body
    panels = {p["name"]: p for p in await conn.overview()}
    assert panels["commands"]["rows"] == []
    assert "helm answered /commands with something that isn't JSON" in panels["commands"]["error"]
    assert all(p["error"] is None for name, p in panels.items() if name != "commands")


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


async def test_cases_about_a_quiet_site_say_there_is_no_news(conn: Conn, fake: Fake) -> None:
    """relay#110: a case about a house nobody hears from must not read as if all is well."""
    # Dispatch runs at the lake; the alarm came from hewie.
    freezer = FREEZER | {"data": FREEZER["data"] | {"_source": {"site": "hewie", "service": "sigint"}}}
    fake.cases = [CASE, freezer]
    cases = build_panels(["cases", "triage", "sites"])
    for p in cases[:2]:
        assert "no_news_since" in p.columns
        assert await p.rows(conn.neighbors, "adam") == [CASE, freezer]  # hewie is heard: nothing added
    assert (await views.case(conn.neighbors, "case_9"))["no_news"] is None

    fake.sites = [SITES[0] | {"status": "quiet"}]
    for p in cases[:2]:
        assert await p.rows(conn.neighbors, "adam") == [CASE, freezer | {"no_news_since": "2026-12-20T08:00:00Z"}]
    assert (await views.case(conn.neighbors, "case_9"))["no_news"] == {"site": "hewie", "since": "2026-12-20T08:00:00Z"}
    assert (await cases[2].rows(conn.neighbors, "adam"))[0]["status"] == "quiet"

    fake.down.add("relay")  # Relay can't say: the cases still show
    assert await cases[0].rows(conn.neighbors, "adam") == [CASE, freezer]


def test_heartbeats_do_not_redraw_anything() -> None:
    from conn.live import matches

    for p in build_panels(["cases", "triage", "state", "sites"]):
        assert any(matches(w, "relay.lake.site.quiet") for w in watches(p, {}))
        assert not any(matches(w, "relay.hewie.site.heartbeat") for w in watches(p, {}))


async def test_every_piece_has_its_health_and_where_to_open_it(conn: Conn, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPS_OS_LINKS", "conn=:8110,relay=:8096,sigint=:8098,helm=https://helm.example.net")
    fake.down = {"helm"}
    rows = (await conn.panel("health"))["rows"]
    assert [(r["piece"], r["ok"], r["url"]) for r in rows] == [
        ("conn", True, ":8110"), ("relay", True, ":8096"), ("sigint", None, ":8098"),  # linked, and not a neighbor
        ("helm", False, "https://helm.example.net"), ("dispatch", True, None), ("seer", True, None),
    ]  # fmt: skip
