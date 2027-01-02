"""One project at a time (areed145/relay#456): what the pieces say of theirs is joined, and each list is of the one asked for."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest
from fastapi.testclient import TestClient
from textual.widgets import Static

import conn as package
from conn.app import Conn, create_app
from conn.by_project import joined
from conn.console import Server
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.tui import ConnConsole

from .conftest import ALERT, CASE, COMMAND, Fake

HOME = {"name": "home", "sites": ["home", "hewie"], "exercise": False, "own": True, "open": 1, "urgent": 1}
FIELD = {"name": "field", "sites": ["northfield"], "exercise": True, "own": False, "open": 2, "urgent": 0}
WELLS = [
    CASE | {"id": f"case_w{i}", "title": f"Well {i} is down", "exercise": True, "data": {"_source": {"about_site": "northfield"}}}
    for i in (1, 2)
]


class Pieces(Fake):
    """Neighbors with two projects. ``knows`` are those new enough to say so and to give one project's rows."""

    def __init__(self) -> None:
        super().__init__()
        self.knows = {"dispatch"}
        self.labels: dict[str, str] = {}
        self.asked: list[tuple[str, str, str | None]] = []
        self.cases = [CASE | {"site": "home"}, *WELLS]
        self.alerts = [ALERT, ALERT | {"id": "m2", "data": {"summary": "Well 1 is down", "site": "northfield", "alert_id": "a2"}}]
        self.sites = [{"site": s, "status": "online"} for s in ("home", "northfield")]

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path, project = req.url.host, req.url.path, req.url.params.get("project")
        self.asked.append((host, path, project))
        if path in ("/api/projects", "/ops/projects") and host in self.knows and host not in self.down:
            return httpx.Response(200, json=[HOME, FIELD])
        if host == "lattice" and path == "/api":
            spaces = [{"name": n, "label": self.labels.get(n)} for n in ("home", "field", "spare")]
            return httpx.Response(200, json={"namespaces": spaces})
        if host == "lattice" and path.endswith("/hierarchies"):
            return httpx.Response(200, json={"hierarchies": [{"name": "location"}]})
        if host == "lattice" and path.endswith("/hierarchies/location/tree"):
            space = path.split("/")[3]
            return httpx.Response(200, json={"roots": [{"id": f"lt-{space}", "name": space, "kind": "site"}]})
        r = super().__call__(req)
        if host in self.knows and project and path == "/cases":
            field = [c for c in r.json() if c.get("exercise")]
            return httpx.Response(200, json=field if project == "field" else [c for c in r.json() if c not in field])
        return r


@pytest.fixture
def pieces() -> Pieces:
    return Pieces()


@pytest.fixture
def two(cfg: Config, pieces: Pieces) -> Conn:
    cfg = Config.model_validate(
        cfg.model_dump() | {"neighbors": {n: {"url": f"http://{n}"} for n in ("relay", "dispatch", "helm", "seer", "lattice")}}
    )
    cfg.live.enabled, cfg.panels = False, [*cfg.panels, "sites"]
    return Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(pieces)))


def test_the_pieces_projects_are_one_list() -> None:
    sigint = [HOME | {"sites": ["home"], "open": 5, "urgent": 0}, FIELD | {"open": 3, "exercise": False}]
    far = {"name": "airfield", "sites": ["harbor"], "exercise": True, "own": False, "open": 1, "urgent": 1}
    said = [[HOME, FIELD | {"open": 0}], [*sigint, far]]
    home, field, airfield = joined(said, said, "home")
    assert home == HOME | {"sites": ["hewie", "home"]}, "its alerts are on its cases, so they aren't counted twice"
    assert field == FIELD | {"open": 3}, "an alert that opened no case still counts"
    assert airfield == far
    assert joined([], [], "home") == [] and joined([[]], [], "home") == []


def test_the_own_project_is_the_one_this_nodes_site_is_in() -> None:
    """A piece that heard nothing of a site says that it is its own."""
    unsure = [HOME | {"sites": ["home", "northfield"]}]
    rows = joined([unsure, [HOME, FIELD]], [], "northfield")
    assert [(r["name"], r["own"], r["exercise"]) for r in rows] == [("field", True, False), ("home", False, False)]


def test_each_list_is_of_the_one_asked_for(two: Conn, pieces: Pieces) -> None:
    http = TestClient(create_app(two.cfg, two))
    assert [r["name"] for r in http.get("/api/projects").json()] == ["home", "field"]

    def got(path: str, field: str, project: str | None = None) -> list[Any]:
        r = http.get(path, params={"project": project} if project else {})
        assert r.status_code == 200, r.text
        return [x[field] for x in r.json()["rows"]]

    assert got("/api/panels/cases", "title", "home") == ["Boiler pressure low"]
    assert got("/api/panels/cases", "title", "field") == ["Exercise: Well 1 is down", "Exercise: Well 2 is down"]
    assert len(got("/api/panels/cases", "title")) == 3
    assert got("/api/panels/alerts", "summary", "home") == ["Boiler pressure low"]
    assert got("/api/panels/alerts", "summary", "field") == ["Well 1 is down"]
    assert got("/api/panels/sites", "site", "field") == ["northfield"] and got("/api/panels/sites", "site", "home") == ["home"]
    assert got("/api/hierarchy", "name", "field") == ["field"]
    assert got("/api/hierarchy", "name", "home") == ["home", "spare"], "a namespace that no piece names isn't lost"
    assert got("/api/panels/health", "piece", "field") == got("/api/panels/health", "piece"), "the pieces work every project"
    panels = {p["name"]: p["rows"] for p in http.get("/api/overview", params={"project": "field"}).json()}
    assert len(panels["cases"]) == 2 and len(panels["alerts"]) == 1
    http.get("/api/on-call", params={"project": "field"})
    http.get("/api/map", params={"project": "field"})
    asked = {(h, p) for h, p, project in pieces.asked if project == "field"}
    assert ("relay", "/api/state") in asked, "the values of the other projects are most of them, and take the longest"
    assert {("dispatch", "/work"), ("dispatch", "/api/on-call"), ("helm", "/commands"), ("seer", "/answers")} <= asked


def test_things_of_the_project_come_first(two: Conn, pieces: Pieces, monkeypatch: Any) -> None:
    """The charts opened on "Ocant", of another project, because its name was the shortest."""
    get = two.neighbors.__class__.get
    found = {"home": [("h1", "Kitchen pump"), ("h2", "Home")], "spare": [],
             "field": [("f0", "GL"), ("f1", "GL-7 pump"), ("f2", "GL-8 mode")]}  # fmt: skip
    watches: list[dict[str, Any]] = []
    values = {"f1": {"p": {"value": 3.5}}, "f2": {"mode": {"value": "idle"}, "on": {"value": True}}}

    async def lattice(self: Neighbors, name: str, path: str, **params: Any) -> Any:
        if name == "lattice" and path.endswith("/entities"):
            rows = found[path.split("/")[3]]
            return {"entities": [{"id": i, "name": x, "kind": "k"} for i, x in rows if params["q"] in x]}
        if (name, path) == ("relay", "/api/state"):
            return [{"entity": e, "components": x} for e, x in values.items()]
        if (name, path) == ("sigint", "/ops/assets"):
            return watches
        return await get(self, name, path, **params)

    monkeypatch.setattr(two.neighbors.__class__, "get", lattice)
    monkeypatch.setattr(two.neighbors.__class__, "has", lambda self, name: True)
    http = TestClient(create_app(two.cfg, two))

    def ids(**params: str) -> list[str]:
        return [r["id"] for r in http.get("/api/things", params=params).json()]

    assert ids(q="pump") == ["f1", "h1"] and ids(q="pump", project="home") == ["h1", "f1"]
    assert ids(q="", project="field") == ["f1"], "neither one that sends nothing nor one that only has words"
    values["f0"] = {"p": {"value": 1}}
    watches[:] = [{"entity": "f1", "monitors": [{}]}, {"entity": "f0", "monitors": []}, {"monitors": [{}]}]
    assert ids(q="", project="field") == ["f1", "f0"], "what an alarm watches is first (#317)"
    watches.clear()
    values.clear()
    assert ids(q="", project="field") == ["f0", "f1", "f2"], "without Relay's word it is every thing of the project"


def test_a_project_has_the_label_lattice_gives_it(two: Conn, pieces: Pieces, monkeypatch: Any) -> None:
    http = TestClient(create_app(two.cfg, two))
    monkeypatch.setattr("conn.by_project.FRESH", 0.0)

    def labels() -> list[str]:
        return [r["label"] for r in http.get("/api/projects").json()]

    assert labels() == ["home", "field"], "this Lattice says none"
    pieces.labels = {"field": "Northfield"}
    assert labels() == ["home", "Northfield"]
    pieces.down = {"lattice"}
    assert labels() == ["home", "Northfield"], "it keeps those it had"


def test_older_pieces_are_sorted_by_site_and_a_row_without_one_stays(two: Conn, pieces: Pieces, monkeypatch: Any) -> None:
    http = TestClient(create_app(two.cfg, two))
    rows = [COMMAND, COMMAND | {"id": "cmd_2", "site": "northfield"}]
    get = two.neighbors.__class__.get

    async def helm(self: Neighbors, name: str, path: str, **params: Any) -> Any:
        return rows if (name, path) == ("helm", "/commands") else await get(self, name, path, **params)

    monkeypatch.setattr(two.neighbors.__class__, "get", helm)
    got = {p: http.get("/api/panels/commands", params={"project": p}).json()["rows"] for p in ("home", "field")}
    ids = {p: [r["id"] for r in rows] for p, rows in got.items()}
    assert ids == {"home": ["cmd_1"], "field": ["cmd_1", "cmd_2"]}, "one that can't be placed is never hidden"


def test_a_piece_that_is_away_keeps_the_projects_it_had(two: Conn, pieces: Pieces, monkeypatch: Any) -> None:
    http = TestClient(create_app(two.cfg, two))
    monkeypatch.setattr("conn.by_project.FRESH", 0.0)
    assert len(http.get("/api/projects").json()) == 2
    pieces.down = {"dispatch"}
    assert len(http.get("/api/projects").json()) == 2
    pieces.down, pieces.knows = set(), set()  # an older one took its place
    assert http.get("/api/projects").json() == []
    assert len(http.get("/api/panels/cases", params={"project": "field"}).json()["rows"]) == 3


async def test_the_console_opens_on_the_nodes_own_and_n_picks_another(two: Conn, pieces: Pieces) -> None:
    pieces.labels = {"field": "Onshore"}
    two.cfg.panels = ["triage", "cases", "alerts", "health"]
    app_ = create_app(two.cfg, Conn(two.cfg, two.neighbors))
    app = ConnConsole(Server("http://conn", None, None, httpx.ASGITransport(app=app_)), splash=False, tab="cases")
    async with app.run_test(size=(120, 40)) as pilot:

        def line() -> str:
            return str(app.query_one(f"#{app.ids['cases']} .choices", Static).render())

        async def until(n: int) -> None:
            for _ in range(200):
                await pilot.pause(0.02)
                if app.info and app.tab == "cases" and len(app.lines.get("cases", {})) == n:
                    return
            raise AssertionError(f"{len(app.lines.get('cases', {}))} cases, not {n}")

        await until(1)
        assert "home ▾" in line() and "●" not in line()
        await pilot.press("N", "down", "enter")
        await until(2)
        assert "Onshore ▾" in line() and "● home: 1 case or alert is open" in line()
        pieces.knows = set()  # Dispatch is being updated: what was picked stays
        two_said = app.projects
        await app._read_projects()
        assert app.projects == two_said and app.project == "field"
        await pilot.press("N", "end", "enter")
        await until(3)
        assert "all ▾" in line() and "●" not in line()


NODE = shutil.which("node")
SCRIPT, SETTINGS = ((Path(package.__file__).parent / "static" / f"{x}.js").read_text() for x in ("projects", "settings"))


def page(steps: str, hash_: str = "#/", rows: list[dict[str, Any]] | None = None, kept: str | None = None) -> Any:
    fakes = f"""
      const heard = {{}}, addEventListener = (name, f) => heard[name] = f;
      const spot = {{hidden: true, innerHTML: "", addEventListener}}, main = {{innerHTML: "", querySelectorAll: () => []}};
      const document = {{getElementById: () => spot, querySelectorAll: () => []}}, location = {{hash: {json.dumps(hash_)}}};
      const store = {{"conn-console-kept": {json.dumps(kept)}}};
      const localStorage = {{getItem: k => store[k], setItem: (k, x) => {{ store[k] = x; }}}};
      const esc = String, api = async () => ({json.dumps([HOME, FIELD] if rows is None else rows)});
    """
    script = f"{fakes}{SCRIPT}{SETTINGS}(async () => {{ {steps} }})().then(x => console.log(JSON.stringify(x)))"
    assert NODE
    return json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_pages_ask_for_the_project_that_is_picked() -> None:
    whole = ["/api/panels/cases", "/api/hierarchy?open=", "/api/case/7", "/api/act", "/api/processes/cold"]
    here = [f"{whole[0]}?project=home", f"{whole[1]}&project=home", *whole[2:]]
    ask = f"return {json.dumps(whole)}.map(ofProject);"
    assert page(f"await projectsFirst(); {ask}") == here
    assert page(f"await projectsFirst(); projects.here = EVERY; {ask}") == whole
    assert page(f"await projectsFirst(); {ask}", rows=[HOME]) == whole
    assert page(f"await projectsFirst(); await readProjects(); {ask}", "#/rule/page:a") == whole, "a link can lead to any project"


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_pages_say_what_is_open_in_another_real_project() -> None:
    line = "await projectsFirst(); return [spot.hidden, spot.innerHTML];"
    hidden, html = page(line)
    assert not hidden and "field · exercise · 2 open" in html and "case or alert" not in html, "an exercise doesn't call"
    _, html = page('await projectsFirst(); projects.here = "field"; drawProjects(); return [0, spot.innerHTML];')
    assert "home: 1 case or alert is open" in html
    assert page(line, rows=[HOME]) == [True, ""]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_pages_call_a_project_by_its_label_and_ask_by_its_name() -> None:
    rows = [HOME | {"label": "Home"}, FIELD | {"label": "North & Co"}]
    start = 'pickProjects(() => {}); await projectsFirst(); changeProject("field");'
    asks, line = page(f'{start} return [ofProject("/api/map"), spot.innerHTML];', rows=rows)
    assert asks == "/api/map?project=field" and "<b>North & Co</b><i>exercise</i>" in line and "Home: 1 case" in line
    assert '<option value="field" selected>North & Co · exercise · 2 open</option>' in line
    html = page("await projectsFirst(); await settingsView(); return main.innerHTML;", rows=rows)
    assert "<b>North & Co</b>" in html and 'data-choose="field"' in html


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_choice_is_one_for_every_page_and_is_kept() -> None:
    layout = '{"span":"7D","panels":[["a","R\\u00f6om"]]}'
    pick = 'pickProjects(() => {}); await projectsFirst(); changeProject("field"); return store["conn-console-kept"];'
    text = page(pick, kept=layout)
    assert json.loads(text) == {**json.loads(layout), "project": "field"} and text.isascii(), "the console's layout is there too"
    ask = 'await projectsFirst(); return [projects.here, ofProject("/api/map"), spot.innerHTML];'
    here, asks, line = page(ask, kept=text)
    assert (here, asks) == ("field", "/api/map?project=field")
    assert "<b>field</b><i>exercise</i>" in line and "home: 1 case or alert is open" in line
    assert page(ask, kept=json.dumps({"project": "gone"}))[0] == "home", "it isn't there any more"
    for wrong in ("", "7", "[]", "{", '{"project": 7}'):
        assert page(ask, kept=wrong)[0] == "home", wrong


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_page_follows_another_tab_but_not_over_what_a_person_is_writing() -> None:
    start = "let read = 0, busy = %s; pickProjects(() => read++, () => busy); await projectsFirst();"
    told = """heard.storage({key: "conn-console-kept"});"""
    other = f"""store["conn-console-kept"] = '{{"project":"field"}}'; {told} return [projects.here, read];"""
    assert page(start % "false" + other) == ["field", 1]
    assert page(start % "true" + other) == ["field", 0]
    assert page(start % "false" + told + "heard.pageshow({persisted: true}); return read;") == 0
    picked = start % "false" + 'changeProject("field"); return [location.hash, read];'
    assert page(picked, "#/case/7") == ["#/", 0], "to the first page"


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_settings_say_which_projects_there_are() -> None:
    html = page("await projectsFirst(); await settingsView(); return main.innerHTML;")
    choices = re.findall(r'aria-checked="(\w+)" data-choose="([^"]+)"', html)
    assert choices == [("true", "home"), ("false", "field"), ("false", "*")]
    assert "exercise" in html and "#/reach" in html
    assert "data-choose" not in page("await projectsFirst(); await settingsView(); return main.innerHTML;", rows=[HOME])


async def test_the_console_opens_on_what_was_picked(two: Conn, monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setattr(ConnConsole, "is_web", property(lambda app: app._driver is not None))  # known once it runs, as it is
    monkeypatch.setenv("CONSOLE_KEPT", '{"span":"7D","panels":[],"project":"field"}')
    said: list[str] = []
    monkeypatch.setattr(ConnConsole, "open_url", lambda self, url, **more: said.append(url))
    app_ = create_app(two.cfg, Conn(two.cfg, two.neighbors))

    def console() -> ConnConsole:
        return ConnConsole(Server("http://conn", None, None, httpx.ASGITransport(app=app_)), splash=False)

    async def opened(app: ConnConsole, pilot: Any) -> str:
        for _ in range(200):
            await pilot.pause(0.02)
            if app.info and app.projects:
                break
        return app.project

    async with (app := console()).run_test(size=(120, 40)) as pilot:
        assert await opened(app, pilot) == "field"
        app.action_show_project("home")
        [keep] = [x for x in said if x.startswith("#keep:")]
        assert json.loads(unquote(keep[6:])) == {"span": "7D", "panels": [], "project": "home"}
    monkeypatch.setattr(ConnConsole, "is_web", False)  # in a shell it is in a file
    async with (app := console()).run_test(size=(120, 40)) as pilot:
        assert await opened(app, pilot) == "home"
        app.action_show_project("field")
    async with (app := console()).run_test(size=(120, 40)) as pilot:
        assert await opened(app, pilot) == "field"


def test_every_script_a_page_loads_is_served(two: Conn) -> None:
    http = TestClient(create_app(two.cfg, two))
    for at in ("/panels", "/m/", "/map"):
        scripts = re.findall(r'(?:<script src|stylesheet" href)="(/[^"]+)"', http.get(at).text)
        assert {"/static/projects.js", "/static/projects.css"} <= {s.partition("?")[0] for s in scripts}
        assert [s for s in scripts if http.get(s).status_code != 200] == []


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_site_goes_by_its_project_only_where_that_has_no_other() -> None:
    rows = [HOME | {"sites": ["lake", "city"]}, FIELD | {"sites": ["northfield"], "label": "Onshore"}]
    says = 'await projectsFirst(); return ["northfield", "lake", "elsewhere"].map(siteName);'
    assert page(says, rows=rows) == ["Onshore", "lake", "elsewhere"]
