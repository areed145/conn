"""Where things are, with their last values: Lattice's hierarchy and Relay's values, joined by id (areed145/conn#54)."""

from __future__ import annotations

import json
import subprocess
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from rich.console import Console
from textual.widgets import DataTable, Static

from conn.app import Conn, create_app
from conn.console import Server
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.tabs import lines_of, tabs_for
from conn.tui import ConnConsole, home_view, keyed

from .test_web import NODE, PHONE, STATIC

PLACES = (STATIC / "places.js").read_text()
ESC = next(line for line in PHONE.splitlines() if line.startswith("function esc("))
Row = dict[str, Any]


def node(i: str, kind: str, name: str, *children: Row, **more: Any) -> Row:
    return {"id": i, "kind": kind, "name": name, "children": list(children), "more": 0} | more


TEMPERATURE = node("temp", "entity", "lake/Temperature")
TREE = {
    "kind_info": {"site": {"label": "House"}, "entity": {"label": "Sensor"}},
    "roots": [
        node("hewie", "site", "Hewie", node("attic", "entity", "hewie/Attic")),
        node("lake", "site", "Lake House",
             node("garage", "area", "lake/Garage",
                  TEMPERATURE,
                  node("freezer", "device", "lake/AC/DC Freezer",
                       node("temp", "entity", "lake/Temperature", seen=True),  # Lattice opened it above
                       node("door", "entity", "lake/Door"),
                       node("battery", "entity", "lake/Battery"),
                       node("signal", "entity", "lake/Signal")),
                  node("shelf", "device", "lake/Shelf"))),
    ],
}  # fmt: skip


def value(v: str, quality: str = "good", age: float = 30.0, **more: Any) -> Row:
    return {"value": v, "quality": quality, "age_s": age, "time": "2026-12-20T08:00:00Z"} | more


def state(entity: str, stale: Row | None = None, **components: Row) -> Row:
    return {"site": "lake", "entity": entity, "refs": [f"sensor.{entity}"], "components": components, "stale": stale or {}}


STATE = [
    state("temp", temperature=value("-4.5", attributes={"unit_of_measurement": "°C"})),
    state("door", {"door": value("closed", age=90000.0)}),
    state("battery", battery=value("unavailable", "bad", attributes={"unit_of_measurement": "%"})),
    state("somewhere else", temperature=value("20")),
]


class Pieces:
    def __init__(self) -> None:
        self.spaces: dict[str, dict[str, Row]] = {"home": {"location": TREE}}
        self.state: list[Row] = STATE
        self.down: set[str] = set()
        self.about: dict[str, Row] = {}  # what each hierarchy's label and description are, by its name

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if r.url.host in self.down:
            raise httpx.ConnectError("refused", request=r)
        if r.url.host == "relay":
            return httpx.Response(200, json=self.state if r.url.path == "/api/state" else [])
        if r.url.path == "/api":
            return httpx.Response(200, json={"namespaces": [{"name": x} for x in self.spaces]})
        _, _, _, space, _, *rest = r.url.path.split("/")
        found = self.spaces[space]
        if not rest:
            return httpx.Response(200, json={"hierarchies": [{"name": x, **self.about.get(x, {})} for x in found]})
        if rest[0] == "-" and len(found) != 1:
            return httpx.Response(400, json={"error": "which hierarchy?"})
        return httpx.Response(200, json=found[rest[0]] if rest[0] != "-" else next(iter(found.values())))


@pytest.fixture
def pieces() -> Pieces:
    return Pieces()


@pytest.fixture
def web(pieces: Pieces) -> TestClient:
    return TestClient(start(pieces))


def start(pieces: Pieces, hierarchies: list[str] | None = None, panels: tuple[str, ...] = ("hierarchy",), **http: Any) -> Any:
    urls = {"relay": {"url": "http://relay"}, "lattice": {"url": "http://lattice"}}
    cfg = Config.model_validate({"viewer": "adam", "panels": list(panels), "neighbors": urls, "live": {"enabled": False},
                                 "hierarchies": hierarchies or [],
                                 "http": {"console": False} | http})  # fmt: skip
    return create_app(cfg, Conn(cfg, Neighbors(cfg, httpx.MockTransport(pieces))))


def rows(web: TestClient, *opened: str) -> dict[str, Row]:
    got = web.get("/api/hierarchy", params={"open": list(opened)} if opened else {}).json()
    return {r["place"]: r for r in got["rows"]}


ALL = ("lake", "garage", "freezer", "hewie")


def test_the_tops_are_open_until_a_person_says_otherwise(web: TestClient) -> None:
    assert [(r["name"], r["depth"], r["open"]) for r in rows(web).values()] == [
        ("Hewie", 0, True), ("Attic", 1, None), ("Lake House", 0, True), ("Garage", 1, False)]  # fmt: skip
    assert list(rows(web, "")) == ["hewie", "lake"]
    assert list(rows(web, "lake", "garage")) == [
        "hewie", "lake", "lake/garage", "lake/garage/temp", "lake/garage/freezer", "lake/garage/shelf"]  # fmt: skip
    assert web.get("/api/panels/hierarchy").json()["rows"] == list(rows(web).values())


def test_each_thing_has_its_last_value_and_what_it_is_worth(web: TestClient) -> None:
    got = {p.rpartition("/")[2]: (r["value"], r["quality"], r["age_s"]) for p, r in rows(web, *ALL).items()}
    assert got["temp"] == ("-4.5 °C", "good", 30.0)
    assert got["battery"] == ("unavailable", "bad", 30.0)  # and no unit
    assert got["door"] == ("closed", "stale", 90000.0)  # expired: still the last there was
    assert got["signal"] == got["attic"] == ("", "none", None)  # other things of their kind send values
    assert got["shelf"] == ("", None, None)  # nothing of its kind does, so it isn't missing one


def test_a_place_counts_what_is_inside_once(web: TestClient) -> None:
    got = rows(web, *ALL)
    assert got["lake"]["counts"] == {"good": 1, "stale": 1, "bad": 1, "none": 1}  # the temperature is there twice
    assert got["lake"]["value"] == "2 with a value, 1 bad, 1 no news, 1 no value yet"
    assert got["lake/garage/freezer"]["name"] == "AC/DC Freezer"
    assert "lake/garage/temp" in got and "lake/garage/freezer/temp" in got


def test_a_house_none_of_whose_sensors_ever_sent_anything(web: TestClient, pieces: Pieces) -> None:
    pieces.state = []
    got = rows(web, *ALL)
    assert got["hewie"]["counts"] == {"none": 1} and got["lake/garage/freezer/door"]["quality"] == "none"


def test_a_place_with_a_value_of_its_own_still_counts_what_is_inside(web: TestClient, pieces: Pieces) -> None:
    pieces.state = [*STATE, state("freezer", power=value("on"))]
    got = rows(web, "lake", "garage")["lake/garage/freezer"]
    assert got["value"] == "on; 2 with a value, 1 bad, 1 no news, 1 no value yet" and got["quality"] == "good"


def test_things_that_never_send_values_are_not_missing_one(web: TestClient, pieces: Pieces) -> None:
    people = node("team", "group", "Team", node("kate", "person", "T/L Kate"))
    pieces.spaces["people"] = {"org": {"roots": [people]}}
    got = rows(web, "team")["team/kate"]
    assert got["quality"] is None and got["name"] == "T/L Kate"  # only a whole word of the top's name is a prefix


def test_it_needs_the_token(pieces: Pieces) -> None:
    c = TestClient(start(pieces, token="s3cret"))
    assert c.get("/api/hierarchy").status_code == 401
    assert c.get("/api/hierarchy", headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_a_thing_that_measures_several(web: TestClient, pieces: Pieces) -> None:
    pieces.state = [state("temp", {"motion": value("off", age=9e4)}, humidity=value("41"), temperature=value("-4", age=5.0))]
    got = rows(web, *ALL)["lake/garage/temp"]
    assert (got["value"], got["quality"], got["age_s"]) == ("humidity 41, temperature -4, motion off", "good", 5.0)
    assert [v["quality"] for v in got["values"]] == ["good", "good", "stale"]


def test_without_relay_the_things_still_show(web: TestClient, pieces: Pieces) -> None:
    pieces.down = {"relay"}
    got = web.get("/api/hierarchy").json()
    assert len(got["rows"]) == 4 and "relay did not answer" in got["error"]
    assert not any(r["quality"] or r["value"] for r in got["rows"])  # not known isn't the same as never sent
    pieces.down = {"lattice"}
    got = web.get("/api/hierarchy").json()
    assert got["rows"] == [] and "lattice did not answer" in got["error"]


def test_home_shows_the_things_and_why_they_have_no_values() -> None:
    panel = {"name": "hierarchy", "title": "Where things are", "columns": ["name", "value"], "error": "relay did not answer",
             "rows": [{"place": "a", "name": "Lake House", "depth": 0, "open": True, "value": "", "quality": None}]}  # fmt: skip
    con = Console(width=100)
    with con.capture() as said:
        tabs = tabs_for({"hierarchy": panel})
        lines = {name: keyed(lines_of(t, {"hierarchy": panel})) for name, t in tabs.items()}
        con.print(home_view(100, tabs, lines, {"hierarchy": panel}, []))
    assert "Lake House" in said.get() and "relay did not answer" in said.get()


def a_field(pieces: Pieces) -> None:
    """One field in two hierarchies: a pumper's route, where a thing may be on several, and what is part of what."""
    well = node("w1", "well", "Well 1")
    pieces.spaces = {"oil": {"routes": {"roots": [node("field", "field", "Field", node("r7", "route", "Route 7", well))]},
                             "equipment": {"roots": [node("field", "field", "Field", well)]},
                             "unused": {"roots": []}}}  # fmt: skip
    pieces.about = {"routes": {"label": "Routes", "description": "What is on each route", "single_parent": False},
                    "equipment": {"label": "Equipment", "single_parent": True}}  # fmt: skip


def test_one_hierarchy_at_a_time_and_which_others_there_are(web: TestClient, pieces: Pieces) -> None:
    """Three of them one under the other were the same field three times, with nothing to tell them apart (#330)."""
    a_field(pieces)
    got = web.get("/api/hierarchy").json()
    assert [r["place"] for r in got["rows"]] == ["field", "field/w1"]  # what is part of what is first, and its top is open
    assert got["hierarchies"] == [
        {"name": "equipment", "label": "Equipment", "description": None, "shown": True},
        {"name": "routes", "label": "Routes", "description": "What is on each route", "shown": False}]  # fmt: skip
    assert web.get("/api/panels/hierarchy").json()["hierarchies"] == got["hierarchies"]
    got = web.get("/api/hierarchy", params={"hierarchy": "routes"}).json()
    assert [r["place"] for r in got["rows"]] == ["field", "field/r7"]
    assert [h["name"] for h in got["hierarchies"] if h["shown"]] == ["routes"]
    gone = web.get("/api/hierarchy", params={"hierarchy": "of another project"}).json()
    assert [h["name"] for h in gone["hierarchies"] if h["shown"]] == ["equipment"]


def test_the_one_lattice_calls_physical_is_first(web: TestClient, pieces: Pieces) -> None:
    a_field(pieces)
    pieces.about["routes"]["physical"] = True
    assert [h["name"] for h in web.get("/api/hierarchy").json()["hierarchies"]] == ["routes", "equipment"]


def test_flow_counts_the_readings_that_are_part_of_what_it_goes_by(web: TestClient, pieces: Pieces) -> None:
    """What flows to what has the wells and the sales meter, and not their readings."""
    casing, tubing = node("c", "tag", "oil/W1.casing"), node("t", "tag", "oil/W1.tubing")
    flow = node("f", "tag", "oil/SALES.flow")
    head = node("head", "system", "oil/W1 head", tubing)
    well, sales = node("w1", "well", "oil/W1", casing, head), node("s", "meter", "oil/SALES", flow)
    fed = node("s", "meter", "oil/SALES", node("l", "line", "oil/L1", node("w1", "well", "oil/W1")))
    pieces.spaces = {"oil": {"equipment": {"roots": [node("field", "field", "Field", well, sales)]}, "flow": {"roots": [fed]}}}
    pieces.about = {"flow": {"single_parent": False, "contains": False}, "equipment": {"physical": True}}
    pieces.state = [state("c", p=value("812")), state("t", p=value("301", "bad")), state("f", p=value("9"))]
    got = web.get("/api/hierarchy", params={"hierarchy": "flow", "open": ["s", "l"]}).json()["rows"]
    assert [(r["name"], r["counts"], r["quality"]) for r in got] == [
        ("SALES", {"good": 2, "bad": 1}, None), ("L1", {"good": 1, "bad": 1}, None),
        ("W1", {"good": 1, "bad": 1}, None)]  # fmt: skip
    assert got[2]["open"] is None and got[2]["value"] == "2 with a value, 1 bad"


def test_no_choice_of_one_hierarchy_or_over_several_namespaces(web: TestClient, pieces: Pieces) -> None:
    assert web.get("/api/hierarchy").json()["hierarchies"] == []
    pieces.spaces = {"empty": {}, "two": {"a": {"roots": [node("x", "site", "X")]}, "b": {"roots": [node("y", "site", "Y")]}},
                     "one": {"c": {"roots": [node("z", "site", "Z")]}}}  # fmt: skip
    got = web.get("/api/hierarchy").json()
    assert ([r["place"] for r in got["rows"]], got["hierarchies"]) == (["x", "z"], [])


async def test_the_console_goes_to_the_next_hierarchy(pieces: Pieces) -> None:
    a_field(pieces)
    app = ConnConsole(Server("http://conn", None, None, httpx.ASGITransport(app=start(pieces))), splash=False, tab="hierarchy")
    async with app.run_test(size=(120, 50)) as p:

        async def until(*names: str) -> str:
            table = app.query_one("#places-rows", DataTable)
            for _ in range(100):
                await p.pause(0.05)
                said = [str(table.get_cell_at((i, 0))).strip() for i in range(table.row_count)]
                if said == list(names):
                    break
            assert said == list(names)
            return str(table.border_title)

        for _ in range(100):
            await p.pause(0.05)
            if app.info and app.tab == "places" and app.query_one("#places-rows", DataTable).row_count:
                break
        title = await until("▾ Field", "Well 1")
        assert "Equipment" in title and "Routes" in title
        await p.press("h")
        await until("▾ Field", "▸ Route 7")
        await p.press("h")
        await until("▾ Field", "Well 1")


def test_only_the_hierarchies_the_config_names(pieces: Pieces) -> None:
    net = {"roots": [node("internet", "device", "Internet")]}
    pieces.spaces = {"home": {"network": net, "location": TREE}, "empty": {}}
    assert "internet" in rows(TestClient(start(pieces)))
    pieces.about = {"network": {"single_parent": False}}
    assert "internet" not in rows(TestClient(start(pieces)))
    assert list(rows(TestClient(start(pieces, ["location"])), "")) == ["hewie", "lake"]
    assert list(rows(TestClient(start(pieces, ["location", "network"])), "")) == ["hewie", "lake"]  # the first it names


def test_a_namespace_with_none_of_those_shows_its_own(pieces: Pieces) -> None:
    """The homes' ``location`` left a field, an airport and a platform with no places at all (#313)."""
    gear = {"roots": [node("ocant", "field", "Ocant")]}
    pieces.spaces = {"offshore": {"equipment": gear},
                     "moved": {"location": {"roots": []}, "physical": {"roots": [node("m", "x", "M")]}}}  # fmt: skip
    assert list(rows(TestClient(start(pieces, ["location"])), "")) == ["ocant", "m"]
    pieces.spaces = {"home": {"location": TREE, "equipment": gear}}
    assert list(rows(TestClient(start(pieces, ["location"])), "")) == ["hewie", "lake"]


def test_a_circle_ends_and_what_lattice_left_out_is_said(web: TestClient, pieces: Pieces) -> None:
    ring = node("a", "area", "A", node("b", "area", "B", node("a", "area", "A", seen=True)), more=3)
    pieces.spaces = {"home": {"location": {"roots": [ring]}}}
    got = rows(web, "a", "b")
    assert list(got) == ["a", "a/b", "a/b/a", "a/+"]
    assert got["a/b/a"]["open"] is None and got["a/+"]["name"] == "and 3 more, in Lattice"


async def test_the_console_opens_and_closes_a_place(pieces: Pieces) -> None:
    app = ConnConsole(Server("http://conn", None, None, httpx.ASGITransport(app=start(pieces))), splash=False, tab="hierarchy")
    async with app.run_test(size=(120, 50)) as p:

        async def press(*keys: str) -> list[str]:
            for k in keys:
                await p.press(k)
                await p.pause(0.3)
            table = app.query_one("#places-rows", DataTable)
            return [str(table.get_cell_at((i, 0))).strip() for i in range(table.row_count)]

        for _ in range(100):
            await p.pause(0.05)
            if app.info and app.tab == "places" and app.query_one("#places-rows", DataTable).row_count:
                break
        assert await press() == ["▾ Hewie", "Attic", "▾ Lake House", "▸ Garage"]
        assert (await press("down", "down", "down", "right"))[3:] == ["▾ Garage", "Temperature", "▸ AC/DC Freezer", "Shelf"]
        assert "Door" in await press("down", "down", "enter")
        await press("r")
        assert "Door" in await press("down", "down")  # still open once it is read again
        con = Console(width=100)
        with con.capture() as said:
            con.print(app.query_one("#places-detail", Static).content)
        assert "closed" in said.get() and "no news since then, 25 h ago" in said.get()
        assert (await press("left", "left"))[5] == "▸ AC/DC Freezer"  # to its parent, then closes that
        table = app.query_one("#places-rows", DataTable)
        table.post_message(DataTable.RowSelected(table, 0, table.ordered_rows[0].key))  # Enter, and the cursor is elsewhere
        assert (await press("r"))[0] == "▸ Hewie"
        await press("right", "right")  # the second before the first is read, or after: open either way
        assert "Door" in await press("r")
        pieces.state = [state("temp", temperature=value("99"))]
        await press("1")
        for _ in range(60):  # Home reads it again too, with what is open
            await p.pause(0.05)
            app.stale.add("hierarchy")
            if any(r["value"] == "99" for r in app.panels["hierarchy"]["rows"]):
                break
        assert "99" in [r["value"] for r in app.panels["hierarchy"]["rows"]]


async def test_a_filter_in_places_finds_a_value_lattice_doesnt_know_and_leaves_the_rest_as_it_was(pieces: Pieces) -> None:
    server = Server("http://conn", None, None, httpx.ASGITransport(app=start(pieces, panels=("hierarchy", "state"))))
    app = ConnConsole(server, splash=False, tab="places")
    async with app.run_test(size=(120, 50)) as p:
        for _ in range(100):
            await p.pause(0.05)
            if app.info and app.tab == "places":
                break
        for opened in (False, True):
            app.every_value = opened
            app._sort("places")
            before = list(app._visible("places"))
            await p.press("escape")  # with no filter it changes nothing
            assert list(app._visible("places")) == before
            await p.press("slash", *"somewhere", "enter")
            assert [x.row["name"] for x in app._visible("places").values()] == ["sensor.somewhere else"]
            await p.press("escape")
            assert list(app._visible("places")) == before and app.every_value is opened


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_phone_escapes_names_and_says_what_a_value_is_worth(web: TestClient, pieces: Pieces) -> None:
    pieces.spaces["home"]["location"] = {"roots": [node("a", "area", "<b>A", node("temp", "e", "T"), node("x", "e", "X"))]}
    pieces.state = [state("temp", {"t": value("<i>", age=32400.0)})]
    given = json.dumps(list(rows(web).values()))
    page = "const hasHelm = true, sessionStorage = {getItem: () => null};"
    script = f"{page}\n{ESC}\n{PLACES}\nconsole.log({given}.map(placeRow).join(''))"
    assert NODE
    said = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    assert "<b>A" not in said and "&lt;b&gt;A" in said and "<i>" not in said and "&lt;i&gt;" in said
    assert "no news for 9h" in said and "no value yet" in said and "1 no news · 1 no value yet" in said
