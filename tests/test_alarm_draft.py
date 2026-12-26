"""Making an alarm in the terminal says and sends what the phone's page does (areed145/conn#119). Both are given the same."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from conn import alarm_draft as D
from conn import alarm_words as W
from conn.console import Refused, Row, Unreachable

from .test_alarms import DOOR, DRAFT, JOINED, RULE, SEEN, js, needs_node

MORE: list[Row] = [
    {"watch": {"entity": "lt-2"}, "name": "Outside", "unit": "°F", "role": "temperature", "kind": "below", "limit": "32",
     "lasting": "0min", "stale": "4h"},
    {"watch": {"entity": "lt-3"}, "name": "Heat tape", "role": "switch", "kind": "on", "lasting": "0min", "not": True},
]  # fmt: skip
DRAFTS: list[Row] = [
    *(DRAFT | {"kind": k} for k in ("below", "above", "on", "off", "silent", "falling", "rising")),
    DRAFT | {"kind": "below", "limit": ""}, DRAFT | {"kind": "falling", "limit": ""}, DRAFT | {"limit": ""},
    DRAFT | {"kind": "above", "limit": 1.5, "holds": True, "lasting": "0min", "within": "1h", "modes": ["away"], "response": " "},
    DRAFT | {"kind": "on", "watch": {"entity": "lt-1"}, "name": "Front door", "role": "door", "more": MORE, "join": "any"},
    DRAFT | {"kind": "below", "name": "Freezer", "unit": "°F", "summary": "", "consequence": " x "},
    DRAFT | {"kind": "below", "name": "Freezer temperature", "unit": "°F", "summary": "Mine"},
]  # fmt: skip
GOT: list[Row] = [
    {"alarm": DOOR, "name": "lake/Front Door", "unit": ""}, {"alarm": JOINED, "conditions": SEEN},
    {"alarm": DOOR | {"limit": {"low": 40}, "summary": "Porch: below 40 °F", "role": "temperature"}, "name": "Porch",
     "unit": "°F"},
    {"alarm": DOOR | {"limit": {"low": 1, "high": 2}}}, {"alarm": DOOR | {"limit": {"high": 1, "silent_after": "1h"}}},
    {"alarm": {k: v for k, v in DOOR.items() if k != "limit"} | {"forecast": {"low": 1, "horizon": "6h", "window": "1h"}}},
    {"alarm": {k: v for k, v in DOOR.items() if k != "limit"} | {"forecast": {"high": None, "horizon": "6h"}}, "stage": "draft"},
    {"alarm": {k: v for k, v in DOOR.items() if k != "limit"} | {"silent_after": "2min", "where": {"a": "b"},
                                                                  "cause": "A latch"}},
    {"alarm": {"entity": "lt-1", "role": "temperature", "stage": "draft"}, "stage": "draft", "name": "Freezer"},
    {"alarm": {"stage": "draft", "summary": "x"}, "stage": "draft"}, {"alarm": DOOR | {"stage": "trial"}, "stage": "trial"},
    *({"alarm": JOINED | {"conditions": c}} for c in (
        {"all": JOINED["conditions"]["all"][::-1]}, {"any": JOINED["conditions"]["all"]},
        {"not": JOINED["conditions"]["all"][0]},
        {"all": JOINED["conditions"]["all"], "on_delay": "5min"}, {"all": "x"}, {"all": [None]}, "x", {"all": [{"not": [1]}, 3]},
        {"all": [{"any": JOINED["conditions"]["all"]}, JOINED["conditions"]["all"][1]]},
        {"all": [JOINED["conditions"]["all"][0], {"entity": "lt-2", "role": "t"}]},
    )),
]  # fmt: skip


def same(a: Any) -> Any:
    """As JSON has it, and without what the page alone keeps for its own form."""
    a = json.loads(json.dumps(a))
    if isinstance(a, dict):
        a.pop("first", None)
        return {k: same(v) for k, v in a.items() if v is not None and v is not False}
    return [same(x) for x in a] if isinstance(a, list) else a


@needs_node
def test_a_draft_is_the_alarm_it_is_on_the_phone() -> None:
    theirs = js(f"{json.dumps(DRAFTS)}.map(d => [alarmOf(d), ruleOf(d), nameOf(d), (reword(d), d.summary)])")
    ours = []
    for d in json.loads(json.dumps(DRAFTS)):
        first = [D.alarm_of(d), D.rule_of(d), W.name_of(d.get("name"), d["role"])]
        D.reword(d)
        ours.append([*first, d["summary"]])
    for a, b, d in zip(ours, theirs, DRAFTS, strict=True):
        if d.get("name") is None:  # the page never draws one without a name
            a[2] = b[2] = None
        assert same(a) == same(b), d


@needs_node
def test_an_alarm_comes_back_as_a_draft_as_on_the_phone() -> None:
    rows = [{"id": "a", "version": 3} | g for g in GOT]
    theirs = js(f"{json.dumps(rows)}.map(g => [draftOf(g, null), draftOf(g, {json.dumps(RULE)})])")
    for g, (alone, told) in zip(rows, theirs, strict=True):
        assert same(D.draft_of(g, None)) == same(alone), g
        assert same(D.draft_of(g, RULE)) == same(told), g


@needs_node
def test_an_id_is_the_one_the_phone_gives() -> None:
    says = ["Chalet: 10 °C, à l'aube!", "°", "The front door has been open for 30 minutes", "x" * 50, "a" * 40 + "-b", "a b" * 20,
            "one-two " + "y" * 60, "", "ﬁne"]  # fmt: skip
    assert [[D.id_of(s), D.id_of(s, 2)] for s in says] == js(f"{json.dumps(says)}.map(s => [idOf(s), idOf(s, 2)])")


class Owners:
    """Sigint and Dispatch with one alarm at most, which answer as asked to: ``after`` does it, and then doesn't answer."""

    def __init__(self, refuse: dict[str, int], after: list[str], version: int | None, rule: Row | None) -> None:
        self.refuse, self.after, self.sent = dict(refuse), list(after), list[str]()
        self.version, self.rule = version, rule
        self.alarm: Row | None = None

    async def call(self, action: str, alarm_id: str, f: Row) -> Any:
        at = "" if f.get("version") is None else f" @{f['version']}"
        what = f"{'check ' if f.get('dry_run') else ''}{action} {alarm_id}{at}"
        self.sent.append(what)
        if status := self.refuse.pop(what, None):
            raise self.no(status)
        changed = True
        if action == "save_alarm":
            changed = f["alarm"] != self.alarm
            if changed and f.get("version") != self.version:
                raise self.no(409)
            if changed and not f.get("dry_run"):
                self.alarm, self.version = f["alarm"], (self.version or 0) + 1
        elif not f.get("dry_run"):
            self.rule = None if action == "remove_recipient" else {
                "rule": f["rule"], "version": (self.rule["version"] if self.rule else 0) + 1}  # fmt: skip
        if what in self.after:
            self.after.remove(what)
            raise self.no(502)
        version = self.version if action == "save_alarm" else (self.rule or {}).get("version")
        return {"changed": changed, "version": version, "status": "active"}

    async def look(self, path: str) -> Any:
        if path.endswith("/rule"):
            return {"rule": self.rule}
        if self.version is None:
            raise self.no(404)
        return {"alarm": {"version": self.version}}

    @staticmethod
    def no(status: int) -> Unreachable:
        e = (Refused if status < 500 else Unreachable)("no")
        e.status = status
        return e


PAGE = """(async () => {
  const [draft, refuse, after, version, rule0, stages] = %s, sent = [], out = [];
  let ver = version, rule = rule0, alarm = null;
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b), no = s => Object.assign(new Error("no"), {status: s});
  const call = async (action, id, f) => {
    const what = `${f.dry_run ? "check " : ""}${action} ${id}${f.version == null ? "" : " @" + f.version}`; sent.push(what);
    if (refuse[what]) { const s = refuse[what]; delete refuse[what]; throw no(s); }
    let changed = true;
    if (action === "save_alarm") {
      changed = !same(f.alarm, alarm);
      if (changed && (f.version ?? null) !== ver) throw no(409);
      if (changed && !f.dry_run) { alarm = f.alarm; ver = (ver || 0) + 1; }
    } else if (!f.dry_run) rule = action === "remove_recipient" ? null : {rule: f.rule, version: (rule ? rule.version : 0) + 1};
    if (after.includes(what)) { after.splice(after.indexOf(what), 1); throw no(502); }
    return {changed, version: action === "save_alarm" ? ver : rule && rule.version, status: "active"};
  };
  const look = async path => {
    if (path.endsWith("/rule")) return {rule};
    if (ver == null) throw no(404); return {alarm: {version: ver}};
  };
  for (const [stage, change] of stages) {
    Object.assign(draft, change);
    try { out.push((await turnOn(draft, call, stage, look)).id); }
    catch (e) { out.push(e.moved ? "moved" : e.unknown ? "unknown" : e.status); }
  }
  return [out, sent, rule, ver, draft.version ?? null, draft.ruleVersion ?? null, !!draft.tries];
})()"""


async def ours(
    draft: Row, refuse: dict[str, int], after: list[str], version: int | None, rule: Row | None, stages: list[Any]
) -> Any:
    owners, out = Owners(refuse, after, version, rule), []
    for stage, change in stages:
        draft |= change
        try:
            out.append((await D.turn_on(draft, owners.call, owners.look, stage))["id"])
        except D.Unsaved as e:
            out.append("moved" if e.moved else "unknown")
        except Unreachable as e:
            out.append(e.status)
    return [
        out,
        owners.sent,
        owners.rule,
        owners.version,
        draft.get("version"),
        draft.get("ruleVersion"),
        bool(draft.get("tries")),
    ]


NEW = DRAFT | {"kind": "below"}
OLD = NEW | {"id": "door", "version": 2, "ruleVersion": 1, "wasRule": RULE["rule"]}
ONCE: list[Any] = [["on", {}]]
AGAIN: list[Any] = [["on", {}], ["on", {}]]
OTHER: list[Any] = [["on", {}], ["on", {"limit": "50"}]]
WAS = {"rule": RULE["rule"], "version": 1}


@needs_node
@pytest.mark.parametrize(("draft", "refuse", "after", "version", "rule", "stages"), [
    (NEW, {}, [], None, None, ONCE), (NEW, {}, [], None, None, [["draft", {}]]),
    (NEW, {"check save_recipient cold": 403}, [], None, None, [["draft", {}]]),
    (NEW | {"to": None}, {}, [], None, None, [["draft", {}]]),
    (NEW, {"check save_alarm cold": 409}, [], None, None, ONCE), (NEW, {"check save_alarm cold": 422}, [], None, None, ONCE),
    (NEW, {"check save_alarm cold": 502}, [], None, None, ONCE), (NEW, {"check save_recipient cold": 403}, [], None, None, ONCE),
    (NEW, {"save_recipient cold": 422}, [], None, None, ONCE), (NEW, {"save_alarm cold": 422}, [], None, None, AGAIN),
    (NEW, {}, ["save_alarm cold"], None, None, AGAIN), (NEW, {}, ["save_alarm cold"], None, None, OTHER),
    (NEW, {}, ["save_recipient cold"], None, None, AGAIN), (NEW, {}, ["save_recipient cold"], None, None, OTHER),
    (NEW, {"save_alarm cold": 503}, [], None, None, AGAIN), (NEW, {"save_recipient cold": 503}, [], None, None, AGAIN),
    (OLD, {}, [], 2, WAS, ONCE), (OLD, {}, [], 5, WAS, ONCE), (OLD, {"save_alarm door @2": 409}, [], 2, WAS, AGAIN),
    (OLD, {}, ["save_alarm door @2"], 2, WAS, OTHER), (OLD, {}, ["save_recipient door @1"], 2, WAS, OTHER),
    (OLD | {"to": "eng"}, {"save_alarm door @2": 422}, ["save_recipient door @2"], 2, WAS, AGAIN),
    (OLD | {"to": "eng"}, {"save_alarm door @2": 422, "save_recipient door @2": 503}, [], 2, WAS, AGAIN),
    (OLD, {"save_alarm door @2": 502}, [], 2, WAS, [["on", {}], ["on", {"to": "eng"}], ["on", {"to": "owner"}]]),
])  # fmt: skip
async def test_it_is_saved_in_the_phones_order(
    draft: Row, refuse: dict[str, int], after: list[str], version: int | None, rule: Row | None, stages: list[Any]
) -> None:
    """Whatever the owners do: refuse, not answer, or do it and not answer. What is sent, what is there after, and what the form
    knows of it are the same."""
    given = [draft, refuse, after, version, rule, stages]
    theirs = await asyncio.to_thread(js, PAGE % json.dumps(given))
    assert await ours(*json.loads(json.dumps(given))) == theirs


@needs_node
async def test_an_alarm_that_is_gone_tells_nobody_of_a_new_one() -> None:
    """Its rule is still there under that name, so a draft that names nobody takes the next."""
    owners = Owners({}, [], None, WAS)
    got = await D.turn_on(dict(NEW | {"to": None}), owners.call, lambda p: owners.look(p) if "cold/" in p else gone(), "draft")
    assert got["id"] == "cold-2"


async def gone() -> Any:
    return {"rule": None}


async def test_a_trial_ends_when_it_did_if_it_is_sent_again() -> None:
    owners, d = Owners({"save_alarm cold": 503}, [], None, None), dict(NEW)
    with pytest.raises(D.Unsaved, match="Sigint didn't answer"):
        await D.turn_on(d, owners.call, owners.look, "trial")
    until = d["until"]
    await D.turn_on(d, owners.call, owners.look, "trial")
    assert owners.alarm and owners.alarm["trial_until"] == until and owners.alarm["stage"] == "trial"
