"""The alarms a site came with and Dispatch's page rules and triggers, on the phone's Alarms page (areed145/conn#71)."""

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

import conn
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

from .test_alarms import HEARS, KEPT, NOTE, SITE_ALARM, Owners, c, owners  # noqa: F401  (fixtures)

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
needs_node = pytest.mark.skipif(NODE is None, reason="needs node")
PIECE = {
    "id": "lake:dispatch", "site": "lake", "piece": "dispatch", "title": "Dispatch stopped", "means": "alarms page nobody",
    "status": "up", "since": "2026-12-24T12:00:00+00:00", "problem": None, "on": True, "after_s": 120, "to": ["adam"],
    "untold": None, "own": {"on": True, "after_s": 120}, "change": None, "version": 0, "at": None, "by": None, "pending": False,
}  # fmt: skip


def js(expr: str) -> Any:
    assert NODE
    script = "\n".join((STATIC / f).read_text() for f in ("alarms.js", "standing.js", "processes.js"))
    script += f"\nconst esc = x => String(x ?? '');\nconsole.log(JSON.stringify({expr}))"
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_everything_that_can_reach_a_person_is_listed(c: TestClient) -> None:  # noqa: F811
    assert c.get("/api/site-alarms").json() == {
        "viewer": "adam",
        "site": [SITE_ALARM],
        "rules": [NOTE, HEARS],
        "pieces": [],
        "errors": {},
    }


def test_relays_watches_on_the_pieces_are_listed_and_changed(owners: Owners) -> None:  # noqa: F811
    cfg = Config.model_validate({"site": "lake", "viewer": "adam", "neighbors": {"relay": {"url": "http://relay"}}})
    with_relay = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(owners)))))
    assert with_relay.get("/api/site-alarms").json()["errors"]["relay"] == "it is too old to list what it watches"
    owners.answers["GET", "relay/api/pieces"] = httpx.Response(200, json=[PIECE])
    got = with_relay.get("/api/site-alarms").json()
    assert got["pieces"] == [PIECE] and "relay" not in got["errors"]
    body = {"action": "change_piece", "target": "lake:dispatch", "fields": {"version": 0, "change": {"on": False}}}
    assert with_relay.post("/api/act", json=body).status_code == 200
    path = "relay/api/pieces/lake%3Adispatch"
    assert owners.calls[-1] == ("PUT", path, {"version": "0", "by": "adam"}, {"on": False})
    body = {"action": "restore_piece", "target": "lake:dispatch", "fields": {"version": 1}}
    assert with_relay.post("/api/act", json=body).status_code == 200
    assert owners.calls[-1] == ("DELETE", path, {"version": "1", "by": "adam"}, None)


@needs_node
def test_a_watch_on_a_piece_says_when_it_goes_off_and_who_hears() -> None:
    opens = HEARS | {"id": "trigger:stopped-pieces", "name": "stopped-pieces", "match": ["relay.*.piece.stopped"]}
    own, sigint = json.dumps(PIECE), json.dumps(PIECE | {"to": None, "piece": "sigint", "title": "Sigint stopped"})
    v = f"{{rules: {json.dumps([NOTE, HEARS, opens])}, errors: {{}}}}"
    assert js(f"saysPiece({own})") == "Not working for 2 minutes"
    assert js(f"saysPiece({own}, {{after_s: 600}})") == "Not working for 10 minutes"
    assert js(f"saysPieceHeard({own}, {v})") == "Relay at lake pages adam itself"
    assert js(f"saysPieceHeard({sigint}, {v})") == "Opens a case for on-call"
    assert js(f"saysPieceHeard({sigint}, {{rules: {json.dumps([HEARS])}, errors: {{}}}})").startswith("Nobody")
    off = f"{{rules: {json.dumps([opens | {'on': False}])}, errors: {{}}}}"
    assert js(f"saysPieceHeard({sigint}, {off})") == "Nobody: what tells people about it is off"
    page = {"alarms": [], "site": [], "rules": [opens], "pieces": [PIECE | {"status": "stopped"}], "errors": {}}
    html = js(f"cards(rowsOf({json.dumps(page)}))")
    assert re.findall(r"<b>(.*?)</b>", html) == ["Dispatch stopped", "Stopped pieces"]
    assert "#/piece/lake%3Adispatch" in html and "stopped now" in html


def test_what_an_owner_cant_say_is_said_and_the_rest_shows(c: TestClient, owners: Owners) -> None:  # noqa: F811
    owners.answers["GET", "sigint/ops/site-alarms"] = httpx.Response(404, json={"detail": "Not Found"})
    owners.answers["GET", "dispatch/api/standing-rules"] = httpx.Response(500)
    assert [a["id"] for a in c.get("/api/alarms").json()["alarms"]] == [KEPT["id"], "other"]
    got = c.get("/api/site-alarms").json()
    assert got["site"] == got["rules"] == []
    assert got["errors"]["sigint"] == "it is too old to list all of its alarms" and "dispatch" in got["errors"]
    owners.answers["GET", "sigint/ops/alarms"] = httpx.Response(500)
    owners.answers.pop(("GET", "dispatch/api/standing-rules"))
    got = c.get("/api/alarms").json()
    assert got["alarms"] == [] and "sigint" in got["errors"]
    assert c.get("/api/site-alarms").json()["rules"] == [NOTE, HEARS]


@pytest.mark.parametrize(
    ("what", "target", "path"),
    [
        ("alarm", "bedroom:limits:temperature", "sigint/ops/site-alarms/bedroom%3Alimits%3Atemperature"),
        ("rule", "page:door-opened", "dispatch/api/standing-rules/page%3Adoor-opened"),
    ],
)
def test_a_change_goes_to_its_owner_with_the_version_and_who(
    c: TestClient,  # noqa: F811
    owners: Owners,  # noqa: F811
    what: str,
    target: str,
    path: str,
) -> None:
    def act(action: str, **fields: Any) -> httpx.Response:
        return c.post("/api/act", json={"action": action, "target": target, "fields": fields})

    assert act(f"change_{what}", version=0, change={"on": False}).status_code == 200
    assert owners.calls[-1] == ("PUT", path, {"version": "0", "by": "adam"}, {"on": False})
    assert act(f"restore_{what}", version=1).status_code == 200
    assert owners.calls[-1] == ("DELETE", path, {"version": "1", "by": "adam"}, None)
    asked = len(owners.calls)
    assert act(f"change_{what}", version=0).status_code == 422 and act(f"restore_{what}").status_code == 422
    assert len(owners.calls) == asked
    owners.answers["PUT", path] = httpx.Response(409, json={"detail": "it was changed since"})
    r = act(f"change_{what}", version=0, change={"on": True})
    assert (r.status_code, r.json()["detail"]) == (409, "it was changed since")


@needs_node
def test_an_alarm_says_when_it_goes_off_and_who_hears() -> None:
    row, rules = json.dumps(SITE_ALARM), json.dumps([NOTE, HEARS])
    assert js(f"saysSite({row})") == "Below 60 °F"
    assert js(f"saysSite({row}, {{low: 55, on_delay: '30min'}})") == "Below 55 °F for 30 minutes"
    v = f"{{rules: {rules}, errors: {{}}}}"
    assert js(f"saysHeard({row}, {v})") == "Opens a case for on-call"
    assert js(f"saysHeard({{...{row}, class: 'event'}}, {v})") == "Kept, and nobody is told"
    off = f"{{rules: {json.dumps([NOTE, HEARS | {'on': False}])}, errors: {{}}}}"
    assert js(f"saysHeard({row}, {off})") == "Nobody: what tells people about it is off"
    for when in ({"data.severity": "major"}, {"data.class": "alarm", "data.reading.entity": "lt-1"}):  # the alert will say
        unsure = f"{{rules: {json.dumps([HEARS | {'when': [when]}])}, errors: {{}}}}"
        assert js(f"saysHeard({row}, {unsure})") == "It may reach people through Sigint alarms"
    here = HEARS | {"match": ["sigint.lake.alert.opened"]}
    assert js(f"[hears({row}, {json.dumps(here)}), hears({{...{row}, site: null}}, {json.dumps(here)})]") == [True, None]
    assert js(f"hears({{...{row}, site: 'hewie'}}, {json.dumps(here)})") is False
    silent = {"monitor": "silent:temperature", "settings": {"silent_after": "6h", "summary": ""}, "name": "Bedroom"}
    assert js(f"saysSite({json.dumps(silent)})") == "No reading for 6 hours"
    door = SITE_ALARM | {"role": "door", "holds": True, "settings": {"high": 0.5, "on_delay": "10min", "summary": ""}}
    assert js(f"saysSite({json.dumps(door)})") == "Open for 10 minutes"
    assert js(f"saysTitle({json.dumps(NOTE)})") == "“… opened”" and js(f"saysTitle({json.dumps(HEARS)})") == ""


@needs_node
def test_a_limit_on_a_sensor_that_only_sends_changes_can_be_moved() -> None:
    """Sigint says ``holds`` of it as of a door, and only a door's limit is no number (areed145/conn#135)."""
    kitchen = SITE_ALARM | {"holds": True, "settings": {"low": 60, "on_delay": "15min", "summary": "Cold"}}
    door, ups = ({"holds": True, "settings": {k: 0.5, "on_delay": "2min", "summary": ""}} for k in ("high", "low"))
    ph = {"holds": False, "settings": {"low": 0.5, "high": 9}}
    assert js(f"{json.dumps([kitchen, door, ups, ph])}.map(numbersOf)") == [["low"], [], [], ["low", "high"]]


@needs_node
def test_every_alarm_is_in_one_list_by_name() -> None:
    """Whoever made it, and with no word on where it came from (areed145/conn#74)."""
    made = KEPT | {"alarm": KEPT["alarm"] | {"summary": "Cellar is damp"}, "rule": None}
    changed = SITE_ALARM | {"change": {"low": 60}}
    v = {"alarms": [made], "site": [changed], "rules": [NOTE, HEARS], "errors": {}}
    html = js(f"cards(rowsOf({json.dumps(v)}))")
    assert re.findall(r"<b>(.*?)</b>", html) == ["Bedroom is cold", "Cellar is damp", "Door opened", "Sigint alarms"]
    assert re.findall(r'href="#/([\w-]+)/', html) == ["site-alarm", "alarm", "rule", "rule"]
    assert "changed" not in html
    # rules that say who hears are apart from what goes off (areed145/conn#202)
    assert re.findall(r"<h2>(.*?)</h2>", html) == ["Alarms (2)", "Who is told (2)"]
    assert js("cards(rowsOf({alarms: [], site: [], rules: [], errors: {}}))") == ""


def field(wells: int) -> dict[str, Any]:
    """An alarm on each well's casing, an alarm on the compressor that is going off, and the rule that tells people."""
    said = {"monitor": "limits:casing_p", "role": "casing_p", "unit": "psi", "settings": {"low": 920, "on_delay": "30min"}}
    rows = [SITE_ALARM | said | {"id": f"GL-{i:02}:c", "asset": f"GL-{i:02}", "name": f"field/GL-{i:02}"}
            for i in range(1, wells + 1)]  # fmt: skip
    trip = SITE_ALARM | {"id": "GLC-B:speed", "name": "field/GLC-B", "settings": {"low": 300, "summary": "GLC-B tripped"},
                         "asset": "GLC-B", "status": "review"}  # fmt: skip
    now = [{"asset": "GLC-B", "monitor": "limits:temperature", "since": "2026-12-20T08:00:00Z", "stale": None}]
    return {"alarms": [], "site": [*rows, trip], "rules": [HEARS], "errors": {}, "now": now}


@needs_node
def test_the_same_alarm_on_many_things_is_one_card_that_opens() -> None:
    v = field(600)
    v["site"][3] |= {"on": False}
    html = js(f"cards(rowsOf({json.dumps(v)}))")
    assert re.findall(r"<h2>(.*?)</h2>", html) == ["Going off now (1)", "Alarms (600)", "Who is told (1)"]
    assert html.count("<details") == 1 and html.count('href="#/site-alarm/') == 601
    head = html.split("<summary>")[1].split("</summary>")[0]
    assert "600 things: GL-01, GL-02, GL-03…" in head and "1 off" in head and "Casing p: below 920 psi for 30 minutes" in head
    assert "going off" in html.split("GLC-B tripped")[1][:300] and "not watching" in html.split("GLC-B tripped")[1][:400]
    few = js(f"cards(rowsOf({json.dumps(field(3))}))")
    assert "<details" not in few and "GL-02" in few


@needs_node
def test_a_search_finds_one_among_many() -> None:
    v = json.dumps(field(600))
    assert re.findall(r"<b>(.*?)</b>", js(f"cards(rowsOf({v}), 'gl-417 casing')")) == [
        "GL-417 casing p: below 920 psi for 30 minutes"
    ]
    assert js(f"cards(rowsOf({v}), 'nothing like it')") == ""
    many = js(f"cards(rowsOf({v}), 'casing')")
    assert many.count("<a ") == 100 and "and 500 more" in many


@needs_node
def test_alarms_that_say_different_things_stay_apart() -> None:
    v = field(5)
    v["site"][0]["settings"] = {"low": 900, "summary": "GL-01 is out of gas"}
    silent = {"monitor": "silent:casing_p", "settings": {"silent_after": "1h"}}
    v["site"] += [g | silent | {"id": g["id"] + "s"} for g in v["site"][:5]]
    html = js(f"cards(rowsOf({json.dumps(v)}))")
    assert sorted(re.findall(r"<summary><b>(.*?)</b>.*?(\d+) things", html)) == [
        ("Casing p: below 920 psi for 30 minutes", "4"), ("Casing p: no reading for 1 hour", "5")]  # fmt: skip


@needs_node
def test_a_group_says_only_what_is_true_of_all() -> None:
    def tanks(*rows: tuple[str, int, str]) -> list[str]:
        site = [SITE_ALARM | {"id": f"t{i}", "asset": f"t{i}", "name": f"field/{name}",
                              "settings": {"high": high, "summary": says}}
                for i, (name, high, says) in enumerate(rows)]  # fmt: skip
        v = {"alarms": [], "site": site, "rules": [], "errors": {}}
        return list(re.findall(r"<summary><b>(.*?)</b>", js(f"cards(rowsOf({json.dumps(v)}))")))

    assert tanks(*((str(i), i * 10 + 5, "") for i in range(1, 5))) == []  # limits of 15 to 45: "1" isn't the thing in "15"
    assert tanks(*((f"Tank {i}", i * 100, f"Over {i}00 psi") for i in range(1, 5))) == []
    assert tanks(*((f"Tank {i}", 100, "Over 100 psi") for i in range(1, 5))) == ["Over 100 psi"]
    assert tanks(*((f"T-{i}", 100, f"Tank {i} is full") for i in range(1, 5))) == ["Tank is full"]


PAGE = """const sayLimits = () => {};

const at = {}, shown = [], esc = x => String(x ?? ""), errors = () => "";
let scrollY = 0, answer;
const scrollTo = (x, y) => { scrollY = y; };
const main = {set innerHTML(html) {  // drawing it again scrolls to the top
  if (at.find) at.find.isConnected = false;
  scrollY = 0;
  Object.assign(at, {new: {}, find: {value: "", isConnected: true},
    unknown: {textContent: html.match(/id="unknown">(.*?)</)[1]}});
  at.list = {groups: [], set innerHTML(x) {
    this.html = x;
    this.groups = [...x.matchAll(/<summary><b>(.*?)<\\/b>/g)].map(m =>
      ({open: false, textContent: m[1], querySelector() { return this; }}));
  }};
}};
const groups = () => at.list ? at.list.groups : [];
const document = {getElementById: k => at[k], querySelectorAll: q => groups().filter(g => !q.includes("[open]") || g.open)};
const api = path => path === "/api/going-off" ? new Promise(done => { answer = done; }) : Promise.resolve(v);
const look = () => shown.push([at.unknown.textContent, at.list.html.includes("Going off now"),
  groups().map(g => g.open), scrollY]);
const pause = () => new Promise(done => setTimeout(done, 5));
(async () => {
  alarmList(); await pause(); look();
  answer({going_off: now}); await pause(); look();
  at.list.groups[0].open = true; scrollY = 900;
  alarmList(); await pause(); look();
  answer({going_off: now}); await pause(); look();
  alarmList(); await pause(); answer({going_off: null, error: "too slow"}); await pause(); look();
  alarmList(); at.find.value = "gl-05"; await pause(); shown.push(at.find.value);
  console.log(JSON.stringify(shown));
})();
"""


@needs_node
def test_the_list_keeps_a_persons_place_when_it_is_drawn_again() -> None:
    v = field(12)
    now = v.pop("now")
    assert NODE
    script = "\n".join((STATIC / f).read_text() for f in ("alarms.js", "standing.js", "processes.js"))
    script += f"\nconst v = {json.dumps(v)}, now = {json.dumps(now)};\n{PAGE}"
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    first, heard, again, same, unknown, search = json.loads(out.stdout)
    assert first[:2] == ["Asking what is going off now…", False]
    assert heard[:2] == ["", True]
    assert again == same == ["", True, [True], 900]
    assert unknown == ["What is going off now isn't known: too slow", False, [True], 900]
    assert search == "gl-05"  # typed while the list was read again


@needs_node
def test_two_alarms_of_one_thing_dont_look_the_same() -> None:
    """Without an alarm record's words, each is named by when it goes off (areed145/conn#81)."""
    door = SITE_ALARM | {"id": "d:limits:door", "monitor": "limits:door", "role": "door", "name": "lake/Front Door"}
    left = door | {"holds": True, "settings": {"high": 0.5, "on_delay": "10min", "summary": ""}}
    quiet = door | {"id": "d:silent:door", "monitor": "silent:door", "settings": {"silent_after": "1d", "summary": ""}}
    html = js(f"cards(rowsOf({json.dumps({'alarms': [], 'site': [left, quiet], 'rules': [], 'errors': {}})}))")
    assert re.findall(r"<b>(.*?)</b>", html) == ["Front Door: no reading for 1 day", "Front Door: open for 10 minutes"]
    assert js("['2min', '1d', '1D', '1h', '1min', '30s'].map(lasts)") == [
        "2 minutes", "1 day", "1 day", "1 hour", "1 minute", "30 seconds"]  # fmt: skip
    assert '<option value="2min" selected>2 minutes</option>' in js("options(only('10min'), '2min')")
    both = {"all": [{"place": "UPS", "role": "battery", "low": 25}]}
    joined = SITE_ALARM | {"monitor": "conditions:a", "role": None, "conditions": both, "settings": {"summary": ""}}
    assert js(f"siteTitle({json.dumps(joined)})") == "Bedroom: UPS below 25"
    assert js("timesWith({'1h': '1 hour', '1D': '1 day'}, '1d')") == {"1h": "1 hour", "1d": "1 day"}
    assert html.lower().count("no reading for") == 1  # the title says it, so the line below doesn't


@needs_node
def test_what_was_changed_before_goes_with_a_new_change() -> None:
    row = {"change": {"on": False, "low": 55, "to": None, "high": 40}, "settings": {"low": 55, "high": 80}}  # 40 isn't in use
    got = js(f"changeOf({json.dumps(row)}, {{low: 55, summary: 'Cold'}}, {{low: 55, summary: ''}})")
    assert got == {"low": 55, "summary": "Cold"}


def test_the_pages_scripts_dont_take_each_others_names() -> None:
    """They share one page, where a later function of the same name replaces the first, and a later const stops its file."""
    page = (STATIC / "mobile.html").read_text()
    files = [(STATIC / f).read_text() for f in re.findall(r'<script src="/static/([\w.-]+)"', page)]
    files.append(page.rsplit("<script>", 1)[1])
    names = [set(re.findall(r"^(?:async )?(?:const|let|function)\s+(\w+)", f, re.M)) for f in files]
    twice = {n for i, x in enumerate(names) for y in names[i + 1 :] for n in x & y}
    assert len(files) > 5 and twice == set()


@needs_node
def test_an_alarm_with_steps_of_its_own_says_whose_they_are_and_shows_them() -> None:
    own = {"room-cold": {"process": "cold", "to": "ops", "person": None}}
    rule = HEARS | {"process": "alarm", "alarms": own}
    usual = {"name": "alarm", "description": "", "steps": [{"name": "triage", "title": "Accept it"}]}
    cold = {"name": "cold", "description": "Keep the pipes from freezing", "steps": [{"name": "heat", "title": "Check the heat"}]}
    row, v, both = json.dumps(SITE_ALARM), json.dumps({"rules": [rule], "errors": {}}), json.dumps([usual, cold])
    assert js(f"saysHeard({row}, {v})") == "Opens a case for ops"
    assert js(f"saysHeard({{...{row}, record: 'other'}}, {v})") == "Opens a case for on-call"
    shown = js(f"stepsFor({row}, {v}, {both})")
    assert "Keep the pipes from freezing" in shown and "Check the heat" in shown and "#/process/cold" in shown
    assert "Accept it" not in shown and "Accept it" in js(f"stepsFor({{...{row}, record: 'other'}}, {v}, {both})")
    before = json.dumps({"rules": [HEARS], "errors": {}})
    assert js(f"stepsFor({row}, {before}, {both})") == "", "a Dispatch that doesn't say which process it starts"


@needs_node
@pytest.mark.parametrize("view", ["siteAlarmView('bedroom:limits:temperature')", "ruleView('trigger:sigint-alarms')"])
@pytest.mark.parametrize("left", [True, False])
def test_a_late_answer_is_not_drawn_over_the_page_a_person_went_to(view: str, left: bool) -> None:
    script = "\n".join((STATIC / f).read_text() for f in ("alarms.js", "standing.js", "processes.js")) + f"""
    let answer;
    const main = {{innerHTML: "the case"}}, esc = String, errors = () => "", priority = () => "", when = String;
    const location = {{hash: ""}};
    const secondFields = () => "", secondSaid = () => ({{}});
    const drawShelf = () => {{}}, drawNotes = () => {{}};
    const document = {{getElementById: () => ({{value: "1"}})}};
    const api = path => path === "/api/processes"
      ? new Promise(done => answer = () => done([]))
      : Promise.resolve({{alarms: [], site: [{json.dumps(SITE_ALARM)}], rules: [{json.dumps(HEARS)}],
      errors: {{}},
    }});
    const drawn = {view};
    setTimeout(async () => {{
      if ({json.dumps(left)}) turn++;
      answer(); await drawn;
      console.log(main.innerHTML === "the case");
    }}, 10);"""
    assert NODE
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.stdout.strip() == json.dumps(left), out.stderr
