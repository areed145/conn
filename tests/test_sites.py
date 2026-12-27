"""A case and an alert say the site they are about, which isn't always the one that raised them (areed145/relay#453)."""

from __future__ import annotations

import pytest

from conn import views
from conn.app import Conn

from .conftest import ALERT, CASE, FREEZER, SITES, Fake

HUB = {"site": "home", "about_site": "harbor"}  # home's Sigint watches harbor, and home's Dispatch works its cases


def _alert(alert_id: str, site: str | None, **data: str) -> dict[str, object]:
    about = {"site": site} if site else {}
    return ALERT | {"id": f"m_{alert_id}", "data": ALERT["data"] | {"alert_id": alert_id} | about | data}


@pytest.fixture(autouse=True)
def tower(fake: Fake) -> None:
    fake.cases = [FREEZER | {"site": "home", "data": {"_source": HUB, "_alerts": {"a1": {}}}}, CASE | {"site": "home"}]


async def test_a_case_says_the_site_it_is_about(conn: Conn) -> None:
    rows = {r["id"]: r["site"] for r in (await conn.panel("cases"))["rows"]}
    assert rows == {"case_9": "harbor", CASE["id"]: "home"}
    assert (await views.case(conn.neighbors, "case_9"))["case"]["site"] == "harbor"


async def test_an_alert_says_the_site_it_is_about_and_keeps_its_case(conn: Conn, fake: Fake) -> None:
    fake.alerts = [_alert("a1", "harbor"), _alert("a2", None), _alert("a3", "harbor", consequence_of="a1")]
    rows = {r["alert_id"]: r for r in (await conn.panel("alerts"))["rows"]}
    assert (rows["a1"]["site"], rows["a1"]["case_id"]) == ("harbor", "case_9")
    assert rows["a2"]["site"] == ALERT["source"]["site"]  # one that names no site is about where it comes from
    assert [k["alert_id"] for k in rows["a1"]["knock_ons"]] == ["a3"]


async def test_no_news_is_from_the_site_it_is_about(conn: Conn, fake: Fake) -> None:
    fake.sites = [SITES[0] | {"site": "harbor", "status": "quiet"}]
    got = await views.case(conn.neighbors, "case_9")
    assert got["no_news"]["site"] == "harbor"


async def test_that_a_site_is_quiet_is_news_of_the_one_that_noticed(conn: Conn, fake: Fake) -> None:
    fake.sites = [SITES[0] | {"site": "harbor", "status": "quiet"}]
    fake.cases[0] |= {"data": {"_source": HUB | {"service": "relay"}}}
    got = await views.case(conn.neighbors, "case_9")
    assert (got["case"]["site"], got["no_news"]) == ("harbor", None)
    assert all("no_news_since" not in r for r in (await conn.panel("cases"))["rows"])
