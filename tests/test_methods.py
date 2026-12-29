"""Running one of Seer's methods from the phone (areed145/seer#78)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

STATIC = Path(__file__).parents[1] / "src/conn/static"
NODE = shutil.which("node")

WHEN = {"type": "string", "format": "date-time"}
SERIES = {"type": "object", "properties": {"readings": {}, "tag": {}, "since": {}}}
SCHEMA = {
    "$defs": {"Series": SERIES, "Known": {"type": "object", "properties": {"slope": {"type": "number"}}}},
    "properties": {
        "behind": {"type": "object", "additionalProperties": {"$ref": "#/$defs/Series"}, "description": "By gate <late>"},
        "level": {"$ref": "#/$defs/Series"},
        "timetable": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
        "failures": {"type": "object", "additionalProperties": {"type": "array", "items": WHEN}},
        "curve": {"type": "array", "items": {"type": "array", "prefixItems": [{"type": "number"}, {"type": "number"}]}},
        "stopped": {"type": "boolean"},
        "opens": {"anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}], "default": None},
        "keep": {"type": "number", "default": 5, "minimum": 0},
        "side": {"enum": ["high", "low"], "type": "string"},
        "less": {"anyOf": [{"$ref": "#/$defs/Series"}, {"type": "null"}], "default": None},
        "earlier": {"anyOf": [{"$ref": "#/$defs/Known"}, {"type": "null"}], "default": None},
    },
    "required": ["behind", "level", "stopped"],
}  # fmt: skip
METHOD = {"name": "lasts", "title": "How long it lasts", "package": "a-pack", "needs": "The level", "holds": "A steady use",
          "standard": "A book", "inputs": SCHEMA, "examples": []}  # fmt: skip
RESULT = {"method": "lasts", "refused": None, "says": "It lasts 3 hours", "value": 3.0, "unit": "h", "low": 2.0, "high": 4.0,
          "level": 0.9, "flag": "order_now", "basis": "Takes the use to stay as it is", "expected": None,
          "used": {"level": {"from": "given", "readings": 2, "first": "2026-12-20T08:00:00Z", "last": "2026-12-20T09:00:00Z"}},
          "detail": {"gone_at": "2026-12-20T12:00:00Z", "left": [1, 2]}}  # fmt: skip


class Pieces:
    """Seer with one method, and a Sigint with one reading that moves and one that said nothing for a month."""

    def __init__(self, **says: Any) -> None:
        self.calls: list[httpx.Request] = []
        self.says = says

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        path = req.url.path
        if path in self.says:
            status, body = self.says[path]
            return httpx.Response(status, json=body)
        if path == "/ops/history":
            at = {"p/level": {"drawn": [["2026-12-20T08:00:00Z", 8, 9, 9], ["2026-12-20T09:00:00Z", 7, 9, 7]], "before": None},
                  "p/quiet": {"drawn": [], "before": {"value": 0.0, "at": "2026-10-01T00:00:00Z"}}}  # fmt: skip
            none: dict[str, Any] = {"drawn": [], "before": None}
            return httpx.Response(
                200, json={"note": None, "tags": [{"tag": t} | at.get(t, none) for t in req.url.params.get_list("tag")]}
            )
        if path == "/api/projects" or path == "/ops/projects":
            return httpx.Response(200, json=[{"name": "home", "sites": ["home"]}, {"name": "airfield", "sites": ["harbor"]}])
        answers = {"/methods": [METHOD], "/methods/lasts": METHOD if req.method == "GET" else RESULT}
        return httpx.Response(200, json=answers[path]) if path in answers else httpx.Response(404, json={"detail": "not found"})

    def to(self, path: str) -> list[httpx.Request]:
        return [r for r in self.calls if r.url.path == path]


def phone(pieces: Pieces) -> TestClient:
    near = {n: {"url": f"http://{n}", "token": f"conn-at-{n}"} for n in ("seer", "sigint")}
    cfg = Config.model_validate({"site": "home", "neighbors": near, "panels": []})
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(pieces)))))


def test_the_readings_go_to_seer_and_no_tag_does() -> None:
    pieces = Pieces()
    inputs = {"behind": {"A1": {"tag": "p/quiet", "since": "3D"}}, "level": {"tag": "p/level", "since": "3D"}, "stopped": True}
    r = phone(pieces).post("/api/methods/lasts?project=airfield", json={"inputs": inputs})
    assert r.status_code == 200 and r.json() == RESULT
    (read,) = pieces.to("/ops/history")  # those over the same time at once, so that they line up
    assert sorted(read.url.params.get_list("tag")) == ["p/level", "p/quiet"] and read.url.params["since"] == "3D"
    assert read.headers["authorization"] == "Bearer conn-at-sigint"
    (ran,) = pieces.to("/methods/lasts")
    assert ran.url.params["project"] == "airfield"
    assert json.loads(ran.content)["inputs"] == {
        "behind": {"A1": {"readings": [{"at": "2026-10-01T00:00:00Z", "value": 0.0}]}},  # what it last said still holds
        "level": {"readings": [{"at": "2026-12-20T08:00:00Z", "value": 9}, {"at": "2026-12-20T09:00:00Z", "value": 7}]},
        "stopped": True,
    }


def test_many_readings_are_asked_for_in_parts() -> None:
    pieces = Pieces()
    behind = {str(i): {"tag": "p/level", "since": f"{i}D"} for i in (1, 3)} | {f"q{i}": {"tag": f"x{i}"} for i in range(30)}
    r = phone(pieces).post("/api/methods/lasts", json={"inputs": {"behind": behind}})
    assert sorted(len(x.url.params.get_list("tag")) for x in pieces.to("/ops/history")) == [1, 1, 6, 24]
    assert r.status_code == 422 and "Sigint has no readings of x0, x1" in r.json()["detail"] and not pieces.to("/methods/lasts")


@pytest.mark.parametrize(
    ("path", "said", "status", "why"),
    [
        ("/methods/lasts", (404, {"detail": "airfield isn't offered it"}), 404, "airfield isn't offered it"),
        ("/methods/lasts", (422, {"detail": "level is missing"}), 422, "level is missing"),
        ("/ops/history", (200, {"note": "the historian is away", "tags": []}), 502, "the historian is away"),
        ("/ops/history", (403, {"detail": "not yours to read"}), 403, "not yours to read"),
    ],
)
def test_what_an_owner_refuses_comes_through(path: str, said: tuple[int, Any], status: int, why: str) -> None:
    http = phone(Pieces(**{path: said}))
    r = http.post("/api/methods/lasts", json={"inputs": {"level": {"tag": "p/level"}}})
    assert r.status_code == status and why in r.json()["detail"]


def test_the_list_is_of_the_project() -> None:
    pieces = Pieces()
    http = phone(pieces)
    assert http.get("/api/methods?project=airfield").json() == [METHOD]
    assert pieces.to("/methods")[-1].url.params["project"] == "airfield"
    assert http.get("/api/methods/lasts").json() == METHOD and http.get("/static/methods.js").status_code == 200
    old = phone(Pieces(**{"/methods": (404, {"detail": "Not Found"})})).get("/api/methods")
    assert old.status_code == 502 and "too old" in old.json()["detail"]


def js(code: str) -> Any:
    """What the page's own functions give for this, as JSON."""
    assert NODE
    page = (STATIC / "mobile.html").read_text().splitlines()
    helpers = "\n".join(next(x for x in page if x.startswith(f"function {f}(")) for f in ("esc", "when"))
    helpers += "\n" + next(x for x in (STATIC / "processes.js").read_text().splitlines() if x.startswith("const spoken"))
    script = (
        f"{helpers}\n{(STATIC / 'methods.js').read_text()}\nconst m = {json.dumps(METHOD)};\nconsole.log(JSON.stringify({code}))"
    )
    got = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, env={"TZ": "UTC"})
    assert not got.returncode, got.stderr
    return json.loads(got.stdout)


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_form_comes_from_the_methods_own_inputs() -> None:
    assert js("Object.fromEntries(inputsOf(m).map(f => [f.name, f.kind]))") == {
        "behind": "many series", "level": "series", "timetable": "lists", "failures": "lists", "curve": "pairs",
        "stopped": "yes or no", "opens": "time", "keep": "number", "side": "one of", "less": "series", "earlier": "other",
    }  # fmt: skip
    page = js("methodPage(m, inputsOf(m), {keep: '7'})")
    assert "By gate &lt;late&gt;" in page and 'value="7"' in page and "5, unless you say otherwise" in page
    assert "Earlier" not in page and "A steady use" in page and "Follows: A book" in page


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_what_was_filled_in_is_what_seer_takes() -> None:
    row = {"tag": "p/a", "since": "3D", "called": " A1 ", "name": "A1, behind"}
    said = {"behind": [row], "level": [row], "stopped": "no", "timetable": "A1: 06:40, 08:10\n", "curve": "0, 120\n50 110",
            "failures": "P-1: 2026-03-04 06:30", "opens": "2026-12-20T08:00", "side": "low"}  # fmt: skip
    assert js(f"asInputs(inputsOf(m), {json.dumps(said)})") == {
        "behind": {"A1": {"tag": "p/a", "since": "3D"}}, "level": {"tag": "p/a", "since": "3D"}, "stopped": False,
        "timetable": {"A1": ["06:40", "08:10"]}, "curve": [[0, 120], [50, 110]], "side": "low",
        "failures": {"P-1": ["2026-03-04T06:30:00.000Z"]}, "opens": "2026-12-20T08:00:00.000Z",
    }  # fmt: skip
    why = "(s => { try { return asInputs(inputsOf(m), s); } catch (e) { return e.message; } })"
    assert js(f"{why}({json.dumps(said | {'stopped': ''})})") == "Stopped is missing"
    assert js(f"{why}({json.dumps(said | {'behind': [row, row]})})") == "Behind: give each its own name"
    assert "isn't two numbers" in js(f"{why}({json.dumps(said | {'curve': '1'})})")
    assert "isn't a number" in js(f"{why}({json.dumps(said | {'keep': 'x'})})")


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_what_it_found_has_its_limits() -> None:
    page = js(f"foundPage({json.dumps(RESULT)}, {{level: 'Tank, level: p/level'}})")
    for x in (
        "It lasts 3 hours",
        "2 to 4 h",
        "right about 90 times in 100",
        "Takes the use to stay",
        "Tank, level: p/level",
        "2 readings",
    ):
        assert x in page
    refused = RESULT | {"refused": "too_little_data", "says": "Needs <10> readings", "value": None}
    page = js(f"foundPage({json.dumps(refused)}, {{}})")
    assert "It can't say" in page and "Needs &lt;10&gt; readings" in page and "<b>3 h</b>" not in page
