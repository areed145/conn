from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conn import app as conn_app
from conn import views
from conn.app import Conn
from conn.panels import build_panels, components, watches
from conn.settings import Config
from conn.tabs import JOINED, drawn

from .conftest import CASE, FREEZER, SITES, TASK, Fake

NODE = shutil.which("node")


async def test_overview_draws_every_panel(conn: Conn, fake: Fake) -> None:
    panels = {p["name"]: p for p in await conn.overview()}
    assert list(panels) == ["health", "alerts", "work", "cases", "commands", "changes", "answers"]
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
    freezer = freezer | {"site": "hewie"}  # what it is about, not where it is worked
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


async def test_a_case_of_a_site_that_cant_be_reached_says_so(conn: Conn, fake: Fake) -> None:
    """relay#356: Dispatch keeps a copy of another site's case, and says whether that site answers."""
    copied = {"site": "hewie", "heard": "2026-12-20T08:00:00Z", "reachable": True}
    theirs = FREEZER | {"site": "hewie", "copied": copied}
    fake.cases = [CASE, theirs]
    panel = build_panels(["cases"])[0]
    assert await panel.rows(conn.neighbors, "adam") == [CASE, theirs]
    assert (await views.case(conn.neighbors, "case_9"))["no_news"] is None

    lost = theirs | {"copied": copied | {"reachable": False}}
    fake.cases = [CASE, lost]
    fake.sites = [SITES[0] | {"status": "quiet", "last_seen": "2026-12-19T00:00:00Z"}]  # Dispatch heard from it later
    assert await panel.rows(conn.neighbors, "adam") == [CASE, lost | {"no_news_since": "2026-12-20T08:00:00Z"}]
    assert (await views.case(conn.neighbors, "case_9"))["no_news"] == {
        "site": "hewie", "since": "2026-12-20T08:00:00Z", "cut_off": True}

    fake.cases = [lost | {"state": "closed"}]  # what was learned can't be written there either
    assert (await views.case(conn.neighbors, "case_9"))["no_news"]["cut_off"]


async def test_a_step_at_a_site_that_cant_be_reached_says_so(conn: Conn, fake: Fake) -> None:
    fake.task = TASK | {"copied": {"site": "hewie", "heard": "2026-12-20T08:00:00Z", "reachable": False}}
    panel = build_panels(["work"])[0]
    assert (await panel.rows(conn.neighbors, "adam"))[0]["no_news_since"] == "2026-12-20T08:00:00Z"
    fake.task = TASK
    assert "no_news_since" not in (await panel.rows(conn.neighbors, "adam"))[0]


def test_heartbeats_do_not_redraw_anything() -> None:
    from conn.live import matches

    for p in build_panels(["cases", "triage", "work", "undecided", "retrospectives", "state", "sites"]):
        assert any(matches(w, "relay.lake.site.quiet") for w in watches(p, {}))
        assert not any(matches(w, "relay.hewie.site.heartbeat") for w in watches(p, {}))


async def test_every_open_case_is_listed_the_oldest_too(conn: Conn, fake: Fake) -> None:
    fake.cases = [CASE | {"id": f"case_{n}", "title": f"Low pressure at GL-{n}"} for n in range(121, 0, -1)]  # newest first
    for p in build_panels(["cases", "triage"]):
        rows = await p.rows(conn.neighbors, "kate")
        assert len(rows) == 121 and rows[-1]["id"] == "case_1"
    fake.owed = fake.big = [c | {"decision_owed_by": "kate", "retrospective_owed_by": "kate"} for c in fake.cases]
    for p in build_panels(["undecided", "retrospectives"]):
        rows = await p.rows(conn.neighbors, "kate")
        assert len(rows) == 121 and rows[-1]["id"] == "case_1"


async def test_the_most_urgent_case_comes_first_and_then_the_costliest(conn: Conn, fake: Fake) -> None:
    """relay#350: thirty wells are down at one priority, and the operator goes to the one that loses the most."""
    def case(name: str, priority: str, value: float | None = None, unit: str = "bbl/d") -> dict[str, object]:
        loss = None if value is None else {"value": value, "unit": unit}
        return CASE | {"id": name, "title": name, "priority": priority, "loss": loss}

    fake.cases = [case("new", "normal"), case("small", "normal", 90), case("kilowatts", "normal", 9000, "kW"),
                  case("big", "normal", 410), case("minor", "low", 5000),
                  case("gas", "urgent"), case("old", "normal")]  # fmt: skip
    for p in build_panels(["cases", "triage"]):
        rows = await p.rows(conn.neighbors, "kate")
        assert [r["id"] for r in rows] == ["gas", "big", "small", "new", "kilowatts", "old", "minor"]
    lines = JOINED["cases"].lines
    assert lines
    drawn_ = {line.row["id"]: drawn("loss", line).plain for line in lines({"cases": rows}, False)}
    assert drawn_["big"] == "410 bbl/d" and drawn_["new"] == ""


async def test_a_persons_own_steps_are_in_the_same_order(conn: Conn, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    """Once an operator has accepted thirty wells, theirs is the list that says where to go first."""
    lost = {"small": 90, "tiny": 45, "big": 310, "late": 1, "aside": 900}
    fake.cases = [CASE | {"id": n, "title": n, "loss": {"value": v, "unit": "bbl/d"}} for n, v in lost.items()]
    aside = {"kind": "deferred"}
    steps = [TASK | {"id": f"t-{n}", "case_id": n, "priority": "normal", "escalated": n == "late",
                     "aside": aside if n == "aside" else None} for n in ("late", "small", "tiny", "big", "aside")]  # fmt: skip
    ask = conn.neighbors.get

    async def get(name: str, path: str, **query: object) -> object:
        return steps if path == "/work" else await ask(name, path, **query)

    monkeypatch.setattr(conn.neighbors, "get", get)
    [work] = build_panels(["work"])
    rows = await work.rows(conn.neighbors, "kate")
    assert [r["case"] for r in rows] == ["late", "big", "small", "tiny", "aside"] and rows[1]["loss"]["value"] == 310
    lines = JOINED["cases"].lines
    assert lines
    got = [(line.cells["title"], drawn("loss", line).plain) for line in lines({"work": rows, "cases": fake.cases}, False)]
    assert got[:2] == [("late", "1 bbl/d"), ("big", "310 bbl/d")]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_phone_says_what_a_case_is_losing() -> None:
    assert NODE
    page = (Path(conn_app.__file__).parent / "static" / "mobile.html").read_text()
    found = re.search(r"^function priority\(c\).*$", page, re.M)
    assert found
    script = f"""const esc = String; {found[0]}
      console.log(priority({{priority: "high", loss: {{value: 1230, unit: "bbl/d"}}}}) + "|" + priority({{priority: "high"}}));"""
    got = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    with_loss, without = got.split("|")
    assert "losing 1,230 bbl/d" in with_loss and "high priority" in with_loss and "losing" not in without


async def test_every_piece_has_its_health_and_where_to_open_it(conn: Conn, fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPS_OS_LINKS", "conn=:8110,relay=:8096,sigint=:8098,helm=https://helm.example.net")
    fake.down = {"helm"}
    rows = (await conn.panel("health"))["rows"]
    assert [(r["piece"], r["ok"], r["url"]) for r in rows] == [
        ("conn", True, ":8110"), ("relay", True, ":8096"), ("sigint", None, ":8098"),  # linked, and not a neighbor
        ("helm", False, "https://helm.example.net"), ("dispatch", True, None), ("seer", True, None),
    ]  # fmt: skip


async def test_alerts_are_one_row_each_and_what_is_wrong_now_comes_first(conn: Conn, fake: Fake) -> None:
    def said(minute: int, what: str, alert: str, **data: str) -> dict[str, object]:
        return {"id": f"m{minute}", "kind": f"sigint.alert.{what}", "time": f"2026-12-20T08:{minute:02}:00Z",
                "source": {"service": "sigint", "site": "lake"}, "entities": ["ent_1"],
                "data": {"alert_id": alert, "monitor": "limits:temperature"} | data}  # fmt: skip

    fake.alerts = [
        said(0, "closed", "old", ended="2026-12-20T07:59:00Z"),  # it opened before the messages Relay gave
        said(1, "opened", "freezer", summary="Freezer is warm", priority="normal"),
        said(2, "opened", "door", summary="Front door is open"),
        said(3, "updated", "freezer", summary="Freezer is very warm", priority="high"),
        said(5, "opened", "attic", summary="Attic is hot"),
        said(6, "closed", "attic", ended="2026-12-20T08:05:30Z"),
        said(7, "opened", "leak", summary="Leak under the sink"),
        said(4, "closed", "door", ended="2026-12-20T08:03:30Z"),  # heard late
        said(3, "opened", "leak", summary="Boiler is off") | {"source": {"service": "sigint", "site": "hewie"}},
    ]
    rows = (await conn.panel("alerts"))["rows"]
    assert [(r["summary"], r["state"]) for r in rows] == [
        ("Leak under the sink", "open"),
        ("Boiler is off", "open"),
        ("Freezer is very warm", "open"),
        ("Attic is hot", "closed"),
        ("Front door is open", "closed"),
        ("limits:temperature", "closed"),
    ]
    assert rows[2]["time"] == "2026-12-20T08:01:00Z" and rows[2]["priority"] == "high" and rows[2]["ended"] is None
    assert rows[4]["ended"] == "2026-12-20T08:03:30Z" and rows[4]["entities"] == ["ent_1"]


async def test_alerts_know_when_they_opened_and_leave_out_a_sink_test(conn: Conn, fake: Fake) -> None:
    def said(sent: str, what: str, alert: str, monitor: str = "limits:temperature", **data: str) -> dict[str, object]:
        return {"id": sent, "kind": f"sigint.alert.{what}", "time": f"2026-12-20T{sent}:00Z",
                "source": {"service": "sigint", "site": "lake"},
                "data": {"alert_id": alert, "monitor": monitor} | data}  # fmt: skip

    fake.alerts = [
        said("01:00", "opened", "a", summary="Again", started="2026-12-20T01:00:00Z"),
        said("02:00", "closed", "a", ended="2026-12-20T02:00:00Z"),
        said("03:00", "opened", "b", summary="Between", started="2026-12-20T03:00:00Z"),
        said("04:00", "opened", "a", summary="Again", started="2026-12-20T04:00:00Z"),  # Sigint opens the same one again
        said("11:15", "opened", "c", summary="Found late", started="2026-12-20T08:01:00Z"),
        said("11:15", "closed", "c", ended="2026-12-20T08:05:00Z"),
        said("12:00", "opened", "test-1a2b3c4d", "test", summary="Test alert. No action needed."),
        said("23:10", "closed", "d", ended="2026-12-20 23:00:00+00:00"),  # as pandas writes it
    ]
    rows = (await conn.panel("alerts"))["rows"]
    assert [r["summary"] for r in rows] == ["Again", "Between", "limits:temperature", "Found late"]
    assert rows[0]["time"] == "2026-12-20T04:00:00Z" and rows[0]["state"] == "open" and rows[0]["ended"] is None
    assert (rows[3]["time"], rows[3]["ended"]) == ("2026-12-20T08:01:00Z", "2026-12-20T08:05:00Z")


async def test_an_alert_stays_closed_on_later_news_and_the_last_to_clear_is_kept(conn: Conn, fake: Fake) -> None:
    def said(day: int, sent: str, what: str, alert: str, **data: str) -> dict[str, object]:
        return {"id": f"{alert}{what}", "kind": f"sigint.alert.{what}", "time": f"2026-12-{day}T{sent}:00Z",
                "source": {"service": "sigint", "site": "lake"},
                "data": {"alert_id": alert, "monitor": "limits:temperature"} | data}  # fmt: skip

    fake.alerts = [said(19, "08:00", "opened", "long", summary="Long"), said(20, "09:00", "closed", "long")]
    for i in range(10, 30):
        fake.alerts += [said(20, f"01:{i}", "opened", f"s{i}"), said(20, f"02:{i}", "closed", f"s{i}")]
    rows = (await conn.panel("alerts"))["rows"]
    assert len(rows) == 20 and rows[0]["summary"] == "Long"
    # Sigint says a cleared one was worse than it thought, after it closed it: nothing closes it a second time
    fake.alerts.append(said(20, "09:10", "updated", "long", summary="Longer", priority="high"))
    row = (await conn.panel("alerts"))["rows"][0]
    assert (row["summary"], row["priority"]) == ("Longer", "high")
    assert (row["state"], row["ended"]) == ("closed", "2026-12-20T09:00:00Z")


def flood(wells: int) -> list[dict[str, object]]:
    """A trip that set off an alert on each well, as Sigint sends them."""

    def said(i: int, what: str, alert: str, entity: str, **data: object) -> dict[str, object]:
        return {"id": f"m{alert}{what}", "kind": f"sigint.alert.{what}", "time": f"2026-12-20T08:{i:02}:00Z",
                "source": {"service": "sigint", "site": "lake"}, "entities": [entity],
                "data": {"alert_id": alert, "monitor": "limits:speed", "asset": f"asset-{alert}"} | data}  # fmt: skip

    reading = {"value": 0, "unit": "rpm", "at": "2026-12-20T08:00:00Z", "side": "below", "limit": 300,
               "since": "2026-12-20T07:55:00Z"}  # fmt: skip
    rows = [said(0, "opened", "trip", "ent_VALVE", summary="Compressor tripped", reading=reading, response="Look at it")]
    rows += [said(i, "opened", f"w{i}", f"ent_w{i}", summary=f"Well {i} is low", consequence_of="trip", root_entity="ent_VALVE")
             for i in range(1, wells + 1)]  # fmt: skip
    return [*rows, said(59, "closed", "w1", "ent_w1")]


async def test_a_flood_is_its_cause_with_what_it_set_off_under_it(conn: Conn, fake: Fake) -> None:
    door = flood(0)[0] | {"id": "door", "time": "2026-12-20T09:00:00Z", "entities": [],
                          "data": {"alert_id": "door", "summary": "Door is open"}}  # fmt: skip
    fake.alerts = [door, *flood(24)]
    fake.cases = [CASE | {"site": "lake", "data": {"_alerts": {"trip": "open", "w1": "cleared"}}},
                  CASE | {"id": "case_8", "site": "hewie", "data": {"_alerts": {"door": "open"}}}]  # fmt: skip
    rows = (await conn.panel("alerts"))["rows"]
    assert [(r["summary"], r["set_off"]) for r in rows] == [("Door is open", None), ("Compressor tripped", "24 more, 23 open")]
    trip = rows[1]
    assert (trip["name"], trip["reading"], trip["case_id"]) == ("asset-trip", "0 rpm, below 300", "case_1")
    assert rows[0]["case_id"] is None  # another site's alert has that id
    assert len(trip["knock_ons"]) == 24 and trip["knock_ons"][-1]["state"] == "closed"  # a closing doesn't say what set it off
    assert trip["knock_ons"][-1]["case_id"] == "case_1" and trip["knock_ons"][0]["set_off_by"] == "ent_VALVE"


async def test_what_is_still_in_alarm_stays_on_top_when_its_cause_cleared(conn: Conn, fake: Fake) -> None:
    over = {"id": "over", "kind": "sigint.alert.closed", "time": "2026-12-20T08:58:00Z", "source": {"site": "lake"},
            "data": {"alert_id": "trip", "ended": "2026-12-20T08:58:00Z"}}  # fmt: skip
    fake.alerts = [*flood(2), over]
    row = (await conn.panel("alerts"))["rows"][0]
    assert (row["summary"], row["state"], row["set_off"]) == ("Compressor tripped", "closed", "2 more, 1 open")
    fake.alerts = [m for m in fake.alerts if m["data"]["alert_id"] != "trip"]  # Relay no longer has it
    rows = (await conn.panel("alerts"))["rows"]
    assert [(r["summary"], r["set_off_by"]) for r in rows] == [("Well 2 is low", "ent_VALVE"), ("Well 1 is low", "ent_VALVE")]


async def test_the_alerts_show_without_dispatch(conn: Conn, fake: Fake) -> None:
    fake.down = {"dispatch"}
    got = await conn.panel("alerts")
    assert "which case an alert is on isn't known" in got["error"] and got["rows"][0]["summary"] == "Boiler pressure low"


async def test_a_new_and_worse_alert_is_on_top_though_what_set_it_off_is_old(conn: Conn, fake: Fake) -> None:
    old = flood(1)[0]
    old = old | {"time": "2026-12-17T08:00:00Z", "data": old["data"] | {"priority": "low"}}  # type: ignore[operator]
    new = flood(1)[1]
    new = new | {"time": "2026-12-20T09:00:00Z", "data": new["data"] | {"priority": "urgent"}}  # type: ignore[operator]
    doors = [flood(0)[0] | {"id": f"d{i}", "time": f"2026-12-20T0{i}:00:00Z", "data": {"alert_id": f"d{i}", "summary": "Door"}}
             for i in range(1, 7)]  # fmt: skip
    fake.alerts = [old, *doors, new]
    row = (await conn.panel("alerts"))["rows"][0]
    assert (row["summary"], row["set_off"]) == ("Compressor tripped", "1 more, 1 urgent")


async def test_my_work_names_the_case_each_step_belongs_to(conn: Conn, fake: Fake) -> None:
    row = (await conn.panel("work"))["rows"][0]
    assert (row["case"], row["title"]) == ("Boiler pressure low", "Check the boiler")
    fake.cases = []  # a case Dispatch no longer lists
    row = (await conn.panel("work"))["rows"][0]
    assert (row["case"], row["title"]) == (None, "Check the boiler")


def test_a_reading_with_nothing_in_it_has_no_value() -> None:
    """What Relay's OPC UA bridge sends for a transmitter that failed."""
    v = {"value": None, "quality": "bad", "why": "sensor failure", "attributes": {"unit_of_measurement": "°F"}}
    [row] = components([{"site": "lake", "entity": "lt-1", "components": {"temperature": v}}])
    assert row["value"] == "no value" and row["why"] == "sensor failure"
