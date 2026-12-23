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


@needs_node
def test_a_sign_in_that_ran_out() -> None:
    """Something in front of Conn answers with its sign-in, which the page sees as a redirect."""
    found = PHONE[PHONE.index("async function signInAgain(") : PHONE.index("function esc(")]
    fakes = """
      let leaving = false; const store = {}, session = Promise.resolve({}), signIn = false, token = () => "";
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
