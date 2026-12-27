"""What is about a project that isn't real is never shown without saying so (#240, areed145/relay#455)."""

from __future__ import annotations

from typing import Any

import pytest

from conn import views
from conn.app import Conn
from conn.neighbors import Neighbors

from .conftest import ALERT, CASE, FREEZER, TASK, Fake

DRILL = "Exercise: Freezer is warm"


@pytest.fixture
def made_up(fake: Fake) -> dict[str, Any]:
    alert_id = str(ALERT["data"].get("alert_id") or ALERT["id"])
    data = {"_alerts": {alert_id: {}}, "_source": {"site": ALERT["source"]["site"]}}
    case = FREEZER | {"title": "Freezer is warm", "exercise": True, "data": data}
    fake.cases = [case, CASE | {"id": "case_2", "title": "Kitchen is cold", "exercise": False}]
    fake.task = TASK | {"case_id": "case_9"}
    return case


async def test_every_panel_with_a_case_marks_a_made_up_one(conn: Conn, fake: Fake, made_up: dict[str, Any]) -> None:
    panels = {p["name"]: p["rows"] for p in await conn.overview()}
    assert sorted(r["title"] for r in panels["cases"]) == [DRILL, "Kitchen is cold"]
    assert panels["work"][0]["case"] == DRILL and panels["work"][0]["title"] == TASK["title"]
    assert panels["alerts"][0]["summary"] == f"Exercise: {ALERT['data']['summary']}"


async def test_a_case_in_full_and_what_leads_to_it_are_marked(conn: Conn, fake: Fake, made_up: dict[str, Any]) -> None:
    n: Neighbors = conn.neighbors
    assert (await views.case(n, "case_9"))["case"]["title"] == DRILL
    fake.cases[1] |= {"exercise": True}
    assert [x["title"] for x in (await views.case(n, "case_9"))["others"]] == ["Exercise: Kitchen is cold"]


async def test_one_that_is_over_is_marked_too(conn: Conn, fake: Fake) -> None:
    from conn.panels import Retrospectives, Undecided

    over = CASE | {"id": "case_5", "title": "Pump tripped", "state": "closed", "exercise": True}
    fake.owed, fake.big = [over | {"decision_owed_by": "adam"}], [over | {"retrospective_owed_by": "adam"}]
    for panel in (Undecided(), Retrospectives()):
        assert [r["title"] for r in await panel.rows(conn.neighbors, "adam")] == ["Exercise: Pump tripped"]


async def test_a_real_one_and_an_older_dispatchs_stay_as_they_are(conn: Conn, fake: Fake) -> None:
    fake.cases = [CASE, CASE | {"id": "case_2", "exercise": False}]
    panels = {p["name"]: p["rows"] for p in await conn.overview()}
    assert {r["title"] for r in panels["cases"]} == {CASE["title"]}
    assert not str(panels["alerts"][0]["summary"]).startswith("Exercise")


async def test_the_case_a_command_is_for_is_marked(conn: Conn, fake: Fake, made_up: dict[str, Any], monkeypatch: Any) -> None:
    get = conn.neighbors.get

    async def for_the_case(name: str, path: str, **query: Any) -> Any:
        got = await get(name, path, **query)
        return got | {"case_id": "case_9"} if path == "/commands/cmd_1" else got

    monkeypatch.setattr(conn.neighbors, "get", for_the_case)
    assert (await views.command(conn.neighbors, "cmd_1"))["case"] == {"id": "case_9", "title": DRILL}
