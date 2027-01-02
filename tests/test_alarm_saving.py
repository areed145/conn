"""Saving an alarm that two pieces own, whatever either does: refuse, not answer, or do it and not answer. The steps are only in
``conn.alarm_draft`` (areed145/conn#203). Each case here is saved both ways: as the terminal does, and by the phone's own script,
which sends its draft along and can lose Conn's answer too.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from conn import alarm_draft as D
from conn.app import Conn, create_app
from conn.errors import Refused, Row, Unreachable
from conn.neighbors import Neighbors
from conn.settings import Config

from .test_alarms import DRAFT, NODE, RULE, SCRIPT

Call = Callable[[str, str, Row], Awaitable[Any]]
NEW = DRAFT | {"kind": "below"}
BEN = {"trigger": "t", "to": "ben", "quiet": False}


def no(status: int, says: str = "no") -> Unreachable:
    e = (Refused if status < 500 else Unreachable)(says)
    e.status = status
    return e


class Kept:
    """Sigint and Dispatch as they keep an alarm and its rule: the same again changes nothing. ``refuse``, ``lose`` (do it, and
    don't answer), ``never`` (it never gets there) and ``late`` (it gets there once Sigint is asked again) name calls."""

    def __init__(self) -> None:
        self.alarm: dict[str, Row] = {}
        self.rule: dict[str, Row] = {}
        self.last: dict[tuple[str, str], int] = {}
        self.sent: list[str] = []
        self.refuse: list[str] = []
        self.lose: list[str] = []
        self.never: list[str] = []
        self.late: list[str] = []
        self.landing: list[Callable[[], Any]] = []

    def of(self, what: str) -> dict[str, Row]:
        return self.alarm if what == "alarm" else self.rule

    def current(self, what: str, alarm_id: str, version: int | None) -> None:
        old = self.of(what).get(alarm_id)
        if (old["version"] if old else None) != version:
            raise no(409, "say which version" if old else "gone")

    def put(self, what: str, alarm_id: str, one: Row, version: int | None = None, dry_run: bool = False) -> Row:
        old = self.of(what).get(alarm_id)
        changed = not old or old[what] != one
        if changed:
            self.current(what, alarm_id, version)
        if changed and not dry_run:
            n = self.last[what, alarm_id] = self.last.get((what, alarm_id), 0) + 1
            self.of(what)[alarm_id] = {what: json.loads(json.dumps(one)), "version": n}
        now = self.of(what).get(alarm_id)
        return {"changed": changed, "version": now["version"] if now else None}

    @staticmethod
    def taken(names: list[str], name: str) -> bool:
        if name in names:
            names.remove(name)
            return True
        return False

    async def call(self, action: str, alarm_id: str, f: Row) -> Any:
        name = f"{'check ' if f.get('dry_run') else ''}{action}"
        what = "alarm" if action.endswith("_alarm") else "rule"
        if not f.get("dry_run"):
            self.sent.append(name)
        if name == "check save_alarm" and self.landing:  # Sigint was still at it, and this one waited
            self.landing.pop(0)()
        if self.taken(self.refuse, name):
            raise no(422, "refused")
        if self.taken(self.late, name):
            self.landing.append(lambda: self.put(what, alarm_id, f[what], f.get("version")))
            raise no(502, "lost")
        if self.taken(self.never, name):
            raise no(502, "lost")
        got: Row = {}
        if action.startswith("save_"):
            got = self.put(what, alarm_id, f[what], f.get("version"), bool(f.get("dry_run")))
        else:
            if alarm_id not in self.of(what):
                raise no(404)
            self.current(what, alarm_id, f.get("version"))
            del self.of(what)[alarm_id]
        if self.taken(self.lose, name):
            raise no(502, "lost")
        return got

    async def look(self, path: str) -> Any:
        alarm_id, _, rule = path.removeprefix("/api/alarms/").partition("/")
        if rule:
            return {"rule": self.rule.get(alarm_id)}
        if alarm_id not in self.alarm:
            raise no(404)
        return {"alarm": self.alarm[alarm_id], "rule": self.rule.get(alarm_id), "errors": {}}

    def hears(self, alarm_id: str = "cold") -> str | None:
        return self.rule[alarm_id]["rule"]["to"] if alarm_id in self.rule else None

    def low(self) -> Any:
        return self.alarm["cold"]["alarm"]["limit"]["low"]


# The page's own turnOn, with what it posts written out for the test to answer. It keeps its draft as a browser does.
PHONE = """
const lines = require("readline").createInterface({input: process.stdin})[Symbol.asyncIterator]();
const say = x => console.log(JSON.stringify(x));
let stored = null;
globalThis.sessionStorage = {setItem: (k, v) => { stored = v; }};
(async () => {
  const [d, stage] = JSON.parse((await lines.next()).value);
  draft = d;
  const post = async body => {
    say({post: body, stored});
    const got = JSON.parse((await lines.next()).value);
    if (got.fail) throw Object.assign(new Error(got.fail.message), got.fail);
    return got;
  };
  let done;
  try { done = await turnOn(d, stage, post); }
  catch (e) { done = {error: {message: e.message, status: e.status, unknown: e.unknown, moved: e.moved}}; }
  say({done, d}); process.exit(0);
})();
"""


class Way:
    """How a draft is saved: ``terminal`` or ``phone``. ``cut`` names the phone's posts, counted from 0, whose answer from Conn is
    lost: ``after`` it did the step, ``before`` it got there, or ``during`` it, so that Conn is still at it."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.cut: dict[int, str] = {}
        self.posts: list[str] = []
        self.going: list[asyncio.Task[Row]] = []  # the steps that Conn is still at
        self.stored: Row = {}  # what a page that is reloaded after its last post begins with

    async def save(self, d: Row, call: Call, look: D.Look, stage: str = "on") -> Row:
        if self.name == "terminal":
            return await D.turn_on(d, call, look, stage)
        node = await asyncio.create_subprocess_exec(
            str(NODE), "-e", f"{SCRIPT}\n{PHONE}", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=2**22
        )
        assert node.stdin and node.stdout
        node.stdin.write(json.dumps([d, stage]).encode() + b"\n")
        try:
            while True:
                said = json.loads(await asyncio.wait_for(node.stdout.readline(), 20))
                if "post" not in said:
                    break
                body, n = json.loads(json.dumps(said["post"])), len(self.posts)
                self.posts.append(body["step"])
                self.stored = json.loads(said["stored"]) if said["stored"] else body["draft"]
                answer: Row = {}
                step = D.saved_step(body["draft"], body["step"], body["stage"], call, look)
                if self.cut.get(n) == "before":
                    step.close()
                elif self.cut.get(n) == "during":
                    self.going.append(asyncio.create_task(step))
                else:
                    answer = await step
                if n in self.cut:
                    answer = {"fail": {"message": "Conn can't be reached"}}
                node.stdin.write(json.dumps(answer).encode() + b"\n")
        finally:
            if node.returncode is None:
                node.kill()
            await node.wait()
        d.clear()
        d |= said["d"]
        done: Row = said["done"]
        if e := done.get("error"):
            if e.get("unknown"):
                raise D.Unsaved(e["message"], moved=bool(e.get("moved")))
            raise no(e.get("status") or 502, e["message"])
        return done

    async def go(self, d: Row, kept: Kept, stage: str = "on", call: Call | None = None) -> str:
        """The id it was saved under, or what went wrong."""
        try:
            return str((await self.save(d, call or kept.call, kept.look, stage))["id"])
        except D.Unsaved:
            return "unknown"
        except Unreachable as e:
            return str(e)


both = pytest.mark.parametrize(
    "way", ["terminal", pytest.param("phone", marks=pytest.mark.skipif(NODE is None, reason="needs node"))], indirect=True
)


@pytest.fixture
def way(request: pytest.FixtureRequest) -> Way:
    return Way(request.param)


def reload(d: Row) -> Row:
    got: Row = json.loads(json.dumps(d))
    return got


def begun(old: bool) -> tuple[Kept, Row]:
    """Nothing there yet, or an alarm that ben hears about, which the draft changes."""
    kept, d = Kept(), reload(NEW)
    if old:
        kept.put("alarm", "cold", {"summary": "Cold"})
        kept.put("rule", "cold", BEN)
        d |= {"id": "cold", "version": 1, "ruleVersion": 1, "wasRule": BEN, "was": {"entity": "lt-1"}, "stage": "on"}
    return kept, d


from_old = pytest.mark.parametrize("old", [False, True])


# -- in which order, and what a refusal leaves --
class Told:
    """Both owners say yes, but to the calls named in ``refuse``. ``sent`` is every call, checks too."""

    def __init__(self, version: int | None, refuse: dict[str, int]) -> None:
        self.version, self.refuse, self.sent = version, refuse, list[str]()
        self.rule: Row | None = None

    async def call(self, action: str, alarm_id: str, f: Row) -> Any:
        at = "" if f.get("version") is None else f" @{f['version']}"
        what = f"{'check ' if f.get('dry_run') else ''}{action} {alarm_id}{at}"
        self.sent.append(what)
        if what in self.refuse:
            raise no(self.refuse[what])
        if what.startswith("save_recipient"):
            self.rule = f["rule"]
        return {"changed": True, "version": 7}

    async def look(self, path: str) -> Any:
        return {"alarm": {"version": self.version}, "rule": self.rule and {"rule": self.rule, "version": 7}}


async def turned_on(way: Way, draft: Row, refuse: dict[str, int], stage: str = "on") -> tuple[Any, list[str]]:
    told, d = Told(draft.get("version"), refuse), reload(draft)
    try:
        return (await way.save(d, told.call, told.look, stage))["id"], told.sent
    except Unreachable as e:
        return {"unknown": isinstance(e, D.Unsaved), "rule": d.get("ruleVersion")}, told.sent


@both
async def test_nothing_is_on_until_the_right_people_hear(way: Way) -> None:
    checks = ["check save_recipient cold", "check save_alarm cold"]
    assert await turned_on(way, NEW, {}) == ("cold", [*checks, "save_recipient cold", "save_alarm cold"])
    # another alarm has that id: this one gets the next
    want = [*checks, "check save_recipient cold-2", "check save_alarm cold-2", "save_recipient cold-2", "save_alarm cold-2"]
    assert await turned_on(way, NEW, {"check save_alarm cold": 409}) == ("cold-2", want)
    refused = {"unknown": False, "rule": None}
    assert await turned_on(way, NEW, {"check save_alarm cold": 422}) == (refused, checks)
    # Sigint refuses after all: nobody is named for an alarm that isn't there
    tried = [*checks, "save_recipient cold", "save_alarm cold"]
    assert await turned_on(way, NEW, {"save_alarm cold": 422}) == (refused, [*tried, "remove_recipient cold @7"])
    # it didn't answer, so the alarm may be on: then they have to stay
    assert await turned_on(way, NEW, {"save_alarm cold": 502}) == ({"unknown": True, "rule": 7}, tried)
    assert await turned_on(way, NEW, {"save_recipient cold": 502}) == ({"unknown": True, "rule": None}, tried[:3])
    old = NEW | {"id": "door", "version": 2, "ruleVersion": 1, "wasRule": RULE["rule"]}
    got, sent = await turned_on(way, old, {"save_alarm door @2": 409})
    assert sent[2:] == ["save_recipient door @1", "save_alarm door @2", "save_recipient door @7"]
    assert got["rule"] == 7  # the version who hears is at now, for the next try


@both
async def test_a_draft_is_kept_however_far_it_came(way: Way) -> None:
    half = {"thing": {"entity": "lt-1"}, "role": "temperature", "name": "Freezer", "kind": "below", "limit": "",
            "severity": "major"}  # fmt: skip
    # nobody is named yet, so Dispatch isn't asked
    assert await turned_on(way, half, {}, "draft") == ("freezer", ["check save_alarm freezer", "save_alarm freezer"])
    # whoever was named reaches nobody now, or this person may not say who hears: the draft is kept without them
    for status in (403, 422):
        got = await turned_on(way, NEW, {"check save_recipient cold": status}, "draft")
        assert got == ("cold", ["check save_recipient cold", "check save_alarm cold", "save_alarm cold"])
    # the form's own words follow the limit, though nobody went back to them
    kept, own = Kept(), NEW | {"name": "Freezer", "unit": "°F", "limit": "20", "summary": "Freezer: below 40",
                               "auto": "Freezer: below 40"}  # fmt: skip
    d = reload(own)
    alarm_id = await way.go(d, kept, "draft")
    assert d["summary"] == kept.alarm[alarm_id]["alarm"]["summary"] == "Freezer temperature: below 20 °F for 30 minutes"
    # with its text cleared, a list calls it by its thing
    alarm_id = await way.go(own | {"summary": ""}, kept, "draft")
    assert kept.alarm[alarm_id]["alarm"]["summary"] == "Freezer"
    # with nothing to do yet it isn't quiet by choice
    alarm_id = await way.go(NEW | {"response": ""}, kept, "draft")
    assert kept.rule[alarm_id]["rule"]["quiet"] is False


@both
async def test_why_who_hears_was_lost_is_told(way: Way) -> None:
    kept, d = begun(False)
    kept.refuse.append("check save_recipient")
    got = await way.save(d, kept.call, kept.look, "draft")
    assert got["lost"] == "refused" and got["id"] == "cold" and got["saved"]["version"] == 1 and kept.hears() is None


@both
async def test_who_hears_stays_while_the_change_waits_for_a_second_person(way: Way) -> None:
    kept, d = begun(True)
    was, whys = json.loads(json.dumps(kept.alarm)), list[Any]()

    async def call(action: str, alarm_id: str, f: Row) -> Any:
        if action == "save_alarm" and not f.get("dry_run"):
            whys.append(f.get("why"))
            return {"asked": True, "changed": False}
        return await kept.call(action, alarm_id, f)

    before = kept.hears()
    got = await way.save(d | {"to": "owner", "why": "Too early"}, call, kept.look, "on")
    assert got["saved"]["waits"].startswith("It waits: somebody else has to agree. Who hears stays as it was")
    assert whys == ["Too early"] and kept.hears() == before == "ben" and kept.alarm == was


@both
async def test_a_draft_asks_no_second_person(way: Way) -> None:
    kept, d = begun(False)

    async def call(action: str, alarm_id: str, f: Row) -> Any:
        got = await kept.call(action, alarm_id, f)
        return {"warnings": ["it takes two people, so it waits"]} if action == "save_recipient" else got

    got = await way.save(d, call, kept.look, "draft")
    assert "takes two people" in got["lost"] and kept.hears() is None and got["saved"]["version"] == 1


@both
@pytest.mark.parametrize("sigint_too", [False, True])
async def test_who_hears_can_wait_for_a_second_person(way: Way, sigint_too: bool) -> None:
    kept, d = begun(True)
    whys = list[Any]()

    async def call(action: str, alarm_id: str, f: Row) -> Any:
        if action == "save_recipient" and not f.get("dry_run"):
            whys.append(f.get("why"))
            return {"asked": True}
        if action == "save_alarm" and not f.get("dry_run") and sigint_too:
            return {"asked": True, "changed": False}
        return await kept.call(action, alarm_id, f)

    got = await way.save(d | {"to": "owner", "why": "Ben is away"}, call, kept.look, "on")
    says = got["saved"]["waits"]
    assert whys == ["Ben is away"] and kept.hears() == "ben"
    assert says == "It waits: somebody else has to agree. So does who hears about it" if sigint_too else "It's saved" in says


@both
async def test_a_trial_keeps_who_would_hear_and_is_the_same_when_sent_again(way: Way) -> None:
    kept, d = begun(False)
    kept.never.append("save_alarm")
    assert await way.go(d, kept, "trial") == "unknown" and kept.hears() == "owner"
    until = d["until"]
    assert timedelta(days=6.9) < datetime.fromisoformat(until) - datetime.now(UTC) <= timedelta(days=7)
    assert await way.go(d, kept, "trial") == "cold"
    trial = kept.alarm["cold"]["alarm"]
    assert trial["stage"] == "trial" and trial["trial_until"] == until
    d |= {"version": 1}
    assert await way.go(d, kept, "on") == "cold"
    assert "stage" not in kept.alarm["cold"]["alarm"] and "trial_until" not in kept.alarm["cold"]["alarm"]


# -- no answer, and what the next save finds --
@both
@from_old
@pytest.mark.parametrize("lost", ["save_alarm", "save_recipient"])
async def test_a_save_whose_answer_was_lost_can_be_changed_and_saved_again(way: Way, old: bool, lost: str) -> None:
    kept, d = begun(old)
    kept.lose.append(lost)
    assert await way.go(d, kept) == "unknown"
    d = reload(d) | {"limit": "40", "to": "kate"}
    assert await way.go(d, kept) == "cold" and (kept.low(), kept.hears()) == (40, "kate")


@both
async def test_nobody_elses_change_is_lost_after_an_unanswered_save(way: Way) -> None:
    kept, d = begun(True)
    kept.lose.append("save_alarm")
    await way.go(d, kept)
    kept.alarm["cold"] = {"version": 9, "alarm": {"summary": "Someone else's"}}
    d["limit"] = "40"
    kept.sent.clear()
    assert [await way.go(d, kept), await way.go(d, kept)] == ["unknown", "unknown"]
    assert kept.alarm["cold"]["alarm"]["summary"] == "Someone else's" and kept.sent == []


@both
@from_old
@pytest.mark.parametrize("refused", ["save_alarm", "check save_recipient"])
async def test_a_refusal_after_an_unanswered_save_puts_who_hears_back(way: Way, refused: str, old: bool) -> None:
    kept, d = begun(old)
    kept.never.append("save_alarm")  # Sigint never got the first one, so the alarm is as it was
    assert await way.go(d, kept) == "unknown"
    kept.refuse.append(refused)
    assert await way.go(d, kept) == "refused" and kept.hears() == ("ben" if old else None)
    assert await way.go(d, kept) == "cold" and kept.hears() == "owner"


@both
async def test_a_refusal_leaves_who_hears_about_an_alarm_that_did_arrive(way: Way) -> None:
    kept, d = begun(False)
    kept.lose.append("save_alarm")
    await way.go(d, kept)
    kept.refuse.append("save_alarm")
    d |= {"limit": "40", "to": "kate"}
    assert await way.go(d, kept) == "refused" and (kept.hears(), kept.low()) == ("owner", 45)


@both
@from_old
@pytest.mark.parametrize("refused", ["", "check save_recipient", "save_alarm"])
async def test_a_save_that_arrives_late_keeps_who_hears_about_it(way: Way, old: bool, refused: str) -> None:
    kept, d = begun(old)
    kept.late.append("save_alarm")
    assert await way.go(d, kept) == "unknown"
    d |= {"limit": "40", "to": "kate"}
    if refused:
        kept.refuse.append(refused)
    got = [await way.go(d, kept), kept.low(), kept.hears()]
    assert got == (["refused", 45, "owner"] if refused else ["cold", 40, "kate"])


@both
@from_old
async def test_one_that_arrives_between_the_check_and_the_save_is_found_too(way: Way, old: bool) -> None:
    kept, d = begun(old)
    kept.late.append("save_alarm")
    await way.go(d, kept)
    land = [kept.landing.pop()]
    d |= {"limit": "40", "to": "kate"}

    async def slow(action: str, alarm_id: str, f: Row) -> Any:
        if action == "save_alarm" and not f.get("dry_run") and land:
            land.pop()()
        return await kept.call(action, alarm_id, f)

    assert [await way.go(d, kept, call=slow), kept.low(), kept.hears()] == ["cold", 40, "kate"]
    if way.name == "phone":
        assert way.posts[-4:] == ["check", "send", "check", "send"]  # it was told to check it again


@both
async def test_the_first_of_two_unanswered_saves_can_be_the_one_that_arrived(way: Way) -> None:
    kept, d = begun(False)
    kept.late.append("save_alarm")
    await way.go(d, kept)
    land = kept.landing.pop()
    d["limit"] = "42"
    kept.never.append("save_alarm")
    await way.go(d, kept)
    land()
    d["limit"] = "40"
    assert [await way.go(d, kept), kept.low()] == ["cold", 40]


@both
@from_old
@pytest.mark.parametrize("twice", [False, True])
async def test_a_put_back_whose_answer_was_lost_can_be_saved_again(way: Way, old: bool, twice: bool) -> None:
    kept, d = begun(old)
    if twice:
        kept.never.append("save_alarm")
        await way.go(d, kept)
    back, n = "save_recipient" if old else "remove_recipient", 0

    async def cut(action: str, alarm_id: str, f: Row) -> Any:
        nonlocal n
        got = await kept.call(action, alarm_id, f)
        if not f.get("dry_run") and action == back:
            n += 1
            if n == (2 if old else 1):  # the second time that who hears is written is the one that puts it back
                raise no(502)
        return got

    kept.refuse.append("save_alarm")
    assert "couldn't be put back" in await way.go(d, kept, call=cut)
    assert await way.go(reload(d), kept) == "cold" and kept.hears() == "owner"


@both
@from_old
@pytest.mark.parametrize("cut", ["never", "put back"])
async def test_who_hears_about_an_alarm_that_somebody_else_made_or_changed_is_left_alone(way: Way, old: bool, cut: str) -> None:
    kept, d = begun(old)
    d["to"] = "kate"
    if cut == "never":
        kept.never.append("save_recipient")
    else:
        kept.refuse.append("save_alarm")
        kept.lose.append("remove_recipient")
    await way.go(d, kept)
    now, was = kept.rule.get("cold"), kept.alarm.get("cold")
    kept.put("alarm", "cold", {"summary": "Theirs"}, was and was["version"])
    kept.put("rule", "cold", BEN | {"to": "kate"}, now and now["version"])  # it even says the same about who hears
    d["limit"] = "40"
    refused = ("unknown", "say which version")
    assert await way.go(d, kept) in refused and kept.hears() == "kate" and kept.alarm["cold"]["alarm"]["summary"] == "Theirs"
    again = await way.go(d, kept)  # a new one gets a name of its own, once the person knows
    assert again in refused if old else again == "cold-2"


@both
async def test_what_somebody_else_does_after_a_save_that_arrived_isnt_undone(way: Way) -> None:
    theirs = "Someone else changed this alarm since"

    async def said(call: Call | None = None) -> str:
        try:
            return str((await way.save(d, call or kept.call, kept.look))["id"])
        except Unreachable as e:
            return str(e)

    # who hears is set back to what it was, which this form didn't do
    kept, d = begun(True)
    d["to"] = "kate"
    kept.never.append("save_alarm")
    await said()
    kept.put("rule", "cold", BEN, 2)
    assert (await said()).startswith(theirs) and kept.hears() == "ben"
    # the alarm is changed just before its version is read
    kept, d = begun(True)
    kept.lose.append("save_alarm")
    await said()
    d["limit"] = "40"
    n = 0

    async def slow(action: str, alarm_id: str, f: Row) -> Any:
        nonlocal n
        got = await kept.call(action, alarm_id, f)
        n += 1
        if n == 1:
            kept.put("alarm", "cold", {"summary": "Theirs"}, 2)
        return got

    assert (await said(slow)).startswith(theirs) and kept.alarm["cold"]["alarm"]["summary"] == "Theirs"
    # a new one that did arrive isn't made twice when only who hears was changed since
    kept, d = begun(False)
    kept.lose.append("save_alarm")
    await said()
    kept.put("rule", "cold", BEN, 1)
    assert (await said()).startswith(theirs) and (await said()).startswith(theirs)
    assert list(kept.alarm) == ["cold"] and kept.hears() == "ben"


@both
async def test_a_new_name_never_touches_who_hears_about_another_alarm(way: Way) -> None:
    kept, d = begun(False)
    kept.put("alarm", "warm", {"summary": "Warm"})
    kept.put("rule", "warm", {"to": "ben"})
    kept.refuse += ["save_alarm", "remove_recipient"]
    assert "couldn't be put back" in await way.go(d, kept)
    d["summary"] = "Warm"
    kept.refuse.append("check save_alarm")
    await way.go(d, kept)
    assert (kept.hears("warm"), kept.hears("cold")) == ("ben", None)
    assert await way.go(d, kept) == "warm-2" and kept.hears("warm") == "ben"


@both
async def test_a_draft_for_nobody_doesnt_take_the_name_of_a_rule_left_behind(way: Way) -> None:
    kept, d = begun(False)
    kept.put("rule", "cold", BEN)
    d["to"] = None
    assert await way.go(d, kept, "draft") == "cold-2"
    kept, d = begun(False)
    d["to"] = None
    assert await way.go(d, kept, "draft") == "cold"


# -- the phone alone: Conn's own answer can be lost, and a page can be reloaded --
phone = pytest.mark.skipif(NODE is None, reason="needs node")


@phone
@from_old
@pytest.mark.parametrize("reloaded", [False, True])
@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("how", ["before", "after"])
@pytest.mark.parametrize("step", ["check", "send"])
@pytest.mark.parametrize("refused", ["", "save_alarm", "check save_recipient"])
async def test_an_answer_of_conns_that_is_lost_can_be_saved_again(
    old: bool, reloaded: bool, first: bool, how: str, step: str, refused: str
) -> None:
    """Whatever Conn was doing then, also putting who hears back after a refusal, for a first try or a second."""
    way = Way("phone")
    kept, d = begun(old)
    if first:
        kept.never.append("save_alarm")
        assert await way.go(d, kept) == "unknown"
    if refused:
        kept.refuse.append(refused)
    way.cut = {len(way.posts) + (step == "send"): how}
    got = await way.go(d, kept)
    if step == "send" and refused == "check save_recipient":
        assert got == "refused"
    else:  # a first check changes nothing, so then there is nothing that could be saved in part
        assert got == ("unknown" if first or step == "send" else "Conn can't be reached")
    way.cut = {}
    kept.refuse.clear()
    d = (reload(way.stored) if reloaded else d) | {"limit": "40", "to": "kate"}
    assert [await way.go(d, kept), kept.low(), kept.hears(), list(kept.alarm)] == ["cold", 40, "kate", ["cold"]]


@phone
@from_old
async def test_a_save_while_conn_is_still_at_the_last_one_waits_for_it(old: bool) -> None:
    """The first is refused late, and puts who hears back. Between the next one's two calls that would leave the alarm on and
    nobody told."""
    way, (kept, d) = Way("phone"), begun(old)
    slow = [0.4, 0.8]  # how long Sigint takes over each save
    kept.refuse.append("save_alarm")

    async def call(action: str, alarm_id: str, f: Row) -> Any:
        if action == "save_alarm" and not f.get("dry_run"):
            await asyncio.sleep(slow.pop(0) if slow else 0)
        return await kept.call(action, alarm_id, f)

    way.cut = {1: "during"}
    assert await way.go(d, kept, call=call) == "unknown"
    assert await way.go(d, kept, call=call) == "cold"
    await asyncio.gather(*way.going)
    assert (kept.low(), kept.hears(), list(kept.alarm)) == (45, "owner", ["cold"])


@phone
async def test_conns_own_no_leaves_the_draft_as_it_was() -> None:
    """Such as a sign-in that ended: nothing was done, so there is nothing to find out later."""
    way, (kept, d) = Way("phone"), begun(True)
    kept.never.append("save_alarm")
    await way.go(d, kept)
    was = reload(d)

    async def never(*_: Any) -> Any:
        raise AssertionError("nothing is asked")

    real = D.saved_step
    try:
        D.saved_step = lambda *_: refuse()  # type: ignore[assignment]
        assert await way.go(d, kept, call=never) == "sign in to act"
    finally:
        D.saved_step = real
    assert d == was


async def refuse() -> Row:
    return {"fail": {"message": "sign in to act", "status": 403}}


# -- the route --
class Owners:
    """Sigint and Dispatch over HTTP, as far as one new alarm goes."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, str], Any]] = []
        self.answers: dict[tuple[str, str, bool], httpx.Response] = {}

    def __call__(self, r: httpx.Request) -> httpx.Response:
        q = dict(r.url.params)
        path = f"{r.url.host}{r.url.path}"
        self.calls.append((r.method, path, q, json.loads(r.content) if r.content else None))
        if (got := self.answers.get((r.method, path, "dry_run" in q))) is not None:
            return got
        if r.method == "GET":
            return httpx.Response(404, json={"detail": "no"})
        return httpx.Response(200, json={"changed": True, "version": 1, "status": "active"})


def served(**more: Any) -> tuple[TestClient, Owners]:
    owners = Owners()
    urls = {"sigint": {"url": "http://sigint"}, "dispatch": {"url": "http://dispatch"}}
    cfg = Config.model_validate({"viewer": "adam", "neighbors": urls, "http": {"console": False}} | more)
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, httpx.MockTransport(owners))))), owners


def test_the_page_checks_a_draft_and_then_sends_it() -> None:
    c, owners = served()
    got = c.post("/api/alarms/save", json={"draft": NEW, "step": "check", "stage": "on"}).json()
    kept = got["draft"]
    assert got["lost"] == "" and kept["id"] == "cold" and kept["tries"][0]["alarm"]["limit"] == {"low": 45, "on_delay": "30min"}
    assert set(kept) == set(D.KEEPS) and all("dry_run" in q for _, _, q, _ in owners.calls)
    owners.calls.clear()
    got = c.post("/api/alarms/save", json={"draft": NEW | kept, "step": "send", "stage": "on"}).json()
    assert got["id"] == "cold" and got["saved"]["status"] == "active" and got["draft"]["tries"] is None
    assert [(m, path, q["by"]) for m, path, q, _ in owners.calls] == [
        ("PUT", "dispatch/api/recipients/cold", "adam"), ("PUT", "sigint/ops/alarms/cold", "adam")]  # fmt: skip


def test_an_owners_refusal_and_its_silence_come_back_with_the_draft() -> None:
    c, owners = served()
    wrong = [{"loc": ["body", "limit"], "msg": "Value error, low is above high"}, {"loc": ["body"], "msg": "too long"}]
    owners.answers["PUT", "sigint/ops/alarms/cold", True] = httpx.Response(422, json={"detail": wrong})
    r = c.post("/api/alarms/save", json={"draft": NEW, "step": "check"})
    assert r.status_code == 200 and r.json()["error"] == {
        "message": "low is above high; too long", "status": 422, "unknown": False, "moved": False}  # fmt: skip
    del owners.answers["PUT", "sigint/ops/alarms/cold", True]
    kept = c.post("/api/alarms/save", json={"draft": NEW, "step": "check"}).json()["draft"]
    owners.answers["PUT", "sigint/ops/alarms/cold", False] = httpx.Response(500)
    got = c.post("/api/alarms/save", json={"draft": NEW | kept, "step": "send"}).json()
    assert got["error"]["unknown"] and "Sigint didn't answer" in got["error"]["message"]
    assert got["draft"]["tries"][0]["open"] and got["draft"]["ruleVersion"] == 1


@pytest.mark.parametrize("body", [
    {"draft": NEW, "step": "send"}, {"draft": NEW, "step": "other"}, {"draft": NEW, "step": "check", "stage": "off"},
    {"draft": NEW | {"until": "2026-12-24T18:00:00"}, "step": "check"},
    {"draft": NEW | {"tries": [{"rule": {}}]}, "step": "check"},
    {"draft": {}, "step": "check"}, {"draft": NEW | {"more": [1], "join": "all"}, "step": "check"},
])  # fmt: skip
def test_what_isnt_a_draft_is_refused_before_anything_is_asked(body: Row) -> None:
    c, owners = served()
    assert c.post("/api/alarms/save", json=body).status_code == 422 and not owners.calls


def test_the_shared_token_saves_nothing_once_people_sign_in() -> None:
    sign_in = {"issuer": "https://id.example", "client_id": "conn", "client_secret": "s", "url": "https://conn.example"}
    c, owners = served(sign_in=sign_in, http={"console": False, "token": "shared"})
    r = c.post("/api/alarms/save", json={"draft": NEW, "step": "check"}, headers={"Authorization": "Bearer shared"})
    assert r.status_code == 403 and "sign in to act" in r.json()["detail"] and not owners.calls


def test_the_phone_has_no_steps_of_its_own() -> None:
    """One copy (#203): the page names an owner's action for an alarm only where it asks for that alone."""
    body = SCRIPT[SCRIPT.index("async function turnOn(") : SCRIPT.index("const refused =")]
    assert not re.search(r"save_|remove_|/rule", body)
