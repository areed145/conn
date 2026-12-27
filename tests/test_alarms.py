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
    assert c.get("/api/alarms/door-open").json() == {"alarm": KEPT, "rule": RULE, "errors": {}}
    assert c.get("/api/alarms/gone").status_code == 404
    owners.answers["GET", "dispatch/api/recipients/door-open"] = httpx.Response(404, json={"detail": "no rule"})
    assert c.get("/api/alarms/door-open").json() == {"alarm": KEPT, "rule": None, "errors": {}}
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


def turned_on(draft: dict[str, Any], refuse: dict[str, int], stage: str = "on") -> tuple[Any, list[str]]:
    """What turning a draft on sends, when the calls named in ``refuse`` are refused."""
    got = js(f"""(async () => {{
      const sent = [], refuse = {json.dumps(refuse)}; let rule = null;
      const look = async path => ({{alarm: {{version: {json.dumps(draft.get("version"))}}}, rule: rule && {{rule, version: 7}}}});
      const call = async (action, id, f) => {{
        const what = `${{f.dry_run ? "check " : ""}}${{action}} ${{id}}${{f.version == null ? "" : " @" + f.version}}`;
        sent.push(what);
        if (refuse[what]) throw Object.assign(new Error("no"), {{status: refuse[what]}});
        if (what.startsWith("save_recipient")) rule = f.rule;
        return {{changed: true, version: 7}};
      }};
      let id = null; const d = {json.dumps(draft)};
      try {{ id = (await turnOn(d, call, "{stage}", look)).id; }}
      catch (e) {{ id = {{unknown: !!e.unknown, rule: d.ruleVersion ?? null}}; }}
      return [id, sent];
    }})()""")
    return got[0], got[1]


@needs_node
def test_nothing_is_on_until_the_right_people_hear() -> None:
    new = DRAFT | {"kind": "below"}
    checks = ["check save_recipient cold", "check save_alarm cold"]
    assert turned_on(new, {}) == ("cold", [*checks, "save_recipient cold", "save_alarm cold"])
    # another alarm has that id: this one gets the next
    want = [*checks, "check save_recipient cold-2", "check save_alarm cold-2", "save_recipient cold-2", "save_alarm cold-2"]
    assert turned_on(new, {"check save_alarm cold": 409}) == ("cold-2", want)
    no = {"unknown": False, "rule": None}
    assert turned_on(new, {"check save_alarm cold": 422}) == (no, checks)
    # Sigint refuses after all: nobody is named for an alarm that isn't there
    tried = [*checks, "save_recipient cold", "save_alarm cold"]
    assert turned_on(new, {"save_alarm cold": 422}) == (no, [*tried, "remove_recipient cold @7"])
    # it didn't answer, so the alarm may be on: then they have to stay
    assert turned_on(new, {"save_alarm cold": 502}) == ({"unknown": True, "rule": 7}, tried)
    assert turned_on(new, {"save_recipient cold": 502}) == ({"unknown": True, "rule": None}, tried[:3])
    old = new | {"id": "door", "version": 2, "ruleVersion": 1, "wasRule": RULE["rule"]}
    got, sent = turned_on(old, {"save_alarm door @2": 409})
    assert sent[2:] == ["save_recipient door @1", "save_alarm door @2", "save_recipient door @7"]
    assert got["rule"] == 7  # the version who hears is at now, for the next try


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
    # nobody is named yet, so Dispatch isn't asked
    assert turned_on(half, {}, "draft") == ("freezer", ["check save_alarm freezer", "save_alarm freezer"])
    # whoever was named reaches nobody now: the draft is kept without them
    whole = DRAFT | {"kind": "below"}
    for status in (403, 422):  # or this person may not say who hears
        got = turned_on(whole, {"check save_recipient cold": status}, "draft")
        assert got == ("cold", ["check save_recipient cold", "check save_alarm cold", "save_alarm cold"])
    kept = {"entity": "lt-1", "role": "temperature", "stage": "draft"}
    # the form's own words follow the limit, though nobody went back to them
    own = whole | {"name": "Freezer", "unit": "°F", "limit": "20", "summary": "Freezer: below 40", "auto": "Freezer: below 40"}
    said = js(
        f"(async () => {{ const d = {json.dumps(own)}; await turnOn(d, async () => ({{}}), 'draft'); return d.summary; }})()"
    )
    assert said == "Freezer temperature: below 20 °F for 30 minutes"
    # with its text cleared, a list calls it by its thing
    bare = own | {"summary": ""}
    sent = f"""(async () => {{
      let a; await turnOn({json.dumps(bare)}, async (_, i, f) => {{ a = f.alarm || a; return {{}}; }}, "draft"); return a.summary;
    }})()"""
    assert js(sent) == "Freezer"
    # with nothing to do yet it isn't quiet by choice
    told = f"""(async () => {{
      let r;
      await turnOn({json.dumps(whole | {"response": ""})}, async (a, i, f) => {{ r = f.rule || r; return {{}}; }}, "draft");
      return r;
    }})()"""
    assert js(told)["quiet"] is False
    back = f"draftOf({{id: 'a', version: 1, stage: 'draft', name: 'Freezer', alarm: {json.dumps(kept)}}}, null)"
    assert js(f"(d => [d.kind ?? null, d.limit ?? null, d.stage, alarmOf(d).entity])({back})") == [None, None, "draft", "lt-1"]


@needs_node
def test_a_trial_keeps_who_would_hear_and_is_the_same_when_sent_again() -> None:
    d = json.dumps(DRAFT | {"kind": "below"})
    got = js(f"""(async () => {{
      const sent = [], d = {d};
      const call = async (a, id, f) => {{ if (!f.dry_run) sent.push(f.alarm || f.rule); return {{version: 1}}; }};
      await turnOn(d, call, "trial"); await turnOn(d, call, "trial"); await turnOn(d, call, "on");
      return [sent, (new Date(sent[1].trial_until) - Date.now()) / 864e5];
    }})()""")
    (rule, trial, _, again, _, on), days = got
    assert rule["to"] == "owner" and trial["stage"] == "trial" and trial == again and 6.9 < days <= 7
    ends = js(
        "[WEEK(), WEEK(Date.now() + 3 * 864e5), WEEK(Date.now() + 30 * 864e5)].map(t => (new Date(t) - Date.now()) / 864e5)"
    )
    assert [round(x) for x in ends] == [7, 10, 31] and ends[2] < 31
    assert js("saysStage({stage: 'trial', status: 'paused'})") == "trial paused"
    assert "stage" not in on and "trial_until" not in on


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


OWNERS = """
  // Sigint and Dispatch as they keep an alarm and its rule: the same again changes nothing
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const fail = (status, m = "no") => Object.assign(new Error(m), {status});
  const kept = {alarm: {}, rule: {}}, last = {}, sent = [], lose = [], refuse = [], late = [];
  const current = (what, id, version) => {
    const old = kept[what][id];
    if ((old ? old.version : null) !== (version ?? null)) throw fail(409, old ? "say which version" : "gone");
  };
  const put = (what, id, key, f) => {
    const old = kept[what][id], one = f[key], changed = !old || !same(old[key], one);
    if (changed) current(what, id, f.version);
    if (f.dry_run) return {changed, version: old ? old.version : null};
    if (changed) kept[what][id] = {[key]: JSON.parse(JSON.stringify(one)), version: last[what + id] = (last[what + id] || 0) + 1};
    return {changed, version: kept[what][id].version};
  };
  const taken = (list, name) => list.includes(name) && list.splice(list.indexOf(name), 1);
  const call = async (action, id, f) => {
    const name = `${f.dry_run ? "check " : ""}${action}`, [verb, on] = action.split("_"), what = on === "alarm" ? on : "rule";
    if (!f.dry_run) sent.push(name);
    if (name === "check save_alarm" && late.length) late.shift()();  // Sigint was still at it, and this one waited
    if (taken(refuse, name)) throw fail(422, "refused");
    if (taken(late.names ||= [], name)) { late.push(() => put(what, id, what, f)); throw fail(502, "lost"); }
    if (taken(late.never ||= [], name)) throw fail(502, "lost");
    let got = {};
    if (verb === "save") got = put(what, id, what, f);
    else { if (!kept[what][id]) throw fail(404); current(what, id, f.version); delete kept[what][id]; }
    if (taken(lose, name)) throw fail(502, "lost");
    return got;
  };
  const look = async path => {
    const [, , , id, rule] = path.split("/");
    if (rule) return {rule: kept.rule[id] || null};
    if (!kept.alarm[id]) throw fail(404);
    return {alarm: kept.alarm[id], rule: kept.rule[id] || null, errors: {}};
  };
  const go = async (d, stage = "on") => {
    try { return (await turnOn(d, call, stage, look)).id; } catch (e) { return e.unknown ? "unknown" : e.message; }
  };
  const hears = id => kept.rule[id] ? kept.rule[id].rule.to : null, reload = d => JSON.parse(JSON.stringify(d));
"""


def saving(then: str) -> Any:
    return js(f"(async () => {{ {OWNERS} const d = {json.dumps(DRAFT | {'kind': 'below'})}; {then} }})()")


OLD = """
  put("alarm", "cold", "alarm", {alarm: {summary: "Cold"}});
  put("rule", "cold", "rule", {rule: {trigger: "t", to: "ben", quiet: false}});
  Object.assign(d, {id: "cold", version: 1, ruleVersion: 1, wasRule: kept.rule.cold.rule, was: {entity: "lt-1"}, stage: "on"});
"""


@needs_node
@pytest.mark.parametrize("before", ["", OLD])
@pytest.mark.parametrize("lost", ["save_alarm", "save_recipient"])
def test_a_save_whose_answer_was_lost_can_be_changed_and_saved_again(before: str, lost: str) -> None:
    then = f"""{before} lose.push("{lost}"); const first = await go(d); d.limit = "40"; d.to = "kate";
      return [first, await go(reload(d)), kept.alarm.cold.alarm.limit.low, hears("cold")];"""
    assert saving(then) == ["unknown", "cold", 40, "kate"]


@needs_node
def test_nobody_elses_change_is_lost_after_an_unanswered_save() -> None:
    then = f"""{OLD} lose.push("save_alarm"); await go(d);
      kept.alarm.cold = {{version: 9, alarm: {{summary: "Someone else's"}}}}; d.limit = "40"; sent.length = 0;
      return [await go(d), await go(d), kept.alarm.cold.alarm.summary, sent];"""
    assert saving(then) == ["unknown", "unknown", "Someone else's", []]


@needs_node
@pytest.mark.parametrize("refused", ["save_alarm", "check save_recipient"])
@pytest.mark.parametrize(("before", "hears"), [("", None), (OLD, "ben")])
def test_a_refusal_after_an_unanswered_save_puts_who_hears_back(refused: str, before: str, hears: str | None) -> None:
    # Sigint never got the first one, so the alarm is as it was
    then = f"""{before} late.never = ["save_alarm"]; const first = await go(d);
      refuse.push("{refused}"); const second = await go(d), then = hears("cold");
      return [first, second, then, await go(d), hears("cold")];"""
    assert saving(then) == ["unknown", "refused", hears, "cold", "owner"]


@needs_node
def test_a_refusal_leaves_who_hears_about_an_alarm_that_did_arrive() -> None:
    then = """lose.push("save_alarm"); await go(d); refuse.push("save_alarm"); d.limit = "40"; d.to = "kate";
      return [await go(d), hears("cold"), kept.alarm.cold.alarm.limit.low];"""
    assert saving(then) == ["refused", "owner", 45]


@needs_node
@pytest.mark.parametrize("before", ["", OLD])
@pytest.mark.parametrize("refused", ["", "check save_recipient", "save_alarm"])
def test_a_save_that_arrives_late_keeps_who_hears_about_it(before: str, refused: str) -> None:
    then = f"""{before} late.names = ["save_alarm"]; const first = await go(d);
      d.limit = "40"; d.to = "kate"; if ("{refused}") refuse.push("{refused}");
      return [first, await go(d), kept.alarm.cold.alarm.limit.low, hears("cold")];"""
    assert saving(then) == ["unknown", *(["refused", 45, "owner"] if refused else ["cold", 40, "kate"])]


@needs_node
@pytest.mark.parametrize("before", ["", OLD])
def test_one_that_arrives_between_the_check_and_the_save_is_found_too(before: str) -> None:
    then = f"""{before} late.names = ["save_alarm"]; await go(d); const land = late.shift(); d.limit = "40"; d.to = "kate";
      const real = call; let n = 0;
      const slow = async (a, id, f) => {{ if (a === "save_alarm" && !f.dry_run && !n++) land(); return real(a, id, f); }};
      return [(await turnOn(d, slow, "on", look)).id, kept.alarm.cold.alarm.limit.low, hears("cold")];"""
    assert saving(then) == ["cold", 40, "kate"]


@needs_node
def test_the_first_of_two_unanswered_saves_can_be_the_one_that_arrived() -> None:
    then = """late.names = ["save_alarm"]; await go(d); const land = late.shift(); d.limit = "42"; late.never = ["save_alarm"];
      await go(d); land(); d.limit = "40"; return [await go(d), kept.alarm.cold.alarm.limit.low];"""
    assert saving(then) == ["cold", 40]


@needs_node
@pytest.mark.parametrize("first", ["", "late.never = ['save_alarm']; await go(d); "])
@pytest.mark.parametrize(("before", "back"), [("", "remove_recipient"), (OLD, "save_recipient")])
def test_a_put_back_whose_answer_was_lost_can_be_saved_again(first: str, before: str, back: str) -> None:
    # the second time that who hears is written is the one that puts it back
    then = f"""{before} {first} const real = call; let n = 0;
      const cut = async (a, id, f) => {{
        const got = await real(a, id, f);
        if (!f.dry_run && a === "{back}" && ++n === (a === "remove_recipient" ? 1 : 2)) throw fail(502);
        return got;
      }};
      refuse.push("save_alarm"); let why = ""; try {{ await turnOn(d, cut, "on", look); }} catch (e) {{ why = e.message; }}
      return [why.includes("couldn't be put back"), await go(reload(d)), hears("cold")];"""
    assert saving(then) == [True, "cold", "owner"]


@needs_node
@pytest.mark.parametrize("before", ["", OLD])
@pytest.mark.parametrize("cut", ["late.never = ['save_recipient'];", "refuse.push('save_alarm'); lose.push('remove_recipient');"])
def test_who_hears_about_an_alarm_that_somebody_else_made_or_changed_is_left_alone(before: str, cut: str) -> None:
    # it even says the same about who hears
    then = f"""{before} d.to = "kate"; {cut} await go(d); const now = kept.rule.cold, was = kept.alarm.cold;
      put("alarm", "cold", "alarm", {{alarm: {{summary: "Theirs"}}, version: was && was.version}});
      put("rule", "cold", "rule", {{rule: {{trigger: "t", to: "kate", quiet: false}}, version: now && now.version}});
      d.limit = "40"; const next = await go(d);
      return [next, hears("cold"), kept.alarm.cold.alarm.summary, await go(d)];"""
    refused, again = ("unknown", "say which version"), "cold-2"  # a new one gets a name of its own, once the person knows
    got = saving(then)
    assert got[0] in refused and got[1:3] == ["kate", "Theirs"] and (got[3] in refused if before else got[3] == again)


@needs_node
@pytest.mark.parametrize("before", ["", OLD])
@pytest.mark.parametrize("arrived", [True, False])
@pytest.mark.parametrize("at", ["save_recipient", "save_alarm"])
def test_a_page_reloaded_during_a_save_knows_of_it(before: str, arrived: bool, at: str) -> None:
    then = f"""{before} let stored = null;
      globalThis.sessionStorage = {{setItem: (k, v) => stored = v}}; draft = d; const real = call;
      const cut = async (a, id, f) => {{  // the page goes while this one waits
        if (a !== "{at}" || f.dry_run) return real(a, id, f);
        if ({json.dumps(arrived)}) await real(a, id, f);
        throw new Error("reloaded");
      }};
      try {{ await turnOn(d, cut, "on", look); }} catch (e) {{}}
      const again = JSON.parse(stored); again.limit = "40"; again.to = "kate";
      return [await go(again), kept.alarm.cold.alarm.limit.low, hears("cold"), Object.keys(kept.alarm)];"""
    assert saving(then) == ["cold", 40, "kate", ["cold"]]


@needs_node
def test_what_somebody_else_does_after_a_save_that_arrived_isnt_undone() -> None:
    said = """const said = async (c = call) => { try { return (await turnOn(d, c, "on", look)).id; }
        catch (e) { return e.message; } };
      late.never = []; const theirs = "Someone else changed this alarm since";"""
    # who hears is set back to what it was, which this form didn't do
    back = f"""{OLD} {said} d.to = "kate"; late.never.push("save_alarm"); await go(d);
      put("rule", "cold", "rule", {{rule: {{trigger: "t", to: "ben", quiet: false}}, version: 2}});
      return [(await said()).startsWith(theirs), hears("cold")];"""
    assert saving(back) == [True, "ben"]
    # the alarm is changed just before its version is read
    alarm = f"""{OLD} {said} lose.push("save_alarm"); await go(d); let n = 0; d.limit = "40";
      const slow = async (a, id, f) => {{
        const got = await real(a, id, f);
        if (!n++) put("alarm", "cold", "alarm", {{alarm: {{summary: "Theirs"}}, version: 2}});
        return got;
      }}, real = call;
      return [(await said(slow)).startsWith(theirs), kept.alarm.cold.alarm.summary];"""
    assert saving(alarm) == [True, "Theirs"]
    # a new one that did arrive isn't made twice when only who hears was changed since
    new = f"""{said} lose.push("save_alarm"); await go(d);
      put("rule", "cold", "rule", {{rule: {{trigger: "t", to: "ben", quiet: false}}, version: 1}});
      return [(await said()).startsWith(theirs), (await said()).startsWith(theirs), Object.keys(kept.alarm), hears("cold")];"""
    assert saving(new) == [True, True, ["cold"], "ben"]


@needs_node
def test_a_page_reloaded_while_who_hears_is_put_back_knows_of_it() -> None:
    then = f"""{OLD} let stored = null, n = 0;
      globalThis.sessionStorage = {{setItem: (k, v) => stored = v}}; draft = d; const real = call;
      const page = {{}}, gone = new Promise(ok => page.gone = ok);
      const cut = async (a, id, f) => {{
        const got = await real(a, id, f);
        if (a !== "save_recipient" || f.dry_run || ++n !== 2) return got;
        page.gone(); return new Promise(() => {{}});
      }};
      refuse.push("save_alarm"); turnOn(d, cut, "on", look); await gone;
      const before = hears("cold"); return [before, await go(JSON.parse(stored)), hears("cold")];"""
    assert saving(then) == ["ben", "cold", "owner"]


@needs_node
def test_a_new_name_never_touches_who_hears_about_another_alarm() -> None:
    then = """put("alarm", "warm", "alarm", {alarm: {summary: "Warm"}}); put("rule", "warm", "rule", {rule: {to: "ben"}});
      refuse.push("save_alarm", "remove_recipient"); const first = await go(d);
      d.summary = "Warm"; refuse.push("check save_alarm");
      await go(d); return [first.includes("couldn't be put back"), hears("warm"), hears("cold"), await go(d), hears("warm")];"""
    first, warm, cold, saved, still = saving(then)
    assert first and (warm, still, cold) == ("ben", "ben", None) and saved == "warm-2"


@needs_node
def test_a_draft_for_nobody_doesnt_take_the_name_of_a_rule_left_behind() -> None:
    left = 'put("rule", "cold", "rule", {rule: {trigger: "t", to: "ben", quiet: false}}); '
    assert saving(left + 'd.to = null; return go(d, "draft");') == "cold-2"
    assert saving('d.to = null; return go(d, "draft");') == "cold"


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
      globalThis.api = path => path !== "/api/act" ? Promise.resolve({{rule: null, alarm: {{version: 1}}}})
        : new Promise((ok, no) => end = {{ok, no}});
      const d = draft = {json.dumps(DRAFT | {"kind": "below", "id": "cold", "version": 1, "to": None})};
      const tick = () => new Promise(r => setTimeout(r, 2));
      const saved = save(d, "draft", () => false); await tick(); end.ok({{}}); await tick();
      {then}
      await saved; return [did, location.hash, draft && draft.summary, !!store["alarm-draft"]];
    }})()""")  # fmt: skip


@needs_node
def test_the_alarms_own_page_shows_a_save_that_ends_there() -> None:
    did, *_ = saved_while('location.hash = "#/alarm/cold"; end.ok({});')
    assert did == ["Draft saved", "route #/alarm/cold"]
    assert saved_while('location.hash = "#/case/7"; end.ok({});')[0] == ["Draft saved"]


@needs_node
def test_an_alarm_started_while_another_is_saved_stays() -> None:
    new = 'draft = {summary: "New"}; keep(); location.hash = "#/make/thing"; '
    want = ["#/make/thing", "New", True]
    assert saved_while(new + "end.ok({});") == [["Draft saved", "route #/make/thing"], *want]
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
