"""A case says how bad it was, in the words of the page about it (#199), and its latest readings while it is open."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from io import StringIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from rich.console import Console

import conn
from conn.app import Conn, create_app
from conn.console import case_view, clock
from conn.neighbors import Neighbors
from conn.readings import beside, measured
from conn.settings import Config

from .conftest import FREEZER, Fake

PHONE = (Path(conn.__file__).parent / "static" / "mobile.html").read_text()
READING = {"value": 0.0, "unit": "rpm", "limit": 300.0, "side": "below", "since": "2026-12-26T14:50:00+00:00",
           "at": "2026-12-26T17:00:00+00:00"}  # fmt: skip


@pytest.mark.parametrize(("reading", "says"), [
    (READING, ("0 rpm", "below", "300")),
    ({**READING, "value": 67.99, "limit": 68, "unit": "°F"}, ("67.99 °F", "below", "68")),  # not 68, which is fine
    ({**READING, "value": 57.2000003, "limit": None, "unit": "°F"}, ("57.2 °F", None, None)),
    ({**READING, "value": 95.5, "unit": "%", "side": "above", "limit": 90}, ("95.5%", "above", "90")),
])  # fmt: skip
def test_the_numbers_are_those_of_the_page(reading: dict[str, Any], says: tuple[Any, ...]) -> None:
    said = measured({"data": {"reading": reading}})
    assert said and (said["value"], said["side"], said["limit"]) == says and said["since"] == READING["since"]


@pytest.mark.parametrize("reading", [None, "57", {}, {**READING, "unit": None}, {**READING, "value": True},
                                     {**READING, "value": float("nan")}, {**READING, "value": 10**400}])  # fmt: skip
def test_a_case_without_a_number_a_person_can_read_says_none(reading: Any) -> None:
    assert measured({"data": {"reading": reading}}) is None and measured({}) is None


def test_since_when_falls_back_to_when_it_started() -> None:
    raw = {k: v for k, v in READING.items() if k != "since"}
    said = measured({"opened": "2026-12-26T17:05:00Z", "data": {"started": "2026-12-26 14:50:00+00:00", "reading": raw}})
    assert said and said["since"] == "2026-12-26T14:50:00+00:00"


def test_what_is_no_time_is_left_out() -> None:
    odd: dict[str, Any] = {**READING, "at": 1766768400, "since": ["x"]}
    said = measured({"opened": "2026-12-26T17:05:00Z", "data": {"started": "noon", "reading": odd}})
    assert said and said["at"] is None and said["since"] == "2026-12-26T17:05:00+00:00"


class Field(Fake):
    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if (host, path) == ("lattice", "/api/ns/lake/entities/lt-538b57c98d"):
            return httpx.Response(200, json={"id": "lt-538b57c98d", "name": "lake/Chest Freezer"})
        if (host, path) == ("sigint", "/ops/things"):
            row = {"tag": "t", "role": "temperature", "label": "temperature", "unit": "°F", "entity": "lt-538b57c98d",
                   "thing": "Chest Freezer", "now": 32.04, "at": "2026-12-26T18:00:00+00:00",
                   "stands": "past", "limits": [{"low": None, "high": 32}]}  # fmt: skip
            return httpx.Response(200, json={"things": [{"entity": "lt-538b57c98d", "readings": [row]}]})
        return super().__call__(req)


def test_the_case_page_has_it_and_the_latest_value() -> None:
    fake = Field()
    near = {n: {"url": f"http://{n}"} for n in ("dispatch", "lattice", "sigint")}
    cfg = Config.model_validate({"site": "home", "viewer": "adam", "neighbors": near})
    c = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(fake)))))
    fake.cases = [FREEZER | {"data": {"reading": READING}}]
    v = c.get("/api/case/case_9").json()
    assert v["state"] == []  # the page doesn't wait for them
    [now] = c.get("/api/latest", params={"entity": ["lt-538b57c98d"]}).json()["state"]
    assert (now["component"], now["value"], now["quality"]) == ("temperature", "32.04 °F", "bad")
    out = StringIO()
    Console(file=out, width=120).print(case_view(v))
    assert f"0 rpm at {clock(READING['at'])}, below 300 since {clock(READING['since'])}" in out.getvalue()
    fake.cases = [FREEZER | {"state": "closed"}]
    v = c.get("/api/case/case_9").json()
    assert v["reading"] is None


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_phone_says_it_in_the_same_words() -> None:
    found = re.search(r"^function measured\(.*?^}$", PHONE, re.M | re.S)
    assert found
    psi = {"value": "3 psi"}
    raw = [{**READING, "value": "<0 rpm", "limit": "300"}, {**psi, "since": READING["since"]}, psi, None]
    script = f"""const esc = s => String(s).replaceAll("<", "&lt;"), when = t => t.slice(11, 16);
      {found.group()}
      console.log(JSON.stringify({json.dumps(raw)}.map(measured)));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [
        "<b>&lt;0 rpm</b> at 17:00, below 300 since 14:50", "<b>3 psi</b>, since 14:50", "<b>3 psi</b>", ""]  # fmt: skip
    assert PHONE.count("${measured(v.reading)}") == 2  # on the page and over it, for whoever tapped a notification


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_a_value_in_alarm_stays_when_sigint_is_slow_the_next_time() -> None:
    found = re.search(r"^let latest = .*?(?=^function values\()", PHONE, re.M | re.S)
    assert found
    cold = {"entity": "e", "component": "temperature", "value": "32.04 °F", "quality": "bad", "age_s": 5, "from": "sigint"}
    door, shut = ({"entity": "e", "component": "door", "value": v, "quality": "good", "age_s": 1} for v in ("open", "shut"))
    warm = {"entity": "e", "component": "Temperature", "value": "0.02 °C", "quality": "good", "age_s": 1}  # Relay's, of the same
    script = f"""const values = rows => JSON.stringify(rows), errors = e => " " + Object.values(e || {{}}).join();
      const at = {{dataset: {{of: "c1"}}}};
      const document = {{getElementById: () => at}}, said = [];
      let answer, clock = 0;
      Date.now = () => clock;
      const api = async () => {{ if (typeof answer === "string") throw new Error(answer); return answer; }};
      {found.group()}
      const next = async (x, id = "c1") => {{
        answer = x; at.innerHTML = "as it was"; await readNow(id, ["e"]); said.push(at.innerHTML);
      }};
      (async () => {{
        await next("no answer");
        await next({{state: {json.dumps([cold, door])}, errors: {{}}}});
        clock = 30000;
        await next({{state: {json.dumps([warm, shut])}, errors: {{sigint: "too slow"}}}});
        await next("no answer");
        await next({{state: [], errors: {{}}}}, "c2");
        await next({{state: [], errors: {{}}}});
        console.log(JSON.stringify(said));
      }})();"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    first, read, slow, away, other, well = json.loads(out.stdout)
    assert first == other == "as it was" and well == "[] "
    assert json.loads(read) == [cold, door]
    for later, why in ((slow, " too slow"), (away, " no answer")):
        assert later.endswith(why) and json.loads(later.removesuffix(why)) == [cold | {"age_s": 35}, shut]


def test_sigints_name_for_a_reading_doesnt_hide_that_relay_has_it_too() -> None:
    relay = [{"entity": "dh", "component": "wet", "value": "6.4 lb/MMcf", "quality": "good"}]
    sigint = [{"entity": "dh", "component": "Water in the gas", "role": "wet", "value": "6.4 lb/MMcf", "quality": "bad"}]
    assert beside(relay, sigint) == sigint
    assert beside(relay, [sigint[0] | {"quality": "good"}]) == [relay[0] | {"component": "Water in the gas", "role": "wet"}]
