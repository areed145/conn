"""What is coming in the next hours (areed145/relay#581): what Conn gathers, in which order, and what it says it couldn't read."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

import conn
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

from .conftest import Fake

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"


def to_come(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


def period(what: str, begins: float, ends: float, severity: str = "severe") -> dict[str, Any]:
    return {"id": what, "what": what, "from": to_come(begins), "until": to_come(ends), "says": "Cover <it>", "severity": severity}


class Coming(Fake):
    """A weather office at one made-up site, and a Dispatch with something of everything."""

    def __init__(self) -> None:
        super().__init__()
        self.periods = [period("Hard Freeze Warning", 6, 20), period("Next week", 40, 50), period("Over", -9, -1),
                        period("Wind Advisory", -1, 2, "moderate")]  # fmt: skip
        self.quality: dict[str, Any] = {"quality": "good", "why": None}
        self.expired, self.weather = False, True
        self.sites = [{"site": "northfield", "status": "online", "exercise": True}]
        self.notes = [{"id": "note_1", "text": "Order a filter", "remind": to_come(3), "reminded": None, "case_id": None},
                      {"id": "note_2", "text": "Said already", "remind": to_come(4), "reminded": to_come(-1), "case_id": None},
                      {"id": "note_3", "text": "No time", "remind": None, "reminded": None, "case_id": None}]  # fmt: skip
        shelved = {"title": "Low flow", "case_id": "case_1", "reason": "A test", "by": "kate", "on": True, "site": "northfield"}
        put_off = {"id": "def_1", "case_id": "case_2", "title": "Pump", "reason": "A part", "by": "kate", "site": "northfield"}
        out = {"id": "visit_1", "person": "sol", "site": "northfield", "place_name": "Station", "missed": None, "late": False,
               "until": to_come(8), "due": to_come(1), "exercise": True, "case_id": None}  # fmt: skip
        self.lists: dict[str, Any] = {
            "/api/on-call": [{"role": "operator", "people": ["nia"], "until": to_come(5), "next": ["sol"]},
                             {"role": "lead", "people": ["kate"], "until": to_come(30), "next": []},
                             {"role": "always", "people": ["kate"], "until": None, "next": []}],
            "/shelved": [shelved | {"id": "s1", "until": to_come(2), "deferral_id": None},
                         shelved | {"id": "s2", "until": to_come(7), "deferral_id": "def_1"}],
            "/deferrals": [put_off | {"due": to_come(7)}],
            "/visits": [out, out | {"id": "visit_2", "person": "nia", "late": True, "missed": to_come(-2)}],
            "/visits/sites": [{"site": "northfield", "every": "1h", "grace": "10m"}],
        }  # fmt: skip

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        got = super().__call__(req)
        if (host, path) == ("relay", "/api/state") and self.weather:
            said = {"value": len(self.periods), "time": to_come(-0.1), "attributes": {"periods": self.periods}} | self.quality
            one = {"site": "northfield", "entity": "weather.outlook", "refs": ["northfield-weather"]}
            here, gone = ({}, {"outlook": said}) if self.expired else ({"outlook": said}, {})
            return httpx.Response(200, json=[one | {"components": here, "stale": gone}])
        if host == "dispatch" and path in self.lists:
            return httpx.Response(200, json=self.lists[path])
        return got


@pytest.fixture
def coming() -> Coming:
    return Coming()


@pytest.fixture
def web(cfg: Config, coming: Coming) -> TestClient:
    cfg.panels = ["ahead"]
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(coming)))))


def test_what_every_piece_says_is_in_one_order(web: TestClient) -> None:
    got = web.get("/api/ahead").json()
    assert got["errors"] == {} and got["hours"] == 12
    assert [(r["kind"], r["what"]) for r in got["rows"]] == [
        ("outlook", "Wind Advisory"), ("visit", "nia was to check in"),  # on already
        ("visit", "sol checks in"), ("shelved", "Alarm comes back: Low flow"), ("note", "Order a filter"),
        ("shift", "Change of shift"), ("outlook", "Hard Freeze Warning"), ("repair", "Repair due: Pump"),
        ("visit", "sol means to be out of there"), ("visit", "nia means to be out of there"),
    ]  # fmt: skip
    by = {r["what"]: r for r in got["rows"]}
    assert by["Change of shift"]["about"] == "operator: sol"
    assert "rings then" in by["Alarm comes back: Low flow"]["about"]
    assert by["Hard Freeze Warning"]["exercise"] and by["Hard Freeze Warning"]["severity"] == "severe"
    assert by["nia was to check in"]["late"] and not by["sol checks in"]["late"]


def test_how_far_ahead_is_asked(web: TestClient) -> None:
    assert [r["what"] for r in web.get("/api/ahead?hours=2").json()["rows"]][-1] in (
        "sol checks in",
        "Alarm comes back: Low flow",
    )
    far = [r["about"] for r in web.get("/api/ahead?hours=48").json()["rows"]]
    assert "lead: nobody" in far
    assert web.get("/api/ahead?hours=0").status_code == web.get("/api/ahead?hours=73").status_code == 422


@pytest.mark.parametrize("down", ["relay", "dispatch"])
def test_what_cannot_be_read_is_said_and_empties_nothing_else(web: TestClient, coming: Coming, down: str) -> None:
    coming.down = {down}
    got = web.get("/api/ahead").json()
    kinds = {r["kind"] for r in got["rows"]}
    assert kinds == ({"outlook"} if down == "dispatch" else {"shift", "shelved", "repair", "visit", "note"})
    parts = {"who is on call next", "what is shelved or put off", "who is out", "your reminders"}
    assert set(got["errors"]) == ({"what is expected"} if down == "relay" else parts)
    panel = web.get("/api/panels/ahead").json()
    assert panel["rows"] and "can't be read" in panel["error"]


def test_a_forecast_that_stopped_is_never_a_quiet_night(web: TestClient, coming: Coming) -> None:
    coming.quality = {"quality": "uncertain", "why": "nothing newer in 2h"}
    assert [s["quality"] for s in web.get("/api/ahead").json()["outlooks"]] == ["uncertain"]
    assert "northfield-weather at northfield may be out of date" in web.get("/api/panels/ahead").json()["error"]
    coming.expired = True
    got = web.get("/api/ahead").json()
    assert "outlook" not in {r["kind"] for r in got["rows"]} and got["outlooks"][0]["quality"] == "bad"
    coming.weather = False
    assert web.get("/api/ahead").json()["outlooks"] == []


def test_the_panel_marks_an_exercise(web: TestClient) -> None:
    panel = web.get("/api/panels/ahead").json()
    assert not panel.get("error") and "Exercise: Hard Freeze Warning" in [r["what"] for r in panel["rows"]]


def js(expr: str) -> Any:
    assert NODE
    script = f"""const esc = x => String(x ?? "").replace(/</g, "&lt;"), when = x => "@" + x;
      {(STATIC / "ahead.js").read_text()}
      console.log(JSON.stringify({expr}))"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, env={"TZ": "America/Chicago"})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")


@needs_node
def test_the_phone_draws_it(web: TestClient) -> None:
    got = web.get("/api/ahead").json()
    strip, rows = js(
        f"[strip({json.dumps(got)}), {json.dumps(got['rows'])}.map(r => comingRow(r, Date.parse({json.dumps(got['now'])})))]"
    )
    assert strip.count("<rect") == 2 and strip.count("<circle") == 8 and "NaN" not in strip
    text = "".join(rows)
    assert "Exercise: Hard Freeze Warning" in text and "Cover &lt;it>" in text and "in 6 h" in text and ">Now<" in text
    assert 'href="#/handover"' in text and 'href="#/case/case_2"' in text and 'class="overdue"' in text


@needs_node
def test_the_phone_says_what_an_empty_list_leaves_out() -> None:
    old = {"name": "wx", "site": "north", "quality": "bad", "time": "T", "why": "<silent>"}
    drawn = js(f"[{{errors: {{}}, outlooks: []}}, {{errors: {{'what is expected': 'down'}}, outlooks: []}}, "
               f"{{errors: {{}}, outlooks: [{json.dumps(old)}]}}].map(aheadDoubts)")  # fmt: skip
    assert "No weather forecast comes in here" in drawn[0]
    assert "Can't read what is expected: down" in drawn[1] and "No weather" not in drawn[1]
    assert "wx at north may be out of date" in drawn[2] and "&lt;silent>" in drawn[2]


@needs_node
def test_the_most_pressing_comes_before_a_shift() -> None:
    shift, wind, freeze = {"kind": "shift"}, {"kind": "outlook"}, {"kind": "outlook", "severity": "severe"}
    late = {"kind": "visit", "late": True}
    lists = [[shift, wind, freeze, late], [shift, wind, freeze], [shift, wind], [shift]]
    assert js(f"{json.dumps(lists)}.map(pressing)") == [late, freeze, wind, shift]


def test_its_names_are_its_own() -> None:
    page = (STATIC / "mobile.html").read_text()
    names = r"^(?:async )?(?:const|let|function) (\w+)"
    ours = set(re.findall(names, (STATIC / "ahead.js").read_text(), re.M))
    others = [page, *((STATIC / f).read_text() for f in re.findall(r'src="/static/(\w+\.js)"', page) if f != "ahead.js")]
    assert not ours & {x for text in others for x in re.findall(names, text, re.M)}
