"""The limits that documents give, beside Sigint's own (#272): what Conn reads, forwards and draws."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

import conn

from .test_alarms import Owners, c, owners  # noqa: F401  (fixtures)

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
OWN = {"alarm": "swd:limits:level", "site_alarm": True, "stage": "on", "unit": "%", "value": 75}
TRIP = {"id": "lim_1", "namespace": "home", "entity": "lt-swd", "entity_name": "lake/SWD <1>", "reading": "level", "way": "high",
        "value": 95.0, "unit": "%", "called": "TRIP", "cite": "P&ID 7, version 2, page 1", "state": "differs", "own": [OWN],
        "answer": None, "note": ""}  # fmt: skip
LIST = {"items": [TRIP], "total": 1, "states": {"differs": 1}}


def test_the_list_is_sigints(c: TestClient, owners: Owners) -> None:  # noqa: F811
    at = ("GET", "sigint/ops/document-limits")
    owners.answers[at] = httpx.Response(200, json=LIST)
    assert c.get("/api/document-limits").json() == LIST
    for status in (404, 409):  # too old, or it doesn't know where Dossier is
        owners.answers[at] = httpx.Response(status, json={"detail": "no"})
        assert c.get("/api/document-limits").json() == {"items": None, "total": 0, "states": {}}
    owners.answers[at] = httpx.Response(502, json={"detail": "Dossier can't be read"})
    assert c.get("/api/document-limits").status_code == 502


def test_an_answer_is_one_call_on_sigint(c: TestClient, owners: Owners) -> None:  # noqa: F811
    path = "sigint/ops/document-limits/lim_1/answer"
    owners.answers["POST", path] = httpx.Response(200, json=TRIP)
    fields = {"take": False, "value": 95, "why": "It trips there", "alarm": None}
    assert c.post("/api/act", json={"action": "answer_limit", "target": "lim_1", "fields": fields}).status_code == 200
    assert owners.calls[-1] == ("POST", path, {"by": "adam"}, {"take": False, "value": 95, "why": "It trips there"})
    owners.answers["POST", path] = httpx.Response(409, json={"detail": "the document says 90 now, not 95"})
    got = c.post("/api/act", json={"action": "answer_limit", "target": "lim_1", "fields": fields})
    assert got.status_code == 409 and "says 90 now" in got.text
    before = len(owners.calls)
    for bad in ({}, {"take": "yes", "value": 1}, {"take": True}):
        assert c.post("/api/act", json={"action": "answer_limit", "target": "lim_1", "fields": bad}).status_code == 422
    assert len(owners.calls) == before


PAGE = """
  const esc = x => String(x ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;"), when = x => "@" + x;
  const sent = [], by = {}, own = [];
  const putTyped = () => {}, act = (...x) => sent.push(x), api = async () => rows;
  const el = () => ({value: " Because ", dataset: {}, isConnected: true, innerHTML: ""});
  const main = {innerHTML: "", querySelectorAll() {
    return [...this.innerHTML.matchAll(/data-own="(\\d+)"/g)].map(m => (own[m[1]] = {dataset: {own: m[1]}}));
  }};
  globalThis.document = {getElementById: id => id === "papers" || main.innerHTML.includes(`id="${id}"`) ? by[id] ||= el() : null};
  run().then(() => {
    for (const b of [...own, by["take-limit"], by["leave-limit"]]) if (b && b.onclick) b.onclick();
    console.log(JSON.stringify({html: main.innerHTML, sent, papers: (by.papers || {}).innerHTML}));
  });
"""


def drawn(run: str, *rows: dict[str, Any], items: bool = True) -> dict[str, Any]:
    """What a view draws, with what tapping each button sends."""
    assert NODE
    files = "\n".join((STATIC / f).read_text() for f in ("alarms.js", "standing.js", "limits.js"))
    script = f"""{files}
      const rows = {json.dumps({"items": list(rows) if items else None})}, run = async () => {run};
      {PAGE}"""
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got: dict[str, Any] = json.loads(out.stdout)
    return got


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")


@needs_node
def test_the_page_lists_those_to_answer_first() -> None:
    same = TRIP | {"id": "lim_2", "state": "same", "value": 75, "called": "ALARM"}
    html = drawn("documentLimitsView()", same, TRIP)["html"]
    assert html.index("lim_1") < html.index("The others") < html.index("lim_2")
    assert "SWD &lt;1>: level above 95 %" in html and "Sigint has 75 %" in html and "P&amp;ID 7" in html
    assert "None waits for an answer" in drawn("documentLimitsView()", same)["html"]
    assert "doesn't know where Dossier is" in drawn("documentLimitsView()", items=False)["html"]


@needs_node
def test_a_limit_is_taken_or_left() -> None:
    page = 'documentLimitView("lim_1")'
    got = drawn(page, TRIP)
    assert "Change 75 % to 95 %" in got["html"] and "#/site-alarm/swd%3Alimits%3Alevel" in got["html"]
    said = {"value": 95, "why": "Because"}
    assert got["sent"] == [["answer_limit", "lim_1", {"take": True, "alarm": OWN["alarm"]} | said],
                           ["answer_limit", "lim_1", {"take": False} | said]]  # fmt: skip
    none = drawn(page, TRIP | {"state": "missing", "own": []})
    assert "Draft an alarm at 95 %" in none["html"] and none["sent"][0][2] == {"take": True} | said
    two = drawn(page, TRIP | {"own": [OWN, OWN | {"alarm": "mine", "site_alarm": False, "stage": "trial", "value": 80}]})
    assert [x[2].get("alarm") for x in two["sent"]] == [OWN["alarm"], "mine", None] and "#/alarm/mine" in two["html"]
    other = drawn(page, TRIP | {"note": "Sigint reads it in ft, and nothing is converted"})  # only turned down
    assert [x[2]["take"] for x in other["sent"]] == [False] and "nothing is converted" in other["html"]
    answer = {"take": False, "value": 90, "unit": "%", "by": "kate", "at": "T", "why": "Too late <b>"}
    again = drawn(page, TRIP | {"answer": answer})["html"]
    assert "Turned down by kate @T, when it said 90 %: Too late &lt;b>" in again
    down = drawn(page, TRIP | {"state": "turned_down", "answer": answer | {"value": 95}})  # a person may change their mind
    assert [x[2]["take"] for x in down["sent"]] == [True]
    assert drawn(page, TRIP | {"state": "same"})["sent"] == []
    assert "No document says this any more" in drawn(page)["html"]


@needs_node
def test_the_alarms_page_says_how_many_wait() -> None:
    assert "1 limit in documents isn't as Sigint has it" in drawn("sayLimits()", TRIP)["papers"]
    assert "2 limits in documents aren't" in drawn("sayLimits()", TRIP, TRIP | {"state": "missing"})["papers"]
    assert ">Limits in documents<" in drawn("sayLimits()", TRIP | {"state": "same"})["papers"]
    assert drawn("sayLimits()")["papers"] == "" == drawn("sayLimits()", items=False)["papers"]
