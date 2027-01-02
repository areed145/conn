"""Notifications on this device: what the service worker shows and opens, and getting there past a sign-in (areed145/conn#59)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import conn
from conn.app import create_app
from conn.settings import Config

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
PHONE = (STATIC / "mobile.html").read_text()
TEAMS = PHONE[PHONE.index("const picked = ") : PHONE.index("/* What was decided on the case")]  # whose step the buttons are for
needs_node = pytest.mark.skipif(NODE is None, reason="needs node")

# as much of a browser as the two scripts use
BROWSER = """
const kept = new Map(), says = {}, out = [], shown = [];
const cache = {put: async (k, r) => kept.set(k, await r.text()),
               match: async k => kept.has(k) ? new Response(kept.get(k)) : undefined,
               delete: async k => kept.delete(k)};
globalThis.caches = {open: async () => cache};
"""
WORKER = """
globalThis.self = {location: {origin: "https://conn.example"}, addEventListener: (n, f) => says[n] = f, clients: {
  matchAll: async () => windows, openWindow: async x => { out.push(["open", x]); }},
  registration: {getNotifications: async ({tag}) => shown.filter(n => n.tag === tag), showNotification: async (title, o) => {
    if (o.renotify && (o.silent || !o.tag)) throw new TypeError("a browser refuses this");
    shown.push({title, ...o, close() { shown.splice(shown.indexOf(this), 1); }}); }}};
const fire = async (name, e) => { let done; says[name]({...e, waitUntil: p => done = p}); await done; };
const push = page => fire("push", {data: {json: () => typeof page === "string" ? JSON.parse(page) : page}});
const tap = n => fire("notificationclick", {notification: {data: n.data, close() {}}});
"""


def run(script: str) -> Any:
    assert NODE
    code = f"{script}\n.then(x => console.log(JSON.stringify(x)));"
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def worker(steps: str, windows: str = "[]") -> Any:
    return run(f"{BROWSER}const windows = {windows};{WORKER}{(STATIC / 'sw.js').read_text()}\n(async () => {{ {steps} }})()")


def page(steps: str, hash: str = "", **more: Any) -> Any:
    """push.js in a page at ``hash``."""
    at = {"secure": True, "ua": "Chrome", "permission": "default", "standalone": False} | more
    fakes = f"""
      const at = {json.dumps(at)};
      globalThis.location = {{hash: {json.dumps(hash)}}};
      globalThis.window = globalThis; globalThis.isSecureContext = at.secure;
      globalThis.document = {{addEventListener: (n, f) => says[n] = f, hidden: false}};
      Object.defineProperty(globalThis, "navigator", {{value: {{userAgent: at.ua, standalone: at.standalone, maxTouchPoints: 5,
        serviceWorker: {{addEventListener: (n, f) => says[n] = f, register: async () => {{}}}}}}}});
      globalThis.matchMedia = () => ({{matches: false}}); globalThis.PushManager = class {{}};
      globalThis.Notification = {{permission: at.permission}};
      const draw = () => out.push("draw");
    """
    return run(f"{BROWSER}{fakes}{(STATIC / 'push.js').read_text()}\n(async () => {{ {steps} }})()")


PAGE = '{title: "Freezer warm", body: "12 °F", link: "http://lake-nuc:8110/m/#/case/7", tag: "case-7", quiet: false}'


@needs_node
def test_one_notification_for_a_case_and_a_quiet_one_makes_no_sound() -> None:
    first, then = worker(f"await push({PAGE}); const a = [...shown]; await push({{...{PAGE}, quiet: true}}); return [a, shown];")
    assert [(n["title"], n["body"], n["silent"], n["renotify"]) for n in first] == [("Freezer warm", "12 °F", False, True)]
    assert [(n["silent"], n["renotify"]) for n in then] == [(True, False)]


@needs_node
def test_something_shows_even_for_words_that_cant_be_read() -> None:
    assert [n["title"] for n in worker('await push("not json"); return shown;')] == ["Something needs a look"]


@needs_node
@pytest.mark.parametrize(
    ("link", "opens"),
    [
        ("http://lake-nuc:8110/m/#/case/7", "/m/#/case/7"),  # at the address Conn is open at, whatever the link says
        ("https://evil.example/steal#/case/7", "/m/"),
        ("javascript:alert(1)", "/m/"),
        ("", "/m/"),
    ],
)
def test_a_tap_opens_conn_and_nothing_else(link: str, opens: str) -> None:
    got = worker(f"await push({{...{PAGE}, link: {json.dumps(link)}}}); await tap(shown[0]); return out;")
    assert got == [["open", opens]]


@needs_node
def test_a_tap_goes_to_the_window_that_is_open() -> None:
    window = '[{url: "https://conn.example/m/#/", focus: async () => {}, postMessage: m => out.push(["tell", m])}]'
    got = worker(f'await push({PAGE}); await tap(shown[0]); return [out, JSON.parse(kept.get("/m/landing")).hash];', window)
    assert got == [[["tell", "landing"]], "#/case/7"]


ASKED = """
globalThis.Notification = {maxActions: MOST};
globalThis.fetch = async (path, o) => { out.push([o.method || "GET", path, o.body ? JSON.parse(o.body) : null]);
  return o.redirect !== "manual" ? null : o.method ? ACT : CASE; };
"""
WAITING = 'Response.json({case: {state: "open", triage: "pending"}})'
CUT_OFF = 'Response.json({case: {state: "open", triage: "pending", copied: {site: "hewie", reachable: REACHED}}})'


def asked(steps: str, most: int = 2, case: str = WAITING, act: str = "Response.json({})") -> Any:
    fakes = ASKED.replace("MOST", str(most)).replace("CASE", case).replace("ACT", act)
    press = "const press = action => fire('notificationclick', {action, notification: {...shown[0], close() {}}});"
    return worker(f"{fakes}{press}await push({PAGE}); {steps}")


@needs_node
@pytest.mark.parametrize(
    ("how", "has"),
    [
        ({}, ["accept", "decline"]),
        ({"most": 0}, []),  # an iPhone: nothing is asked either
        ({"case": 'Response.json({case: {state: "open", triage: "accepted"}})'}, []),
        ({"case": CUT_OFF.replace("REACHED", "true")}, ["accept", "decline"]),
        ({"case": CUT_OFF.replace("REACHED", "false")}, []),  # its site can't be reached, so no answer would be taken
        ({"case": '{type: "opaqueredirect", ok: false}'}, []),  # a sign-in that ran out
        ({"case": 'Promise.reject(new TypeError("offline"))'}, []),
    ],
)
def test_buttons_only_while_the_case_waits_for_an_answer(how: dict[str, Any], has: list[str]) -> None:
    [note], calls = asked("return [shown, out];", **how)
    assert [a["action"] for a in note.get("actions", [])] == has and note["title"] == "Freezer warm"
    assert calls == ([] if how.get("most") == 0 else [["GET", "/api/case/7", None]])


@needs_node
def test_a_quiet_page_has_no_buttons() -> None:
    assert asked(f"await push({{...{PAGE}, quiet: true}}); return shown.map(n => n.actions || null);") == [None]


@needs_node
def test_accept_on_the_notification() -> None:
    out, note = asked('await press("accept"); return [out.slice(1), shown.at(-1)];')
    assert out == [["POST", "/api/act", {"action": "accept_case", "target": "7", "fields": {}}]]
    assert (note["title"], note["body"], note["silent"]) == ("Accepted", "Freezer warm", True)


@needs_node
@pytest.mark.parametrize(
    "act", ['new Response("", {status: 409})', '{type: "opaqueredirect", ok: false}', "Promise.reject(new Error())"]
)
def test_an_accept_that_didnt_go_through_opens_the_case(act: str) -> None:
    out, landing, notes = asked(
        'await press("accept"); return [out.at(-1), JSON.parse(kept.get("/m/landing")), shown.length];', act=act
    )
    assert out == ["open", "/m/#/case/7"] and landing["tap"] == "accept" and notes == 1
    assert 'tapped.how === "accept"' in PHONE  # and the case says so, over its answers


@needs_node
def test_an_accept_that_didnt_go_through_never_leaves_nothing() -> None:
    steps = 'self.clients.openWindow = async () => { throw 0; }; await press("accept"); return shown.at(-1).title;'
    assert asked(steps, act='new Response("", {status: 409})') == "Not accepted yet. Tap to open it"


@needs_node
def test_a_page_that_waits_for_its_buttons_isnt_shown_over_a_newer_one() -> None:
    slow = f"new Promise(r => setTimeout(() => r({WAITING}), 40))"
    steps = (
        f'shown.length = 0; await Promise.all([push({PAGE}), push({{...{PAGE}, title: "Cleared", quiet: true}})]); return shown;'
    )
    assert [n["title"] for n in asked(steps, case=slow)] == ["Cleared"]


@needs_node
def test_a_page_that_couldnt_be_shown_doesnt_stop_the_next() -> None:
    fails = """const as = self.registration.showNotification; shown.length = 0;
      self.registration.showNotification = async () => { self.registration.showNotification = as; throw new Error("no"); };"""
    assert len(asked(f"{fails} await push({PAGE}).catch(() => {{}}); await push({PAGE}); return shown;")) == 1


@needs_node
def test_false_alarm_on_the_notification_opens_the_case_to_say_what_it_was() -> None:
    out, landing = asked('await press("decline"); return [out.slice(1), JSON.parse(kept.get("/m/landing"))];')
    assert out == [["open", "/m/#/case/7"]] and (landing["hash"], landing["tap"]) == ("#/case/7", "decline")


@needs_node
def test_the_answers_come_up_only_after_a_tap_and_also_past_a_sign_in() -> None:
    tap = 'kept.set("/m/landing", JSON.stringify({hash: "#/case/7", tap: "decline", at: Date.now()})); await firstPage(draw);'
    assert page(f"{tap} return tapped;") == {"hash": "#/case/7", "how": "decline"}
    again = 'await keepLanding("#/case/7"); tapped = null; await landing(); return tapped;'
    assert page(f"{tap} {again}") == {"hash": "#/case/7", "how": "decline"}
    assert page('await keepLanding("#/case/7"); await firstPage(draw); return tapped;') is None


@needs_node
def test_after_a_sign_in_the_page_goes_where_the_notification_led_once() -> None:
    assert page('await keepLanding("#/case/7"); await firstPage(draw); return [location.hash, out, kept.size];') == [
        "#/case/7",
        [],
        0,
    ]
    assert page("await firstPage(draw); return [location.hash, out];") == ["", ["draw"]]
    # an address left from before the sign-in doesn't win over the notification, nor does the page's own place
    both = 'await keepLanding("#/case/7"); await keepLanding("#/"); await firstPage(draw); return [location.hash, out];'
    assert page(both, "#/case/3") == ["#/case/7", []]
    # it got there without one: nothing is left for the next time
    assert page('await keepLanding("#/case/7"); await firstPage(draw); return [out, kept.size];', "#/case/7") == [["draw"], 0]
    old = 'kept.set("/m/landing", JSON.stringify({hash: "#/case/7", at: Date.now() - 11 * 60 * 1000}));'
    assert page(f"{old} await firstPage(draw); return [location.hash, out];") == ["", ["draw"]]


@needs_node
def test_an_open_page_goes_there_when_told_or_shown() -> None:
    wait = "await new Promise(r => setTimeout(r, 20));"
    for told in ('says.message({data: "landing"})', "says.visibilitychange()"):
        got = page(f'await firstPage(draw); await keepLanding("#/case/7"); {told}; {wait} return location.hash;', "#/reach")
        assert got == "#/case/7"


@needs_node
@pytest.mark.parametrize(
    ("at", "says"),
    [
        ({"secure": False}, "https address"),
        ({"ua": "iPhone Safari"}, "Home Screen first"),
        ({"ua": "iPhone Safari", "standalone": True}, ""),
        ({"permission": "denied"}, "turned off on this device"),
        ({}, ""),
    ],
)
def test_why_notifications_cant_be_turned_on(at: dict[str, Any], says: str) -> None:
    got = page("return noPush();", **at)
    assert says in got if says else got == ""


LOAD = """
  const load = async (url, answer, mode = "navigate") => {
    globalThis.fetch = answer; let got = "left alone";
    says.fetch({request: {url: "https://conn.example" + url, mode, method: "GET"}, respondWith: r => got = r});
    got = await got; return got.status === 503 ? await got.text() : got;
  };
"""


@needs_node
@pytest.mark.parametrize("answer", ["async () => { throw new TypeError('Load failed'); }", "async () => ({status: 530})"])
def test_a_page_says_when_conn_cant_be_reached(answer: str) -> None:
    got = worker(f"{LOAD} return load('/m/', {answer});")
    assert "Conn can't be reached" in got and "Try again" in got


@needs_node
def test_nothing_else_comes_between_the_browser_and_a_sign_in() -> None:
    steps = f"""{LOAD} const sign = {{type: "opaqueredirect", status: 0}}, down = async () => {{ throw new Error("down"); }};
      return [await load("/m/", async () => sign), await load("/api/cases", down, "cors"),
        await load("/m/sw.js", down, "cors")];"""
    assert worker(steps) == [{"type": "opaqueredirect", "status": 0}, "left alone", "left alone"]


@needs_node
def test_a_home_screen_has_the_worker_without_notifications() -> None:
    steps = "navigator.serviceWorker.register = async at => { out.push(at); }; await firstPage(() => {}); return out;"
    assert page(steps, standalone=True) == ["/m/sw.js"] and page(steps) == []


@needs_node
@pytest.mark.parametrize("answer", [
    "() => Promise.reject(new TypeError('Failed to fetch'))",
    "async () => new Response('<html>error 1033', {status: 530})",
    "async () => new Response('error code: 1033', {status: 530})",
])  # fmt: skip
def test_an_action_says_when_conn_cant_be_reached(answer: str) -> None:
    found = PHONE[PHONE.index("const unreached") : PHONE.index("function esc(")]
    fakes = f"""const session = Promise.resolve({{}}), signIn = false, token = () => "";
      const ofProject = path => path;
      globalThis.sessionStorage = {{removeItem() {{}}}}; globalThis.fetch = {answer};"""
    got = run(f"{fakes}{found}\n(async () => api('/api/act', {{method: 'POST'}}).catch(e => e.message))()")
    assert got.startswith("Conn can't be reached, so this may not have gone through")
    owner = "globalThis.fetch = async () => new Response('{\"detail\": \"Dispatch timed out\"}', {status: 502});"
    assert run(f"{fakes}{found}{owner}\n(async () => api('/api/act').catch(e => [e.message, e.status]))()") == [
        "Dispatch timed out",
        502,
    ]


@needs_node
@pytest.mark.parametrize(("waiting", "leads"), [
    (None, ["#/case/7", ""]),
    ('{hash: "#/case/7", tap: "decline", at: Date.now() - 11 * 60000}', ["#/case/7", "decline"]),  # a long outage
    ('{hash: "#/case/8", tap: "open", at: Date.now()}', ["#/case/8", "open"]),
    ('{hash: "#/case/8", tap: "open", at: Date.now() - 864e5}', ["#/case/7", ""]),
])  # fmt: skip
def test_try_again_leads_back_to_where_it_was(waiting: str | None, leads: list[str]) -> None:
    script = (STATIC / "sw.js").read_text()
    script = script[script.index("<script>") + 8 : script.index("</script>")].replace("${LANDING}", "conn-landing")
    fakes = f"""{BROWSER} const again = {{click() {{ return this.onclick(); }}}};
      const location = {{hash: "#/case/7", reload: () => out.push("reload")}};
      const document = {{getElementById: () => again}};
      const navigator = {{serviceWorker: {{addEventListener: (n, f) => says[n] = f}}}};
      {f'kept.set("/m/landing", JSON.stringify({waiting}));' if waiting else ""}"""
    steps = """await again.click(); const {hash, tap, at} = JSON.parse(kept.get("/m/landing"));
      says.message(); await new Promise(r => setTimeout(r, 5)); return [[hash, tap], Date.now() - at < 5000, out];"""
    assert run(f"(async () => {{ {fakes}{script} {steps} }})()") == [leads, True, ["reload", "reload"]]


@needs_node
def test_a_sign_in_that_ran_out() -> None:
    """Something in front of Conn answers with its sign-in, which the page sees as a redirect."""
    found = PHONE[PHONE.index("async function signInAgain(") : PHONE.index("function esc(")]
    fakes = """
      let leaving = false; const store = {}, session = Promise.resolve({}), signIn = false, token = () => "";
      const ofProject = path => path;
      globalThis.sessionStorage = {getItem: k => store[k], setItem: (k, v) => store[k] = v, removeItem: k => delete store[k]};
      const location = {hash: "#/case/7", reload: () => out.push("reload")}, keepLanding = async h => { out.push(h); };
      globalThis.fetch = async (path, o) => { out.push(o.redirect); return {type: "opaqueredirect"}; };
    """
    steps = """
      const said = await api("/api/act", {method: "POST"}).catch(e => e.message);
      await api("/api/case/7", {stay: true}).catch(e => { if (e.status !== 401) throw e; });
      api("/api/case/7"); api("/api/panels/triage"); await new Promise(r => setTimeout(r, 20)); return [said, out];
    """
    said, out = run(f"{BROWSER}{fakes}{found}\n(async () => {{ {steps} }})()")
    assert "didn't go through" in said
    assert out == ["manual"] * 4 + ["#/case/7", "reload"]  # once, and not for the action or while something is typed


@needs_node
@pytest.mark.parametrize(
    ("others", "asks"),
    [
        ([("untested", "always")], True),
        ([("failing", "always"), ("confirmed", "unanswered")], True),  # the failing one gets the page, the other much later
        ([("confirmed", "unanswered")], False),  # it moves up, so it gets every page
        ([("confirmed", "failed")], False),
        ([("failing", "always"), ("confirmed", "failed")], False),
    ],
)
def test_removing_the_only_way_that_works_asks_first(others: list[tuple[str, str]], asks: bool) -> None:
    ways = [
        {"channel": "a", "address": str(n), "state": s, "when": w} for n, (s, w) in enumerate([("confirmed", "always"), *others])
    ]
    script = (STATIC / "reach.js").read_text()
    assert run(f"{script}\n(async () => lastThatWorks({json.dumps(ways)}, 0))()") is asks


def again(steps: str) -> Any:
    """How to reach me on a device whose browser gives a new address each time, and a Relay that keeps the ways."""
    fakes = """
      let n = 0, sub = null, refuse = null, saved = [], els = {}, add = null;
      const key = "AAAA", browser = {
        getSubscription: async () => sub,
        subscribe: async () => sub = {endpoint: "https://push/" + ++n, options: {applicationServerKey: fromB64url(key)},
          getKey: () => new Uint8Array(3), unsubscribe: async () => { sub = null; }},
      };
      const store = {}, localStorage = {getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }};
      globalThis.localStorage = localStorage;
      Object.defineProperty(globalThis, "navigator", {value: {userAgent: "Chrome", serviceWorker: {register: async () => {},
        getRegistration: async () => ({pushManager: browser}), ready: Promise.resolve({pushManager: browser})}}});
      globalThis.window = globalThis; globalThis.isSecureContext = true; globalThis.PushManager = class {};
      globalThis.matchMedia = () => ({matches: false});
      globalThis.Notification = {permission: "granted", requestPermission: async () => "granted"};
      const esc = String, when = String, toast = m => out.push(m), location = {hash: "#/reach"}, route = () => reachView();
      const el = id => els[id] ||= {dataset: {}, setAttribute() {}};
      const document = {getElementById: id => el(id)};
      const main = {set innerHTML(h) { els = {}; add = el("conn"); add.dataset.to = "conn"; },
        querySelectorAll: q => q.startsWith("[data-set") ? [add] : []};
      const api = async (path, o) => {
        if (!o) return {person: "adam", set_by: "self", version: 1,
          channels: [{name: "conn", type: "webpush", key, addresses: []}],
          ways: saved.map(w => ({...w}))};
        if (refuse) { const e = refuse; refuse = null; throw e; }
        saved = JSON.parse(o.body).fields.reach.ways.map(w => ({state: "confirmed", ...w})); return {};
      };
      const tapOn = async () => {
        await reachView(); add.onclick(); const b = els["save-way"];
        if (!b) return els.where.innerHTML; b.onclick(); await new Promise(r => setTimeout(r, 10));
      };
      const ways = () => saved.map(w => w.address.split("#")[0]);
    """
    scripts = "".join((STATIC / f"{name}.js").read_text() for name in ("alarms", "push", "reach"))
    return run(f"{BROWSER}(async () => {{ {fakes}{scripts}\n{steps} }})()")


@needs_node
@pytest.mark.parametrize("refused", ["", "refuse = Object.assign(new Error('No'), {status: 409}); await tapOn();"])
@pytest.mark.parametrize("stopped", ["saved[1].state = 'failing';", "sub = null;"])  # by Relay, or the browser
def test_turning_notifications_on_again_replaces_the_old_way(refused: str, stopped: str) -> None:
    steps = f"""saved = [{{channel: "ha", address: "phone", when: "always", state: "confirmed"}}];
      await tapOn();
      const first = ways(); {stopped} {refused} await tapOn(); return [first, ways(), sub.endpoint, await tapOn()];"""
    first, then, at, last = again(steps)
    assert first == ["phone", "https://push/1"] and then == ["phone", at] and at != "https://push/1"
    assert "gets them already" in last


@needs_node
def test_two_people_on_one_device_keep_each_others_notifications() -> None:
    steps = """await tapOn(); const adam = saved; saved = []; await tapOn(); const beth = saved;
      sub = null; saved = adam; await tapOn(); const now = ways(); saved = beth; await tapOn();
      return [now, ways(), sub.endpoint];"""
    assert again(steps) == [["https://push/2"], ["https://push/2"], "https://push/2"]


@needs_node
def test_a_way_from_before_addresses_were_noted_is_known_and_the_current_ones_settings_stay() -> None:
    steps = """await tapOn(); const old = saved[0]; delete store["push-had"]; await reachView(); sub = null;
      saved = [{channel: "ha", address: "phone", when: "always"}, {...old, when: "unanswered"}];
      await browser.subscribe(); saved.push({...old, address: sub.endpoint + "#", when: "failed", state: "failing"});
      await tapOn(); return saved.map(w => [w.address.split("#")[0], w.when]);"""
    assert again(steps) == [["phone", "always"], ["https://push/3", "failed"]]


def case_page(tapped: str, triage: str = "pending", then: str = "", more: str = "") -> Any:
    """The case page at #/case/7, as far as its HTML and the answers over it go."""
    script = TEAMS
    script += PHONE[PHONE.index("async function caseView(") : PHONE.index("async function route(")]
    script += "".join((STATIC / name).read_text() for name in ("aside.js", "visits.js", "notes.js"))
    route = PHONE[PHONE.index("async function route(") : PHONE.index('window.addEventListener("hashchange"')]
    fakes = f"""
      const acts = [], removed = [], putTyped = () => {{}}, els = {{}}, main = {{innerHTML: ""}}, location = {{hash: "#/case/7"}};
      let turn = 0, tapped = {tapped}, over = null;
      const el = id => els[id] ||= {{hidden: true, dataset: {{}}, className: "over",
        firstElementChild: {{removeAttribute() {{}}}},
        parentElement: {{remove() {{}}}}, remove() {{ removed.push(id); }},
        removeAttribute() {{ this.className = ""; }}, click() {{ this.onclick(); }}}};
      const document = {{getElementById: id => main.innerHTML.includes(`id="${{id}}"`) ? el(id) : null,
        querySelector: () => over, querySelectorAll: () => []}};
      const esc = x => String(x ?? ""), when = esc, mins = esc, toast = () => {{}}, act = (...a) => acts.push(a);
      const projectsFirst = () => null, siteLabel = x => esc(x);
      const priority = () => "", steps = priority, stepForm = priority, retired = priority;
      const investigation = priority, impact = priority, decided = priority, decisionForm = priority, wireDecision = priority;
      const learned = priority, lookBack = priority, wireLookBack = priority;
      const optionsCard = priority, wireOptions = priority, wentBy = () => [], toLookBackOn = priority;
      const drafted = priority, wireDrafted = priority, toCheck = priority, knownOfCase = priority;
      var toAsk = priority, askedFor = priority;  // commands.js, when it is there, has its own
      const alerts = priority, values = priority, valuesNow = priority, timeline = priority, errors = priority;
      let api = async () => ({{case: {{id: "7", title: "Freezer", state: "open", triage: "{triage}",
        data: {{response: "Look"}}}}}});
    """
    return run(f"{fakes}{script}{more}{route}\n(async () => {{ await caseView('7'); {then} }})()")


HERE = '{hash: "#/case/7", how: "open"}'


@needs_node
def test_each_of_several_teams_finds_its_own_step_on_the_case() -> None:
    """areed145/relay#579: the buttons are for the viewer's step, and a tap on another one moves them there."""
    tow = {"id": "t1", "title": "Count the vehicles", "queue": "tow", "state": "ready", "mark": "Nobody came"}
    power = {"id": "t2", "title": "Try the standby", "queue": "techops", "state": "ready"}
    then = f"""
      const seen = html => [html.match(/aria-pressed="true"[^]*?<b>(.*?)</)?.[1],
        html.includes('id="take"'), html.includes("teams at work")];
      const tasks = {json.dumps([tow, power])}, got = [], tap = {{dataset: {{step: "t1"}}}};
      document.querySelectorAll = q => q === "[data-step]" ? [tap] : [];
      const show = async (yours, viewer, some = tasks) => {{
        api = async () => ({{viewer, yours, case: {{id: "7", title: "Storm", state: "open", triage: "accepted", tasks: some}}}});
        await caseView("7"); got.push(seen(main.innerHTML)); }};
      await show([], "pat"); await show(["t2"], "ray"); await show(["t2"], null);
      await show(["t2"], "ray", [tasks[0], {{...tasks[1], assignee: "ray"}}]);
      const all = main.innerHTML; globalThis.asksFor = () => false;
      await show(["t2"], "ray", [tasks[1]]);
      await show(["t2"], "ray"); els.take.click(); els.done.onclick();
      tap.onclick(); await 0; await caseView("7"); got.push(seen(main.innerHTML)); els.take.click();
      return [got, all.includes("You have it"), all.includes("Count the vehicles: Nobody came"), acts.map(a => a.slice(0, 2))];
    """
    got, have, mark, acts = case_page("null", "accepted", then)
    count, standby = "Count the vehicles", "Try the standby"
    assert got == [[count, True, True], [standby, True, True], [standby, False, True], [standby, False, True],
                   [None, False, False], [standby, True, True], [count, True, True]]  # fmt: skip
    assert have and mark
    assert acts == [["claim_task", "t2"], ["complete_task", "t2"], ["claim_task", "t1"]]


@needs_node
def test_the_answers_come_up_over_a_case_that_waits_and_was_tapped() -> None:
    html = "return main.innerHTML;"
    assert 'class="sheet"' in case_page(HERE, then=html) and "See the case first" in case_page(HERE, then=html)
    for tapped, triage in (("null", "pending"), ('{hash: "#/case/8", how: "open"}', "pending"), (HERE, "accepted")):
        got = case_page(tapped, triage, html)
        assert "sheet" not in got and ('id="accept"' in got) is (triage == "pending")
    asks = 'return [els.why.hidden, main.innerHTML.includes("sheet")];'
    assert case_page(HERE.replace("open", "decline"), then=asks) == [False, True]


@needs_node
@pytest.mark.parametrize("triage", ["pending", "accepted"])
def test_a_case_whose_site_cant_be_reached_offers_no_answer(triage: str) -> None:
    """relay#356: Dispatch would refuse every one. It says so, and where to answer it."""
    page = """const was = await api(); was.case.tasks = [{id: "t", state: "claimed", title: "Look"}];
      was.case.copied = {site: "hewie", reachable: REACHED}; was.no_news = NEWS; api = async () => was;
      await caseView("7"); return main.innerHTML;"""
    there = case_page(HERE, triage, page.replace("REACHED", "true").replace("NEWS", "null"))
    assert "<button" in there and "can't be reached" not in there
    news = '{site: "hewie", since: "8:00", cut_off: true}'
    away = case_page(HERE, triage, page.replace("REACHED", "false").replace("NEWS", news))
    assert "<button" not in away.split('id="saying"')[0] and "sheet" not in away
    assert "hewie can't be reached since 8:00, so this may have changed and can only be answered there." in away


@needs_node
def test_putting_the_answers_away_forgets_only_their_own_tap() -> None:
    see = 'els.answer.dataset.at = "#/case/7"; els.see.click(); return [tapped, removed];'
    assert case_page(HERE, then=see) == [None, ["gist"]]
    assert case_page(HERE, then='tapped = {hash: "#/case/8"}; ' + see)[0] == {"hash": "#/case/8"}


@needs_node
@pytest.mark.parametrize("left", ["#/", "#/handover", "#/handover/3", "#/command/9"])
def test_a_page_that_loads_late_isnt_drawn_over_the_case_opened_since(left: str) -> None:
    views = PHONE[PHONE.index("function to(h)") : PHONE.index("async function caseView(")]
    command = (STATIC / "commands.js").read_text()
    late = {
        "/api/panels/triage": {"rows": []},
        "/api/handovers": {"offers": []},
        "/api/panels/undecided": {"rows": []},
        "/api/panels/retrospectives": {"rows": []},
        "/api/handover": {"draft": {"note": {}}, "offers": [], "people": []},
        "/api/handover/3": {"handover": {"role": "on-call"}},
        "/api/command/9": {"command": {"action": "set"}},
    }
    go = f"""
      const late = {json.dumps(late)}, opened = api, answer = [];
      api = path => path in late ? new Promise(done => answer.push(() => done(late[path]))) : opened(path);
      location.hash = {json.dumps(left)}; const leaving = route();
      location.hash = "#/case/7"; await route(); const html = main.innerHTML;
      answer.forEach(f => f()); await leaving; return [answer.length > 0, html.includes("Freezer"), main.innerHTML === html];
    """
    assert case_page("null", then=go, more=views + command) == [True, True, True]


def answering(steps: str) -> Any:
    """The page's own case, command and handover pages, with act() and what it keeps, as far as boxes to type in go."""
    script = TEAMS + PHONE[PHONE.index("const TYPED") : PHONE.index("function values(")]
    script += PHONE[PHONE.index("async function handoverView(") : PHONE.index("/* The way to the other pieces")]
    script += PHONE[PHONE.index("async function caseView(") : PHONE.index("async function route(")]
    script += PHONE[PHONE.index("const typing =") : PHONE.index("setInterval(")]
    script += "".join((STATIC / name).read_text() for name in ("commands.js", "aside.js", "visits.js", "notes.js"))
    fakes = """
      const store = {}, said = [], sent = [], location = {hash: "#/case/7"}, DONE = {}, says = {};
      const does = {getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: k => { delete store[k]; }};
      const sessionStorage = new Proxy(store, {get: (t, k) => does[k] ?? t[k]});
      let turn = 0, tapped = null, els = {}, answer = null, drawn = 0;
      let task = {id: "a", state: "claimed", assignee: "adam", title: "A"};
      const attr = (id, a) => (new RegExp(`id="${id}"[^>]*data-${a}="([^"]*)"`).exec(main.html) || [])[1];
      const el = id => els[id] ||= {id, value: "", defaultValue: "", hidden: true, disabled: false,
        dataset: {typed: attr(id, "typed")}, closest: () => boxOf(id), focus() {}, click() { return this.onclick(); },
        querySelector: q => el(id + " " + q)};
      const boxOf = id => {
        const before = main.html.slice(0, main.html.indexOf(`id="${id}"`));
        const box = el([...before.matchAll(/id="([^"]+)" hidden/g)].at(-1)[1]);
        box.removeAttribute = () => { box.hidden = false; }; return box; };
      const main = {html: "", set innerHTML(h) { this.html = h; els = {}; drawn++; }, addEventListener: (n, f) => says[n] = f,
        querySelectorAll: () => [...main.html.matchAll(/id="([^"]+)"[^>]*data-typed/g)].map(m => el(m[1]))};
      const document = {activeElement: null, getElementById: id => id === "me" ? {addEventListener: (n, f) => says[n] = f}
          : main.html.includes(`id="${id}"`) ? el(id) : null,
        querySelectorAll: q => q.startsWith(".actions") ? Object.values(els).filter(e => e.onclick)
          : main.querySelectorAll()};
      const esc = x => String(x ?? ""), when = esc, mins = esc, none = () => "", toast = m => said.push(m), to = h => h.person;
      const siteLabel = esc;
      const priority = none, impact = none, investigation = none, alerts = none, values = none, timeline = none;
      const errors = none, retired = none;
      const decided = none, decisionForm = none, wireDecision = none;
      const drawSecond = none, learned = none, lookBack = none, wireLookBack = none, optionsCard = none,
        wireOptions = none, drafted = none, wireDrafted = none, knownOfCase = none;
      const steps = none, stepForm = none, scope = none, asksFor = () => false;
      const api = async (path, o) => {
        if (o && o.method) { sent.push(JSON.parse(o.body)); if (answer) throw answer; return {}; }
        if (path.includes("/handover/"))
          return {viewer: "kate", handover: {id: "3", by: "adam", role: "x", state: "offered"}};
        const triage = path.endsWith("/7") ? "pending" : "accepted";
        const others = [{id: "the door", title: "Door"}];
        const id = path.split("/").at(-1);
        return {others, viewer: "adam", case: {id, title: "Freezer", state: "open", triage, tasks: [task]}};
      };
      const route = async () => { turn++; const [, kind, id] = location.hash.split("/");
        if (kind === "case") await caseView(id); else if (kind === "handover") await handoverView(id);
        else main.innerHTML = ""; };
      const go = async hash => { location.hash = hash; await route(); };
      const type = (id, text) => { boxOf(id).hidden = false; el(id).value = text; says.input({target: el(id)}); };
      const no = status => Object.assign(new Error("No"), {status}), tick = () => new Promise(r => setTimeout(r, 5));
      const shown = id => [el(id).value, boxOf(id).hidden];
    """
    return run(f"(async () => {{ {fakes}{script}\n await route(); {steps} }})()")


@needs_node
@pytest.mark.parametrize(("page", "field", "button"), [
    ("#/case/7", "reason", "send-decline"), ("#/case/7", "into-id", "send-merge"), ("#/handover/3", "reason", "send-no"),
])  # fmt: skip
def test_what_was_typed_stays_until_the_answer_went_through(page: str, field: str, button: str) -> None:
    start = f"await go('{page}'); drawn = 0; type('{field}', 'the door'); "
    tap = f"await el('{button}').click(); await tick();"
    for status, times in (("undefined", 0), (502, 0), (401, 0), (409, 1)):  # refused: something changed, so the page shows what
        got = answering(f"{start} answer = no({status}); {tap} return [shown('{field}'), el('{button}').disabled, drawn];")
        assert got == [["the door", False], False, times]
    assert answering(f"{start} await go('#/'); await go('{page}'); return shown('{field}');") == ["the door", False]
    assert answering(f"{start} {tap} return [shown('{field}'), Object.keys(store)];") == [["", True], []]
    # it goes through after the person moved on: what they type there stays
    moved = f"""{start} const s = el('{button}').click(); await go('#/case/8'); type('told', 'x'); await s;
      return Object.keys(store);"""
    assert answering(moved) == ["typed #/case/8"]


@needs_node
@pytest.mark.parametrize("then", ['id: "b"', 'assignee: "kate"', 'offer: {handover_id: "3", by: "adam"}'])
def test_a_note_to_hand_a_step_on_is_for_that_step_and_who_has_it(then: str) -> None:
    start = "await go('#/case/8'); type('person', 'bob'); type('brief', 'about step a'); await go('#/'); "
    back = "await go('#/case/8'); return [shown('person'), shown('brief')];"
    assert answering(start + back) == [["bob", False], ["about step a", False]]
    assert answering(f"{start} task = {{...task, {then}}}; {back}") == [["", True], ["", True]]


@needs_node
def test_a_step_someone_else_has_is_not_offered_to_a_person() -> None:
    """Dispatch lets only its holder offer it; anyone can put it in a queue."""
    seen = """const has = () => ["give", "free"].map(id => main.html.includes(`id="${id}"`));
      await go("#/case/8"); const mine = has(); task = {...task, assignee: "kate"}; await route(); const theirs = has();
      task = {...task, assignee: null}; await route(); return [mine, theirs, has()];"""
    assert answering(seen) == [[True, True], [False, True], [True, True]]


@needs_node
def test_a_page_with_what_was_typed_still_refreshes() -> None:
    steps = """await go("#/case/8"); type("person", "bob"); type("brief", "x"); document.activeElement = el("brief");
      const at = typing(); document.activeElement = null; const after = typing(); type("brief", ""); await route();
      const kept = shown("person"), sending = el("send-give").click(), during = typing(); await sending;
      return [at, after, kept, during, typing()];"""
    assert answering(steps) == [True, False, ["bob", False], True, False]


def test_the_page_isnt_drawn_again_under_a_list_that_is_open() -> None:
    again = PHONE[PHONE.index("setInterval(() => { if (!document.hidden") :].splitlines()[0]
    assert "#into:not([hidden]) select" in again  # a choice lost there could merge a case into the wrong one, which stays so


@needs_node
def test_a_button_is_tapped_once_while_its_answer_is_on_its_way() -> None:
    steps = """await go("#/case/8"); type("queue", "ops"); type("told", "x"); el("off").disabled = true;
      el("off").onclick = () => {};
      const late = caseView("8"); drawn = 0; answer = no(502); const sending = el("send-free").click();
      await late; const during = drawn; await sending; await tick();
      return [during, sent.length, el("send-free").disabled, el("off").disabled, shown("told")];"""
    assert answering(steps) == [0, 1, False, True, ["x", False]]


@needs_node
def test_signing_out_leaves_nothing_that_was_typed() -> None:
    assert answering("type('reason', 'x'); store.unsent = '{}'; store.other = '1'; says.submit(); return store;") == {
        "other": "1"
    }


@needs_node
def test_a_reason_about_a_command_stays_too() -> None:
    steps = """main.innerHTML = whyBox("lift-0", "Why?", "Lift", "lift hold_1").replace("<textarea", '<textarea id="t"');
      type("t", "it is safe"); main.innerHTML = main.html; putTyped(); return shown("t");"""
    assert answering(steps) == ["it is safe", False]
    script = (STATIC / "commands.js").read_text()
    assert script.count("  putTyped();") == 3 and script.count('"lift " + h.id') == 1


@needs_node
def test_a_sentence_for_seer_stays_over_a_sign_in() -> None:
    script = (STATIC / "processes.js").read_text()
    script = script[script.index("const seers") : script.index("\n}\n", script.index("function setUnsent(")) + 3]
    fakes = "const store = {}; globalThis.sessionStorage = {getItem: k => store[k] ?? null, setItem: (k, v) => store[k] = v};"
    page = f"(() => {{ {script} return {{unsent, setUnsent}}; }})()"  # each time as the page is loaded
    steps = f"""{page}.setUnsent("alarm", "Ask ops first"); const after = {page}, kept = after.unsent.alarm;
      after.setUnsent("alarm", ""); return [kept, Object.keys({page}.unsent)];"""
    assert run(f"{fakes}(async () => {{ {steps} }})()") == ["Ask ops first", []]


@needs_node
def test_another_cases_answers_go_before_the_next_case_has_loaded() -> None:
    go = """
      const gone = []; over = {dataset: {at: "#/case/7"}, remove() { gone.push(location.hash); }};
      api = () => new Promise(() => {});
      route(); location.hash = "#/case/8"; tapped = {hash: "#/case/8", how: "open"}; route(); return [gone, tapped.hash];
    """
    assert case_page(HERE, then=go) == [["#/case/8"], "#/case/8"]


def test_what_a_home_screen_needs_is_served() -> None:
    c = TestClient(create_app(Config.model_validate({"http": {"console": False}})))
    assert 'rel="manifest" href="/static/conn.webmanifest" crossorigin="use-credentials"' in PHONE  # a sign-in is a cookie
    manifest = c.get("/static/conn.webmanifest").json()
    assert (manifest["display"], manifest["start_url"]) == ("standalone", "/m/")
    for icon in [*(i["src"] for i in manifest["icons"]), "/static/icon-180.png"]:
        assert icon in PHONE or icon in json.dumps(manifest)
        assert c.get(icon).content.startswith(b"\x89PNG")
    for script in ("/m/sw.js", "/static/push.js", "/static/reach.js"):
        r = c.get(script)
        assert r.headers["content-type"].startswith("text/javascript") and r.headers["cache-control"] == "no-cache"
