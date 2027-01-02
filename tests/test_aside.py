"""Shelving an alarm and putting a repair off (areed145/relay#54, areed145/relay#68): what Conn forwards, lists and draws."""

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
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

from .conftest import Fake

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
SHELVED: dict[str, Any] = {
    "id": "shelved_1", "alarm": "front-door", "entity": None, "title": "Front door <open>", "case_id": None, "deferral_id": None,
    "reason": "Painting", "by": "kate", "at": "2026-12-20T08:00:00Z", "until": "2026-12-20T12:00:00Z", "times": 2, "on": 1,
    "site": None,
}  # fmt: skip
OUT = SHELVED | {"id": "shelved_2", "alarm": "sensor", "case_id": "case_9", "deferral_id": "deferral_1"}
DEFERRED = {
    "id": "deferral_1", "case_id": "case_9", "title": "Sensor is dead", "reason": "Part on order", "limits": ["Look by hand"],
    "by": "adam", "at": "2026-12-20T08:00:00Z", "due": "2026-12-20T10:00:00Z", "alarms": ["sensor"], "still_ring": [],
    "site": "lake",
}  # fmt: skip


class Dispatch(Fake):
    """A Dispatch that can set things aside, unless it is ``old``."""

    old = False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        out = super().__call__(req)
        lists = {"/shelved": [SHELVED, OUT], "/deferrals": [DEFERRED]}
        if req.url.host == "dispatch" and not self.old and out.status_code == 404:
            return httpx.Response(200, json=lists.get(req.url.path, {}) if req.method == "GET" else {"id": "x"})
        return out


@pytest.fixture
def dispatch() -> Dispatch:
    return Dispatch()


@pytest.fixture
def web(cfg: Config, dispatch: Dispatch) -> TestClient:
    cfg.panels = ["aside"]
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(dispatch)))))


@pytest.mark.parametrize(
    ("action", "target", "fields", "path", "body"),
    [
        ("shelve_case", "case_9", {"until": "T", "reason": "x"}, "/cases/case_9/shelve",
         {"by": "adam", "until": "T", "reason": "x"}),
        ("defer_case", "case_9", {"due": "T", "reason": "x", "limits": ["y"]}, "/cases/case_9/defer",
         {"by": "adam", "due": "T", "reason": "x", "limits": ["y"]}),
        ("resume_case", "case_9", {}, "/cases/case_9/resume", {"person": "adam"}),
        ("shelve_alarm", "front-door", {"until": "T", "reason": "x", "entity": "ent_F", "title": None}, "/shelved",
         {"alarm": "front-door", "by": "adam", "until": "T", "reason": "x", "entity": "ent_F"}),
        ("return_alarm", "shelved_1", {}, "/shelved/shelved_1/return", {"person": "adam"}),
    ],
)  # fmt: skip
def test_each_is_one_call_on_dispatch(
    web: TestClient, dispatch: Dispatch, action: str, target: str, fields: dict[str, Any], path: str, body: dict[str, Any]
) -> None:
    assert web.post("/api/act", json={"action": action, "target": target, "fields": fields}).status_code == 200
    assert dispatch.calls[-1] == ("dispatch", "POST", path, body)


@pytest.mark.parametrize(("action", "end"), [("shelve_case", "until"), ("shelve_alarm", "until"), ("defer_case", "due")])
def test_nothing_is_set_aside_without_an_end_and_a_reason(web: TestClient, dispatch: Dispatch, action: str, end: str) -> None:
    for fields in ({}, {end: "T"}, {end: "T", "reason": " "}, {"reason": "x"}):
        assert web.post("/api/act", json={"action": action, "target": "x", "fields": fields}).status_code == 422
    assert dispatch.calls == []


def test_the_list_and_the_panel(web: TestClient, dispatch: Dispatch) -> None:
    assert web.get("/api/aside").json() == {"site": "home", "viewer": "adam", "shelved": [SHELVED, OUT], "deferrals": [DEFERRED]}
    panel = web.get("/api/panels/aside").json()
    assert [(r["title"], r["what"], r["until"]) for r in panel["rows"]] == [  # an alarm out of service is part of its repair
        ("Sensor is dead", "repair put off", DEFERRED["due"]), ("Front door <open>", "shelved", SHELVED["until"])]  # fmt: skip
    dispatch.old = True
    assert web.get("/api/aside").json() == {"site": "home", "viewer": "adam", "shelved": None, "deferrals": None}
    assert web.get("/api/panels/aside").json()["rows"] == [] and web.get("/api/panels/aside").json()["error"] is None
    dispatch.down = {"dispatch"}
    assert web.get("/api/aside").status_code == 502


def js(expr: str) -> Any:
    assert NODE
    script = f"""const esc = x => String(x ?? "").replace(/</g, "&lt;"), when = x => "@" + x;
      {(STATIC / "aside.js").read_text()}
      console.log(JSON.stringify({expr}))"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")
ASIDE = {"kind": "deferred", "id": "d", "since": "2026-12-20T08:00:00Z", "until": "2027-01-03T08:00:00Z", "by": "kate",
         "reason": "Part on order", "limits": ["Look by hand"]}  # fmt: skip


@needs_node
def test_a_case_says_why_it_is_quiet_and_until_when() -> None:
    case = {"id": "case_9", "state": "open", "triage": "accepted", "aside": ASIDE}
    card = js(f"asideCard({json.dumps(case)}, false)")
    assert (
        "Repair put off until @2027-01-03T08:00:00Z" in card
        and "kate" in card
        and "Look by hand" in card
        and 'id="resume"' in card
    )
    assert 'id="resume"' not in js(f"asideCard({json.dumps(case)}, true)")  # its site can't be reached
    assert js(f"asideCard({json.dumps(case | {'state': 'closed'})}, false)") == ""
    form = js(f"asideForms({json.dumps(case)}, false)")  # changing it starts from what it says now
    assert "Part on order</textarea>" in form and "Look by hand</textarea>" in form and 'id="shelve"' not in form


@needs_node
@pytest.mark.parametrize(
    ("case", "shelve", "defer"),
    [
        ({"triage": "accepted", "aside": None}, True, True),
        ({"triage": None, "aside": None}, True, True),
        ({"triage": "pending", "aside": None}, True, False),  # nobody said yet that the fault is real
        ({"triage": "accepted"}, False, False),  # an older Dispatch
        ({"state": "closed", "aside": None}, False, False),
    ],
)
def test_what_a_case_offers(case: dict[str, Any], shelve: bool, defer: bool) -> None:
    form = js(f"asideForms({json.dumps({'id': 'c', 'state': 'open'} | case)}, false)")
    assert ('id="shelve"' in form, 'id="defer"' in form) == (shelve, defer)


@needs_node
def test_an_alarm_is_found_on_the_shelf_only_where_it_is() -> None:
    on = SHELVED | {"entity": "ent_F", "site": "lake"}
    asked = [
        {"alarm": "front-door"},
        {"alarm": "front-door", "about": "ent_G"},
        {"alarm": "x"},
    ]
    assert js(f"{json.dumps(asked)}.map(x => covers({json.dumps(on)}, x))") == [True, False, False]
    of = json.dumps({"about": "ent_F"})
    assert js(f"[['lake', {of}], ['lake', {{}}], ['hewie', {of}]].map(([home, x]) => partOnly({json.dumps(on)}, x, home))") == [
        False, True, True]  # fmt: skip
    assert js(f"partOnly({json.dumps(SHELVED)}, {{}}, 'lake')") is False
    card = js(f"shelvedCard({json.dumps(SHELVED)}, 0)")
    assert "Front door &lt;open>" in card and "Went off 2 times since, and is still on" in card


@needs_node
def test_a_repair_that_is_put_off_shows_while_another_alarm_makes_its_case_ring() -> None:
    put_off = DEFERRED | {"still_ring": ["gas-high"]}
    case = {"id": "case_9", "state": "open", "triage": "accepted", "aside": None, "deferral": put_off}
    card, form = js(f"[asideCard({json.dumps(case)}, false), asideForms({json.dumps(case)}, false)]")
    assert "So it rings." in card and "Nobody is paged" not in card and "Look by hand" in card and 'id="resume"' in card
    assert "Still rings when it goes off again: gas-high" in card
    assert "Look by hand</textarea>" in form and 'id="shelve"' not in form  # putting it off again keeps its limits
    quiet = js(f"asideCard({json.dumps(case | {'aside': ASIDE})}, false)")
    assert "Nobody is paged about it until then, except as below." in quiet and "So it rings" not in quiet


def drawn(shelf: str, alarm: dict[str, Any], tap: str = 'made["send-shelving"]?.onclick?.();') -> dict[str, Any]:
    """An alarm's own page once what is shelved is known: what it shows, and what its first button of a kind sends."""
    assert NODE
    script = f"""const esc = x => String(x ?? ""), when = x => "@" + x; let turn = 0; const sent = [];
      const putTyped = () => 0, toast = () => 0;
      const act = (...a) => sent.push(a), api = async () => {{ {shelf} }};
      const made = {{}}, el = id => made[id] ??= {{id, isConnected: true, innerHTML: "", value: "why", dataset: {{hours: "1"}},
        setAttribute() {{}}, querySelectorAll: s => s === "[data-hours]" ? [el("hour")] : [], querySelector: () => el("hour")}};
      const document = {{getElementById: el}};
      {(STATIC / "aside.js").read_text()}
      drawShelf({json.dumps(alarm)}).then(() => {{ {tap}
        console.log(JSON.stringify({{html: el("shelf").innerHTML, sent}})); }})"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return dict(json.loads(out.stdout))


@needs_node
def test_an_alarms_own_page_says_what_is_shelved_and_shelves_it_at_home_only() -> None:
    def page(alarm: dict[str, Any], *rows: dict[str, Any]) -> dict[str, Any]:
        return drawn(f"return {json.dumps({'site': 'lake', 'shelved': rows})}", alarm)

    alarm = {"alarm": "front-door", "title": "Front door", "site": "lake", "about": "ent_F"}
    [(action, target, fields)] = page(alarm)["sent"]
    assert (action, target, "site" in fields) == ("shelve_alarm", "front-door", False)
    far = page(alarm | {"site": "hewie"})  # who works it isn't known here, so nothing is offered that may not hold
    assert far["sent"] == [] and "Shelve it for a while" not in far["html"] and "open one of its cases" in far["html"]
    assert "Shelve it for a while" not in page(alarm, SHELVED)["html"]
    got = page(alarm | {"about": None}, SHELVED | {"entity": "ent_F", "site": "lake", "case_id": "case_9"})
    assert "It still rings for anything else." in got["html"] and "Shelve it for a while" in got["html"]
    assert "Can't tell whether it is shelved: gone" in drawn('throw new Error("gone")', alarm)["html"]
    assert drawn("return {shelved: null}", alarm) == {"html": "", "sent": []}


@needs_node
def test_an_alarm_with_no_case_is_put_off_until_a_day() -> None:
    alarm = {"alarm": "sensor-silent", "title": "Bedroom: silent", "site": "lake", "about": "ent_S", "shared": True}
    tap = 'el("off-until").value = "2027-01-01"; el("send-off").onclick();'
    got = drawn("return {site: 'lake', shelved: []}", alarm, tap)
    [(action, target, fields)] = got["sent"]
    assert (action, target, fields["entity"], fields["site"]) == ("shelve_alarm", "sensor-silent", "ent_S", "lake")
    assert fields["reason"] == "why" and fields["until"].startswith("2027-01-01T") and "Put it off until a day" in got["html"]
    assert "Put it off until a day" not in drawn("return {site: 'lake', shelved: []}", alarm | {"about": None})["html"]


def test_no_page_file_takes_a_name_that_another_has() -> None:
    """The phone's files share one scope: a second ``const`` of a name stops the whole file, and only a browser says so."""
    import re

    ours = set(re.findall(r"^(?:async )?(?:const|let|function) (\w+)", (STATIC / "aside.js").read_text(), re.M))
    page = (STATIC / "mobile.html").read_text()
    others = [(STATIC / f).read_text() for f in re.findall(r'src="/static/(\w+\.js)"', page) if f != "aside.js"]
    theirs = {n for text in [*others, page] for n in re.findall(r"^(?:async )?(?:const|let|function) (\w+)", text, re.M)}
    assert len(ours) > 10 and not ours & theirs
