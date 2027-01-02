"""A still from the nearest camera on a case (areed145/relay#746): which camera, from when, and who may look."""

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
from pydantic import ValidationError

import conn
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
JPEG = {"content-type": "image/jpeg"}
OPENED = "2026-12-20T08:00:00Z"
AT = "/api/case/case_9/cameras"

# The house: a door's reading is part of the door, which is in the hall, on the ground floor. Another house has a drive.
IN = {"state": "door", "door": "hall", "hall": "ground", "ground": "house", "porch": "ground", "attic": "house",
      "cam-hall": "hall", "cam-porch": "porch", "cam-attic": "attic", "cam-drive": "drive", "drive": "farm"}  # fmt: skip


def camera(name: str, **more: Any) -> dict[str, Any]:
    at = f"http://{name.lower()}.cam"
    return {
        "name": name,
        "entity": f"cam-{name.lower()}",
        "namespace": "home",
        "still": f"{at}/now.jpg",
        "token": "secret",
    } | more


class House:
    def __init__(self) -> None:
        self.case = {"id": "case_9", "state": "open", "opened": OPENED, "entities": ["state"]}
        self.sees: dict[str, str] = {}
        self.network: dict[str, Any] = {}  # what Lattice says of that hierarchy
        self.asked: list[httpx.Request] = []
        self.cameras: dict[str, httpx.Response | Exception] = {}

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.asked.append(r)
        path = r.url.path
        if r.url.host.endswith(".cam"):
            got = self.cameras.get(r.url.host + path, httpx.Response(200, content=b"jpg", headers=JPEG))
            if isinstance(got, Exception):
                raise got
            return got
        if path == "/cases/case_9":
            return httpx.Response(200, json=self.case)
        if path == "/api":
            return httpx.Response(200, json={"namespaces": [{"name": "home"}]})
        if path == "/api/ns/home/lookup":
            i = r.url.params["ref"]
            return httpx.Response(200, json={"entities": [i] if i in IN else []})
        if path == "/api/ns/home/hierarchies":
            return httpx.Response(200, json={"hierarchies": [{"name": "location"}, {"name": "network"} | self.network]})
        i = path.split("/")[5] if path.startswith("/api/ns/home/entities/") else ""
        if path.endswith("/path"):
            if r.url.params["hierarchy"] == "network":
                return httpx.Response(200, json={"paths": [[{"id": "internet"}, {"id": "switch"}, {"id": i}]]})
            chain = [i]
            while chain[0] in IN:
                chain.insert(0, IN[chain[0]])
            return httpx.Response(200, json={"paths": [[{"id": x} for x in chain]]})
        if path.endswith("/neighbors"):
            assert r.url.params["direction"] == "out"
            to = self.sees.get(i)
            rows = [{"from_entity": i, "to_entity": to, "type": r.url.params["type"]}] if to else []
            return httpx.Response(200, json={"relations": rows})
        return httpx.Response(200, json={"id": i, "name": i}) if i else httpx.Response(404, json={"detail": "no"})

    def conn(self, *cameras: dict[str, Any], **more: Any) -> TestClient:
        cfg = Config.model_validate({"site": "lake", "cameras": list(cameras), "hierarchies": ["location"],
            "neighbors": {n: {"url": f"http://{n}"} for n in ("lattice", "dispatch")}} | more)  # fmt: skip
        t = httpx.MockTransport(self)
        return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=t)), transport=t))


@pytest.fixture
def house() -> House:
    return House()


def shown(c: TestClient) -> list[str]:
    return [x["name"] for x in c.get(AT).json()["cameras"]]


def test_nothing_is_asked_or_shown_until_a_camera_is_listed(house: House) -> None:
    c = house.conn()
    assert c.get(AT).json()["cameras"] == [] and c.get(AT + "/Hall/now").status_code == 404
    assert house.asked == []


def test_the_one_in_the_same_room_comes_before_one_on_the_floor(house: House) -> None:
    assert shown(house.conn(camera("Porch"), camera("Hall"))) == ["Hall"]
    assert shown(house.conn(camera("Porch"))) == ["Porch"], "both are on the ground floor"


def test_a_whole_house_and_its_network_make_nothing_near(house: House) -> None:
    c = house.conn(camera("Attic"), camera("Drive"), hierarchies=["location"])
    assert shown(c) == []


def test_what_flows_to_the_same_place_is_not_near(house: House) -> None:
    c = house.conn(camera("Attic"), hierarchies=[])
    assert shown(c) == ["Attic"], "on the same switch"
    house.network = {"contains": False}
    assert shown(c) == []


def test_what_lattice_says_a_camera_sees_counts_and_not_where_it_hangs(house: House) -> None:
    house.sees = {"cam-attic": "door", "cam-hall": "drive"}
    assert shown(house.conn(camera("Hall"), camera("Attic"))) == ["Attic"]


def test_two_that_see_the_same_place_both_show_and_one_that_only_hangs_there_does_not(house: House) -> None:
    both = camera("Hall"), camera("Attic")
    house.sees = {"cam-attic": "hall"}
    assert shown(house.conn(*both)) == ["Attic"]
    house.sees["cam-hall"] = "hall"
    assert shown(house.conn(*both)) == ["Hall", "Attic"]


def test_one_that_lattice_does_not_know_hides_no_other(house: House) -> None:
    assert shown(house.conn(camera("Gone"), camera("Hall"))) == ["Hall"]
    assert shown(house.conn(camera("Hall", namespace="field"))) == [], "a camera of another project"


def test_a_picture_from_now_is_passed_on_and_kept_nowhere(house: House) -> None:
    got = house.conn(camera("Hall")).get(AT + "/Hall/now")
    assert (got.content, got.headers["content-type"]) == (b"jpg", "image/jpeg")
    assert got.headers["cache-control"] == "private, no-store"
    asked = house.asked[-1]
    assert str(asked.url) == "http://hall.cam/now.jpg" and asked.headers["authorization"] == "Bearer secret"


def test_one_from_when_the_alarm_went_off_comes_from_the_recorder(house: House) -> None:
    c = house.conn(camera("Hall", then="http://rec.cam/hall/{time}.jpg"))
    got = c.get(AT).json()
    assert got == {"cameras": [{"name": "Hall", "then": True, "live": None}], "at": OPENED, "now": True}
    assert c.get(AT + "/Hall/then").content == b"jpg" and house.asked[-1].url.path == "/hall/1797753600.jpg"
    house.cameras["rec.cam/hall/1797753600.jpg"] = httpx.Response(404)
    gone = c.get(AT + "/Hall/then")
    assert gone.status_code == 404 and gone.json()["detail"] == "Hall has no picture from then"
    assert house.conn(camera("Hall")).get(AT + "/Hall/then").status_code == 404


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        (httpx.ConnectTimeout("no route to hall.cam"), "Hall didn't answer"),
        (httpx.Response(401), "Hall gave no picture: it answered 401"),
        (httpx.Response(302, headers={"location": "http://elsewhere/"}), "Hall gave no picture: it answered 302"),
        (httpx.Response(200, text="<html>", headers={"content-type": "text/html"}), "isn't a picture"),
        (httpx.Response(200, text="<svg>", headers={"content-type": "image/svg+xml"}), "isn't a picture"),
        (httpx.Response(200, content=b"x" * 10_000_001, headers=JPEG), "too big"),
    ],
)
def test_a_camera_that_gives_none_says_so_without_its_address(house: House, answer: Any, says: str) -> None:
    house.cameras["hall.cam/now.jpg"] = answer
    got = house.conn(camera("Hall")).get(AT + "/Hall/now")
    assert got.status_code == 502 and says in got.json()["detail"]
    assert ".cam" not in got.text and "secret" not in got.text


def test_a_case_gives_only_its_own_cameras_and_now_only_while_open(house: House) -> None:
    c = house.conn(camera("Hall"), camera("Attic"))
    assert c.get(AT + "/Attic/now").status_code == 404
    house.case["state"] = "closed"
    assert c.get(AT).json()["now"] is False and c.get(AT + "/Hall/now").status_code == 409
    assert not any(r.url.host.endswith(".cam") for r in house.asked)


def test_a_cameras_own_page_shows_it_only_where_the_config_says_so(house: House) -> None:
    c = house.conn(camera("Hall"), camera("Attic", page=True))
    assert c.get("/api/thing/cam-attic").json()["cameras"] is True
    here = {"cameras": [{"name": "Attic", "then": False, "live": None}], "at": None, "now": True}
    assert c.get("/api/thing/cam-attic/cameras").json() == here
    got = c.get("/api/thing/cam-attic/cameras/Attic/now")
    assert got.content == b"jpg" and got.headers["cache-control"] == "private, no-store"
    house.asked.clear()
    for thing in ("cam-hall", "attic", "hall", "nothing"):
        assert c.get(f"/api/thing/{thing}/cameras").json() == {"cameras": [], "at": None, "now": False}, thing
        for name in ("Hall", "Attic"):
            assert c.get(f"/api/thing/{thing}/cameras/{name}/now").status_code == 404, "listed for cases, and no more"
    assert not any(r.url.host.endswith(".cam") for r in house.asked)
    assert house.conn(camera("Hall")).get("/api/thing/cam-hall").json()["cameras"] is False, "so the page doesn't ask"


def test_where_people_sign_in_somebody_has_to(house: House) -> None:
    sign_in = {"issuer": "https://id", "client_id": "conn", "url": "https://conn"}
    callers = [{"name": "nora", "token": "hers"}, {"name": "mia", "token": "made-up", "exercises": ["harbor"]}]
    c = house.conn(camera("Hall", page=True), sign_in=sign_in, http={"token": "shared", "callers": callers})
    for token, status in (("shared", 403), ("made-up", 403), ("hers", 200)):
        for path in (AT, AT + "/Hall/now", "/api/thing/cam-hall/cameras", "/api/thing/cam-hall/cameras/Hall/now"):
            assert c.get(path, headers={"authorization": f"Bearer {token}"}).status_code == status, (token, path)
    assert c.get(AT).status_code == 401


@pytest.mark.parametrize(
    "wrong",
    [{"still": "file:///etc/passwd"}, {"then": "http://rec/latest.jpg"}, {"live": "javascript:alert(1)"}, {"name": "a/b"}],
)
def test_a_camera_that_is_listed_wrong_stops_conn(wrong: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        Config.model_validate({"cameras": [camera("Hall") | wrong]})


def test_an_address_can_be_in_the_environment_and_without_it_only_that_camera_is_left_out(monkeypatch: Any) -> None:
    both = {"cameras": [camera("Hall", still="${CAMS}:8930/now.jpg", then="${CAMS}/{time}.jpg"), camera("Porch")]}
    assert [x.name for x in Config.model_validate(both).cameras] == ["Porch"]
    monkeypatch.setenv("CAMS", "http://192.0.2.1")
    hall = Config.model_validate(both).cameras[0]
    assert (hall.still, hall.then) == ("http://192.0.2.1:8930/now.jpg", "http://192.0.2.1/{time}.jpg")


def test_two_cameras_have_two_names() -> None:
    with pytest.raises(ValidationError, match="same name"):
        Config.model_validate({"cameras": [camera("Hall"), camera("Hall")]})


def drawn(steps: str, listed: Any) -> list[str]:
    """What is on the page after each of ``steps``, which call ``see()``."""
    assert NODE
    script = f"""
      const esc = x => String(x ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
      const when = t => t, asked = [], seen = [];
      const window = {{addEventListener: (e, f) => window.left = f, open() {{}}}}, location = {{hash: "#/case/c"}};
      let fails = {{}}, n = 0;
      URL.createObjectURL = () => "blob:" + ++n; URL.revokeObjectURL = () => 0;
      let buttons = {{}};
      const at = {{innerHTML: "", querySelectorAll: q => {{
        const k = q.match(/data-(\\w+)/)[1]; return [buttons[k] = {{dataset: {{[k]: "0"}}}}]; }}}};
      const document = {{getElementById: () => at}};
      const api = async (p, o = {{}}) => {{
        asked.push(p); if (fails[p]) throw new Error(fails[p]); return o.picture ? "blob" : {json.dumps(listed)}; }};
      const see = () => seen.push(at.innerHTML), settle = () => new Promise(r => setTimeout(r, 5));
      {(STATIC / "cameras.js").read_text()}
      (async () => {{ {steps} console.log(JSON.stringify([...seen, asked.join(" ")])); }})();"""
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got: list[str] = json.loads(out.stdout)
    return got


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")
ONE = {"cameras": [{"name": "Hall <1>", "then": True, "live": "https://cam.example/hall"}], "at": OPENED, "now": True}


@needs_node
def test_the_page_shows_then_by_itself_and_now_when_asked() -> None:
    steps = "await drawCameras('c'); await settle(); see(); await drawCameras('c'); await buttons.now.onclick(); see();"
    first, second, asked = drawn(steps, ONE)
    assert 'src="blob:1"' in first and f"When the alarm went off, {OPENED}" in first and "Hall &lt;1>" in first
    assert 'href="https://cam.example/hall"' in first and "See it now" in first
    assert 'src="blob:2"' in second and "Now, at" in second
    at = "/api/case/c/cameras"
    assert asked.split() == [at, f"{at}/Hall%20%3C1%3E/then", f"{at}/Hall%20%3C1%3E/now"], "a redraw asks for nothing again"


@needs_node
def test_the_page_says_when_a_camera_does_not_answer_and_draws_nothing_without_one() -> None:
    steps = "fails['/api/case/c/cameras/Hall/now'] = \"Hall didn't answer\"; await drawCameras('c');"
    steps += " await buttons.now.onclick(); see();"
    page, _ = drawn(steps, {"cameras": [{"name": "Hall", "then": False, "live": None}], "at": OPENED, "now": True})
    assert "Hall didn't answer" in page and "<img" not in page and "keeps no picture" in page
    assert drawn("await drawCameras('c'); see();", {"cameras": [], "at": None, "now": False})[0] == ""


@needs_node
def test_a_picture_from_then_that_failed_can_be_asked_for_again() -> None:
    steps = "fails['/api/case/c/cameras/Hall/then'] = 'Hall has no picture from then'; await drawCameras('c'); await settle();"
    steps += " see(); fails = {}; await buttons.then.onclick(); see();"
    failed, again, _ = drawn(steps, {"cameras": [{"name": "Hall", "then": True, "live": None}], "at": OPENED, "now": False})
    assert "has no picture from then" in failed and "Ask again" in failed
    assert 'src="blob:1"' in again and "Ask again" not in again


@needs_node
def test_a_cameras_own_page_gets_its_picture_when_asked_and_forgets_it_after() -> None:
    steps = "location.hash = '#/thing/x'; await drawCameras('x', 'thing'); await settle(); see(); await buttons.now.onclick();"
    steps += " see(); window.left(); see(); location.hash = '#/'; window.left(); await drawCameras('x', 'thing'); see();"
    one = {"cameras": [{"name": "Hall", "then": False, "live": None}], "at": None, "now": True}
    first, second, same, back, asked = drawn(steps, one)
    assert "What it sees" in first and "See it now" in first and "<img" not in first and "alarm" not in first
    assert 'src="blob:1"' in second and second == same and "<img" not in back
    at = "/api/thing/x/cameras"
    assert asked.split() == [at, f"{at}/Hall/now", at]


def test_the_page_asks_for_cameras_only_where_one_is_listed(house: House) -> None:
    at = AT.removesuffix("/cameras")
    assert house.conn().get(at).json()["cameras"] is False and house.conn(camera("Hall")).get(at).json()["cameras"] is True
    assert "if (v.cameras) drawCameras(" in (STATIC / "mobile.html").read_text()
    assert 'if (v.cameras) drawCameras(v.id, "thing")' in (STATIC / "commands.js").read_text()


def test_every_script_of_the_phones_page_is_served(house: House) -> None:
    c = house.conn()
    scripts = re.findall(r'<script src="([^"]+)"', c.get("/m/").text)
    assert any("cameras.js" in x for x in scripts)
    assert {x: c.get(x).status_code for x in scripts} == dict.fromkeys(scripts, 200)
