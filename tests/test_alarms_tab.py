"""The terminal console's Alarms tab: everything that can page a person, and a change to it (areed145/conn#119)."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from rich.console import Console
from textual.pilot import Pilot
from textual.widgets import DataTable, Input, Select, Static

from conn import alarm_words as W
from conn import alarms_tab as A
from conn.app import Conn, create_app
from conn.console import Server, says_area
from conn.neighbors import Neighbors
from conn.settings import Config
from conn.tabs import alarms
from conn.tui import Ask, ConnConsole

from .test_alarms import HEARS, JOINED, KEPT, NOTE, RULE, SEEN, SITE_ALARM
from .test_standing import PIECE, js, needs_node

TRIAL = {
    "id": "attic", "version": 4, "status": "active", "stage": "trial", "over": False, "name": "lake/Attic", "unit": "°F",
    "at": "2026-12-20T08:00:00+00:00", "by": "adam", "times": [{"start": "2026-12-24T01:00:00+00:00", "end": None}],
    "alarm": {"entity": "lt-9", "role": "temperature", "limit": {"high": 110}, "summary": "Attic is hot", "stage": "trial",
              "trial_until": "2026-12-27T08:00:00+00:00", "severity": "major", "response": "Open the hatch"},
}  # fmt: skip
WHOLE = {
    "alarms": [KEPT | {"rule": RULE}, TRIAL | {"rule": RULE | {"alarm": "attic"}}], "site": [SITE_ALARM],
    "rules": [NOTE, HEARS | {"process": "alarm"}], "pieces": [PIECE], "errors": {}, "told": True,
    "processes": [{"name": "alarm", "can_change": True, "description": "",
                   "steps": [{"name": "triage", "title": "Accept it"}, {"name": "do_it"}]}],
}  # fmt: skip


def said(row: dict[str, Any], v: dict[str, Any]) -> str:
    page = Console(width=100, record=True, file=io.StringIO())
    page.print(A.view(row, v))
    return page.export_text()


def row(title: str, v: dict[str, Any] = WHOLE) -> dict[str, Any]:
    return next(r for r in A.rows_of(v) if r["title"] == title)


# -- the words --
LIMITS: list[dict[str, Any]] = [
    {"limit": {"low": 60}}, {"limit": {"high": 1.5, "on_delay": "30min"}}, {"limit": {"low": 1, "high": 2.0}},
    {"limit": {"high": 0.5, "holds": True, "on_delay": "1h"}}, {"limit": {"low": 0.5, "holds": True}}, {"limit": {"low": None}},
    {"forecast": {"low": 45, "horizon": "6h"}}, {"forecast": {"high": None, "horizon": "6h"}}, {"silent_after": "1D"}, {},
    {"limit": {"low": 3, "on_delay": "0min"}},
]  # fmt: skip
CONDITIONS: list[Any] = [
    JOINED["conditions"], {"any": JOINED["conditions"]["all"]}, {"all": JOINED["conditions"]["all"], "on_delay": "5min"},
    {"all": [{"any": JOINED["conditions"]["all"][:2]}, JOINED["conditions"]["all"][2]]}, {"not": JOINED["conditions"]["all"][0]},
    {"all": []}, {"all": "x"}, {"all": [{"place": "UPS", "role": "battery", "low": 25}]}, {"all": [None]}, {"any": [[]]},
    {"all": JOINED["conditions"]["all"][::-1]}, {"all": [{"entity": "lt-1", "role": "x"}, {"entity": "y", "high": 2}]},
]  # fmt: skip


@needs_node
def test_the_terminal_says_what_the_phone_says() -> None:
    """One alarm reads the same on both. The phone's own script is asked, so a word changed there fails here."""
    alarms = [(a, "°F", None) for a in LIMITS] + [({"conditions": c}, "", SEEN) for c in CONDITIONS]
    alarms += [({"conditions": c}, "", None) for c in CONDITIONS]
    theirs = js(f"{json.dumps(alarms)}.map(([a, u, s]) => saysWhen(a, u, s))")
    assert [W.says_when(*a) for a in alarms] == theirs

    times = ["0min", "5min", "90min", "1h", "24h", "1d", "3D", "30s", "", None, "soon"]
    assert [W.lasts(t) for t in times] == js(f"{json.dumps(times)}.map(lasts)")
    secs = [30, 45, 60, 90, 120, 600, 3600, 7200, 86400]
    assert [W.waits(s) for s in secs] == js(f"{json.dumps(secs)}.map(waits)")

    stages: list[dict[str, Any]] = [
        {"stage": "draft"}, {"stage": "trial", "status": "active"}, {"stage": "trial", "status": "paused"},
        {"stage": "trial", "status": "review"}, {"stage": "trial", "status": "active", "over": True}, {"status": "active"},
        {"status": "active", "unsure": True}, {"status": "active", "suppressed": {"mode": "home"}}, {"status": "paused"},
        {"status": "review"}, {"status": "review", "conditions": [{"true": False}]},
    ]  # fmt: skip
    assert [W.says_stage(g) for g in stages] == js(f"{json.dumps(stages)}.map(saysStage)")

    areas = [{"id": "lt-n", "name": "North", "role": "north-pumper", "why": None}, {"id": "lt-n", "role": "x"},
             {"why": "it is in no area"}, {"id": "lt-n", "name": "North", "why": "nobody holds north-pumper"}]  # fmt: skip
    assert [says_area(a) for a in areas] == js(f"{json.dumps(areas)}.map(saysArea)")
    assert says_area(areas[0]) == "North, which north-pumper has"
    held = [{"site": "field", "suppressed": s} for s in ({"mode": "home"}, {"mode": "workover", "of": "GL-12"})]
    assert [W.says_held(g) for g in held] == js(f"{json.dumps(held)}.map(saysHeld)")
    assert W.says_held(held[1]) == "GL-12 is in mode workover"

    rules = [
        NOTE, HEARS, HEARS | {"on": False}, HEARS | {"match": ["sigint.lake.alert.opened"], "to": None},
        HEARS | {"when": [{"data.severity": "major"}]}, HEARS | {"alarms": {"room-cold": {"to": "ops"}}},
        NOTE | {"match": ["ha.>", "sigint.>"], "when": [{}, {"site": ["lake", "hewie"]}]}, HEARS | {"when": []},
        HEARS | {"areas": [{"place": "r=N", "to": "north"}, {"place": "r=M", "to": "north"}, {"place": "r=S", "to": "south"}]},
        HEARS | {"id": "trigger:p", "name": "stopped-pieces", "match": ["relay.*.piece.stopped"]},
    ]  # fmt: skip
    site: list[dict[str, Any]] = [
        SITE_ALARM, SITE_ALARM | {"class": "event"}, SITE_ALARM | {"site": None}, SITE_ALARM | {"site": "x", "on": False},
        SITE_ALARM | {"holds": True, "settings": {"high": 0.5, "summary": ""}, "role": "door", "name": "lake/Front Door"},
        SITE_ALARM | {"monitor": "silent:t", "settings": {"silent_after": "6h"}},
        SITE_ALARM | {"monitor": "forecast:t", "settings": {"low": 3, "horizon": "2h"}, "status": "review"},
        SITE_ALARM | {"monitor": "conditions:a", "role": None, "conditions": CONDITIONS[7], "settings": {}, "status": "paused"},
    ]  # fmt: skip
    for g in site:
        v = {"rules": rules, "errors": {}}
        ask = f"((g, v) => [siteTitle(g), saysSite(g), watching(g), saysHeard(g, v), v.rules.map(r => [hears(g, r), \
            saysHearing(r, g), saysTitle(r), saysHeard(g, {{...v, rules: [r]}})])])({json.dumps(g)}, {json.dumps(v)})"
        each = [[W.hears(g, r), W.says_hearing(r, g), W.says_title(r), W.says_heard(g, [r])] for r in rules]
        assert [W.site_title(g), W.says_site(g), W.watching(g), W.says_heard(g, rules), each] == js(ask), g
    for p in (PIECE, PIECE | {"to": None}, PIECE | {"title": "Nothing is heard from hewie", "after_s": 7200, "to": None}):
        for some in (rules, rules[:2]):
            ask = (
                f"((p, v) => [saysPiece(p), saysPieceHeard(p, v)])({json.dumps(p)}, {json.dumps({'rules': some, 'errors': {}})})"
            )
            assert [W.says_piece(p), W.says_piece_heard(p, some)] == js(ask)


def test_a_change_is_what_differs_and_what_was_changed_before() -> None:
    was = {"change": {"on": False, "low": 55, "to": None, "high": 40}, "settings": {"low": 55, "high": 80}}  # 40 isn't in use
    assert A.change_of(was, {"summary": "Cold"}) == {"low": 55, "summary": "Cold"}


# -- the list and one in full --
def test_every_one_is_in_one_list_by_name() -> None:
    got = [(r["title"], r["goes_off"], r["who_hears"], r["state"]) for r in A.rows_of(WHOLE)]
    assert got == [
        ("Attic is hot", "Above 110 °F", "Pages owner", "on trial"),
        ("Bedroom is cold", "Below 60 °F", "Opens a case for on-call", ""),
        ("Dispatch stopped", "Not working for 2 minutes", "Relay at lake pages adam itself", ""),
        ("Front door open", "Open for 10 minutes", "Pages owner", ""),
        ("Door opened", "“… opened”", "One quiet page to on-call", ""),
        ("Sigint alarms", "", "Opens a case for on-call", ""),
    ]
    away = A.rows_of(WHOLE | {"rules": [], "errors": {"dispatch": "no answer"}, "told": False})
    assert [r["who_hears"] for r in away] == ["", "", "Relay at lake pages adam itself", ""]


def test_one_that_is_going_off_is_on_top() -> None:
    now = [{"asset": "bedroom", "monitor": "limits:temperature", "since": "x", "stale": None}]
    v = WHOLE | {"site": [SITE_ALARM | {"status": "review"}], "now": now}
    first = A.rows_of(v)[0]
    assert (first["title"], first["state"]) == ("Bedroom is cold", "going off, not watching")


@needs_node
def test_both_say_the_same_of_what_is_going_off() -> None:
    now = [{"asset": "a", "monitor": "limits:p", "stale": None}, {"asset": "b", "monitor": "limits:p", "stale": "x"}]
    for ask in (["a", "limits:p"], ["a", "silent:p"], ["a", None], ["b", "limits:p"], ["b", None], [None, None], ["c", None]):
        assert W.going(ask[0], ask[1], now) == js(f"going(...{json.dumps(ask)}, {json.dumps(now)})"), ask
    assert W.going("a", None, now) == "going off" and W.going("b", None, now) == "going off, no news"


def test_a_rule_names_what_the_event_fills_in() -> None:
    page = said(row("Door opened"), WHOLE)
    assert "(name) opened" in page and "{data" not in page
    assert W.filled("{data[action]} on {data[target]}") == "(action) on (target)" and W.filled(None) == ""


def test_one_in_full_has_its_steps_and_its_original() -> None:
    page = said(row("Bedroom is cold"), WHOLE)
    for x in ("goes off when", "Below 60 °F", "Bedroom · temperature", "lake's setup", "told through", "1 Accept it", "2 Do it"):
        assert x in page, x
    assert "the original" not in page
    changed = SITE_ALARM | {"settings": {"low": 50, "summary": "Bedroom is cold"}, "change": {"low": 50}, "by": "adam", "at": "x"}
    v = WHOLE | {"site": [changed]}
    page = said(row("Bedroom is cold", v), v)
    assert "Below 50 °F" in page and "Below 60 °F, “Bedroom is cold”" in page and "by adam" in page
    page = said(row("Attic is hot"), WHOLE)
    assert "It would have gone off once so far" in page and "still going on" in page and "would hear" in page
    assert "Accept it" in page and "Open the hatch" in page
    assert "At least 1 alarm tells people through this" in said(row("Sigint alarms"), WHOLE)
    assert "Do it" in said(row("Sigint alarms"), WHOLE)
    off = WHOLE | {"rules": [NOTE, HEARS | {"process": "alarm", "on": False}]}
    assert "Accept it" in said(row("Attic is hot"), WHOLE) and "Accept it" not in said(row("Attic is hot"), off)
    unsure = WHOLE | {
        "alarms": [KEPT | {"rule": RULE, "note": "lake's mode isn't known", "alarm": KEPT["alarm"] | {"modes": ["away"]}}]
    }
    assert "lake's mode isn't known" in said(row("Front door open", unsure), unsure)
    assert "It works" in said(row("Dispatch stopped"), WHOLE)


@pytest.mark.parametrize("odd", [
    {"conditions": {"all": [{"entity": 4, "low": "x"}]}}, {"summary": 5, "limit": "x"}, {"conditions": [None], "modes": 3},
    {"forecast": 4, "response": ["x"]},
])  # fmt: skip
def test_a_draft_that_makes_no_sense_is_listed_and_hides_no_other(odd: dict[str, Any]) -> None:
    v = WHOLE | {"alarms": [{"id": "odd", "version": 1, "stage": "draft", "alarm": odd, "rule": None}]}
    rows = A.rows_of(v)
    assert len(rows) == 5
    assert "draft" in said(next(r for r in rows if r["id"] == "alarm/odd"), v)


def test_a_long_name_is_cut_in_the_list_only() -> None:
    long = "Bedroom Temperature has stopped reporting: check it in Home Assistant, and its battery"
    rows = A.rows_of(WHOLE | {"site": [SITE_ALARM | {"settings": {"low": 60, "summary": long}}]})
    line = next(x for x in alarms({A.ALARMS: rows}, False) if x.row["title"] == long)
    assert line.cells["title"] == "Bedroom Temperature has stopped reporting…"
    assert long in said(line.row, WHOLE)


def test_a_limit_has_a_number_and_a_door_has_none() -> None:
    """A sensor that only sends changes ``holds`` too, and its limit is still a number."""
    kitchen = SITE_ALARM | {"holds": True, "settings": {"low": 60, "on_delay": "15min", "summary": "Cold"}}
    assert [f.name for f in A.fields_of(A.SITE, kitchen, [])] == ["low", "on_delay", "summary"]
    door = SITE_ALARM | {"holds": True, "settings": {"high": 0.5, "on_delay": "10min", "summary": "Open"}}
    assert [f.name for f in A.fields_of(A.SITE, door, [])] == ["on_delay", "summary"]


def test_what_can_be_done_goes_by_what_it_is() -> None:
    every = {"change_alarm", "restore_alarm", "change_rule", "change_piece", "restore_piece", "remove_alarm", "save_alarm"}
    assert A.takes(row("Bedroom is cold"), WHOLE, every) == {"off": "change_alarm", "change": "change_alarm"}
    assert A.takes(row("Sigint alarms"), WHOLE, every) == {"off": "change_rule"}  # a trigger is only on or off
    assert set(A.takes(row("Attic is hot"), WHOLE, every)) == {"change", "on", "longer", "remove"}
    assert set(A.takes(row("Front door open"), WHOLE, every)) == {"change", "remove"}
    assert A.takes(row("Bedroom is cold"), WHOLE, set()) == {}  # a console that only looks
    old = WHOLE | {"errors": {"dispatch": "too old to list its rules"}}  # who hears of a made one is still known
    assert "remove" in A.takes(row("Attic is hot"), old, every)
    down = old | {"told": False}
    assert A.takes(row("Attic is hot"), down, every) == {}  # who hears can't be looked after
    fixed = WHOLE | {"rules": [HEARS | {"can": []}]}
    assert A.takes(row("Sigint alarms", fixed), fixed, every) == {}


# -- on the screen --
class Pieces:
    """Sigint, Dispatch and Relay with an alarm of each kind."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, str], Any]] = []
        self.no: dict[str, httpx.Response] = {}

    def __call__(self, r: httpx.Request) -> httpx.Response:
        path, q = f"{r.url.host}{r.url.path}", dict(r.url.params)
        if r.method != "GET":
            self.calls.append((r.method, path, q, json.loads(r.content) if r.content else None))
            if (no := self.no.get(path)) and "dry_run" not in q:
                return no
            return httpx.Response(200, json={"warnings": ["cases for 1 alarm stop"]} if "dry_run" in q else {"pending": True})
        lists = {
            "sigint/ops/alarms": [{k: x for k, x in a.items() if k != "rule"} for a in WHOLE["alarms"]],  # type: ignore[attr-defined]
            "dispatch/api/recipients": [RULE, RULE | {"alarm": "attic"}], "sigint/ops/site-alarms": WHOLE["site"],
            "dispatch/api/standing-rules": WHOLE["rules"], "relay/api/pieces": WHOLE["pieces"],
            "dispatch/api/processes": WHOLE["processes"], "dispatch/api/on-call": [{"role": "ops", "people": ["kate"]}],
            "dispatch/api/triggers": [],
        }  # fmt: skip
        return httpx.Response(200, json=lists.get(path, []))


@pytest.fixture
def pieces() -> Pieces:
    return Pieces()


@pytest.fixture
def console(pieces: Pieces) -> Iterator[Any]:
    def make(**kw: Any) -> ConnConsole:
        cfg = Config.model_validate({
            "site": "lake", "viewer": "adam", "panels": ["alerts", "health"], "live": {"enabled": False},
            "neighbors": {n: {"url": f"http://{n}"} for n in ("sigint", "dispatch", "relay")},
        })  # fmt: skip
        app = create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(pieces))))
        server = Server("http://conn", transport=httpx.ASGITransport(app=app))
        return ConnConsole(server, splash=False, tab="alarms", **kw)

    yield make


async def until(p: Pilot[Any], what: Any) -> None:
    for _ in range(400):
        if what():
            return
        await p.pause(0.03)
    raise AssertionError("it never came to be")


def says(app: ConnConsole, where: str) -> str:
    con = Console(width=100, color_system=None)
    with con.capture() as got:
        con.print(app.screen.query_one(where, Static).content)
    return got.get()


async def go_to(p: Pilot[Any], app: ConnConsole, title: str) -> None:
    await until(p, lambda: app.screen_stack[0].query("#alarms-rows"))
    table = app.screen_stack[0].query_one("#alarms-rows", DataTable)
    await until(p, lambda: table.row_count == 6)
    at = [title in map(str, table.get_row_at(i)) for i in range(6)].index(True)
    table.move_cursor(row=at)
    await until(p, lambda: title in says(app, "#alarms-detail"))


@pytest.mark.parametrize("size", [(140, 45), (48, 34)])
async def test_the_tab_lists_them_and_shows_one(console: Any, size: tuple[int, int]) -> None:
    app = console()
    async with app.run_test(size=size) as p:
        await go_to(p, app, "Bedroom is cold")
        await until(p, lambda: "Opens a case for on-call" in says(app, "#alarms-detail"))
        assert "2 Do it" in says(app, "#alarms-detail")
        await p.press("slash", *"door", "enter")
        await until(p, lambda: app.screen.query_one("#alarms-rows", DataTable).row_count == 2)


async def test_a_limit_is_moved(console: Any, pieces: Pieces) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Bedroom is cold")
        await p.press("e")
        await until(p, lambda: isinstance(app.screen, A.Form))
        box = app.screen.query(Input).first()
        assert box.value == "60"
        for wrong in ("cold", "5,5"):  # a comma for a point is no 55
            app.screen.query_one("#why", Static).update("")
            box.value = wrong
            await p.press("enter")
            await until(p, lambda: "give a number" in says(app, "#why"))
        assert pieces.calls == []
        box.value = "55"
        pieces.no["sigint/ops/site-alarms/bedroom:limits:temperature"] = httpx.Response(422, json={"detail": "never below 56"})
        await p.press("enter")
        await until(p, lambda: "never below 56" in says(app, "#why"))  # the owner's words, and what was typed is still there
        assert box.value == "55"
        pieces.no.clear()
        await p.press("enter")
        await until(p, lambda: not isinstance(app.screen, A.Form))
    method, path, q, sent = pieces.calls[-1]
    assert (method, path, q) == ("PUT", "sigint/ops/site-alarms/bedroom:limits:temperature", {"version": "0", "by": "adam"})
    assert sent == {"low": 55, "on": True}


async def test_who_hears_is_picked_from_who_holds_a_role(console: Any, pieces: Pieces) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Door opened")
        await p.press("e")
        await until(p, lambda: isinstance(app.screen, A.Form))
        app.screen.query(Select).first().value = "ops"
        app.screen.query(Input).first().focus()
        await p.press("enter")
        await until(p, lambda: pieces.calls and not isinstance(app.screen, A.Form))
    assert pieces.calls[-1][3] == {"to": "ops", "on": True}


async def test_turning_one_off_says_what_goes_quiet_with_it_first(console: Any, pieces: Pieces) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Sigint alarms")
        await p.press("o")
        await until(p, lambda: isinstance(app.screen, Ask))
        assert "Cases for 1 alarm stop." in says(app, "#what") and "dry_run" in pieces.calls[-1][2]
        await p.press("escape")
        await p.pause(0.1)
        assert len(pieces.calls) == 1
        await p.press("o")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")
        await until(p, lambda: len(pieces.calls) == 3)
    assert pieces.calls[-1][3] == {"on": False} and "dry_run" not in pieces.calls[-1][2]


async def test_a_trial_is_turned_on_or_goes_on_or_is_removed(console: Any, pieces: Pieces) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        for key, n in (("o", 2), ("l", 3), ("x", 6)):
            await go_to(p, app, "Attic is hot")
            await p.press(key)
            await until(p, lambda: isinstance(app.screen, Ask))
            await p.press("enter")
            await until(p, lambda n=n: len(pieces.calls) == n)
            await until(p, lambda: not isinstance(app.screen, Ask))
    check, on, longer, may, gone, rule = pieces.calls
    assert "dry_run" in check[2] and not {"stage", "trial_until"} & set(on[3]) and on[3]["summary"] == "Attic is hot"
    assert longer[3]["stage"] == "trial" and longer[3]["trial_until"] > "2026-12-27T08"
    assert "dry_run" in may[2] and [x[:2] for x in (gone, rule)] == [
        ("DELETE", "sigint/ops/alarms/attic"), ("DELETE", "dispatch/api/recipients/attic")]  # fmt: skip


async def test_a_console_that_only_looks_offers_nothing(console: Any) -> None:
    app = console(read_only=True)
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Bedroom is cold")
        await p.press("e", "o", "x")
        await p.pause(0.2)
        assert len(app.screen_stack) == 1


async def test_a_field_that_nobody_touched_is_not_sent(console: Any, pieces: Pieces, monkeypatch: Any) -> None:
    """A text from a YAML block ends in a line break, which the form doesn't keep."""
    rules = [NOTE | {"message": "{data.name} opened\n"}, HEARS]
    monkeypatch.setitem(WHOLE, "rules", [*rules, HEARS | {"id": "trigger:b", "name": "b", "process": "alarm"}])
    monkeypatch.setitem(WHOLE, "alarms", WHOLE["alarms"][:1])
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Door opened")
        await p.press("e")
        await until(p, lambda: isinstance(app.screen, A.Form))
        app.screen.query(Select).first().value = "ops"
        app.screen.query(Input).first().focus()
        await p.press("enter")
        await until(p, lambda: pieces.calls and not isinstance(app.screen, A.Form))
    assert pieces.calls[-1][3] == {"to": "ops", "on": True}


async def test_a_change_with_no_answer_says_it_may_be_there(console: Any, pieces: Pieces) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Bedroom is cold")
        await p.press("e")
        await until(p, lambda: isinstance(app.screen, A.Form))
        app.screen.query(Input).first().value = "55"
        pieces.no["sigint/ops/site-alarms/bedroom:limits:temperature"] = httpx.Response(503, text="busy")
        await p.press("enter")
        await until(p, lambda: "may have been done all the same" in " ".join(says(app, "#why").split()))


async def test_an_alarm_removed_without_its_rule_says_so(console: Any, pieces: Pieces) -> None:
    app = console()
    async with app.run_test(size=(120, 45)) as p:
        await go_to(p, app, "Attic is hot")
        pieces.no["dispatch/api/recipients/attic"] = httpx.Response(409, json={"detail": "somebody changed it"})
        await p.press("x")
        await until(p, lambda: isinstance(app.screen, Ask))
        await p.press("enter")
        await until(
            p, lambda: any("is removed, but" in n.message and "somebody changed it" in n.message for n in app._notifications)
        )
