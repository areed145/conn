"""Where a thing is, on its own page (areed145/conn#347): a small drawing of what is around it."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.spot import HIGH, MOST, WIDE, draw

from .conftest import Fake
from .test_web import STATIC

Row = dict[str, Any]


def placed(i: str, kind: str, coordinates: Any) -> Row:
    return {"id": i, "geometry": {"type": kind, "coordinates": coordinates}, "properties": {"name": f"field/{i}"}}


def square(lon: float, lat: float, half: float) -> list[list[list[float]]]:
    w, e, s, n = lon - half, lon + half, lat - half, lat + half
    return [[[w, s], [e, s], [e, n], [w, n], [w, s]]]


WELL = placed("W", "Point", [-96.0, 28.0])
PAD = placed("PAD", "Polygon", square(-96.0, 28.0, 0.001))
PIPE = placed("PIPE", "LineString", [[-96.0, 28.0], [-95.99, 28.0]])
AWAY = placed("AWAY", "Point", [-95.0, 29.0])


def test_the_thing_is_in_the_middle_on_what_it_lies_in() -> None:
    got = draw([WELL, PIPE, PAD, placed("W2", "Point", [-96.0005, 28.0005])], "W")
    assert got and [(s["id"], s["is"], s["it"]) for s in got["shapes"]][-1] == ("W", "point", True)
    assert got["shapes"][-1]["lines"] == [[[WIDE // 2, HIGH // 2]]]
    assert got["shapes"][0]["id"] == "PAD", "what is large lies under what is small"
    assert got["shapes"][0]["name"] == "field/PAD"
    [north] = [s["lines"][0][0][1] for s in got["shapes"] if s["id"] == "W2"]
    assert north < HIGH // 2, "north is up"


def test_what_is_far_away_does_not_make_what_is_near_small() -> None:
    near = [placed(f"N{i}", "Point", [-96.0 + 0.0001 * i, 28.0]) for i in range(1, 9)]
    got = draw([WELL, AWAY, *near], "W")
    assert got and got["meters"] < 300 and "AWAY" not in {s["id"] for s in got["shapes"]}


def test_a_point_with_nothing_around_it_has_no_drawing_and_an_area_has() -> None:
    assert draw([WELL], "W") is None and draw([WELL], "other") is None
    alone = draw([PAD], "PAD")
    assert alone and alone["shapes"][0]["it"]


def test_a_long_line_and_a_crowd_stay_small() -> None:
    line = placed("L", "LineString", [[-96.0 + i / 1e5, 28.0] for i in range(5000)])
    crowd = [placed(f"C{i}", "Point", [-96.0, 28.0]) for i in range(MOST * 3)]
    got = draw([line, *crowd], "L")
    assert got and len(got["shapes"]) == MOST + 1 and len(got["shapes"][-1]["lines"][0]) <= 202


def asked(cfg: Config, answer: httpx.Response) -> tuple[httpx.Response, list[httpx.Request]]:
    """What a page gets when Lattice's map answers with this, and what Lattice was asked for."""
    cfg.neighbors["lattice"] = cfg.neighbors["helm"].model_copy(update={"url": "http://lattice"})
    fake, maps = Fake(), []

    def lattice(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/map"):
            maps.append(req)
            return answer
        return fake(req)

    client = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(lattice)))))
    return client.get("/api/thing/ent_VALVE/spot"), maps


def test_a_thing_without_a_place_is_where_the_nearest_thing_it_is_in_is(cfg: Config) -> None:
    got, maps = asked(cfg, httpx.Response(200, json={"features": [PAD, WELL], "of": {"ent_VALVE": "PAD"}}))
    assert got.json() | {"drawing": 0} == {"id": "ent_VALVE", "at": "PAD", "name": "field/PAD", "drawing": 0}
    assert [s["id"] for s in got.json()["drawing"]["shapes"]] == ["W", "PAD"]
    assert maps[0].url.path == "/api/ns/lake/map" and maps[0].url.params["of"] == "ent_VALVE"


def test_no_place_or_no_map_is_no_drawing_and_a_lattice_that_fails_says_so(cfg: Config) -> None:
    for answer in (httpx.Response(200, json={"features": [], "of": {}}), httpx.Response(404, json={"detail": "no"})):
        got, _ = asked(cfg, answer)
        assert got.status_code == 200 and got.json()["drawing"] is None
    assert asked(cfg, httpx.Response(500, json={"detail": "broken"}))[0].status_code >= 500


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_page_draws_it_with_names_that_do_not_cover_each_other() -> None:
    shapes = [
        {"id": "P", "name": "field/PAD", "it": False, "is": "area", "lines": [[[0, 0], [1600, 0], [1600, 900], [0, 900]]]},
        {"id": "A/1", "name": "field/<b>A", "it": False, "is": "point", "lines": [[[805, 455]]]},
        {"id": "W", "name": "field/W-1", "it": True, "is": "point", "lines": [[[800, 450]]]},
    ]
    v = {"id": "S", "at": "W", "name": "field/W-1", "drawing": {"meters": 300, "wide": 1600, "high": 900, "shapes": shapes}}
    script = (STATIC / "spot.js").read_text() + f"""
    const esc = s => String(s).replace(/</g, "&lt;"), bare = s => s.split("/").pop(), ownedCard = (t, p, h) => t + h;
    const v = {json.dumps(v)}, at = {{innerHTML: ""}};
    let turn = 1, answer = v;
    const document = {{getElementById: () => at}}, api = async () => answer;
    (async () => {{
      await drawSpot("S");
      const first = at.innerHTML, again = spotPlace("S"), other = spotPlace("X");
      answer = {{...v, drawing: null}};
      await drawSpot("S");
      console.log(JSON.stringify([first, again.includes(first), other, at.innerHTML, acrossOf(300), acrossOf(8000)]));
    }})();"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    drawn, again, other, gone, feet, miles = json.loads(out.stdout)
    assert "It is in W-1, which is marked." in drawn and 'href="/map#thing=W"' in drawn
    assert 'href="#/thing/A%2F1"' in drawn and 'href="#/thing/W"' not in drawn, "the thing itself is no link"
    assert '<text x="800"' in drawn and "&lt;b>A</text>" not in drawn and "<b>A" not in drawn
    assert (again, other, gone, feet, miles) == (True, '<div id="spot-of"></div>', "", "980 ft", "5.0 mi")
