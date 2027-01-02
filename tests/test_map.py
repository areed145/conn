"""The map (areed145/conn#251): what the pieces know, joined on Lattice's places, on the page and in the terminal."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from textual.widgets import DataTable, Static

from conn.app import Conn, create_app
from conn.console import Server
from conn.map_draw import View, draw, flat
from conn.map_screen import Drawn, MapScreen
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.tui import ConnConsole

from .conftest import ALERT, FREEZER, Fake
from .test_web import NODE, STATIC

Row = dict[str, Any]
TASK = {"id": "t1", "title": "Go and look", "state": "claimed", "assignee": "omar", "queue": "field", "due": None,
        "escalated": True}
CASES = [
    FREEZER | {"id": "case_low", "title": "Tank is high", "priority": "low", "entities": ["tank"], "data": {}},
    FREEZER | {"id": "case_top", "title": "Pump stopped", "priority": "urgent", "entities": ["pump"], "tasks": [TASK],
               "data": {"_impact": [{"id": "w1"}, {"id": "w2"}, {"id": "gauge"}]}},
]  # fmt: skip
TILES = {"name": "Streets", "url": "https://tiles.example/{z}/{x}/{y}.png", "attribution": "Example"}

ROADS = {"id": "l1", "name": "Roads", "source": "roads.zip", "features": 3, "bounds": [-103.6, 31.8, -103.5, 31.9]}
LAYERS = {"items": [ROADS], "total": 1}


def thing(i: str, geometry: str, coordinates: Any, within: str | None = None) -> Row:
    return {"type": "Feature", "id": i, "geometry": {"type": geometry, "coordinates": coordinates},
            "properties": {"name": f"field/{i.upper()}", "kind": "well", "in": within}}  # fmt: skip


def square(x: float, y: float, size: float) -> list[list[list[float]]]:
    return [[[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]]


FEATURES = [
    thing("station", "Polygon", square(-103.60, 31.80, 0.002)),
    thing("pump", "Point", [-103.599, 31.801], "station"),
    thing("tank", "Point", [-103.5985, 31.8015], "station"),
    thing("pad", "Polygon", square(-103.55, 31.83, 0.002)),
    thing("w1", "Point", [-103.549, 31.831], "pad"),
    thing("w2", "Point", [-103.5495, 31.8315], "pad"),
    thing("line", "LineString", [[-103.599, 31.801], [-103.57, 31.82], [-103.549, 31.831]]),
]
ON = {"gauge": "w1", "sensor": "tank"}  # things with no place of their own


class Site(Fake):
    """Neighbors of a site that has a map. A Lattice with no ``places`` is too old to say where things are."""

    def __init__(self) -> None:
        super().__init__()
        self.cases, self.alerts = CASES, []
        self.places = True
        self.state: list[Row] = []
        self.visits: list[Row] | None = None
        self.commands: list[Row] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host in self.down:
            raise httpx.ConnectError("refused", request=req)
        if (host, path) == ("lattice", "/api"):
            return httpx.Response(200, json={"namespaces": [{"name": "field"}]})
        if (host, path) == ("lattice", "/api/ns/field/map") and self.places:
            asked = [i for i in req.url.params.get("of", "").split(",") if i]
            own = {f["id"] for f in FEATURES}
            return httpx.Response(200, json={
                "type": "FeatureCollection", "features": FEATURES, "links": [["pump", "w1"]], "problems": [],
                "of": {i: i if i in own else ON.get(i) for i in asked}})  # fmt: skip
        if host == "dispatch" and (c := next((c for c in self.cases if path == f"/cases/{c['id']}"), None)):
            return httpx.Response(200, json=c)
        if (host, path) == ("helm", "/commands"):
            return httpx.Response(200, json=self.commands)
        if host == "dispatch" and path.startswith("/visits") and self.visits is not None:
            return httpx.Response(200, json=[{"site": "field"}] if path.endswith("/sites") else self.visits)
        if (host, path) == ("relay", "/api/state"):
            return httpx.Response(200, json=self.state)
        if host == "dossier" and path == "/api/layers":
            return httpx.Response(200, json=LAYERS)
        if host == "dossier" and req.url.raw_path == b"/api/layers/roads%2F1":
            return httpx.Response(200, json={"type": "FeatureCollection", "features": []})
        return super().__call__(req)


@pytest.fixture
def site() -> Site:
    return Site()


def of(site: Site, **more: Any) -> Conn:
    names = ("lattice", "relay", "dispatch", "helm", "dossier")
    cfg = Config.model_validate({"site": "field", "viewer": "omar", "live": {"enabled": False},
                                 "neighbors": {n: {"url": f"http://{n}"} for n in names}} | more)  # fmt: skip
    return Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(site)))


def read(site: Site, **more: Any) -> Row:
    conn = of(site, **more)
    r = TestClient(create_app(conn.cfg, conn)).get("/api/map")
    assert r.status_code == 200, r.text
    got: Row = r.json()
    return got


def states(m: Row) -> dict[str, str]:
    return {f["id"]: s for f in m["features"] if (s := f["properties"]["state"])}


def test_the_most_urgent_case_is_the_first_with_who_has_it_and_what_it_reaches(site: Site) -> None:
    m = read(site)
    assert [(c["n"], c["id"], c["at"]) for c in m["cases"]] == [(1, "case_top", ["pump"]), (2, "case_low", ["tank"])]
    top = m["cases"][0]
    assert top["next"] == {"title": "Go and look", "who": "omar", "queue": "field", "due": None, "late": True}
    assert (top["reaches"], top["reached"]) == (["w1", "w2"], 3), "the gauge is on w1, and counts among what it reaches"
    assert states(m) == {"pump": "alarm", "tank": "alarm", "w1": "reached", "w2": "reached"}
    assert m["links"] == [["pump", "w1"]] and m["errors"] == {}
    assert m["layers"] == [ROADS]


def test_an_alert_that_is_on_no_case_is_on_the_map_too(site: Site) -> None:
    site.cases = []
    site.alerts = [ALERT | {"entities": ["sensor"]}]
    m = read(site)
    assert [a["at"] for a in m["alerts"]] == [["tank"]] and states(m) == {"tank": "alarm"}


def test_a_thing_has_no_news_only_when_nothing_in_it_has(site: Site) -> None:
    def value(entity: str, quality: str) -> Row:
        return {"site": "field", "entity": entity, "refs": [], "stale": {},
                "components": {"p": {"value": "1", "quality": quality, "age_s": 9, "time": "2026-12-20T08:00:00Z"}}}  # fmt: skip

    site.cases, site.state = [], [value("gauge", "stale"), value("sensor", "stale"), value("tank", "good")]
    assert states(read(site)) == {"w1": "no_news"}


def test_a_piece_that_is_down_takes_only_its_part_of_the_map(site: Site) -> None:
    site.down = {"dispatch", "dossier"}
    m = read(site)
    assert len(m["features"]) == len(FEATURES) and m["cases"] == m["layers"] == []
    assert set(m["errors"]) == {"dispatch", "dossier"}


def test_a_lattice_without_a_map_says_so(site: Site) -> None:
    site.places = False
    conn = of(site)
    r = TestClient(create_app(conn.cfg, conn)).get("/api/map")
    assert r.status_code == 502 and "too old to have a map" in r.json()["detail"]


def test_who_is_out_and_what_waits_for_a_yes_are_at_their_places(site: Site) -> None:
    assert read(site)["visits"] is None, "nobody can say"
    site.visits = []
    assert read(site)["visits"] == [], "a site that keeps them, and nobody is out"
    site.visits = [{"id": "v1", "person": "kim", "place": "gauge", "due": None, "late": True, "site": "field"},
                   {"id": "v2", "person": "ana", "place": "gone", "site": "field", "exercise": True}]
    site.commands = [{"id": "cmd_1", "action": "open_valve", "target": "tank", "requested_by": "seer", "site": "field"}]
    m = read(site)
    assert [(v["person"], v["at"], v["late"]) for v in m["visits"]] == [("kim", ["w1"], True), ("Exercise: ana", [], None)]
    assert [(w["id"], w["action"], w["at"]) for w in m["waiting"]] == [("cmd_1", "open_valve", ["tank"])]


def test_a_case_says_whether_its_next_step_is_known(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("conn.site_map.MOST_STEPS", 1)
    assert [(c["next_known"], c["next"] is not None) for c in read(site)["cases"]] == [(True, True), (False, False)]


@pytest.mark.parametrize(("lattice", "first"), [(True, "/map"), (False, "/panels")])
def test_the_map_is_the_first_page_where_something_says_where_things_are(site: Site, lattice: bool, first: str) -> None:
    conn = of(site)
    if not lattice:
        del conn.cfg.neighbors["lattice"]
    web = TestClient(create_app(conn.cfg, conn))
    assert web.get("/web", follow_redirects=False).headers["location"] == first
    assert web.get("/api/pages").json()[0]["url"] == first and "<title>Conn" in web.get("/web").text


def test_a_layer_of_a_file_is_as_dossier_has_it(site: Site) -> None:
    conn = of(site)
    assert TestClient(create_app(conn.cfg, conn)).get("/api/map/layers/roads/1").json()["type"] == "FeatureCollection"


def test_no_outside_service_is_asked_for_a_background_unless_the_project_is_named(site: Site) -> None:
    assert read(site)["backgrounds"] == [], "none by default"
    assert read(site, map={"backgrounds": [TILES | {"projects": ["airfield"]}]})["backgrounds"] == []
    shown = read(site, map={"backgrounds": [TILES | {"projects": ["field"]}]})["backgrounds"]
    assert [b["name"] for b in shown] == ["Streets"] and "projects" not in shown[0]
    everywhere = read(site, map={"backgrounds": [TILES | {"projects": ["*"]}]})["backgrounds"]
    assert everywhere == shown, "the same ones in every project, also in one that is new"
    spread = TILES | {"projects": ["field"], "url": "https://{s}.tiles.example/{z}/{x}/{y}", "hosts": ["a", "b"]}
    assert read(site, map={"backgrounds": [spread]})["backgrounds"][0]["hosts"] == ["a", "b"]
    apart = (spread | {"hosts": []}, spread | {"url": TILES["url"]})  # {s} and the hosts go together
    for bad in (TILES, TILES | {"projects": []}, TILES | {"projects": ["field"], "url": "https://tiles.example/map.png"}, *apart):
        with pytest.raises(ValidationError):
            Config.model_validate({"map": {"backgrounds": [bad]}})


def test_the_page_and_what_it_needs_are_served_from_here(site: Site) -> None:
    conn = of(site)
    web = TestClient(create_app(conn.cfg, conn))
    page = web.get("/map").text
    for name in ("leaflet.js", "leaflet.css", "map.js", "map.css"):
        assert f"/static/{name}" in page and web.get(f"/static/{name}").status_code == 200
    assert "BSD 2-Clause" in web.get("/static/leaflet.LICENSE").text


@pytest.mark.parametrize("at", ["/map", "/m/", "/panels"])
def test_a_changed_script_has_another_address(site: Site, at: str) -> None:
    """A proxy told browsers to keep them for four hours, so a new page ran with old scripts (#269)."""
    conn = of(site)
    web = TestClient(create_app(conn.cfg, conn))
    got = web.get(at)
    assert got.headers["cache-control"] == "no-cache"
    asked = re.findall(r'(?:src|href)="(/static/([\w.-]+\.(?:js|css))[^"]*)"', got.text)
    assert asked
    for address, name in asked:
        script = web.get(address)
        assert address == f"/static/{name}?v={hashlib.sha256(script.content).hexdigest()[:8]}"


# -- what moves --
def plane(track: str, seen: float = 0.0, **more: Any) -> Row:
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-96.03, 28.6]},
            "properties": {"track": track, "seen_s": seen} | more}  # fmt: skip


def sees(sensor: str, *features: Row, site: str = "field", quality: str = "good") -> Row:
    return {"site": site, "entity": sensor, "refs": [f"{sensor.upper()}.traffic"], "stale": {}, "components": {
        "up": {"value": True, "quality": "good", "attributes": {"unit": "x"}},
        "traffic": {"value": len(features), "quality": quality, "time": "2026-12-20T08:00:00Z", "age_s": 2.0,
                    "attributes": {"type": "FeatureCollection", "features": list(features)}}}}  # fmt: skip


def test_what_a_sensor_sees_is_what_its_last_value_has_as_geojson(site: Site) -> None:
    no_place = [{"type": "Feature", "geometry": None, "properties": {}}, plane("far") | {"geometry": {
        "type": "Point", "coordinates": [400, 2]}}]  # fmt: skip
    site.state = [sees("radar", plane("7"), *no_place), sees("adsb")]
    site.state.append(site.state[0] | {"entity": "gone", "components": {}, "stale": site.state[0]["components"]})
    conn = of(site)
    got = TestClient(create_app(conn.cfg, conn)).get("/api/map/moving").json()["sensors"]
    assert [(s["id"], s["name"], s["quality"], [f["properties"]["track"] for f in s["features"]]) for s in got] == [
        ("radar", "RADAR", "good", ["7"]), ("adsb", "ADSB", "good", [])]  # fmt: skip


def joined(sensors: list[Row], had: str = "") -> dict[str, Row]:
    """What the page draws, by key. ``had`` is the sensor that drew ``address:f1`` last."""
    code = re.search(r"^function joined\(.*?^}$", (STATIC / "map.js").read_text(), re.M | re.S)
    assert code and NODE
    script = f"""{code.group()}
      const had = new Map({json.dumps([["address:f1", {"id": had}]] if had else [])});
      console.log(JSON.stringify([...joined({json.dumps(sensors)}, had, 5)]));"""
    return dict(json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout))


def seen_by(i: str, *features: Row, quality: str = "good") -> Row:
    return {"id": i, "name": i, "quality": quality, "features": list(features)}


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_two_sensors_that_see_the_same_one_make_one_mark() -> None:
    both = [seen_by("adsb", plane("f1", 1, address="f1")), seen_by("radar", plane("115", 0.5, address="f1"), plane("7"))]
    marks = joined(both)
    assert marks.keys() == {"address:f1", "radar/7"} and marks["address:f1"]["by"] == ["adsb", "radar"]
    assert marks["address:f1"]["id"] == "radar", "the freshest"
    assert joined(both, "adsb")["address:f1"]["id"] == "adsb", "it doesn't hop for half a second"
    old = [seen_by("adsb", plane("f1", 9, address="f1")), both[1]]
    assert joined(old, "adsb")["address:f1"]["id"] == "radar"
    late = [seen_by("adsb", plane("f1", 0, address="f1"), quality="uncertain"), both[1]]
    assert joined(late, "adsb")["address:f1"]["id"] == "radar"


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_another_project_leaves_nothing_of_the_last_one_and_a_slow_answer_still_comes() -> None:
    """A busy site asks for the map again every second. Each time that threw away the answer on its way, so with a slow Lattice
    the things of the last project stayed (#266)."""
    page = (STATIC / "map.js").read_text()
    code = page[page.index("let reading = null") : page.index("async function readIt()")]
    script = """
      let data = {}, picked = "c1", fitted = "home",
        place = "lake", only = "late", yours = null, loose = [], known = new Set(), fresh = new Map(), listed = "",
        things = new Map([["lake", {}]]), inside = new Map(), files = {}, sensors = [];
      let note = "", looking = 0, cleared = 0, asked = 0, most = 0, now = 0, drawn = null, last = "home";
      const long = new Set(), ring = () => {}, moving = new Map(), tails = new Map(), failed = new Set(["Satellite"]),
        layer = {clearLayers: () => cleared++};
      const under = layer, shapes = layer, marks = layer, movers = layer;
      const map = {closePopup() {}}, at = () => ({}), says = () => {};
      async function readIt() {
        const mine = ++looking, of = last; asked++; most = Math.max(most, ++now);
        await new Promise(r => setTimeout(r, 120)); now--;
        if (mine === looking) drawn = of;
      }
    """ + code + """
      (async () => {
        await read(); last = "field"; read(); another();
        const left = [data, things.size, cleared, place, known, only, failed.size];
        const busy = setInterval(read, 20);
        await new Promise(r => setTimeout(r, 200)); clearInterval(busy);
        console.log(JSON.stringify({left, drawn, most}));
      })();"""
    said = subprocess.run([str(NODE), "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(said) == {"left": [None, 0, 4, None, None, "open", 0], "drawn": "field", "most": 2}, "one at a time"


# -- in characters --
def drawn(m: Row, width: int = 100, height: int = 30, **kw: Any) -> str:
    return draw(m, flat(m["features"]), width, height, **kw).text.plain


def test_a_small_screen_draws_a_place_with_a_mark_for_each_thing_in_it(site: Site) -> None:
    text = drawn(read(site))
    assert " 1 " in text and " 2 " in text and "STATION" in text and "omar" in text
    assert "PAD △△" in text and "PUMP" not in text, "the station is too small here for what is in it"
    assert all(len(line) <= 100 for line in text.splitlines()) and len(text.splitlines()) == 30


def test_closer_shows_what_is_in_a_place(site: Site) -> None:
    m = read(site)
    a, b, c, d = flat(m["features"])["station"].box
    text = drawn(m, view=View((a + c) / 2, (b + d) / 2, 16))
    assert "PUMP" in text and "TANK" in text and "PAD" not in text


def test_nothing_with_a_place_says_so() -> None:
    assert "Nothing here has a place" in drawn({"features": [], "cases": [], "links": []})


# -- the terminal console --
async def ready(app: ConnConsole, p: Any, screen: bool = False) -> None:
    for _ in range(200):
        if app.info and len(app.query("TabPane")) == len(app.tabs) and (
            not screen or (isinstance(app.screen, MapScreen) and app.screen.things)
        ):
            break
        await p.pause(0.05)
    await p.pause(0.2)


def console(site: Site) -> ConnConsole:
    conn = of(site, panels=["cases"])
    return ConnConsole(Server("http://conn", transport=httpx.ASGITransport(app=create_app(conn.cfg, conn))), splash=False)


async def test_m_opens_the_map_on_the_highlighted_case_and_enter_goes_back_to_one(site: Site) -> None:
    app = console(site)
    async with app.run_test(size=(120, 40)) as p:
        await ready(app, p)
        await p.press("2")
        await ready(app, p)
        app.screen.query_one("#cases-rows", DataTable).move_cursor(row=0)
        await p.pause(0.2)
        first = app._line()
        assert first is not None
        await p.press("M")
        await ready(app, p, screen=True)
        there = app.screen
        assert isinstance(there, MapScreen) and there.picked == first.row["entities"][0]
        assert "Pump stopped" in str(there.query_one("#map-cases Static", Static).content)
        await p.press("2")
        assert there.picked == "tank"
        await p.press("enter")
        await ready(app, p)
        assert app.tab == "cases" and (line := app._line()) and line.row["id"] == "case_low"


async def test_keys_and_a_tap_move_around_the_map(site: Site) -> None:
    app = console(site)
    async with app.run_test(size=(80, 40)) as p:
        await ready(app, p)
        await p.press("M")
        await ready(app, p, screen=True)
        there = app.screen
        assert isinstance(there, MapScreen) and there.has_class("narrow")
        await p.press("tab")
        assert there.picked == "pump"
        await p.press("tab")
        assert there.picked == "tank"
        await p.press("plus", "plus")
        assert there.view and there.view.zoom == 4
        await p.press("f")
        await p.pause(0.1)
        assert there.view is None
        at = there.query_one(Drawn)
        spot = next(s for s in at.drawing.spots if s.id == "pad")
        await p.click(Drawn, offset=(spot.col + 1, spot.row))
        assert there.picked == "pad"
        await p.press("left")
        assert there.picked != "pad"
        await p.press("escape")
        await p.pause(0.1)
        assert not isinstance(app.screen, MapScreen)


def test_a_pad_far_from_the_gate_that_it_is_in_is_drawn_where_it_is() -> None:
    """Lattice said that a station is in its lease gate. A gate is a point, which is always small, so only it was drawn (#334)."""
    far = [thing("gate", "Point", [-103.60, 31.80]), thing("station", "Polygon", square(-103.57, 31.82, 0.002), "gate"),
           thing("pump", "Point", [-103.569, 31.821], "station"), thing("lamp", "Point", [-103.60, 31.8001], "gate")]  # fmt: skip
    far[1]["properties"]["state"] = "alarm"
    got = draw({"cases": [], "links": []}, flat(far), 80, 24)
    drawn = {s.id for s in got.spots}
    assert {"gate", "station"} <= drawn and "lamp" not in drawn, "the lamp is at the gate, and the station isn't"


PICKS = [
    ("a finger beside a dot, in a lease", (9, 9), 24, "cam"), ("a mouse there", (9, 9), 6, "lease"),
    ("nothing near", (-30, 40), 24, "lease"), ("the line", (60, 90), 24, "line"),
    ("a small pad whose line is near", (100, 52), 24, "pad"), ("outside it all", (-900, 0), 24, None),
    ("just outside the lease", (-510, 0), 24, "lease"),
]  # fmt: skip


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_finger_means_the_closest_thing_and_not_the_lease_under_it() -> None:
    """The dot of a camera is 9 pixels wide, so a tap beside it opened the lease that it stands on (#335)."""
    code = re.search(r"^function nearest\(.*?^}$", (STATIC / "map.js").read_text(), re.M | re.S)
    assert code and NODE

    def box(x: float, y: float, size: float) -> list[list[Row]]:
        return [[{"x": x + a * size, "y": y + b * size} for a, b in ((0, 0), (1, 0), (1, 1), (0, 1), (0, 0))]]

    targets = [
        {"id": "lease", "as": "area", "paths": box(-500, -500, 1000)},
        {"id": "cam", "as": "point", "radius": 4.5, "paths": [[{"x": 0, "y": 0}]]},
        {"id": "line", "as": "line", "paths": [[{"x": -400, "y": 80}, {"x": 400, "y": 80}]]},
        {"id": "pad", "as": "area", "paths": box(90, 40, 30)},
    ]  # fmt: skip
    script = f"""{code.group()}
      const all = {json.dumps(targets)}, taps = {json.dumps([[p, reach] for _, p, reach, _ in PICKS])};
      console.log(JSON.stringify(taps.map(([[x, y], reach]) => nearest({{x, y}}, all, reach)?.id ?? null)));"""
    got = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)
    assert dict(zip([p[0] for p in PICKS], got, strict=True)) == {p[0]: p[3] for p in PICKS}


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_shape_of_a_map_file_goes_by_its_own_name_and_says_which_file() -> None:
    page = (STATIC / "map.js").read_text()
    code = re.search(r"^function aboutShape\(.*?^}$", page, re.M | re.S)
    assert code and NODE
    helpers = "\n".join(line for line in page.splitlines() if line.startswith(("const esc =", "const words =")))
    lease = {"LEASE": "Northfield West", "cite": "leases, version 2, feature Northfield West"}
    shapes = [lease, {"NAME": "WL-1", "FROM_": "W-1"}, {}]
    script = f"""{helpers}\n{code.group()}
      console.log(JSON.stringify({json.dumps(shapes)}.map(p => aboutShape(p, {{name: "leases"}}))));"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    named, line, bare = json.loads(out)
    assert named == '<b>Northfield West</b><div>Lease</div><div class="dim">From the map file leases</div>'
    assert line == '<b>WL-1</b><div>From: W-1</div><div class="dim">From the map file leases</div>'
    assert bare.startswith("<b>A shape with no name</b>")


def test_a_shape_that_is_a_thing_on_the_map_is_drawn_once() -> None:
    page = (STATIC / "map.js").read_text()
    assert "!things.has(f.properties?.entity)" in page and "{filter: ownShape, style:" in page and "&& ownShape(f))" in page


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_missing_tile_is_cut_from_the_one_further_out() -> None:
    """A service with no photo of the sea past some zoom answered 404, and the map dropped its photos everywhere (#353)."""
    code = re.search(r"^function outer\(.*?^}$", (STATIC / "map.js").read_text(), re.M | re.S)
    assert code and NODE
    script = f"""{code.group()}
      const at = {{x: 13, y: 6, z: 4}};
      console.log(JSON.stringify([0, 1, 2].map(up => outer(at, up))));"""
    got = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)
    assert got == [
        {"x": 13, "y": 6, "z": 4, "larger": 1, "left": 0, "top": 0},
        {"x": 6, "y": 3, "z": 3, "larger": 2, "left": 1, "top": 0},
        {"x": 3, "y": 1, "z": 2, "larger": 4, "left": 1, "top": 2},
    ]
