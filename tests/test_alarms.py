"""Making an alarm on a screen: what there is to pick from, and what goes to which owner (areed145/relay#200)."""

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
from conn import alarm_draft as D
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

NODE = shutil.which("node")
SCRIPT = (Path(conn.__file__).parent / "static" / "alarms.js").read_text()

DOOR = {"entity": "lt-door", "namespace": "home", "role": "door", "limit": {"high": 0.5, "holds": True, "on_delay": "10min"},
        "summary": "Front door open", "response": "Close it", "severity": "major"}  # fmt: skip
KEPT = {"id": "door-open", "version": 2, "alarm": DOOR, "status": "active", "name": "Front Door"}
RULE = {"alarm": "door-open", "version": 1, "rule": {"trigger": "sigint-alarms", "to": "owner", "quiet": False}}
THINGS = {
    "home": [{"id": "lt-1", "name": "lake/Porch Light", "kind": "device"},
             {"id": "lt-door", "name": "lake/Front Door", "kind": "device"}],
    "wells": [{"id": "lt-9", "name": "Pad 4 front door", "kind": "door"}],
}  # fmt: skip
# An alarm a site came with, as Sigint lists it, and the page rule and trigger of a config file, as Dispatch does.
SITE_ALARM = {"id": "bedroom:limits:temperature", "asset": "bedroom", "monitor": "limits:temperature", "role": "temperature",
              "name": "lake/Bedroom", "unit": "°F", "site": "lake", "from": "lake", "on": True, "holds": False, "change": None,
              "own": {"low": 60, "summary": "Bedroom is cold"}, "settings": {"low": 60, "summary": "Bedroom is cold"},
              "version": 0, "class": "alarm", "record": "room-cold", "status": "active", "note": "",
              "conditions": None}  # fmt: skip
NOTE = {"id": "page:door-opened", "kind": "page", "name": "door-opened", "match": ["ha.*.state.changed"], "when": [{}],
        "on": True, "to": "on-call", "quiet": True, "can": ["on", "to", "title", "message"], "version": 0, "change": None,
        "title": "{data[name]} opened", "message": ""}  # fmt: skip
HEARS = {"id": "trigger:sigint-alarms", "kind": "trigger", "name": "sigint-alarms", "match": ["sigint.*.alert.opened"],
         "when": [{"data.class": "alarm"}], "on": True, "to": "on-call", "quiet": False, "can": ["on"], "version": 0,
         "change": None, "title": "{data[summary]}", "message": ""}  # fmt: skip


EVENTS: list[dict[str, Any]] = [
    {"asset": "bedroom", "monitor": "limits:temperature", "start": "2026-12-20T08:00:00Z", "open": True},
    {"asset": "bedroom", "monitor": "silent:temperature", "start": "2026-12-19T08:00:00Z", "open": False},
    {"asset": "attic", "monitor": "limits:temperature", "start": "x", "open": True, "sent": False},  # on trial
    {"asset": "well", "monitor": "limits:p", "start": "x", "open": True, "suppressed": {"mode": "workover"}},
    {"asset": "hewie", "monitor": "limits:p", "start": "x", "open": True, "suppressed": {"mode": "a", "until": "y"},
     "stale_since": "z"},
]  # fmt: skip


class Owners:
    """Lattice, Sigint and Dispatch, as far as an alarm goes."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, str], Any]] = []
        self.answers: dict[tuple[str, str], httpx.Response] = {}
        self.timeouts: dict[str, Any] = {}

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path = f"{r.url.host}{r.url.raw_path.decode().split('?')[0]}"
        self.calls.append((r.method, path, dict(r.url.params), json.loads(r.content) if r.content else None))
        self.timeouts[path] = r.extensions["timeout"]["read"]
        got: dict[tuple[str, str], Any] = {
            ("GET", "lattice/api"): {"namespaces": [{"name": n} for n in THINGS]},
            **{("GET", f"lattice/api/ns/{n}/entities"): {"entities": rows} for n, rows in THINGS.items()},
            ("GET", "sigint/ops/alarms"): [KEPT, KEPT | {"id": "other"}],
            ("GET", "sigint/ops/events"): [e for e in EVENTS if e["open"] or r.url.params.get("open") != "true"],
            ("GET", "sigint/ops/alarms/door-open"): KEPT,
            ("GET", "sigint/ops/readings"): {"entity": "lt-door", "readings": []},
            ("POST", "sigint/ops/alarms/try"): {"times": []},
            ("GET", "sigint/ops/site-alarms"): [SITE_ALARM],
            ("GET", "dispatch/api/standing-rules"): [NOTE, HEARS],
            ("GET", "dispatch/api/recipients"): [RULE],
            ("GET", "dispatch/api/recipients/door-open"): RULE,
            ("GET", "dispatch/api/triggers"): [{"name": "sigint-alarms", "to": "on-call"}],
            ("GET", "dispatch/api/on-call"): [{"role": "on-call", "people": ["adam"]}, {"role": "nobody", "people": []}],
        }
        if (r.method, path) in self.answers:
            return self.answers[r.method, path]
        if r.method in ("PUT", "DELETE"):
            return httpx.Response(200, json={"changed": True, "version": 3})
        return (
            httpx.Response(200, json=got[r.method, path])
            if (r.method, path) in got
            else httpx.Response(404, json={"detail": "no"})
        )


@pytest.fixture
def owners() -> Owners:
    return Owners()


@pytest.fixture
def c(owners: Owners) -> TestClient:
    cfg = Config.model_validate({
        "site": "lake", "viewer": "adam",
        "neighbors": {n: {"url": f"http://{n}"} for n in ("lattice", "sigint", "dispatch", "seer")},
    })  # fmt: skip
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(owners)))))


def test_things_come_from_every_namespace_with_the_name_first(c: TestClient) -> None:
    got = c.get("/api/things?q=front door").json()
    assert [(r["id"], r["namespace"]) for r in got] == [("lt-door", "home"), ("lt-9", "wells"), ("lt-1", "home")]


def test_what_a_thing_has_and_who_can_hear(c: TestClient, owners: Owners) -> None:
    assert c.get("/api/readings?entity=lt-door&namespace=home").json()["entity"] == "lt-door"
    assert owners.calls[-1][2] == {"entity": "lt-door", "namespace": "home"}
    got = c.get("/api/hears").json()
    assert [(r["role"], len(r["people"])) for r in got["roles"]] == [("on-call", 1), ("nobody", 0)] and got["triggers"][0][
        "to"
    ] == "on-call"
    assert ("GET", "dispatch/api/triggers", {"subject": "sigint.lake.alert.opened"}, None) in owners.calls
    c.get("/api/hears?site=hewie")
    assert ("GET", "dispatch/api/triggers", {"subject": "sigint.hewie.alert.opened"}, None) in owners.calls


def test_what_is_going_off_is_open_and_told(c: TestClient, owners: Owners) -> None:
    got = c.get("/api/going-off").json()
    assert [(x["asset"], x["monitor"], x["stale"]) for x in got["going_off"]] == [
        ("bedroom", "limits:temperature", None), ("hewie", "limits:p", "z")]  # fmt: skip
    assert owners.calls[-1][2] == {"open": "true"}
    owners.answers["GET", "sigint/ops/events"] = httpx.Response(500)
    got = c.get("/api/going-off").json()  # that nothing is said doesn't mean that nothing goes off
    assert got["going_off"] is None and "sigint" in got["error"]


def test_the_modes_an_alarm_can_apply_in(c: TestClient, owners: Owners) -> None:
    assert c.get("/api/modes").json() == []  # a Sigint without them
    lake = {"site": "lake", "mode": "home", "since": "2026-12-20T08:00:00Z", "modes": ["home", "away"]}
    owners.answers["GET", "sigint/ops/modes"] = httpx.Response(200, json=[lake])
    assert c.get("/api/modes").json() == [lake]
    assert c.get("/api/modes/things").json() == []  # a Sigint without those
    well = lake | {"entity": "lt-gl12", "mode": "workover", "modes": ["producing", "workover"]}
    owners.answers["GET", "sigint/ops/modes/things"] = httpx.Response(200, json=[well])
    assert c.get("/api/modes/things").json() == [well]
    assert c.get("/api/modes/things?entity=lt-gl12").json() == [well]
    assert c.get("/api/modes/things?entity=lt-casing").json() == []  # an older Sigint, which can't tell the nearest
    near = well | {"name": "GL-12"}
    owners.answers["GET", "sigint/ops/modes/things"] = httpx.Response(200, json=[near])
    assert c.get("/api/modes/things?entity=lt-casing&namespace=wells").json() == [near]
    assert owners.calls[-1][2] == {"entity": "lt-casing", "namespace": "wells"}
    owners.answers["GET", "sigint/ops/modes"] = httpx.Response(500)
    assert c.get("/api/modes").status_code >= 500


def test_the_alarms_with_who_hears(c: TestClient, owners: Owners) -> None:
    got = c.get("/api/alarms").json()
    assert [(a["id"], a["rule"] and a["rule"]["rule"]["to"]) for a in got["alarms"]] == [("door-open", "owner"), ("other", None)]
    assert c.get("/api/alarms/door-open").json() == {"viewer": "adam", "alarm": KEPT, "rule": RULE, "errors": {}}
    assert c.get("/api/alarms/gone").status_code == 404
    owners.answers["GET", "dispatch/api/recipients/door-open"] = httpx.Response(404, json={"detail": "no rule"})
    assert c.get("/api/alarms/door-open").json() == {"viewer": "adam", "alarm": KEPT, "rule": None, "errors": {}}
    for path in ("dispatch/api/recipients", "dispatch/api/recipients/door-open"):
        owners.answers["GET", path] = httpx.Response(500)
    assert len(c.get("/api/alarms").json()["alarms"]) == 2 and "dispatch" in c.get("/api/alarms").json()["errors"]
    assert "dispatch" in c.get("/api/alarms/door-open").json()["errors"]  # not "nobody was named"


def test_trying_waits_for_sigint_and_passes_a_refusal_on(c: TestClient, owners: Owners) -> None:
    assert c.post("/api/alarms/try", json={"alarm": DOOR}).json() == {"times": []}
    assert owners.calls[-1] == ("POST", "sigint/ops/alarms/try", {"since": "7D"}, DOOR)
    assert owners.timeouts["sigint/ops/alarms/try"] == 60
    owners.answers["POST", "sigint/ops/alarms/try"] = httpx.Response(422, json={"detail": "it has no door to watch"})
    r = c.post("/api/alarms/try", json={"alarm": DOOR})
    assert (r.status_code, r.json()["detail"]) == (422, "it has no door to watch")


def test_each_save_goes_to_its_owner(c: TestClient, owners: Owners) -> None:
    def act(action: str, target: str | None = "door-open", **fields: Any) -> int:
        return c.post("/api/act", json={"action": action, "target": target, "fields": fields}).status_code

    assert act("save_alarm", alarm=DOOR, version=2, dry_run=True) == 200
    assert owners.calls[-1] == ("PUT", "sigint/ops/alarms/door-open", {"version": "2", "dry_run": "true", "by": "adam"}, DOOR)
    assert owners.timeouts["sigint/ops/alarms/door-open"] == 60  # a save waits for a run that is going on
    assert act("save_recipient", rule=RULE["rule"], version=None) == 200
    assert owners.calls[-1] == ("PUT", "dispatch/api/recipients/door-open", {"by": "adam"}, RULE["rule"])
    assert act("remove_recipient", version=1) == 200
    assert owners.calls[-1] == ("DELETE", "dispatch/api/recipients/door-open", {"version": "1", "by": "adam"}, None)
    assert act("remove_alarm", version=2) == 200 and owners.calls[-1][:3] == (
        "DELETE",
        "sigint/ops/alarms/door-open",
        {"version": "2", "by": "adam"},
    )
    sent = len(owners.calls)
    assert act("save_alarm") == act("remove_alarm") == act("save_alarm", target=None, alarm=DOOR) == 422
    assert len(owners.calls) == sent
    act("save_alarm", "../setups/lake", alarm=DOOR)  # an id is one name, never a way to somewhere else
    assert owners.calls[-1][1] == "sigint/ops/alarms/..%2Fsetups%2Flake"


def js(expr: str) -> Any:
    """What the page's own script makes of ``expr``."""
    assert NODE
    script = f"{SCRIPT}\n(async () => console.log(JSON.stringify(await ({expr}))))();"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout)


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")
DRAFT = {"thing": {"entity": "lt-1", "namespace": "home"}, "role": "temperature", "limit": "45", "lasting": "30min",
         "summary": " Cold ",
         "consequence": "", "response": "Turn the heat up",
         "severity": "severe", "within": "", "trigger": "t", "to": "owner", "quiet": False}  # fmt: skip


@needs_node
@pytest.mark.parametrize(
    ("kind", "wrong"),
    [
        ("below", {"limit": {"low": 45, "on_delay": "30min"}}),
        ("above", {"limit": {"high": 45, "on_delay": "30min"}}),
        ("falling", {"forecast": {"low": 45, "horizon": "30min"}}),
        ("rising", {"forecast": {"high": 45, "horizon": "30min"}}),
        ("on", {"limit": {"high": 0.5, "on_delay": "30min", "holds": True}}),
        ("off", {"limit": {"low": 0.5, "on_delay": "30min", "holds": True}}),
        ("silent", {"silent_after": "30min"}),
    ],
)
def test_each_kind_of_wrong_and_back(kind: str, wrong: dict[str, Any]) -> None:
    sent = js(f"alarmOf({json.dumps(DRAFT | {'kind': kind})})")
    rest = {"entity": "lt-1", "namespace": "home", "role": "temperature", "summary": "Cold", "response": "Turn the heat up"}
    assert sent == rest | {"severity": "severe"} | wrong
    back = f"alarmOf(draftOf({{id: 'a', version: 1, alarm: {json.dumps(sent)}}}, null))"
    assert js(back) == sent


@needs_node
def test_an_alarms_modes_and_back() -> None:
    sent = js(f"alarmOf({json.dumps(DRAFT | {'kind': 'below', 'modes': ['away']})})")
    assert sent["modes"] == ["away"]
    back = f"draftOf({{id: 'a', version: 1, alarm: {json.dumps(sent)}}}, null)"
    assert js(f"alarmOf({back})") == sent
    assert "modes" not in js(f"alarmOf({{...{back}, modes: []}})")  # every mode again
    for odd in ("away", [None, 3, "away"], {"a": 1}):  # a draft can say anything
        assert js(f"modesOf({json.dumps({'modes': odd})})") == (["away"] if isinstance(odd, list) else [])
    held = {"stage": "on", "status": "active", "suppressed": {"mode": "home", "since": "2026-12-20T08:00:00Z"}}
    assert js(f"saysStage({json.dumps(held)})") == "held back (home)"


@needs_node
def test_the_form_offers_a_things_own_modes_apart_from_its_sites() -> None:
    well = {"entity": "lt-gl12", "site": "field", "mode": "workover", "modes": ["producing", "workover"]}
    site = {"site": "field", "mode": "home", "modes": ["home", "shut"]}
    watches = [DRAFT | {"watch": None, "thing": {"entity": "lt-gl12"}}, DRAFT | {"watch": {"entity": "lt-gl12"}}]
    watches.append(DRAFT | {"watch": {"entity": "lt-casing"}, "thing": {"entity": "lt-gl12"}})
    ask = f"async id => id === 'lt-gl12' ? [{json.dumps(well)}] : []"
    for d in watches:
        assert js(f"ownModes({json.dumps(d)}, {ask})") == well | {"whose": None}
    assert js(f"ownModes({json.dumps(DRAFT)}, {ask})") is None
    above = well | {"name": "field/GL-12"}  # it has none itself, and goes by the well it is part of
    casing = {"watch": {"entity": "lt-casing"}, "thing": {"entity": "lt-casing", "namespace": "wells"}}
    near = js(f"ownModes({json.dumps(DRAFT | casing)}, async (id, space) => space === 'wells' ? [{json.dumps(above)}] : [])")
    assert near == above | {"whose": "field/GL-12"}
    room = DRAFT | {"thing": None, "watch": {"place": "ha_area=lake/nursery"}, "was": {"place": "ha_area=lake/nursery"}}
    of_it = js(f"ownModes({json.dumps(room)}, async id => id === 'ha_area=lake/nursery' ? [{json.dumps(above)}] : [])")
    assert of_it == near  # an alarm on a place goes by the place's own
    theirs = js(f"(globalThis.esc = String, modeField)({{}}, {json.dumps(site)}, {json.dumps(near)})")
    assert "Of GL-12" in theirs and "Its own" not in theirs and "GL-12 is in mode workover now" in theirs
    assert "Pick GL-12's or the site's, not both." in theirs

    lists = json.dumps([well["modes"], site["modes"]])
    assert js(f"pressed(['home'], 'producing', {lists})") == ["producing"]  # both would hold nothing back
    assert js(f"pressed(['producing'], 'workover', {lists})") == ["producing", "workover"]
    assert js(f"pressed(['producing', 'workover'], 'workover', {lists})") == ["producing"]
    form = js(f"(globalThis.esc = String, modeField)({{modes: ['producing']}}, {json.dumps(site)}, {json.dumps(well)})")
    assert "Its own" in form and "Of the whole site" in form and "It is in mode workover now. field is in mode home now." in form
    assert form.count("data-mode=") == 4 and form.count('aria-pressed="true"') == 1
    plain = js(f"(globalThis.esc = String, modeField)({{}}, {json.dumps(site)}, null)")
    assert plain.count("data-mode=") == 2 and "Its own" not in plain and "whole site" not in plain
    assert js("(globalThis.esc = String, modeField)({}, null, null)") == ""


@needs_node
def test_an_alarm_that_says_more_than_the_form_is_left_alone() -> None:
    for more in (
        {"limit": {"low": 1, "high": 2}},
        {"forecast": {"low": 1, "horizon": "6h", "window": "1h"}},
        {"limit": {"high": 1, "silent_after": "1h"}},
    ):
        alarm = {k: v for k, v in DOOR.items() if k != "limit"} | more
        assert js(f"draftOf({{id: 'a', version: 1, alarm: {json.dumps(alarm)}}}, null)") is None, more
    kept = DOOR | {"cause": "A latch", "where": {"platform": "zha"}, "class": "alarm"}
    assert js(f"alarmOf(draftOf({{id: 'a', version: 1, alarm: {json.dumps(kept)}}}, null))") == kept  # what it doesn't show stays
    unheld = DOOR | {"role": "level", "limit": {"high": 9, "on_delay": "10min", "holds": False}}  # leaving it out means true
    assert js(f"alarmOf(draftOf({{id: 'a', version: 1, alarm: {json.dumps(unheld)}}}, null))") == unheld
    assert D.alarm_of(D.draft_of({"id": "a", "version": 1, "alarm": unheld}, None) or {}) == unheld


JOINED = {
    "entity": "lt-1", "namespace": "home", "summary": "Cold", "severity": "severe",
    "conditions": {"all": [
        {"entity": "lt-1", "role": "door", "high": 0.5, "holds": True, "on_delay": "10min"},
        {"entity": "lt-2", "role": "temperature", "low": 32, "stale_after": "4h"},
        {"not": {"entity": "lt-3", "role": "switch", "high": 0.5, "holds": True}},
    ]},
}  # fmt: skip
SEEN = [{"name": "lake/Front door"}, {"name": "lake/Outside", "unit": "°F"}, {"name": "lake/Heat tape"}]


@needs_node
def test_several_conditions_and_back() -> None:
    door = {"watch": {"entity": "lt-1"}, "name": "Front door", "role": "door", "kind": "on", "lasting": "10min", "limit": ""}
    cold = {"watch": {"entity": "lt-2"}, "name": "Outside", "unit": "°F", "role": "temperature", "kind": "below", "limit": "32",
            "lasting": "0min", "stale": "4h"}  # fmt: skip
    tape = {"watch": {"entity": "lt-3"}, "name": "Heat tape", "role": "switch", "kind": "on", "lasting": "0min", "not": True}
    draft = DRAFT | {"response": "", "thing": {"entity": "lt-1", "namespace": "home"}} | door | {"more": [cold, tape]}
    assert js(f"alarmOf({json.dumps(draft)})") == JOINED
    got = f"draftOf({{id: 'a', version: 1, alarm: {json.dumps(JOINED)}, conditions: {json.dumps(SEEN)}}}, null)"
    assert js(f"alarmOf({got})") == JOINED
    words = "Front door open for 10 minutes and Outside below 32 °F, unless Heat tape on or open"
    assert js(f"[saysWhen({json.dumps(JOINED)}, '', {json.dumps(SEEN)}), autoSays({got})]") == [words, words]
    alone = js(f"(d => {{ d.more = []; return alarmOf(d); }})({got})")  # the others left out: an alarm on one reading again
    assert "conditions" not in alone and (alone["entity"], alone["role"]) == ("lt-1", "door")
    assert alone["limit"] == {"high": 0.5, "holds": True, "on_delay": "10min"}


@needs_node
@pytest.mark.parametrize("given", [
    {}, "x", 5, [], [None], {"all": "x"}, {"all": {}}, {"all": 5}, {"all": [None]}, {"any": [[]]}, {"not": None}, {"not": "x"},
    {"all": [{"not": [None]}, 3]}, {"all": [{"entity": 4, "low": "x"}]}, {"all": [{}, {"not": {}}]},
])  # fmt: skip
def test_a_draft_that_makes_no_sense_can_still_be_listed(given: Any) -> None:
    alarm = json.dumps({"stage": "draft", "summary": "x", "conditions": given})
    page = "globalThis.readings = async () => { throw new Error('no'); }"
    shown = f"(async () => {{ {page}; await namesOf({alarm}); return typeof saysWhen({alarm}); }})()"
    assert js(shown) == "string"
    assert js(f"draftOf({{id: 'a', version: 1, stage: 'draft', alarm: {alarm}}}, null)") is None


@needs_node
def test_one_alarm_that_cant_be_read_hides_no_other() -> None:
    odd = {"id": "a", "alarm": {"summary": {"toString": 1}, "conditions": {"all": [{"entity": "x", "low": {"toString": 1}}]}}}
    said = f"[titled({json.dumps(odd)}), readable(() => saysWhen({json.dumps(odd)}.alarm), UNREAD)]"
    assert js(said) == ["Unfinished: a", "Sigint has it, but this page can't read it"]
    gone = {"status": "review", "conditions": [{"entity": "lt-1", "role": "door"}]}  # Sigint reads none of its things
    assert js(f"[saysStage({json.dumps(gone)})]") == ["not watching"]
    gone["conditions"].append({"entity": "lt-2", "true": False})  # type: ignore[attr-defined]
    assert js(f"[saysStage({json.dumps(gone)})]") == ["partly watching"]


@needs_node
def test_a_condition_can_be_added_to_an_alarm_and_a_draft_may_lack_its_limit() -> None:
    placed = {k: v for k, v in DOOR.items() if k != "entity"} | {"place": "ha_area=lake/porch", "where": {"platform": "zha"}}
    more = [{"watch": {"entity": "lt-2"}, "name": "Out", "role": "temperature", "kind": "below", "limit": "", "lasting": "1h"}]
    got = js(f"(d => {{ d.more = {json.dumps(more)}; d.join = 'any'; return alarmOf(d); }})"
             f"(draftOf({{id: 'a', version: 1, alarm: {json.dumps(placed)}}}, null))")  # fmt: skip
    first, second = got["conditions"]["any"]
    assert (first["place"], first["where"], first["role"]) == ("ha_area=lake/porch", {"platform": "zha"}, "door")
    assert second == {"entity": "lt-2", "role": "temperature"} and got["place"] == "ha_area=lake/porch"
    assert not {"role", "where", "limit"} & set(got)
    kept = json.dumps(got | {"stage": "draft"})
    back = f"draftOf({{id: 'a', version: 1, stage: 'draft', alarm: {kept}}}, null)"
    assert js(f"(d => [d.more[0].kind, d.more[0].limit])({back})") == [None, ""]  # a person says which


@needs_node
@pytest.mark.parametrize("change", [
    {"all": [{"any": JOINED["conditions"]["all"]}, JOINED["conditions"]["all"][1]]},
    {"all": JOINED["conditions"]["all"], "on_delay": "5min"},
    {"not": JOINED["conditions"]["all"][0]},
    {"all": JOINED["conditions"]["all"][::-1]},
    {"all": [JOINED["conditions"]["all"][0], {"entity": "lt-2", "role": "temperature", "low": 1, "high": 9}]},
])  # fmt: skip
def test_conditions_that_say_more_than_the_form_are_left_alone(change: dict[str, Any]) -> None:
    alarm = json.dumps(JOINED | {"conditions": change})
    assert js(f"draftOf({{id: 'a', version: 1, alarm: {alarm}}}, null)") is None
    assert js(f"saysWhen({alarm}, '', [])")  # and it can still be read


@needs_node
def test_an_id_and_the_words() -> None:
    assert js('[idOf("Chalet: 10 °C, à l\'aube!"), idOf("°"), idOf("Cold", 2)]') == ["chalet-10-c-a-l-aube", "alarm", "cold-2"]
    assert js('idOf("The front door has been open for 30 minutes")') == "the-front-door-has-been-open-for-30"
    assert js(f"saysWhen({json.dumps(DOOR)})") == "Open for 10 minutes"
    assert js('saysWhen({limit: {low: 1, high: 3}}, "°F")') == "Below 1 °F or above 3 °F"


@needs_node
def test_an_alarm_is_never_on_without_who_hears_when_it_is_taken_away() -> None:
    def sent(refuse: str, status: int = 403) -> Any:
        return js(f"""(async () => {{
          const sent = [], call = async (a, id, f) => {{
            const what = (f.dry_run ? "check " : "") + a; sent.push(what);
            if (what === "{refuse}") throw Object.assign(new Error("no"), {{status: {status}}});
          }};
          try {{ await takeAway("door", {{version: 2}}, {json.dumps(RULE)}, call); }} catch (e) {{}}
          return sent;
        }})()""")

    assert sent("") == ["check save_recipient", "remove_alarm", "remove_recipient"]
    assert sent("check save_recipient") == ["check save_recipient"]  # not this person's to change
    assert sent("check save_recipient", 422) == sent("")  # a rule that reaches nobody any more can still go
    assert sent("remove_alarm") == ["check save_recipient", "remove_alarm"]


@needs_node
def test_the_forms_own_words_follow_a_change() -> None:
    made = {"limit": {"low": 40}, "summary": "Porch: below 40 °F", "role": "temperature"}
    got = f"draftOf({{id: 'a', version: 1, name: 'Porch', unit: '°F', alarm: {json.dumps(made)}}}, null)"
    assert js(f"(d => d.auto === d.summary)({got})")
    assert js(f"(d => quiet(d))({got})")  # nothing to do about it, so it can't be loud


@needs_node
def test_a_draft_is_kept_however_far_it_came() -> None:
    half = {
        "thing": {"entity": "lt-1"},
        "role": "temperature",
        "name": "Freezer",
        "kind": "below",
        "limit": "",
        "severity": "major",
    }
    assert js(f"alarmOf({json.dumps(half)})") == {"entity": "lt-1", "role": "temperature", "summary": "", "severity": "major"}
    kept = {"entity": "lt-1", "role": "temperature", "stage": "draft"}
    back = f"draftOf({{id: 'a', version: 1, stage: 'draft', name: 'Freezer', alarm: {json.dumps(kept)}}}, null)"
    assert js(f"(d => [d.kind ?? null, d.limit ?? null, d.stage, alarmOf(d).entity])({back})") == [None, None, "draft", "lt-1"]


@needs_node
def test_a_trial_that_goes_on_ends_a_week_later() -> None:
    ends = js(
        "[WEEK(), WEEK(Date.now() + 3 * 864e5), WEEK(Date.now() + 30 * 864e5)].map(t => (new Date(t) - Date.now()) / 864e5)"
    )
    assert [round(x) for x in ends] == [7, 10, 31] and ends[2] < 31
    assert js("saysStage({stage: 'trial', status: 'paused'})") == "trial paused"


def test_a_sentence_goes_to_seer(c: TestClient, owners: Owners) -> None:
    def act(**fields: Any) -> httpx.Response:
        return c.post("/api/act", json={"action": "draft_alarm", "fields": fields})

    owners.answers["POST", "seer/drafts/alarm"] = httpx.Response(200, json={"id": "door-open"})
    assert act(text="the front door is open").json() == {"id": "door-open"}
    assert owners.calls[-1] == ("POST", "seer/drafts/alarm", {}, {"text": "the front door is open"})
    assert owners.timeouts["seer/drafts/alarm"] == 150
    assert act(text=" ").status_code == 422
    owners.answers["POST", "seer/drafts/alarm"] = httpx.Response(503, json={"detail": "no model"})
    assert (act(text="x").status_code, act(text="x").json()["detail"]) == (502, "seer answered 503: no model")


def row(kind: str | None, limit: float | None, lasting: str | None, *missing: str, **more: Any) -> dict[str, Any]:
    reading = {"entity": "lt-1", "namespace": "home", "role": "temperature", "name": "lake/Porch", "unit": "°F", "steps": False}
    return {"reading": reading, "kind": kind, "limit": limit, "lasting": lasting, "not": False,
            "missing": [*missing], "guessed": []} | more  # fmt: skip


def seers(said: dict[str, Any], then: str = "null") -> Any:
    """What the form makes of Seer's answer, its marks, and ``then``."""
    page = {"alarm": {"id": "a", "version": 1}}
    said = {"id": "a", "text": "too warm", "alarm": {"stage": "draft"}, "missing": [], "guessed": []} | said
    return js(f"""(async () => {{
      globalThis.document = {{querySelectorAll: () => []}};
      globalThis.api = async p => p.startsWith("/api/alarms/") ? {json.dumps(page)} : {{site: "lake"}};
      const d = await fromSeer({json.dumps(said)});
      const marks = x => Object.keys(SEERS).filter(k => mark(x, k)).map(k => k + (mark(x, k).includes("guess") ? "?" : ""));
      return {{d, marks: [d, ...d.more].map(marks), then: {then}}};
    }})()""")


@needs_node
def test_seers_draft_opens_in_the_form_with_what_is_missing_marked() -> None:
    said = {"conditions": [row("above", None, "45min", "limit")], "missing": ["limit", "severity", "who"],
            "guessed": ["response"], "alarm": {"summary": "Porch warm", "response": "Open a window"}}  # fmt: skip
    set_both = 'settled(d, "severity"), settled(d, "response")'
    got = seers(said, f'({set_both}, [mark(d, "severity"), mark(d, "response"), alarmOf(d)])')
    d = got["d"]
    assert (d["kind"], d["limit"], d["lasting"], d["severity"]) == ("above", "", "45min", None)
    assert (d["name"], d["site"]) == ("Porch", "lake")
    assert (d["id"], d["version"], d["stage"]) == ("a", 1, "draft")  # finishing it changes the same draft
    assert got["marks"] == [["limit", "response?", "severity"]]
    assert got["then"] == ["", "", {"entity": "lt-1", "namespace": "home", "role": "temperature", "summary": "Porch warm",
                                    "response": "Open a window", "severity": None}]  # fmt: skip


@needs_node
def test_each_of_seers_conditions_keeps_its_own_words_and_marks() -> None:
    rows = [row("on", None, "10min"), row("above", None, "30min", "limit"), row("above", 5, None, "minutes", **{"not": True})]
    got = seers({"conditions": rows, "missing": ["limit", "minutes"], "alarm": {"conditions": {"any": []}}},
                "(d.more[0].limit = 90, alarmOf(d).conditions)")  # fmt: skip
    assert got["marks"] == [[], ["limit"], ["lasting"]]
    at = {"entity": "lt-1", "role": "temperature"}
    assert got["then"] == {"any": [at | {"high": 0.5, "on_delay": "10min", "holds": True}, at | {"high": 90, "on_delay": "30min"},
                                   {"not": at | {"high": 5}}]}  # fmt: skip


@needs_node
def test_what_seer_found_nothing_to_watch_for_starts_at_the_first_step() -> None:
    d = seers({"id": None, "conditions": [row("above", 200, None, "reading", "minutes", reading=None)]})["d"]
    assert "id" not in d and "role" not in d and "thing" not in d
    assert (d["kind"], d["limit"], d["lasting"]) == ("above", 200, "0min")
    for kind in ("silent", "falling"):  # these can't be at once
        assert seers({"id": None, "conditions": [row(kind, None, None, reading=None)]})["d"]["lasting"] == "6h"


@needs_node
def test_no_side_of_a_limit_is_saved_before_a_person_says_which() -> None:
    d = DRAFT | {"kind": None, "limit": "40"}
    assert "limit" not in js(f"alarmOf({json.dumps(d)})")
    two = d | {"watch": {"entity": "lt-1"}, "more": [{"watch": {"entity": "lt-2"}, "role": "door", "kind": None, "limit": "4"}]}
    assert js(f"alarmOf({json.dumps(two)}).conditions") == {"all": [{"entity": "lt-1", "role": "temperature"},
                                                                    {"entity": "lt-2", "role": "door"}]}  # fmt: skip


@needs_node
@pytest.mark.parametrize("kind", ["below", "above", "falling", "rising", "on", "off", "silent"])
def test_there_and_back_between_a_number_and_on_or_off_changes_nothing(kind: str) -> None:
    twice = "(d => { flipped(d, null); const there = d.kind; flipped(d, 'on'); return [there, d.kind]; })"
    there = js(f"{twice}({{kind: '{kind}'}})")
    assert there == ["silent" if kind == "silent" else None, kind]


def through_the_form(alarm: dict[str, Any], steps: str) -> Any:
    """What the form makes of ``alarm`` after ``steps``: ``flip()`` taps the link under the kinds, ``pick(kind)`` a kind,
    and ``cond()`` opens its first extra condition, where ``flip()`` taps the link there."""
    kept = {"id": "a", "version": 1, "stage": "active", "name": "Freezer", "alarm": alarm}
    return js(f"""(async () => {{
      const els = {{}}, by = id => els[id] ||= {{dataset: {{}}, classList: {{toggle() {{}}}}}};
      Object.assign(globalThis, {{main: {{querySelectorAll: () => []}}, document: {{getElementById: by}}, location: {{}},
        sessionStorage: {{setItem() {{}}, removeItem() {{}}}}, api: () => new Promise(() => {{}})}});
      globalThis.esc = String; showModes = () => {{}}; showPace = () => {{}}; next = () => {{}};
      const d = draft = draftOf({json.dumps(kept)}, null), form = () => sayWhat(d, () => true);
      makeAlarm = form; await form();
      const flip = async () => {{ by("flip").onclick({{preventDefault() {{}}}}); }};
      const pick = async kind => {{ d.kind = kind; await form(); }}, cond = () => {{ d.on = 0; sayCond(d); }};
      {steps}
      return alarmOf(d);
    }})()""")


FALLING = {"entity": "lt-1", "namespace": "home", "role": "temperature", "forecast": {"low": 77, "horizon": "36h"},
           "summary": "x", "severity": "major"}  # fmt: skip
THERE_AND_BACK = ["await flip(); await flip();", "await pick('silent'); await pick('falling');",
                  "await pick('above'); await pick('silent'); await pick('falling');"]  # fmt: skip


@needs_node
@pytest.mark.parametrize("steps", THERE_AND_BACK)
def test_the_form_gives_back_the_time_it_had(steps: str) -> None:
    assert through_the_form(FALLING, steps)["forecast"] == {"low": 77, "horizon": "36h"}


@needs_node
def test_a_door_made_a_number_no_longer_says_it_holds() -> None:
    door = DOOR | {"entity": "lt-1"}
    assert "holds" not in through_the_form(door, "await flip(); await pick('above'); d.limit = '9';")["limit"]
    assert through_the_form(door, "await flip(); await flip();")["limit"] == door["limit"]


@needs_node
@pytest.mark.parametrize("one", [{"high": 9, "holds": True}, {"low": 9, "holds": False}, {"high": 0.5, "holds": True}])
def test_a_condition_there_and_back_is_as_it_was(one: dict[str, Any]) -> None:
    more = {"entity": "lt-2", "role": "level"} | one
    alarm = {k: v for k, v in DOOR.items() if k not in ("limit", "role", "entity")}
    alarm["conditions"] = {"all": [{"entity": "lt-1", "role": "temperature", "high": 10, "on_delay": "10min"}, more]}
    assert through_the_form(alarm, "cond(); await flip(); await flip();")["conditions"] == alarm["conditions"]


def graph(root: tuple[str, str, str], up: Any = None, parts: tuple[Any, ...] = ()) -> httpx.Response:
    """Lattice's answer about what a thing is part of, and what is part of it."""
    near = [*([up] if up else []), *parts]
    rel = ([(root, up)] if up else []) + [(p, root) for p in parts]
    return httpx.Response(200, json={
        "root": root[0], "entities": [{"id": i, "kind": k, "name": x} for i, k, x in (root, *near)],
        "relations": [{"from_entity": a[0], "to_entity": b[0], "type": "part_of"} for a, b in rel],
    })  # fmt: skip


def test_each_thing_is_listed_once_and_no_place(owners: Owners) -> None:
    """A person picks a thing, never one of two rows that are the same lamp to them (areed145/conn)."""
    lamp, bulb = ("d1", "device", "lake/Desk Lamp"), ("e1", "entity", "lake/Desk Lamp")
    room, floor = ("a1", "area", "lake/Desk"), ("f1", "floor", "lake/Desk floor")
    box, temp = ("d2", "device", "lake/Desk Box"), ("e2", "entity", "lake/Desk Box · Temperature")
    loose, lone = ("e3", "entity", "lake/Desk count"), ("d3", "device", "lake/Desk Fan")
    rows = [{"id": i, "kind": k, "name": x} for i, k, x in (floor, room, lamp, bulb, temp, loose, lone)]
    at = "lattice/api/ns/home/entities"
    owners.answers["GET", at] = httpx.Response(200, json={"entities": rows})
    owners.answers["GET", "lattice/api/ns/wells/entities"] = httpx.Response(200, json={"entities": []})
    for got in (graph(lamp, parts=(bulb,)), graph(bulb, lamp), graph(floor, parts=(room,)), graph(box, parts=(temp,)),
                graph(temp, box), graph(loose)):  # fmt: skip
        owners.answers["GET", f"{at}/{got.json()['root']}/neighbors"] = got
    # Lattice has no answer about the fan: it is listed all the same
    near = {n: {"url": f"http://{n}"} for n in ("lattice", "sigint")}
    cfg = Config.model_validate({"neighbors": near, "watch": ["device", "entity"]})
    c = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(owners)))))
    got = c.get("/api/things?q=desk").json()
    assert {(r["id"], tuple(r["has"])) for r in got} == {("d1", ()), ("d2", ("Temperature",)), ("d3", ()), ("e3", ())}


@pytest.mark.parametrize("devices", [0, 1])
def test_a_site_with_nothing_of_the_kinds_to_watch_has_all_of_its_things(owners: Owners, devices: int) -> None:
    """The homes' kinds left a field and an airport with nothing to find (#307)."""
    near = {n: {"url": f"http://{n}"} for n in ("lattice", "sigint")}
    cfg = Config.model_validate({"neighbors": near, "watch": ["device", "entity"]})
    well, room = {"id": "w1", "kind": "well", "name": "field/NCS-1"}, {"id": "a1", "kind": "area", "name": "lake/NCS room"}

    def lattice(r: httpx.Request) -> httpx.Response:
        kind, wells = r.url.params.get("kind"), "/wells/" in r.url.path
        if kind and r.url.path.endswith("/entities"):  # the home has devices, though none that this search finds
            some = kind == "device" and (not wells or devices)
            return httpx.Response(200, json={"entities": [{"id": "d9", "kind": "device", "name": "Box"}] if some else []})
        if r.url.path.endswith("/entities"):
            return httpx.Response(200, json={"entities": [well if wells else room]})
        return owners(r)

    c = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(lattice)))))
    assert [r["id"] for r in c.get("/api/things?q=ncs").json()] == ([] if devices else ["w1"])


def test_how_often_sigint_looks(c: TestClient, owners: Owners) -> None:
    owners.answers["GET", "sigint/ops/scheduler"] = httpx.Response(200, json={"scheduler": "running", "every": "5min"})
    assert c.get("/api/pace").json() == {"every": "5min"}
    for off in (b"null", b'{"scheduler": "off", "every": "5min"}'):
        owners.answers["GET", "sigint/ops/scheduler"] = httpx.Response(200, content=off)
        assert c.get("/api/pace").json() == {"every": None}


@needs_node
def test_an_alarm_is_on_the_reading_that_was_picked() -> None:
    """Of a thing with two temperatures, "temperature" is whichever comes first, and another sensor could take its place."""
    got = js("""(async () => {
      const asked = [], fridge = {role: "temperature", tag: "s.fridge", now: 38, unit: "F"};
      const both = [fridge, {...fridge, role: "freezer", tag: "s.freezer"}];
      const own = {entity: "e2", name: "lake/Box · Freezer", namespace: "home", readings: [{...both[1], role: "temperature"}]};
      const whole = {entity: "d1", name: "lake/Box", namespace: "home", tag_scheme: "ha", readings: both};
      const buttons = [0, 1].map(i => ({dataset: {i}}));
      Object.assign(globalThis, {location: {hash: "#/make/thing"}, esc: String, sessionStorage: {setItem() {}}});
      globalThis.api = async p => {
        const e = new URLSearchParams(p.split("?")[1]).get("entity"); asked.push(e); return e === "ha=s.freezer" ? own : whole; };
      const d = {};
      await readingsOf(d, {id: "d1", name: "lake/Box"}, {querySelectorAll: () => buttons}, () => true);
      await buttons[1].onclick();
      return [asked, alarmOf({...d, limit: 10}).entity, d.role, d.name, location.hash];
    })()""")
    assert got == [["d1", "ha=s.freezer"], "e2", "temperature", "Box · Freezer", "#/make/what"]


@needs_node
def test_the_form_in_a_persons_words() -> None:
    row = {"name": "lake/Bedroom Sensor", "kind": "device", "has": ["Occupancy", "Temperature"]}
    assert js(f"aboutOf({json.dumps(row)})") == "lake · Occupancy, Temperature"
    assert js('aboutOf({name: "Pad 4", kind: "well"})') == "well"
    lamp, lights = {"name": "Office Desk Lamp", "role": "office_desk_lamp"}, {"name": "Kitchen Sensor", "role": "kitchen_lights"}
    assert js(f"[nameOf({json.dumps(lamp)}), nameOf({json.dumps(lights)})]") == [
        "Office Desk Lamp",
        "Kitchen Sensor kitchen lights",
    ]
    # nothing read yet: on or off, unless it has a unit
    given = [{"steps": None}, {"steps": None, "unit": "°F"}, {"steps": False}, {"steps": True}]
    assert js(f"{json.dumps(given)}.map(r => isSwitch(r))") == [True, False, False, True]
    assert js("isSwitch({steps: null}, 'no historian')") is False
    assert js('[saysPace("5min"), saysPace("1h")].map(s => s.match(/up to (.*?) later/)[1])') == ["5 minutes", "1 hour"]


@needs_node
def test_a_text_the_form_wrote_before_it_named_the_reading_still_follows() -> None:
    alarm = {
        "entity": "lt-1",
        "role": "temperature",
        "limit": {"low": 60},
        "severity": "major",
        "summary": "Bedroom: below 60 °F",
    }
    got = {"id": "a", "version": 1, "name": "lake/Bedroom", "unit": "°F", "alarm": alarm}
    words = js(f"(d => {{ d.limit = 55; reword(d); return d.summary; }})(draftOf({json.dumps(got)}, null))")
    assert words == "Bedroom temperature: below 55 °F"


FORM = """
  const all = {};  // the page: main's fields by id, and the list's buttons
  const box = id => ({id, value: "", dataset: {}, focus() {}, buttons: [],
    set innerHTML(h) {
    this.buttons = [...h.matchAll(/data-i="(\\d+)"/g)].map(m => ({dataset: {i: m[1]}}));
    }, querySelectorAll() { return this.buttons; }});
  Object.assign(globalThis, {esc: String, toast() {}, sessionStorage: {setItem() {}}, location: {hash: "#/make/also"},
    document: {getElementById: id => all[id] ??= box(id)},
    main: {set innerHTML(h) { for (const k in all) delete all[k]; all.q = Object.assign(box("q"), {value: d.q});
    }, querySelectorAll: () => []}});
  const waiting = [], land = async () => { waiting.shift()(); await new Promise(ok => setTimeout(ok, 5)); };
  globalThis.api = path => {
    const q = new URLSearchParams(path.split("?")[1]);
    if (path.startsWith("/api/things"))
      return Promise.resolve(["a", "b"].map(id => ({id, name: "lake/" + id, namespace: "home", kind: "device"})));
    const id = q.get("entity").replace("ha=s.", ""), tags = id === "a" && MANY ? ["a", "c"] : [id];
    const v = {entity: id, name: "lake/" + id, namespace: "home", tag_scheme: "ha",
      readings: tags.map(t => ({role: "temperature", tag: "s." + t, now: 38, unit: "F"}))};
    return new Promise(ok => waiting.push(() => ok(v)));
  };
  const d = {was: {namespace: "home"}, q: "lake", watch: {entity: "freezer"}, name: "Freezer", to: "owner"};
  const open = async at => { location.hash = at; const mine = ++turn; await pickThing(d, () => mine === turn); };
  const tap = i => { all.found.buttons[i].onclick(); };
"""


def picking(steps: str, many: bool = False) -> Any:
    """What the draft watches after these steps on the page where a reading is picked."""
    return js(
        "(async () => {"
        + FORM.replace("MANY", str(many).lower())
        + steps
        + "return [d.name, d.watch.entity, d.to, d.adding ? d.adding.name : null, location.hash]; })()"
    )


@needs_node
@pytest.mark.parametrize("to", ["#/make/what", "#/alarms"])
@pytest.mark.parametrize("answered", [0, 1])
def test_leaving_while_a_reading_is_looked_up_changes_nothing(to: str, answered: int) -> None:
    steps = f"""await open("#/make/also"); tap(0); if ({answered}) await land();
      location.hash = "{to}"; while (waiting.length) await land();"""
    assert picking(steps) == ["Freezer", "freezer", "owner", None, to]


@needs_node
@pytest.mark.parametrize("answered", [0, 1])
def test_a_late_answer_doesnt_win_after_coming_back(answered: int) -> None:
    steps = f"""await open("#/make/also"); tap(0); if ({answered}) await land();
      location.hash = "#/alarms"; await open("#/make/also"); tap(1); while (waiting.length) await land();"""
    assert picking(steps) == ["Freezer", "freezer", "owner", "b", "#/make/cond"]


@needs_node
def test_a_second_tap_on_a_reading_adds_one_condition() -> None:
    steps = """await open("#/make/also"); tap(0); await land(); tap(0); tap(0); while (waiting.length) await land();"""
    assert picking(steps, many=True) == ["Freezer", "freezer", "owner", "a", "#/make/cond"]


@needs_node
@pytest.mark.parametrize("kind", ["falling", "rising"])
def test_a_draft_keeps_which_way_it_goes_before_it_has_a_limit(kind: str) -> None:
    d = json.dumps(DRAFT | {"kind": kind, "limit": "", "lasting": "6h"})
    back = f"draftOf({{id: 'a', version: 1, stage: 'draft', name: 'Freezer', alarm: {{...alarmOf({d}), stage: 'draft'}}}}, null)"
    assert js(f"(x => [x.kind, x.limit, x.lasting])({back})") == [kind, "", "6h"]
    assert js(f"saysWhen(alarmOf({d}))") == ""


def saved_while(then: str) -> Any:
    """What the page does when a save ends after ``then``, with the person somewhere else by now."""
    return js(f"""(async () => {{
      const did = [], store = {{}}; let end;
      Object.assign(globalThis, {{location: {{hash: "#/make/try"}}, route: () => did.push("route " + location.hash),
        toast: m => did.push(m), main: {{querySelectorAll: () => []}}, document: {{getElementById: () => null}},
        sessionStorage: {{setItem: (k, v) => store[k] = v, removeItem: k => delete store[k]}}}});
      globalThis.api = (path, o) => JSON.parse(o.body).step === "check" ? Promise.resolve({{lost: "", draft: {{}}}})
        : new Promise((ok, no) => end = {{ok, no}});
      const d = draft = {json.dumps(DRAFT | {"kind": "below", "id": "cold", "version": 1, "to": None})};
      const tick = () => new Promise(r => setTimeout(r, 2));
      const saved = save(d, "draft", () => false); await tick();
      {then}
      await saved; return [did, location.hash, draft && draft.summary, !!store["alarm-draft"]];
    }})()""")  # fmt: skip


@needs_node
def test_the_alarms_own_page_shows_a_save_that_ends_there() -> None:
    did, *_ = saved_while('location.hash = "#/alarm/cold"; end.ok({draft: {}, id: "cold", saved: {}});')
    assert did == ["Draft saved", "route #/alarm/cold"]
    assert saved_while('location.hash = "#/case/7"; end.ok({draft: {}, id: "cold", saved: {}});')[0] == ["Draft saved"]


@needs_node
def test_an_alarm_started_while_another_is_saved_stays() -> None:
    new = 'draft = {summary: "New"}; keep(); location.hash = "#/make/thing"; '
    want = ["#/make/thing", "New", True]
    assert saved_while(new + "end.ok({draft: {}, id: 'cold', saved: {}});") == [["Draft saved", "route #/make/thing"], *want]
    got = saved_while(new + 'end.no(Object.assign(new Error("Too low"), {status: 422}));')
    assert got == [["Cold: Too low", "route #/make/thing"], *want]


def test_a_rule_left_behind_can_be_read(c: TestClient, owners: Owners) -> None:
    assert c.get("/api/alarms/door-open/rule").json() == {"rule": RULE}
    assert c.get("/api/alarms/gone/rule").json() == {"rule": None}
    owners.answers["GET", "dispatch/api/recipients/gone"] = httpx.Response(500)
    assert c.get("/api/alarms/gone/rule").status_code == 502


NEW_NAME = {"entity": "lt-1", "role": "door", "summary": "Open", "limit": {"high": 0.5, "holds": True},
            "consequence_level": "severe"}  # fmt: skip


def test_how_bad_it_is_reads_under_either_name_in_the_terminal() -> None:
    for more in ({}, {"severity": "severe"}):  # Sigint sends both until nothing reads the old one (areed145/relay#403)
        d = D.draft_of({"id": "a", "version": 1, "name": "Door", "alarm": NEW_NAME | more}, None)
        assert d and d["severity"] == "severe" and D.alarm_of(d)["severity"] == "severe"


@needs_node
def test_how_bad_it_is_reads_under_either_name_on_the_phone() -> None:
    for more in ({}, {"severity": "severe"}):
        got = js(f"draftOf({{id: 'a', version: 1, name: 'Door', alarm: {json.dumps(NEW_NAME | more)}}}, null)")
        assert got["severity"] == "severe"
    seer = seers({"conditions": [row("above", 90, "45min")], "missing": ["consequence_level"], "alarm": {"summary": "Warm"}})
    assert "severity" in seer["marks"][0]
    seer = seers({"conditions": [row("above", 90, "45min")], "alarm": {"summary": "Warm", "consequence_level": "minor"}})
    assert seer["d"]["severity"] == "minor"
