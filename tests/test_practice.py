"""Practice (areed145/relay#745): a seat at a made-up site, and nothing of it at a real one."""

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

import conn as conn_package
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.practice import Practice
from conn.settings import Config

from .conftest import Fake

UNTIL = "2026-12-20T18:00:00+00:00"
PROJECTS = [
    {"name": "home", "sites": ["home", "lake"], "own": True},
    {"name": "field", "sites": ["north"], "exercise": True},
]
ROLES = {"home": ["on-call", "both"], "field": ["operator", "both"]}


class World(Fake):
    """Dispatch with a real project and an exercise, and the simulators of two sites, in the order they are asked."""

    def __init__(self) -> None:
        super().__init__()
        self.now: dict[str, Any] | None = None
        self.held: dict[str, str] = {}
        self.order: list[str] = []
        self.refuses: dict[str, httpx.Response] = {}
        self.silent, self.made = False, []  # Dispatch makes the override, and its answer is lost
        self.gives: str | None = None  # another seat than the one that was asked for

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path, out = req.url.host, req.url.path, super().__call__(req)
        what = f"{host} {req.method} {path}"
        body = json.loads(req.content) if req.content else {}
        if req.method != "GET" or host == "sims":
            self.order.append(what)
        if what in self.refuses:
            return self.refuses[what]
        if what == "dispatch GET /api/projects":
            return httpx.Response(200, json=PROJECTS)
        if what == "dispatch GET /api/on-call":
            return httpx.Response(200, json=[{"role": r, "people": ["ana"]} for r in ROLES[req.url.params["project"]]])
        if what == "dispatch POST /api/on-call/overrides":
            self.held["ovr_1"] = body["person"]
            self.made = [body | {"id": "ovr_1"}]
            if self.silent:
                raise httpx.ReadTimeout("no answer", request=req)
            return httpx.Response(201, json=body | {"id": "ovr_1"})
        if what == "dispatch GET /api/on-call/overrides":
            others = [{"id": "ovr_0", "role": "on-call", "person": "adam", "by": "adam", "ends": UNTIL}]
            return httpx.Response(200, json=others + self.made)
        if what.startswith("dispatch DELETE /api/on-call/overrides/"):
            person = self.held.pop(path.rpartition("/")[2], None)
            return httpx.Response(200, json={"person": person}) if person else httpx.Response(404, json={"detail": "no override"})
        if host != "sims":
            return out
        if req.headers.get("authorization") != "Bearer s3cret":
            return httpx.Response(401, json={"detail": "practice needs the token that Conn has for it"})
        if what == "sims POST /practice":
            self.now = {"role": self.gives or body["role"], "until": UNTIL, "override": None, "person": body["person"]}
        elif path == "/practice/begin" and self.now:
            self.now["override"] = body["override"]
        elif path == "/practice/leave":
            self.now = None
        return httpx.Response(200, json={"site": "x", "now": self.now, "seats": [], "done": [], "busy": None})


def config(**more: Any) -> dict[str, Any]:
    sims = {"url": "http://sims", "token": "s3cret"}
    neighbors = {n: {"url": f"http://{n}", "sign_in": n == "dispatch"} for n in ("relay", "dispatch")}
    callers = [{"name": "adam", "token": "adams"}, {"name": "nia", "token": "nias", "exercises": ["north"]}]
    http = {"token": "shared", "callers": callers}
    return {"site": "home", "neighbors": neighbors, "http": http, "practice": {"north": sims, "lake": sims}} | more


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def web(world: World) -> TestClient:
    cfg, wire = Config.model_validate(config()), httpx.MockTransport(world)
    app = create_app(cfg, Conn(cfg, Neighbors(cfg, transport=wire), Practice(cfg, wire)))
    return TestClient(app, headers={"Authorization": "Bearer adams"})


def test_a_person_goes_on_call_as_themselves_before_anything_goes_wrong(web: TestClient, world: World) -> None:
    got = web.post("/api/practice", json={"site": "north", "role": "operator", "upset": "overload"})
    assert got.status_code == 201 and got.json()["now"]["override"] == "ovr_1"
    asked = "sims GET /practice"  # whether they have a seat already
    assert world.order == [asked, "sims POST /practice", "dispatch POST /api/on-call/overrides", "sims POST /practice/begin"]
    sent = {(h, p): b for h, m, p, b in world.calls if m == "POST"}
    assert sent["dispatch", "/api/on-call/overrides"] == {"role": "operator", "person": "adam", "by": "adam", "ends": UNTIL}
    assert sent["sims", "/practice"] == {"person": "adam", "role": "operator", "upset": "overload"}
    assert "Bearer adams" in [a for (h, m, p, _), a in zip(world.calls, world.auth, strict=True) if p == "/api/on-call/overrides"]


@pytest.mark.parametrize(("site", "role", "status"), [
    ("lake", "on-call", 403),  # a real site, whatever the config says
    ("home", "on-call", 403),  # the node's own
    ("nowhere", "operator", 403),
    ("north", "both", 403),  # a role that the homes have too: taking it would ring for them
    ("north", "on-call", 403),
])  # fmt: skip
def test_nothing_can_be_started_at_a_real_site_nor_a_seat_taken_there(
    web: TestClient, world: World, site: str, role: str, status: int
) -> None:
    assert web.post("/api/practice", json={"site": site, "role": role}).status_code == status
    assert world.order == [] and not world.held


def test_only_exercises_are_listed(web: TestClient, world: World) -> None:
    got = web.get("/api/practice").json()
    assert [s["site"] for s in got["sites"]] == ["north"] and got["viewer"] == "adam"
    world.refuses["sims GET /practice"] = httpx.Response(404, json={"detail": "Not Found"})
    assert "too old" in web.get("/api/practice").json()["sites"][0]["error"]


@pytest.mark.parametrize("fails", ["dispatch POST /api/on-call/overrides", "sims POST /practice/begin"])
def test_a_start_that_fails_halfway_leaves_nobody_on_call(web: TestClient, world: World, fails: str) -> None:
    world.refuses[fails] = httpx.Response(409, json={"detail": "not now"})
    r = web.post("/api/practice", json={"site": "north", "role": "operator"})
    assert r.status_code == 409 and r.json()["detail"] == "not now"
    assert not world.held and world.now is None


def test_an_answer_of_dispatchs_that_is_lost_leaves_nobody_on_call(web: TestClient, world: World) -> None:
    world.silent = True
    assert web.post("/api/practice", json={"site": "north", "role": "operator"}).status_code == 502
    assert not world.held and world.now is None
    assert [o for o in world.order if "DELETE" in o] == ["dispatch DELETE /api/on-call/overrides/ovr_1"]  # and no other of theirs


def test_nobody_has_two_seats(web: TestClient, world: World) -> None:
    web.post("/api/practice", json={"site": "north", "role": "operator"})
    world.order.clear()
    r = web.post("/api/practice", json={"site": "north", "role": "operator"})
    assert r.status_code == 409 and "already" in r.json()["detail"] and world.order == ["sims GET /practice"]


def test_a_simulator_that_gives_another_seat_is_not_believed(web: TestClient, world: World) -> None:
    world.gives = "on-call"
    assert web.post("/api/practice", json={"site": "north", "role": "operator"}).status_code == 502
    assert not world.held and "dispatch POST /api/on-call/overrides" not in world.order and world.now is None


def test_leaving_takes_them_off_call_first_also_when_the_simulator_is_slow_to_say_so(web: TestClient, world: World) -> None:
    web.post("/api/practice", json={"site": "north", "role": "operator"})
    world.refuses["sims POST /practice/leave"] = httpx.Response(500)
    assert web.post("/api/practice/north/leave").status_code == 502 and not world.held
    del world.refuses["sims POST /practice/leave"]
    assert web.post("/api/practice/north/leave").status_code == 200 and world.now is None


def test_practice_is_for_people_who_say_who_they_are(web: TestClient, world: World) -> None:
    ask = {"site": "north", "role": "operator"}
    assert web.post("/api/practice", json=ask, headers={"Authorization": "Bearer nias"}).status_code == 403
    assert web.post("/api/practice?viewer=kate", json=ask).status_code == 403
    assert web.get("/api/practice?viewer=kate").status_code == 403
    assert web.get("/api/practice", headers={"Authorization": "Bearer x"}).status_code == 401
    shared = {"Authorization": "Bearer shared"}  # whoever has it could ring anybody
    assert web.post("/api/practice?viewer=kate", json=ask, headers=shared).status_code == 403
    assert world.order == []


def test_what_is_done_by_hand_goes_to_the_site(web: TestClient, world: World) -> None:
    assert web.post("/api/practice/north/hand", json={"what": "reset", "thing": "W-1"}).status_code == 200
    assert world.calls[-1] == ("sims", "POST", "/practice/hand", {"person": "adam", "what": "reset", "thing": "W-1"})
    world.refuses["sims POST /practice/hand"] = httpx.Response(409, json={"detail": "W-9 has no overload to reset"})
    r = web.post("/api/practice/north/hand", json={"what": "reset", "thing": "W-9"})
    assert (r.status_code, r.json()["detail"]) == (409, "W-9 has no overload to reset")


def test_the_crew_takes_a_seat_back_by_ending_the_override(web: TestClient, world: World) -> None:
    world.held["ovr_1"] = "adam"
    act = {"action": "end_on_call", "target": "ovr_1"}
    assert web.post("/api/act", json=act, headers={"Authorization": "Bearer nias"}).json() == {"person": "adam"}
    assert web.post("/api/act", json=act).status_code == 404  # over already


def test_a_site_whose_variable_is_not_set_is_off_and_conn_runs(monkeypatch: pytest.MonkeyPatch, caplog: Any) -> None:
    sims = {"north": {"url": "${SIMS_URL}:8830", "token": "${SIMS_PRACTICE_TOKEN}"}}
    for name in ("SIMS_URL", "SIMS_PRACTICE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    cfg = Config.model_validate(config(practice=sims))
    assert Practice(cfg).sites == {} and "SIMS_URL and SIMS_PRACTICE_TOKEN isn't set" in caplog.text
    monkeypatch.setenv("SIMS_URL", "http://10.0.0.4")
    monkeypatch.setenv("SIMS_PRACTICE_TOKEN", "s3cret")
    (site,) = Practice(Config.model_validate(config(practice=sims))).sites.values()
    assert (site.url, site.token) == ("http://10.0.0.4:8830", "s3cret")
    with pytest.raises(ValueError, match="needs a token"):
        Config.model_validate(config(practice={"north": {"url": "http://sims", "token": ""}}))


def test_the_page_is_offered_only_where_somebody_can_practice(web: TestClient, cfg: Config, conn: Conn) -> None:
    assert web.get("/api/info").json()["practice"] is True
    assert TestClient(create_app(cfg, conn)).get("/api/info").json()["practice"] is False


NODE, STATIC = shutil.which("node"), Path(conn_package.__file__).parent / "static"
DONE = {
    "id": "practice_1", "title": "Unit trips", "says": "<b>A</b> trips", "seat": "Operator", "at": UNTIL, "left": None,
    "passed": False,
    "checks": [{"name": "The first step", "ok": False, "said": "Something else", "key": "A unit's shutdown"}],
    "steps": [{"what": "By hand: reset, A", "done": False}, {"what": "Say that you heard", "done": None, "by": "Tow crew"},
              {"what": "Ask for it", "done": True, "crew": True}],
    "yours": [], "cases": [{"id": "case_1", "title": "<i>A</i> tripped"}],
}  # fmt: skip
NOW = {"role": "operator", "seat": "Operator", "title": None, "surprise": True, "asked": UNTIL, "left": None}
NOW |= {"did": [], "cases": []}


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_page_says_what_was_missed_and_never_which_one_a_surprise_is() -> None:
    assert NODE
    site = {"site": "north", "label": "North <field>", "now": NOW, "by_hand": [{"name": "reset", "title": "Reset"}], "things": []}
    script = f"""const esc = x => String(x ?? "").replace(/</g, "&lt;"), when = x => "@" + x;
      {(STATIC / "practice.js").read_text()}
      console.log(JSON.stringify([seatCard({json.dumps(site)}), resultCard({json.dumps(site)}, {json.dumps(DONE)})]))"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    seat, result = json.loads(out.stdout)
    assert "A surprise" in seat and "within 20 minutes" in seat and "North &lt;field>" in seat and "undefined" not in seat
    assert "1 step was missed. The crew did 1 of them, not you." in result and "the crew did it" in result
    assert "nobody can tell" in result and "1 of 1 not as it should be" in result
    assert "A unit's shutdown" in result and "<b>A</b>" not in result and "<i>" not in result


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_while_nobody_was_paged_the_page_says_until_when_that_is_normal() -> None:
    assert NODE
    times = {"starts_by": "2026-12-20T18:17:00+00:00", "page_by": "2026-12-20T19:02:00+00:00"}
    seat = {"role": "operator", "page_within": 3720, "upsets": [{"name": "wears", "title": "Wears", "page_within": 18000}]}
    form = {"site": "north", "seats": [seat | {"name": "Operator"}]}
    old = {"site": "south", "seats": [{"role": "r", "name": "R", "upsets": [{"name": "x", "title": "Trips"}]}]}
    script = f"""const esc = x => String(x ?? ""), when = x => "@" + x, n = {json.dumps(NOW | times)};
      const at = t => quietCard(n, Date.parse(t));
      {(STATIC / "practice.js").read_text()}
      console.log(JSON.stringify([at("2026-12-20T18:05:00Z"), at("2026-12-20T18:30:00Z"), at("2026-12-20T19:10:00Z"),
        quietCard({json.dumps(NOW)}), seatForm({json.dumps(form)}), seatForm({json.dumps(old)})]))"""
    env = {"TZ": "UTC", "LC_ALL": "en_US.UTF-8", "PATH": "/usr/bin:/bin"}
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, env=env)
    assert out.returncode == 0, out.stderr
    before, started, late, older, new, plain = (x.replace("\u202f", " ") for x in json.loads(out.stdout))
    assert "It starts by 6:17 PM" in before and "rings by 7:02 PM at the latest" in before and "quiet phone is normal" in before
    assert "It has started" in started and "7:02 PM" in started and "normal" in started
    assert "should have come by 7:02 PM" in late and "normal" not in late
    assert "within 20 minutes" in older and "Invalid" not in older
    assert "Surprise me (first page within 65 min)" in new and "Wears (first page within 5 h)" in new
    assert ">Trips<" in plain and ">Surprise me<" in plain


def test_every_script_of_the_phones_page_is_served(web: TestClient) -> None:
    page = web.get("/m/").text
    scripts = re.findall(r'<script src="([^"]+)"', page)
    assert any("practice.js" in s for s in scripts) and all(web.get(s).status_code == 200 for s in scripts)
