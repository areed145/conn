"""Conn's own Grafana at /charts/: who gets there, and what goes along."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from conn.app import Conn, create_app
from conn.settings import Caller, Config, GrafanaConfig, SignInConfig, Widget, load_config

DEPLOY = Path(__file__).parent.parent / "deploy/grafana"
Ask = Callable[[Config, Conn], TestClient]


class Grafana:
    def __init__(self) -> None:
        self.asked: list[httpx.Request] = []
        self.down = False
        self.page = b"<p>views</p>"
        self.views: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        self.asked.append(request)
        if request.url.path == "/charts/api/search":
            return httpx.Response(200, json=self.views)
        headers = {"Content-Type": "text/html", "X-Frame-Options": "deny", "Set-Cookie": "grafana_session=x", "X-Kept": "1"}
        return httpx.Response(200, headers=headers, stream=httpx.ByteStream(self.page))


@pytest.fixture
def grafana() -> Grafana:
    return Grafana()


@pytest.fixture
def ask(grafana: Grafana) -> Ask:
    def make(cfg: Config, conn: Conn) -> TestClient:
        cfg.grafana = GrafanaConfig(url="http://grafana:3000")
        return TestClient(create_app(cfg, conn, transport=httpx.MockTransport(grafana)), follow_redirects=False)

    return make


def test_it_passes_a_request_on_as_it_came_but_not_the_sign_in(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    cfg.http.token = "secret"
    c = ask(cfg, conn)
    mine = {"Authorization": "Bearer secret", "Cookie": "conn_session=mine", "Cf-Access-Jwt-Assertion": "me", "X-Mine": "1"}
    got = c.get("/charts/d/a%2Fb/x?var=1%202&theme=dark", headers=mine)
    assert (got.status_code, got.text, got.headers["x-kept"]) == (200, "<p>views</p>", "1")
    went = grafana.asked[0]
    assert str(went.url) == "http://grafana:3000/charts/d/a%2Fb/x?var=1%202&theme=dark"
    assert went.headers["x-mine"] == "1"
    assert not {"authorization", "cookie", "cf-access-jwt-assertion"} & set(went.headers)
    assert "set-cookie" not in got.headers and "x-frame-options" not in got.headers
    assert got.headers["content-security-policy"] == "frame-ancestors 'self'"


def test_a_view_can_ask_with_a_body(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    c = ask(cfg, conn)
    assert c.post("/charts/api/ds/query", json={"q": 1}).status_code == 200
    assert grafana.asked[0].content == b'{"q":1}'
    assert c.post("/charts/api/ds/query", content=b"x" * 1_000_001).status_code == 413
    assert c.delete("/charts/api/dashboards/uid/x").status_code == 405
    assert len(grafana.asked) == 1


def test_leaving_the_page_while_a_chart_asks_is_no_error(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    app, sent = ask(cfg, conn).app, []
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http"}
    scope |= {"path": "/charts/api/ds/query", "raw_path": b"/charts/api/ds/query", "query_string": b"", "root_path": ""}
    scope |= {"headers": [(b"host", b"testserver"), (b"content-length", b"9")], "server": ("testserver", 80)}

    async def receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    async def send(message: Any) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))  # type: ignore[arg-type]
    assert not grafana.asked


def test_only_who_is_let_in_gets_there(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    cfg.http.token = "secret"
    cfg.http.callers = [Caller(name="test-kim", token="kims", exercises=["drill"])]
    c = ask(cfg, conn)
    assert c.get("/charts/").status_code == 401
    assert c.get("/charts/", headers={"Authorization": "Bearer kims"}).status_code == 403
    assert not grafana.asked


def test_a_page_goes_to_the_sign_in_and_comes_back(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    cfg.sign_in = SignInConfig(issuer="https://id", client_id="conn", url="https://conn")
    c = ask(cfg, conn)
    got = c.get("/charts/d/rooms?from=now-7d", headers={"Sec-Fetch-Dest": "document"})
    assert (got.status_code, got.headers["location"]) == (303, "/login?next=%2Fcharts%2Fd%2Frooms%3Ffrom%3Dnow-7d")
    assert c.get("/charts/d/rooms", headers={"Sec-Fetch-Dest": "iframe"}).status_code == 401  # a sign-in can't be in a frame
    assert not grafana.asked


def test_without_grafana_the_rest_works(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    plain = TestClient(create_app(cfg, conn))
    assert plain.get("/charts/").status_code == 404
    assert plain.get("/api/info").json()["charts"] is None
    c = ask(cfg, conn)
    grafana.down = True
    got = c.get("/charts/")
    assert got.status_code == 502 and "doesn't answer" in got.json()["detail"]
    assert c.get("/api/info").json()["charts"] == "/charts/"
    assert c.get("/charts").headers["location"] == "/charts/"


@pytest.mark.parametrize("url", ["grafana:3000", "http://grafana/charts", "ftp://grafana", "http://"])
def test_its_address_has_no_path(url: str) -> None:
    with pytest.raises(ValidationError):
        GrafanaConfig(url=url)


def test_the_environment_names_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CONN_CONFIG", raising=False)
    monkeypatch.setenv("CONN_GRAFANA", "http://grafana:3000")
    assert load_config().grafana == GrafanaConfig(url="http://grafana:3000")
    monkeypatch.setenv("CONN_GRAFANA", "")
    assert load_config().grafana is None


def test_the_view_it_starts_with_reads_from_conn() -> None:
    plugin = json.loads((DEPLOY / "plugins/opsos-conn-datasource/plugin.json").read_text())["id"]
    source = yaml.safe_load((DEPLOY / "provisioning/datasources/conn.yaml").read_text())["datasources"][0]
    view = json.loads((DEPLOY / "views/readings.json").read_text())
    used = [x["datasource"] for x in [*view["templating"]["list"], *view["panels"]]]
    assert source["type"] == plugin and used == [{"uid": source["uid"], "type": plugin}] * 3
    assert f"GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS={plugin} " in (DEPLOY / "Dockerfile").read_text()


def test_a_widget_can_be_one_of_its_charts() -> None:
    own: Any = Widget(title="Rooms", url="/charts/d-solo/rooms/?panelId=1")
    assert own.url.startswith("/charts/")
    with pytest.raises(ValidationError):
        Widget(title="Rooms", url="/api/info")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
@pytest.mark.parametrize(("query", "typed", "asked"), [
    ("things $__searchFilter", None, ""), ("things ${__searchFilter}", None, ""), ("things $__searchFilter", "garage", "garage"),
    ("things pump", None, "pump"),
])  # fmt: skip
def test_a_thing_to_type_in_starts_with_no_words(query: str, typed: str | None, asked: str) -> None:
    """Grafana leaves ``$__searchFilter`` as it is until somebody types."""
    script = """
      const [file, query, typed] = JSON.parse(process.argv[1]), asked = [];
      const answer = (url) => url.startsWith("/api/info") ? {} : [];
      globalThis.fetch = async (url) => { asked.push(url); return {ok: true, status: 200, json: async () => answer(url)}; };
      globalThis.define = (names, make) => {
        const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } }};
        const {plugin} = make(data, {getTemplateSrv: () => ({replace: (x) => x})});
        new plugin.c().metricFindQuery(query, typed ? {searchFilter: typed} : {}).then(() => console.log(asked.pop()));
      };
      require("vm").runInThisContext(require("fs").readFileSync(file, "utf8"));
    """
    args = json.dumps([str(DEPLOY / "plugins/opsos-conn-datasource/module.js"), query, typed])
    got = subprocess.run(["node", "-e", script, args], capture_output=True, text=True, check=True, timeout=30)
    assert got.stdout.strip() == f"/api/things?q={asked}"


OPENED = """
  const [file, kept] = JSON.parse(process.argv[1]), asked = [];
  globalThis.localStorage = {getItem: () => kept};
  const rows = [{name: "home", own: true}, {name: "field", own: false}];
  const reading = (tag, unit) => ({tag, unit, label: tag, now: 1});
  const answer = (url) => url.startsWith("/api/projects") ? rows
    : url.startsWith("/api/info") ? {trends: [{entity: "lt-1", name: "Freezer"}]}
    : url.startsWith("/api/trends/things") ? {things: [{readings: [reading("a", "F"), reading("b", "psi")]}]}
    : url.startsWith("/api/trends") ? {tags: []} : [{id: "w1", name: "W1", namespace: "field"}];
  globalThis.fetch = async (url) => { asked.push(url); return {ok: true, status: 200, json: async () => answer(url)}; };
  globalThis.define = async (names, make) => {
    const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } }};
    const conn = new (make(data, {getTemplateSrv: () => ({replace: (x) => x})}).plugin.c)();
    const [first] = await conn.metricFindQuery("things ", {}), range = {from: new Date(), to: new Date()};
    await conn.metricFindQuery("units " + first.value, {});
    await Promise.all(["F", "psi"].map((unit) => conn.query({range, targets: [{thing: first.value, unit}]})));
    console.log(JSON.stringify([first.text, asked]));
  };
  require("vm").runInThisContext(require("fs").readFileSync(file, "utf8"));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
@pytest.mark.parametrize(("kept", "first"), [(None, "Freezer"), ('{"project": "field"}', "W1"),
                                             ('{"project": "gone"}', "Freezer")])  # fmt: skip
def test_a_view_opens_on_the_project_that_is_shown_and_reads_a_thing_once(kept: str | None, first: str) -> None:
    """It opened on the shortest name of any project, and asked for its readings again for each chart (#305)."""
    args = json.dumps([str(DEPLOY / "plugins/opsos-conn-datasource/module.js"), kept])
    got = subprocess.run(["node", "-e", OPENED, args], capture_output=True, text=True, check=True, timeout=30)
    opened, asked = json.loads(got.stdout)
    assert opened == first
    assert ("/api/things?q=&project=field" in asked) is (first == "W1")
    assert len([x for x in asked if x.startswith("/api/trends/things")]) == 1


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
@pytest.mark.parametrize("signs_in", [True, False])
def test_a_view_left_open_signs_in_again(signs_in: bool) -> None:
    """The sign-in runs out after an hour, and a view asks again every minute (#307)."""
    script = """
      const [file, sign_in] = JSON.parse(process.argv[1]), went = [];
      globalThis.window = {}; window.top = window.self = window;
      globalThis.location = {pathname: "/charts/d/readings", search: "?kiosk", assign: (to) => went.push(to)};
      globalThis.fetch = async (url) => url === "/api/session" ? {ok: true, status: 200, json: async () => ({sign_in})}
        : {ok: false, status: 401, json: async () => ({})};
      globalThis.define = (names, make) => {
        const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } }};
        const conn = new (make(data, {getTemplateSrv: () => ({replace: (x) => x})}).plugin.c)();
        const ask = () => conn.testDatasource().catch((e) => e.message);
        Promise.all([ask(), ask()]).then((said) => setTimeout(() => console.log(JSON.stringify([said[0], went])), 20));
      };
      require("vm").runInThisContext(require("fs").readFileSync(file, "utf8"));
    """
    args = json.dumps([str(DEPLOY / "plugins/opsos-conn-datasource/module.js"), signs_in])
    got = subprocess.run(["node", "-e", script, args], capture_output=True, text=True, check=True, timeout=30)
    back = ["/login?next=%2Fcharts%2Fd%2Freadings%3Fkiosk"] if signs_in else []
    assert json.loads(got.stdout) == ["Sign in to Conn, then load this again", back]


def test_a_page_has_the_header_and_a_frame_does_not(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    grafana.page = b"<html><head></head><body></body></html>"
    c = ask(cfg, conn)
    page = {"Accept": "text/html,*/*", "Accept-Encoding": "gzip", "Sec-Fetch-Dest": "document"}
    got = c.get("/charts/d/rooms", headers=page)
    assert re.search(r"/static/charts\.js\?v=\w{8}\"></script></head><body>", got.text)
    assert grafana.asked[-1].headers["accept-encoding"] == "identity"  # what is compressed can't be added to
    assert int(got.headers["content-length"]) == len(got.content)
    for name in re.findall(r"/static/[\w.-]+", got.text):
        assert c.get(name).status_code == 200
    framed = c.get("/charts/d-solo/rooms", headers=page | {"Sec-Fetch-Dest": "iframe"})
    assert framed.content == grafana.page


def test_the_header_lists_the_pages_and_the_views(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    grafana.views = [{"uid": "lights", "title": "Lights", "folderTitle": "House"},
                     {"uid": "readings", "title": "Readings", "tags": []},
                     {"uid": "one-chart", "title": "One chart", "tags": ["in-page"]},  # only for frames in Conn's pages
                     {"uid": "a b", "title": "Live", "folderTitle": "House"},
                     {"uid": "power", "title": "Power", "folderTitle": "Energy"}]
    c = ask(cfg, conn)
    got = c.get("/api/pages").json()
    assert [p["title"] for p in got] == ["Work", "Alarms", "Places", "Terminal", "Charts", "Energy", "House"]
    house = [{"title": "Lights", "url": "/charts/d/lights"}, {"title": "Live", "url": "/charts/d/a%20b"}]
    assert got[4:] == [{"title": "Charts", "url": "/charts/d/readings"}, {"title": "Energy", "url": "/charts/d/power"},
                       {"title": "House", "url": "/charts/", "pages": house}]
    asked = len(grafana.asked)
    assert c.get("/api/pages").json() == got and len(grafana.asked) == asked  # not asked again at once
    home = c.get("/charts/?theme=light", headers={"Accept": "text/html"})
    assert (home.status_code, home.headers["location"]) == (307, "/charts/d/readings?theme=light")


def test_the_header_works_with_grafana_stopped_or_without_one(cfg: Config, conn: Conn, ask: Ask, grafana: Grafana) -> None:
    grafana.down = True
    assert ask(cfg, conn).get("/api/pages").json()[-1] == {"title": "Charts", "url": "/charts/"}
    cfg.grafana = None
    assert "Charts" not in [p["title"] for p in TestClient(create_app(cfg, conn)).get("/api/pages").json()]


@pytest.mark.parametrize("page", ["/panels", "/map", "/m/"])
def test_every_page_has_the_header(cfg: Config, conn: Conn, page: str) -> None:
    c = TestClient(create_app(cfg, conn))
    assert "connPages(" in c.get(page).text
    cfg.http.token = "secret"
    assert TestClient(create_app(cfg, conn)).get("/api/pages").status_code == 401


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_reading_in_alarm_has_the_first_chart_to_itself() -> None:
    script = """
      const r = (tag, unit, stands, more) => ({tag, unit, stands, now: 1, watched: [], ...more});
      const rows = [r("suction", "F"), r("flow", "m3"), r("moved", "psi", "moved"), r("hot", "F", "alert"), r("oil", "F"),
                    r("pump", null, null, {states: ["off", "on"]}), r("old", "V", null, {now: null}), r("speed", "rpm")];
      console.log(JSON.stringify(chartsOf(rows).map((c) => c.map((x) => x.tag))));
    """
    own = files("conn").joinpath("static/thing-charts.js").read_text()
    got = subprocess.run(["node", "-e", own + script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(got.stdout) == [["hot"], ["moved"], ["suction", "oil"]]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_chart_in_a_page_has_the_readings_it_was_given_and_their_limits() -> None:
    script = """
      const given = [{tag: "a", label: "discharge", stands: "alert"}, {tag: "b", label: "suction"}], asked = [];
      const rows = ["a", "b"].map((tag) => ({tag, unit: "F", drawn: [["2027-01-01T00:00:00Z", 1, 1, 2, 1]],
                                             limits: [{low: null, high: 275}, {low: null, high: 200, held: "start-up"}]}));
      const answer = {ok: true, status: 200, json: async () => ({tags: rows})}, told = [];
      globalThis.window = {parent: {postMessage: (x, to) => told.push([x.connChart.error, to])}};
      globalThis.location = {origin: "http://conn"};
      globalThis.fetch = async (url) => { asked.push(url.split("?")[0]); return answer; };
      globalThis.define = (names, make) => {
        const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } },
                      FieldType: {}, toDataFrame: (f) => f};
        const {plugin} = make(data, {getTemplateSrv: () => ({replace: () => JSON.stringify(given)})});
        const range = {from: new Date(Date.now() - 36e5), to: new Date()};
        new plugin.c().query({range, targets: [{refId: "A", readings: "$readings"}]}).then((got) => console.log(JSON.stringify(
          [asked, got.data.map((f) => [f.name, (f.fields[1].config.thresholds || {steps: []})
            .steps.slice(1).map((s) => s.value)]), told])));
      };
    """
    plugin = (DEPLOY / "plugins/opsos-conn-datasource/module.js").read_text()
    got = subprocess.run(["node", "-e", script + plugin], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(got.stdout) == [["/api/trends"], [["discharge", [275]], ["suction", []]], [["", "http://conn"]]]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_chart_in_a_page_says_why_it_could_not_be_drawn() -> None:
    """A case had two empty charts with a red mark, and nothing in words (#337)."""
    script = """
      const told = [], range = {from: new Date(Date.now() - 36e5), to: new Date()};
      globalThis.window = {parent: {postMessage: (x) => told.push(x.connChart.error)}};
      globalThis.location = {origin: "http://conn"};
      const answers = [{ok: false, status: 503, json: async () => ({detail: "others are reading the past"})},
                       {ok: true, status: 200,
                        json: async () => ({note: "the historian can't be read", tags: [{tag: "a", drawn: []}]})}];
      globalThis.fetch = async () => answers.shift();
      globalThis.define = async (names, make) => {
        const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } }};
        const conn = new (make(data, {getTemplateSrv: () => ({replace: () => '[{"tag": "a"}]'})}).plugin.c)();
        for (const _ of [1, 2]) await conn.query({range, targets: [{readings: "$readings"}]}).catch(() => 0);
        console.log(JSON.stringify(told));
      };
    """
    plugin = (DEPLOY / "plugins/opsos-conn-datasource/module.js").read_text()
    got = subprocess.run(["node", "-e", script + plugin], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(got.stdout) == ["others are reading the past", "the historian can't be read"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_puts_such_a_chart_away_and_one_line_says_why() -> None:
    script = """
      const frame = (title) => { const f = {title, contentWindow: {}};
                                 f.card = {dataset: {}, hidden: false, querySelector: () => f};
                                 f.closest = () => f.card; return f; };
      const frames = [frame("Water in the gas"), frame("Temp")], line = {hidden: true};
      globalThis.location = {origin: "http://conn"};
      charted.box = {querySelector: () => line, querySelectorAll: (x) => x === "iframe" ? frames
        : frames.map((f) => f.card).filter((c) => x.includes("empty") ? c.dataset.empty : c.dataset.why)};
      const say = (i, error, origin = "http://conn", empty = false) =>
        heardFromChart({origin, source: frames[i].contentWindow, data: {connChart: {error, empty}}});
      const out = [], look = () => out.push([line.hidden, line.textContent, ...frames.map((f) => f.card.hidden)]);
      say(0, "nobody", "http://elsewhere"); look();
      say(0, "sigint answered 502: <html>oops"); look(); say(1, "too busy"); look();
      say(0, ""); say(1, ""); look();
      say(0, "", undefined, true); look(); say(1, "", undefined, true); look();
      console.log(JSON.stringify(out));
    """
    own = files("conn").joinpath("static/thing-charts.js").read_text()
    got = subprocess.run(["node", "-e", own + script], capture_output=True, text=True, check=True, timeout=30)
    why = " can't be drawn just now: sigint answered 502. Trying again each minute."
    assert json.loads(got.stdout) == [[True, None, False, False],
                                      [False, "“Water in the gas”" + why, True, False], [False, "The charts" + why, True, True],
                                      [True, "", False, False], [True, "", True, False],
                                      [False, "There are no readings from this time.", True, True]]  # fmt: skip


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_view_opens_on_a_thing_with_something_to_draw() -> None:
    """Ocant opened on a flow line with no reading in the historian (#317)."""
    script = """
      const has = {flow: [], flat: [1], pump: [1], hot: [1], tank: [1]}, asked = [];
      const reading = (id) =>
        has[id].map((now) => ({tag: id, now, varied: id !== "flat", stands: id === "hot" ? "alert" : null}));
      const answer = (url) => url.startsWith("/api/trends/things")
        ? {things: new URLSearchParams(url.split("?")[1]).getAll("entity").map((id) => ({readings: reading(id)}))}
        : url.startsWith("/api/things") ? Object.keys(has).map((id) => ({id, name: id, namespace: "field"})) : [];
      globalThis.fetch = async (url) => { asked.push(url); return {ok: true, status: 200, json: async () => answer(url)}; };
      globalThis.define = async (names, make) => {
        const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } }};
        const conn = new (make(data, {getTemplateSrv: () => ({replace: (x) => x})}).plugin.c)();
        const names_ = async (o) => (await conn.metricFindQuery("things ", o)).map((t) => t.text);
        const opened = await names_({});
        await conn.metricFindQuery("units field|hot", {});
        const once = asked.filter((x) => x.startsWith("/api/trends/things")).length;
        console.log(JSON.stringify([opened, once, await names_({searchFilter: "f"})]));
      };
    """
    plugin = (DEPLOY / "plugins/opsos-conn-datasource/module.js").read_text()
    got = subprocess.run(["node", "-e", script + plugin], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(got.stdout) == [["hot", "pump", "tank", "flat", "flow"], 1, ["flow", "flat", "pump", "hot", "tank"]]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_sensor_that_stopped_has_its_last_readings_or_a_line_that_says_so() -> None:
    """What was in alarm because nothing came any more had no chart at all (#322)."""
    script = """
      const now = Date.parse("2027-01-01T12:00:00Z"), when = (t) => t.slice(0, 10);
      const r = (tag, at, stands, more) => ({tag, label: tag, unit: tag[0], at, stands, now: 1, varied: true, ...more});
      const rows = [r("flat", "2027-01-01T11:00:00Z", null, {varied: false}), r("moves", "2027-01-01T11:00:00Z"),
                    r("quiet", "2026-12-22T00:00:00Z"), r("stopped", "2026-12-22T00:00:00Z", "alert"),
                    r("gone", "2026-10-01T00:00:00Z", "alert"),
                    r("blank", null, "alert", {now: null, alert: {start: "2026-12-22T05:00:00Z"}})];
      console.log(JSON.stringify([chartsOf(rows, now).map((c) => c.map((x) => x.tag)), silentOf(rows, now).map(silence)]));
    """
    own = files("conn").joinpath("static/thing-charts.js").read_text()
    got = subprocess.run(["node", "-e", own + script], capture_output=True, text=True, check=True, timeout=30)
    charts, lines = json.loads(got.stdout)
    assert charts == [["stopped"], ["moves"], ["flat"]]
    assert lines == ["Gone: last heard 2026-10-01", "Blank: no reading to draw, and in alarm since 2026-12-22"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_unit_with_nothing_in_the_period_has_no_chart() -> None:
    """A thermostat had two empty charts of four (#324)."""
    script = """
      let rows = [{unit: "F", now: 70, at: "2027-01-01T11:00:00Z"}, {unit: "min", now: 15, at: "2026-12-20T00:00:00Z"},
                  {now: null, at: null}];
      globalThis.fetch = async (url) => ({ok: true, status: 200, json: async () => ({things: [{readings: rows}]})});
      globalThis.define = async (names, make) => {
        const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } }};
        const conn = new (make(data, {getTemplateSrv: () => ({replace: (x) => x})}).plugin.c)();
        const units = async (thing, from) =>
          (await conn.metricFindQuery("units " + thing, {range: {from: new Date(from)}})).map((u) => u.text);
        const got = [await units("a|1", "2026-12-31T12:00:00Z"), await units("a|1", "2026-12-10T00:00:00Z")];
        rows = rows.slice(1);
        console.log(JSON.stringify([...got, await units("a|2", "2026-12-31T12:00:00Z")]));
      };
    """
    plugin = (DEPLOY / "plugins/opsos-conn-datasource/module.js").read_text()
    got = subprocess.run(["node", "-e", script + plugin], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(got.stdout) == [["F"], ["F", "min"], ["min", "no unit"]], "all of them, when none has anything"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_closed_case_has_the_charts_of_its_time() -> None:
    """People look back at what happened once it is closed, and there was nothing to see (#355)."""
    script = """
      const now = Date.parse("2027-01-01T12:00:00Z"), iso = (t) => new Date(t).toISOString().slice(0, 16);
      const c = (opened, closed, data) => ({opened, closed, data});
      const spans = [c("2026-12-20T08:00:00Z", "2026-12-20T12:00:00Z", {started: "2026-12-20T07:40:00Z"}),
                     c("2027-01-01T11:50:00Z", "2027-01-01T11:55:00Z"), c("2026-10-01T00:00:00Z", "2026-12-20T00:00:00Z"),
                     c("2026-12-20T08:00:00Z", null)].map((x) => timeOf(x, now)).map((t) => t && [iso(t.from), iso(t.to)]);
      const then = timeOf(c("2026-12-20T08:00:00Z", "2026-12-20T12:00:00Z", {monitor: "limits:wet", reading: {unit: "%"}}), now);
      const r = (role, unit, more) => ({tag: role, role, unit, now: 1, at: "2027-01-01T11:59:00Z", ...more});
      const rows = [r("flow", "m3", {stands: "alert"}), r("wet", "%"), r("level", "%"),
                    r("gone", "F", {at: "2026-11-01T00:00:00Z"})];
      const tags = (t) => chartsThen(rows, t).map((x) => x.map((y) => y.tag));
      console.log(JSON.stringify([spans, tags(then), tags({...then, role: undefined, unit: "m3"})]));
    """
    own = files("conn").joinpath("static/thing-charts.js").read_text()
    got = subprocess.run(["node", "-e", own + script], capture_output=True, text=True, check=True, timeout=30)
    spans, limits, by_unit = json.loads(got.stdout)
    assert spans == [["2026-12-20T06:35", "2026-12-20T13:05"], ["2027-01-01T11:20", "2027-01-01T12:00"],
                     ["2026-11-21T00:00", "2026-12-21T00:00"], None]  # fmt: skip
    assert limits == [["wet"], ["flow"], ["level"]]  # what it was about, and not what is in alarm now
    assert by_unit == [["flow"], ["wet", "level"]]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_time_that_is_over_is_asked_for_as_such() -> None:
    """An hour three weeks ago was asked for as three weeks, and got one point (areed145/sigint#228)."""
    script = """
      const asked = [], day = 864e5;
      globalThis.window = {};
      globalThis.fetch = async (url) => { asked.push(new URL(url, "http://conn").searchParams);
                                          return {ok: true, status: 200, json: async () => ({tags: []})}; };
      globalThis.define = async (names, make) => {
        const data = {DataSourceApi: class {}, DataSourcePlugin: class { constructor(c) { this.c = c; } }};
        const {plugin} = make(data, {getTemplateSrv: () => ({replace: (x) => x})}), at = new plugin.c();
        const ask = (from, to) => at.query({range: {from: new Date(from), to: new Date(to)}, targets: [{tags: ["a"]}]});
        await ask(Date.parse("2026-01-01T00:00:00Z"), Date.parse("2026-01-01T02:00:00Z"));
        await ask(Date.now() - day, Date.now());
        console.log(JSON.stringify(asked.map((p) => [p.get("since"), p.get("until")])));
      };
    """
    plugin = (DEPLOY / "plugins/opsos-conn-datasource/module.js").read_text()
    got = subprocess.run(["node", "-e", script + plugin], capture_output=True, text=True, check=True, timeout=30)
    past, now = json.loads(got.stdout)
    assert past == ["2H", "2026-01-01T02:00:00.000Z"] and now[1] is None and now[0] in ("24H", "25H")
