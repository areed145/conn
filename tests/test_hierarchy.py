"""Where things are, with their last values: Lattice's hierarchy and Relay's values, joined by id (areed145/conn#54)."""

from __future__ import annotations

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
from conn.tui import ConnConsole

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
            return httpx.Response(200, json={"hierarchies": [{"name": x} for x in found]})
        if rest[0] == "-" and len(found) != 1:
            return httpx.Response(400, json={"error": "which hierarchy?"})
        return httpx.Response(200, json=found[rest[0]] if rest[0] != "-" else next(iter(found.values())))


@pytest.fixture
def pieces() -> Pieces:
    return Pieces()


@pytest.fixture
def web(pieces: Pieces) -> TestClient:
    return TestClient(start(pieces))


def start(pieces: Pieces) -> Any:
    urls = {"relay": {"url": "http://relay"}, "lattice": {"url": "http://lattice"}}
    cfg = Config.model_validate({"viewer": "adam", "panels": ["hierarchy"], "neighbors": urls, "live": {"enabled": False},
                                 "http": {"console": False}})  # fmt: skip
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
    assert got["lake"]["value"] == "2 with a value, 1 bad, 1 no news, 1 never sent one"
    assert got["lake/garage/freezer"]["name"] == "AC/DC Freezer"
    assert "lake/garage/temp" in got and "lake/garage/freezer/temp" in got


def test_a_house_none_of_whose_sensors_ever_sent_anything(web: TestClient, pieces: Pieces) -> None:
    pieces.state = []
    got = rows(web, *ALL)
    assert got["hewie"]["counts"] == {"none": 1} and got["lake/garage/freezer/door"]["quality"] == "none"


def test_a_thing_that_measures_several(web: TestClient, pieces: Pieces) -> None:
    pieces.state = [state("temp", {"motion": value("off", age=9e4)}, humidity=value("41"), temperature=value("-4", age=5.0))]
    got = rows(web, *ALL)["lake/garage/temp"]
    assert (got["value"], got["quality"], got["age_s"]) == ("humidity 41, temperature -4, motion off", "stale", 5.0)
    assert [v["quality"] for v in got["values"]] == ["good", "good", "stale"]


def test_without_relay_the_things_still_show(web: TestClient, pieces: Pieces) -> None:
    pieces.down = {"relay"}
    got = web.get("/api/hierarchy").json()
    assert len(got["rows"]) == 4 and "relay did not answer" in got["error"]
    assert not any(r["quality"] or r["value"] for r in got["rows"])  # not known isn't the same as never sent
    pieces.down = {"lattice"}
    got = web.get("/api/hierarchy").json()
    assert got["rows"] == [] and "lattice did not answer" in got["error"]


def test_every_hierarchy_of_every_namespace(web: TestClient, pieces: Pieces) -> None:
    pieces.spaces = {"empty": {}, "two": {"a": {"roots": [node("x", "site", "X")]}, "b": {"roots": [node("y", "site", "Y")]}}}
    assert list(rows(web)) == ["x", "y"]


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
            table = app.query_one("#hierarchy-rows", DataTable)
            return [str(table.get_cell_at((i, 0))).strip() for i in range(table.row_count)]

        for _ in range(100):
            await p.pause(0.05)
            if app.info and app.tab == "hierarchy":
                break
        assert await press() == ["▾ Hewie", "Attic", "▾ Lake House", "▸ Garage"]
        assert (await press("down", "down", "down", "right"))[3:] == ["▾ Garage", "Temperature", "▸ AC/DC Freezer", "Shelf"]
        assert "Door" in await press("down", "down", "enter")
        await press("r")
        assert "Door" in await press("down", "down")  # still open once it is read again
        con = Console(width=100)
        with con.capture() as said:
            con.print(app.query_one("#hierarchy-detail", Static).content)
        assert "closed" in said.get() and "no news since then, 25 h ago" in said.get()
        assert (await press("left", "left"))[5] == "▸ AC/DC Freezer"  # to its parent, then closes that
        assert "Hewie" in (await press("1"))[0]
