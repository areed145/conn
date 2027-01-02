"""A second person before an important alarm is turned off (areed145/relay#748): what waits, the tag, and a yes or a no."""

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
from conn import alarms_tab
from conn.app import Conn, create_app
from conn.errors import Refused
from conn.forms import Ask
from conn.neighbors import Neighbors
from conn.second import title
from conn.settings import Config

from .test_alarms_tab import Pieces, console, go_to, pieces, says, until  # noqa: F401
from .test_standing import SITE_ALARM

STATIC = Path(conn.__file__).parent / "static"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="needs node")
WAITS = {
    "id": "change_1", "what": "site-alarm", "target": "bedroom:limits:temperature", "change": {"on": False}, "by": "kate",
    "at": "2026-12-20T08:00:00Z", "alarms": [{"id": "bedroom:limits:temperature", "name": "Bedroom is cold", "entity": "ent_B",
                                              "site": "lake"}],
    "why": "New sensor", "until": "2026-12-20T20:00:00Z", "version": 0, "site": "lake", "agreed": [], "takes_away": False,
    "lapses": "2026-12-20T20:00:00Z", "needs": 1,
}  # fmt: skip
TAG = {"how": "off", "by": "kate", "why": "New sensor", "at": "2026-12-20T08:00:00Z", "until": "2026-12-20T20:00:00Z",
       "agreed_by": ["sam"]}  # fmt: skip
LISTED = SITE_ALARM | {"entity": "ent_B", "second_person": True, "longest": "24h", "on": False, "weakened": TAG, "waiting": None}


class Sigint:
    """A Sigint with an alarm that takes two people, unless it is ``old``."""

    def __init__(self) -> None:
        self.old = self.down = False
        self.waits = [WAITS]
        self.asked: list[str] = []
        self.calls: list[tuple[str, str, dict[str, str], Any]] = []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path = r.url.raw_path.decode().partition("?")[0]
        self.asked.append(path)
        if r.method != "GET":
            self.calls.append((r.method, path, dict(r.url.params), json.loads(r.content) if r.content else None))
            return httpx.Response(202, json={"asked": True})
        if self.down and path == "/ops/site-alarms":
            return httpx.Response(500, text="busy")
        lists: dict[str, Any] = {"/ops/site-alarms": [LISTED, SITE_ALARM | {"weakened": TAG, "second_person": False}]}
        if not self.old:
            lists["/ops/waiting-changes"] = self.waits
        return httpx.Response(200, json=lists[path]) if path in lists else httpx.Response(404, json={"detail": "Not Found"})


@pytest.fixture
def sigint() -> Sigint:
    return Sigint()


@pytest.fixture
def web(sigint: Sigint) -> TestClient:
    cfg = Config.model_validate({"site": "lake", "viewer": "adam", "panels": ["commands", "holds"], "live": {"enabled": False},
                                 "neighbors": {"sigint": {"url": "http://sigint"}}})  # fmt: skip
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(sigint)))))


def test_what_waits_and_what_is_off_of_all_or_one_thing(web: TestClient, sigint: Sigint) -> None:
    got = web.get("/api/second-person").json()
    assert [w["title"] for w in got["waiting"]] == ["Turn off Bedroom is cold"] and got["viewer"] == "adam"
    [weak] = got["weakened"]  # only those on a list: a house without one sees nothing new
    assert weak["weakened"] == TAG and weak["id"] == SITE_ALARM["id"]
    other = web.get("/api/second-person", params={"entity": "ent_X"}).json()
    assert (other["waiting"], other["weakened"]) == ([], [])
    sigint.old = True
    assert web.get("/api/second-person").json() == {"viewer": "adam", "waiting": [], "weakened": None, "errors": {}}


def test_a_site_without_a_list_reads_no_more_and_shows_no_error(web: TestClient, sigint: Sigint) -> None:
    sigint.waits, sigint.down = [], True
    assert web.get("/api/second-person").json()["errors"] == {}, "nothing is known to be listed, so nothing is missing"
    sigint.old = True
    sigint.asked.clear()
    web.get("/api/second-person")
    assert sigint.asked == ["/ops/waiting-changes"], "one without the route is asked no more"


def test_its_alarms_are_read_once_in_a_while_without_a_list(web: TestClient, sigint: Sigint, monkeypatch: Any) -> None:
    sigint.waits = []
    monkeypatch.setitem(LISTED, "second_person", False)
    for _ in range(3):
        assert web.get("/api/second-person").json()["weakened"] == []
    assert sigint.asked.count("/ops/site-alarms") == 1


def test_what_waits_shows_when_its_names_cant_be_read(web: TestClient, sigint: Sigint) -> None:
    sigint.down = True
    got = web.get("/api/panels/changes").json()
    assert got["error"] is None and [r["title"] for r in got["rows"]] == ["Turn off Bedroom is cold"]
    got = web.get("/api/second-person").json()
    assert len(got["waiting"]) == 1 and "sigint" in got["errors"]


def test_the_panel_goes_along_with_the_commands(web: TestClient, sigint: Sigint) -> None:
    assert web.get("/api/info").json()["panels"] == ["commands", "changes", "holds"]
    assert web.get("/api/panels/changes").json()["rows"][0]["title"] == "Turn off Bedroom is cold"
    sigint.old = True
    assert web.get("/api/panels/changes").json() | {"columns": []} == {
        "name": "changes", "title": "Waiting for a second person", "columns": [], "rows": [], "error": None}  # fmt: skip


def test_an_answer_goes_to_sigint_as_the_viewers(web: TestClient, sigint: Sigint) -> None:
    def act(action: str, target: str, **fields: Any) -> Any:
        assert web.post("/api/act", json={"action": action, "target": target, "fields": fields}).status_code == 200
        return sigint.calls[-1]

    assert act("agree_change", "change_1") == ("POST", "/ops/waiting-changes/change_1/agree", {}, {"by": "adam", "why": ""})
    assert act("turn_down_change", "change_1", why="No")[1:] == (
        "/ops/waiting-changes/change_1/turn-down", {}, {"by": "adam", "why": "No"})  # fmt: skip
    back = act("restore_alarm", "a:b", version=2, why="It works again", override=True)
    assert back[2] == {"version": "2", "by": "adam", "why": "It works again", "override": "true"}
    assert act("remove_alarm", "door", version=2, why="Gone")[2] == {"version": "2", "by": "adam", "why": "Gone"}
    assert act("save_alarm", "door", version=2, alarm={}, why="Too early")[2]["why"] == "Too early"
    assert act("restore_alarm", "a:b", version=2)[2] == {"version": "2", "by": "adam"}


def test_a_title_says_what_would_change() -> None:
    assert title(WAITS | {"change": {"on": True, "low": 50, "summary": "Cold"}}) == "Loosen Bedroom is cold: low limit 50"
    assert title(WAITS | {"what": "setup", "target": "lake", "change": {}}) == (
        "Change the setup of lake, which weakens Bedroom is cold")  # fmt: skip
    assert title(WAITS | {"what": "alarm", "change": None, "takes_away": True}) == "Remove the alarm Bedroom is cold"
    many = [{"name": x} for x in "abcde"]
    assert title(WAITS | {"alarms": many}) == "Turn off a, b, c and 2 more"


def test_the_terminal_asks_for_what_sigint_needs() -> None:
    on = LISTED | {"on": True, "weakened": None}
    assert [x[0] for x in alarms_tab.second_asks(on, "off", "adam")] == ["why", "for"]
    assert alarms_tab.second_asks(SITE_ALARM, "off", "adam") == [] == alarms_tab.second_asks(LISTED, "on", "Kate")
    assert alarms_tab.second_asks(LISTED, "restore", "adam")[0][0] == "why"
    assert alarms_tab.second_said(LISTED, "restore", "adam", {"why": "Back"}) == {"why": "Back", "override": True}
    assert alarms_tab.second_said(LISTED, "change", "adam", {"why": "Back"}) == {"why": "Back", "override": True}
    got = alarms_tab.second_said(on, "off", "adam", {"why": "x", "for": "4 hours"})
    assert got["why"] == "x" and re.fullmatch(r"[\d-]+T[\d:]+Z", got["until"])
    with pytest.raises(Refused, match="4h or 2d"):
        alarms_tab.second_said(on, "off", "adam", {"for": "a while"})


async def test_turning_it_off_in_the_terminal_says_why_and_until(console: Any, pieces: Pieces, monkeypatch: Any) -> None:  # noqa: F811
    from .test_alarms_tab import WHOLE

    row = next(r for r in WHOLE["site"] if r["on"])
    two = row | {"second_person": True, "longest": "24h"}
    monkeypatch.setitem(WHOLE, "site", [two if r is row else r for r in WHOLE["site"]])
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, _title(two))
        assert "two people" in says(app, "#alarms-detail")
        await p.press("o")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press(*"cal", "tab", *"4h", "enter")
        await until(p, lambda: len(pieces.calls) == 2)
    sent = pieces.calls[-1][3]
    assert sent["on"] is False and sent["why"] == "cal" and sent["until"].endswith("Z")


def _title(g: dict[str, Any]) -> str:
    from conn.alarm_words import site_title

    return site_title(g)


async def test_who_hears_stays_while_a_removal_waits() -> None:
    sent: list[str] = []

    class Server:
        async def act(self, action: str, target: str, fields: dict[str, Any]) -> Any:
            sent.append(action)
            return {"asked": True} if action == "remove_alarm" else {}

    of = {"id": "door", "version": 1, "rule": {"rule": {}, "version": 1}}
    assert "waits" in await alarms_tab.take_away(Server(), of, {"why": "Gone"})  # type: ignore[arg-type]
    assert sent == ["save_recipient", "remove_alarm"]

    class Gone(Server):
        async def act(self, action: str, target: str, fields: dict[str, Any]) -> Any:
            return {"asked": True} if action == "remove_recipient" and fields["why"] else {}

    assert "stays until somebody else agrees" in await alarms_tab.take_away(Gone(), of)  # type: ignore[arg-type]


SHELVES = {"id": "change_2", "what": "shelve", "target": "gas", "title": "Shelve gas", "alarms": [{"id": "gas", "name": "gas"}],
           "site": "lake", "role": None, "by": "kate", "at": "2026-12-20T08:00:00Z", "why": "Painting",
           "until": "2026-12-20T12:00:00Z", "lapses": "2026-12-21T08:00:00Z", "agreed": [], "needs": 1}  # fmt: skip
SETUP = {"id": "change_3", "what": "setup", "target": "lake", "title": "Loosen the setup of lake",
         "does": ["valves takes 0 approvals", "b"], "site": "lake", "role": None, "by": "kate",
         "at": "2026-12-20T08:00:00Z", "why": "Too slow",
         "lapses": "2026-12-21T08:00:00Z", "agreed": [], "needs": 1}  # fmt: skip
QUIET = {"id": "page:gas-alarms", "name": "gas-alarms", "site": "lake", "on": False, "second_person": True, "longest": "24h",
         "weakened": {k: x for k, x in TAG.items() if k != "how"}}  # fmt: skip


class Three:
    """Sigint, Dispatch and Helm, each with something that waits."""

    def __init__(self) -> None:
        self.down: set[str] = set()
        self.calls: list[tuple[str, str, dict[str, str], Any]] = []
        self.lists: dict[str, Any] = {
            "sigint/ops/waiting-changes": [WAITS], "sigint/ops/site-alarms": [LISTED], "dispatch/waiting-changes": [SHELVES],
            "dispatch/api/standing-rules": [QUIET, {"id": "page:b", "name": "b", "on": False}], "helm/waiting-changes": [SETUP],
        }  # fmt: skip

    def __call__(self, r: httpx.Request) -> httpx.Response:
        at = f"{r.url.host}{r.url.path}"
        if r.url.host in self.down:
            return httpx.Response(500, text="busy")
        if r.method != "GET":
            self.calls.append((r.method, at, dict(r.url.params), json.loads(r.content) if r.content else None))
            return httpx.Response(202, json={"asked": True})
        return httpx.Response(200, json=self.lists[at]) if at in self.lists else httpx.Response(404, json={"detail": "Not Found"})


@pytest.fixture
def three() -> Three:
    return Three()


@pytest.fixture
def all_of_them(three: Three) -> TestClient:
    cfg = Config.model_validate({"site": "lake", "viewer": "adam", "panels": ["commands"], "live": {"enabled": False},
                                 "neighbors": {n: {"url": f"http://{n}"} for n in ("sigint", "dispatch", "helm")}})  # fmt: skip
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(three)))))


def test_what_waits_at_each_piece_is_one_list(all_of_them: TestClient, three: Three) -> None:
    got = all_of_them.get("/api/second-person").json()
    assert [(w["owner"], w["title"]) for w in got["waiting"]] == [
        ("sigint", "Turn off Bedroom is cold"), ("dispatch", "Shelve gas"), ("helm", "Loosen the setup of lake")]  # fmt: skip
    assert [(g["kind"], g["title"], g["weakened"]["how"]) for g in got["weakened"]] == [
        ("alarm", "Bedroom is cold", "off"), ("rule", "Gas alarms", "off")]  # fmt: skip
    one = all_of_them.get("/api/second-person", params={"entity": "ent_B"}).json()
    assert [len(one[k]) for k in ("waiting", "weakened")] == [1, 1], "a rule is about no thing"
    three.down = {"helm"}  # what the others have still shows
    panel = all_of_them.get("/api/panels/changes").json()
    assert [r["owner"] for r in panel["rows"]] == ["sigint", "dispatch"] and "helm" in panel["error"]
    assert list(all_of_them.get("/api/second-person").json()["errors"]) == ["helm"]


def test_a_slow_piece_hides_nothing_of_the_others_on_the_map(three: Three, monkeypatch: Any) -> None:
    import asyncio

    from conn import second
    from conn.neighbors import Partly

    cfg = Config.model_validate({"site": "lake", "neighbors": {x: {"url": f"http://{x}"} for x in ("sigint", "helm")}})
    n, get = Neighbors(cfg, transport=httpx.MockTransport(three)), Neighbors.get
    n.lists["helm"].some = True

    async def slow(self: Neighbors, name: str, path: str, **params: Any) -> Any:
        await asyncio.sleep(5 if name == "helm" else 0)
        return await get(self, name, path, **params)

    monkeypatch.setattr(Neighbors, "get", slow)
    monkeypatch.setattr(second, "SOON", 0.05)
    with pytest.raises(Partly, match="helm did not answer in time") as e:
        asyncio.run(second.on_the_map(n))
    assert [r["owner"] for r in e.value.rows] == ["sigint"]


def test_a_title_has_all_that_a_setup_loosens() -> None:
    does = ["a", "b", "c", "d"]
    assert title(SETUP | {"owner": "helm", "title": "Change pad's setup: a; b; c and 1 more", "does": does}) == (
        "Change pad's setup: a; b; c; d")  # fmt: skip


def test_one_that_never_listed_anything_misses_nothing(all_of_them: TestClient, three: Three) -> None:
    three.down = {"dispatch", "helm", "sigint"}
    assert all_of_them.get("/api/second-person").json()["errors"] == {}
    assert all_of_them.get("/api/panels/changes").json()["error"] is None


def test_an_answer_goes_to_the_one_whose_change_it_is(all_of_them: TestClient, three: Three) -> None:
    def act(action: str, target: str, **fields: Any) -> Any:
        r = all_of_them.post("/api/act", json={"action": action, "target": target, "fields": fields})
        return three.calls[-1] if r.status_code == 200 else r.status_code

    assert act("agree_change", "change_2", owner="dispatch")[1] == "dispatch/waiting-changes/change_2/agree"
    assert act("turn_down_change", "change_3", owner="helm", why="No")[1::2] == (
        "helm/waiting-changes/change_3/turn-down", {"by": "adam", "why": "No"})  # fmt: skip
    assert act("agree_change", "change_1")[1] == "sigint/ops/waiting-changes/change_1/agree"
    assert act("agree_change", "x", owner="relay") in (400, 422)
    two = {"why": "Painting", "until": "2026-12-20T12:00:00Z", "override": True}
    for given in (two | {"change": {"on": False}}, {"change": {"on": False} | two}):  # as the terminal and the phone send it
        sent = act("change_rule", "page:gas", version=1, **given)
        assert sent[2:] == ({"version": "1", "by": "adam", **two, "override": "true"}, {"on": False})
    assert act("change_rule", "page:gas", version=1, change={"on": False})[2:] == ({"version": "1", "by": "adam"}, {"on": False})
    assert act("save_process", "gas", version=1, process={}, why="Two steps")[2]["why"] == "Two steps"
    assert act("resume_case", "case_1", why="Done", override=True)[3] == {"person": "adam", "why": "Done", "override": True}
    assert act("return_alarm", "shelved_1")[3] == {"person": "adam"}


def test_the_terminal_says_what_became_of_a_rule() -> None:
    from conn.alarm_words import rule_tag, says_tag

    assert says_tag(rule_tag(QUIET), str).startswith("Off by kate, agreed by sam")
    assert says_tag(rule_tag(QUIET | {"on": True}), str).startswith("Without a sound by kate")
    assert [x[0] for x in alarms_tab.second_asks(QUIET, "on", "adam")] == ["why"]


@needs_node
def test_bringing_back_what_two_agreed_on_asks_somebody_else_why() -> None:
    assert NODE
    script = f"""let turn = 0; const said = [], sent = [], toast = x => said.push(x), esc = x => x;
      const box = {{value: "", setAttribute() {{}}, focus() {{}}}}, document = {{createElement: () => box}};
      {(STATIC / "second.js").read_text()}
      const button = () => ({{parentElement: {{before() {{}}}}}}), x = {{by: "kate", agreed_by: ["sam"]}};
      for (const [of, me] of [[x, "Kate"], [{{by: "kate"}}, "adam"]]) {{
        const b = button(); endsIt(b, of, me, f => sent.push(f)); b.onclick(); }}
      const b = button(); endsIt(b, x, "adam", f => sent.push(f)); b.onclick(); b.onclick(); box.value = " Done "; b.onclick();
      console.log(JSON.stringify([said, sent, sayTag(tagOf({json.dumps(QUIET | {"on": True})}))]))"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-500:]
    said, sent, tag = json.loads(out.stdout)
    assert said == ["Say why"] and sent == [{}, {}, {"why": "Done", "override": True}]
    assert tag == "Without a sound by kate, agreed by sam"


@needs_node
def test_the_phone_offers_a_yes_to_everybody_but_who_asked() -> None:
    assert NODE
    script = f"""const esc = x => String(x ?? ""), when = x => "@" + x, lasts = x => x;
      {(STATIC / "second.js").read_text()}
      const w = {json.dumps(WAITS | {"title": "Turn off Bedroom is cold"})}, g = {json.dumps(LISTED)};
      const el = {{"why-weaker": {{value: " Back "}}, "weaker-for": {{value: "4"}}}}, document = {{getElementById: id => el[id]}};
      console.log(JSON.stringify([changeCard(w, 0, "adam"), changeCard(w, 0, "Kate"), secondFields(g), secondFields({{}}),
        secondSaid(g, "adam", true), secondSaid(g, "kate", true), secondSaid(g, "adam"), secondSaid({{}}, "adam")]))"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-500:]
    theirs, mine, fields, none, back, own, off, free = json.loads(out.stdout)
    assert "Agree" in theirs and "New sensor" in theirs and "one more person" in theirs
    assert "Agree" not in mine and "Take it back" in mine
    assert "Off by kate, agreed by sam" in fields and "until @2026-12-20T20:00:00Z" in fields and none == ""
    assert '<option value="12">' in fields and '<option value="24">' not in fields, "no longer than the list allows"
    assert back == {"why": "Back", "override": True} and own == {"why": "Back"} and free == {}
    assert off["why"] == "Back" and off["until"].endswith("Z")


def test_its_file_takes_no_name_that_another_has() -> None:
    def names(text: str) -> set[str]:
        return set(re.findall(r"^(?:async )?(?:const|let|function) (\w+)", text, re.M))

    page = (STATIC / "mobile.html").read_text()
    others = [f for f in re.findall(r'src="/static/(\w+\.js)"', page) if f != "second.js"]
    ours = names((STATIC / "second.js").read_text())
    assert len(ours) > 10 and not ours & {n for f in others for n in names((STATIC / f).read_text())} | ours & names(page)
