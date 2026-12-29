"""Who is out at a place (areed145/relay#577): what Conn forwards, lists and draws."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from rich.console import Console

import conn
from conn.app import Conn, create_app
from conn.console import case_view
from conn.neighbors import Neighbors
from conn.settings import Config

from .conftest import Fake

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
SOL: dict[str, Any] = {
    "id": "visit_1", "person": "sol", "site": "north", "place": "ent_GD", "place_name": "Station <1>", "note": "",
    "case_id": None, "since": "2026-12-20T08:00:00Z", "until": "2026-12-20T12:00:00Z", "every_s": 3600,
    "heard": "2026-12-20T08:00:00Z", "heard_by": "sol", "due": "2026-12-20T09:00:00Z",
    "late": False, "missed": None, "exercise": False, "can_be_reminded": True,
}  # fmt: skip
NIA = SOL | {
    "id": "visit_2", "person": "nia", "exercise": True, "late": True, "missed": "2026-12-20T08:30:00Z", "case_id": "case_9",
}  # fmt: skip
THERE = {"kept": True, "visits": [SOL | {"because": "there", "near": "Station 1"}], "unsure": None}
SITES = [{"site": "north", "every": "1h", "grace": "10m"}]


class Dispatch(Fake):
    """A Dispatch that keeps visits, unless it is ``old``, and a Lattice with two projects."""

    def __init__(self) -> None:
        super().__init__()
        self.old, self.there, self.fails = False, dict[str, Any](THERE), False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        out = super().__call__(req)
        if host == "dispatch" and path == "/cases/case_9/visits" and self.fails:
            return httpx.Response(503, json={"detail": "busy"})
        if host == "lattice" and path == "/api":
            return httpx.Response(200, json={"namespaces": [{"name": "home"}, {"name": "field"}]})
        if host == "lattice" and path.endswith("/entities"):
            space = path.split("/")[3]
            found = [{"id": f"{space}_1", "name": "Pump station shed", "kind": "room"}, {"id": f"{space}_2", "name": "Station"}]
            return httpx.Response(200, json={"entities": found})
        if host != "dispatch" or self.old or host in self.down:
            return out
        if path == "/api/projects":
            return httpx.Response(200, json=[{"name": "home", "sites": ["home"], "own": True},
                                             {"name": "field", "sites": ["north"], "exercise": True}])  # fmt: skip
        lists = {"/visits": [NIA, SOL], "/visits/sites": SITES, "/cases/case_9/visits": self.there}
        if out.status_code == 404 and (path in lists or req.method == "POST"):
            return httpx.Response(200, json=lists[path] if req.method == "GET" else {"id": "x"})
        return out


@pytest.fixture
def dispatch() -> Dispatch:
    return Dispatch()


@pytest.fixture
def web(cfg: Config, dispatch: Dispatch) -> TestClient:
    cfg.panels = ["visits"]
    cfg.neighbors["lattice"] = cfg.neighbors["relay"].model_copy(update={"url": "http://lattice"})
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(dispatch)))))


@pytest.mark.parametrize(
    ("action", "target", "fields", "path", "body"),
    [
        ("start_visit", "ent_GD", {"until": "T", "person": "nia", "site": "north", "note": "", "by": "eve"}, "/visits",
         {"by": "adam", "place": "ent_GD", "until": "T", "person": "nia", "site": "north"}),
        ("check_in", "visit_1", {}, "/visits/visit_1/check-in", {"by": "adam"}),
        ("check_in", "visit_1", {"until": "T"}, "/visits/visit_1/check-in", {"by": "adam", "until": "T"}),
        ("end_visit", "visit_1", {}, "/visits/visit_1/end", {"by": "adam"}),
    ],
)  # fmt: skip
def test_each_is_one_call_on_dispatch(
    web: TestClient, dispatch: Dispatch, action: str, target: str, fields: dict[str, Any], path: str, body: dict[str, Any]
) -> None:
    assert web.post("/api/act", json={"action": action, "target": target, "fields": fields}).status_code == 200
    assert dispatch.calls[-1] == ("dispatch", "POST", path, body)


def test_a_visit_needs_a_place_and_an_end(web: TestClient, dispatch: Dispatch) -> None:
    for target, fields in ((None, {"until": "T"}), ("ent_GD", {})):
        assert web.post("/api/act", json={"action": "start_visit", "target": target, "fields": fields}).status_code == 422
    assert dispatch.calls == []


def test_the_list_and_the_panel_have_the_real_ones_first(web: TestClient, dispatch: Dispatch) -> None:
    assert web.get("/api/visits").json() == {"viewer": "adam", "visits": [SOL, NIA], "sites": SITES}
    panel = web.get("/api/panels/visits").json()
    assert [(r["person"], r["check_in"]) for r in panel["rows"]] == [("sol", None), ("Exercise: nia", "missed")]
    dispatch.old = True
    assert web.get("/api/visits").json() == {"viewer": "adam", "visits": None, "sites": None}
    old = web.get("/api/panels/visits").json()  # an empty list would read as if nobody were out
    assert old["rows"] == [] and "too old" in old["error"]
    dispatch.down = {"dispatch"}
    assert web.get("/api/visits").status_code == 502


def test_the_places_to_pick_are_those_of_the_sites_project(web: TestClient) -> None:
    got = web.get("/api/visits/places", params={"q": "station", "site": "north"}).json()
    assert not got["more"] and [r["in"] for r in got["places"]] == ["", ""]  # Lattice didn't say
    assert [(r["id"], r["name"]) for r in got["places"]] == [("field_2", "Station"), ("field_1", "Pump station shed")]


def test_a_case_says_who_is_there(web: TestClient, dispatch: Dispatch) -> None:
    def there() -> Any:
        return web.get("/api/case/case_9").json()["visits"]

    assert there() == THERE
    dispatch.there = {"kept": False, "visits": [], "unsure": "hewie's own Dispatch works this case"}
    assert there() is None  # a home keeps none, so nothing is said of it
    dispatch.fails = True  # not knowing is never taken for nobody
    assert there()["visits"] is None and "busy" in there()["unsure"]
    dispatch.fails, dispatch.old = False, True
    assert there() is None


def test_the_terminal_says_it_too() -> None:
    def drawn(there: Any, state: str = "open") -> str:
        console = Console(width=200, record=True, file=open("/dev/null", "w"))
        console.print(case_view({"case": {"title": "Gas", "state": state}, "visits": there}))
        return console.export_text()

    assert "sol said they are at Station <1> until" in drawn(THERE)
    none = {"kept": True, "visits": [], "unsure": "Lattice can't be reached"}
    assert "Nobody has said they are there" in drawn(none) and "There may be others: Lattice can't be reached" in drawn(none)
    assert "It isn't known who is there" in drawn({"kept": True, "visits": None, "unsure": "busy"})
    assert "there" not in drawn(None) and "there" not in drawn(none, "closed")


def js(expr: str) -> Any:
    assert NODE
    script = f"""const esc = x => String(x ?? "").replace(/</g, "&lt;"), when = x => "@" + x;
      {(STATIC / "visits.js").read_text()}
      console.log(JSON.stringify({expr}))"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")


@needs_node
def test_the_phone_never_says_that_nobody_is_there() -> None:
    case = {"id": "case_9", "state": "open"}
    empty = {"kept": True, "visits": [], "unsure": None}
    drawn = js(f"[whoIsThere({json.dumps(empty)}, {json.dumps(case)}, 'adam'), "
               f"whoIsThere({json.dumps(empty | {'unsure': 'Lattice is away'})}, {json.dumps(case)}, 'adam'), "
               f"whoIsThere(null, {json.dumps(case)}, 'adam'), thereLine({json.dumps(empty | {'unsure': 'Lattice is away'})}), "
               f"thereLine({json.dumps(THERE)}), thereLine(null), thereLine({json.dumps(empty)})]")  # fmt: skip
    assert "Nobody has said they are there" in drawn[0] and "There can be others" in drawn[0]
    assert "There may be others: Lattice is away" in drawn[1] and drawn[2] == ""
    away = {"kept": True, "visits": None, "unsure": "Dispatch can't say"}
    late = THERE | {"visits": [NIA | {"because": "affected"}], "unsure": "Lattice is away"}
    card, line, far = js(f"[whoIsThere({json.dumps(away)}, {json.dumps(case)}, 'adam'), thereLine({json.dumps(late)}), "
                         f"whoIsThere({json.dumps(late)}, {json.dumps(case)}, 'adam')]")  # fmt: skip
    assert "It isn't known who is there" in card and "Nobody" not in card
    assert "nia at Station &lt;1>, not heard from" in line and "There may be others: Lattice is away" in line
    assert "Somebody is at what this affects" in far and "said they are there" not in far
    assert "Lattice is away" in drawn[3] and "sol" in drawn[4] and drawn[5:] == ["", ""]


@needs_node
def test_whoever_has_the_case_can_say_that_they_heard_them() -> None:
    there = {"kept": True, "visits": [SOL | {"because": "there"}, NIA | {"because": "there"}], "unsure": None}
    drawn = js(f"whoIsThere({json.dumps(there)}, {json.dumps({'id': 'case_9', 'state': 'open'})}, 'adam')")
    assert "2 people said they are there" in drawn and "Station &lt;1>" in drawn
    assert re.findall(r'data-(?:heard|out)="(\w+)"', drawn) == ["visit_2", "visit_2"]  # only the one that the case is about
    mine, theirs = js(f"[outCard({json.dumps(SOL)}, 'Sol'), outCard({json.dumps(NIA)}, 'sol')]")
    assert "I'm all right" in mine and "I heard from them" in theirs and "Exercise: " in theirs and "#/case/case_9" in theirs


@needs_node
def test_its_names_are_its_own() -> None:
    page = (STATIC / "mobile.html").read_text()
    names = r"^(?:async )?(?:const|let|function) (\w+)"
    ours = set(re.findall(names, (STATIC / "visits.js").read_text(), re.M))
    others = [page, *((STATIC / f).read_text() for f in re.findall(r'src="/static/(\w+\.js)"', page) if f != "visits.js")]
    assert not ours & {x for text in others for x in re.findall(names, text, re.M)}


@needs_node
def test_the_list_is_never_of_one_project_alone() -> None:
    """A reminder to check in lands there, whichever project somebody last looked at."""
    code = (STATIC / "projects.js").read_text()
    rule = re.search(r"const ONE_THING = .*", code)
    assert NODE and rule
    pages = ["#/out", "#/out/new", "#/case/1", "#/", "#/outer", "#/case"]
    said = f"{rule[0]} console.log(JSON.stringify({pages}.map(x => ONE_THING.test(x))))"
    out = subprocess.run([NODE, "-e", said], capture_output=True, text=True, timeout=30)
    assert json.loads(out.stdout) == [True, True, True, False, False, False]
