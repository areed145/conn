"""What is about a project that isn't real is never shown without saying so (#240, areed145/relay#455)."""

from __future__ import annotations

from typing import Any

import pytest

from conn import views
from conn.app import Conn
from conn.neighbors import Neighbors
from conn.tabs import cases as cases_tab

from .conftest import ALERT, CASE, COMMAND, FREEZER, TASK, Fake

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


async def test_what_is_real_comes_first_however_urgent_the_rest_is(conn: Conn, fake: Fake) -> None:
    fake.cases = [
        CASE | {"id": "drill", "priority": "urgent", "exercise": True},
        CASE | {"id": "low", "priority": "low", "exercise": False},
        CASE | {"id": "old", "priority": "normal"},  # from a Dispatch that doesn't say
    ]
    got = {"cases": (await conn.panel("cases"))["rows"], "work": [{"id": "t", "case_id": "drill", "exercise": True}]}
    assert [r["id"] for r in got["cases"]] == ["old", "low", "drill"]
    assert [x.row["id"] for x in cases_tab(got, True)] == ["old", "low", "t"]


def commands() -> list[dict[str, Any]]:
    return [COMMAND | {"id": "cmd_2", "target": "ent_FAN", "exercise": True}, COMMAND | {"id": "cmd_1", "target": "ent_VALVE"}]


async def test_a_made_up_command_says_so_where_people_approve_it(conn: Conn, monkeypatch: Any) -> None:
    get = conn.neighbors.get
    made_up = {"exercise": True}
    holds = [{"id": "h1", "site": "harbor"} | made_up, {"id": "h2", "target": "ent_FAN"} | made_up, {"id": "h3", "site": "lake"}]

    async def helm(name: str, path: str, **query: Any) -> Any:
        if name == "helm" and path in ("/commands", "/commands/cmd_2", "/holds"):
            return {"/commands": commands(), "/holds": holds}.get(path) or commands()[0]
        return await get(name, path, **query)

    monkeypatch.setattr(conn.neighbors, "get", helm)
    rows = (await conn.panel("commands"))["rows"]
    assert [r["name"] for r in rows] == [rows[0]["name"], "Exercise: ent_FAN"] and not rows[0]["name"].startswith("Exercise")
    on_phone = await views.commands(conn.neighbors)
    assert [c["id"] for c in on_phone["waiting"]] == ["cmd_1", "cmd_2"]
    assert [h["what"] for h in on_phone["holds"]] == ["Exercise: everything at harbor", "Exercise: ent_FAN", "everything at lake"]
    assert (await views.command(conn.neighbors, "cmd_2"))["name"] == "Exercise: ent_FAN"
