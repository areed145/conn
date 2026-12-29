"""The web page's own script, run in Node.js. Skips when ``node`` is not on the PATH."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

import conn

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
PAGE = (STATIC / "console.html").read_text()
PHONE = (STATIC / "mobile.html").read_text()


def pressed(action: str, answer: str | None) -> list[dict[str, Any]]:
    """What the page sends when a person presses ``action`` and answers its prompt; None is Cancel."""
    found = re.search(r"^async function act\(.*?^}$", PAGE, re.M | re.S)
    assert found and NODE
    script = f"""
      const panels = [], sent = [], prompt = () => {json.dumps(answer)}, toast = () => {{}}, load = () => {{}};
      const api = async (path, opts) => {{ sent.push(JSON.parse(opts.body)); }};
      {found.group()}
      act({json.dumps(action)}, "cmd_1").then(() => console.log(JSON.stringify(sent)));
    """
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    sent: list[dict[str, Any]] = json.loads(out.stdout)
    return sent


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize("action", ["approve_command", "reject_command", "decline_case"])
def test_cancel_sends_nothing(action: str) -> None:
    assert pressed(action, None) == []


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize("note", ["", "checked with Kate"])
def test_ok_sends_the_note_even_an_empty_one(note: str) -> None:
    assert pressed("approve_command", note) == [{"action": "approve_command", "target": "cmd_1", "fields": {"note": note}}]


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize(("why", "sent"), [("", []), ("  ", []), ("stuck", [{"note": "stuck"}])])
def test_a_rejection_is_sent_only_with_its_reason(why: str, sent: list[dict[str, str]]) -> None:
    assert [s["fields"] for s in pressed("reject_command", why)] == sent


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize(
    ("panel", "reached", "offers"),
    [("triage", "true", ["accept_case", "decline_case", "open_case"]), ("triage", "false", ["open_case"]),
     ("work", "true", ["claim_task", "complete_task"]), ("work", "false", [])],
)
def test_a_case_whose_site_cant_be_reached_can_only_be_opened(panel: str, reached: str, offers: list[str]) -> None:
    at = PAGE.index("const unfolded")
    script = f"""
      const grid = {{querySelectorAll: () => []}}, document = {{getElementById: () => grid}}, esc = String, field = () => "";
      const ROW_ACTIONS = {PAGE.split("const ROW_ACTIONS = ")[1].split("};")[0]}}};
      let sel = -1, focus = 0, panels = [{{name: "{panel}", title: "Work", columns: ["title"], error: null,
        rows: [{{id: "case_9", copied: {{site: "hewie", reachable: {reached}}}}}]}}];
      {PAGE[at:PAGE.index("/* A piece's own console", at)]}
      {PAGE[PAGE.index("function draw()"):PAGE.index("function pick(n)")]}
      draw(); console.log(JSON.stringify([...grid.innerHTML.matchAll(/data-a="(\\w+)"/g)].map(m => m[1])));
      console.log(grid.innerHTML.includes("hewie can't be reached"));
    """
    assert NODE
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    has, says = out.stdout.splitlines()
    assert json.loads(has) == offers and json.loads(says) is (not offers)


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_what_an_alert_set_off_is_folded_under_it_and_it_leads_to_its_case() -> None:
    at = PAGE.index("const unfolded")
    under = [{"id": f"lake/w{i}", "summary": f"Well {i} <low>", "case_id": "case_1"} for i in (1, 2)]
    rows = [{"id": "lake/trip", "summary": "Compressor tripped", "set_off": "2 more", "case_id": "case_1", "knock_ons": under},
            {"id": "lake/x", "summary": "Door is open", "set_off": None, "case_id": None, "knock_ons": []}]  # fmt: skip
    script = f"""
      const grid = {{querySelectorAll: () => []}}, document = {{getElementById: () => grid}};
      const esc = s => String(s).replaceAll("<", "&lt;"), cell = (c, v) => esc(v ?? "");
      const ROW_ACTIONS = {PAGE.split("const ROW_ACTIONS = ")[1].split("};")[0]}}};
      let sel = -1, focus = 0, panels = [{{name: "alerts", title: "Alerts", columns: ["summary", "set_off"], error: null,
        rows: {json.dumps(rows)}}}];
      {PAGE[at:PAGE.index("/* A piece's own console", at)]}
      {PAGE[PAGE.index("function field("):PAGE.index("function pick(n)")]}
      const say = () => console.log(JSON.stringify([[...grid.innerHTML.matchAll(/<tr data-p/g)].length,
        [...grid.innerHTML.matchAll(/data-a="(\\w+)" data-id="(\\w*)"/g)].map(m => m[2]),
        grid.innerHTML.includes("Well 2 &lt;low>")]));
      draw(); say(); fold("lake/trip"); say(); fold("lake/trip"); say();
    """
    assert NODE
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    folded, opened, again = map(json.loads, out.stdout.splitlines())
    assert folded == again == [2, ["case_1"], False] and opened == [4, ["case_1"] * 3, True]


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize(("given", "color"), [("low", ""), ("normal", ""), ("high", "high"), ("urgent", "urgent"), ("<b>", "")])
def test_a_priority_says_that_it_is_one(given: str, color: str) -> None:
    script = "\n".join(line for line in PHONE.splitlines() if line.startswith(("function esc(", "function priority(")))
    assert NODE
    said = subprocess.run([NODE, "-e", f"{script}\nconsole.log(priority({json.dumps({'priority': given})}))"],
                          capture_output=True, text=True, check=True, timeout=30)  # fmt: skip
    name = given.replace("<", "&lt;").replace(">", "&gt;")
    assert said.stdout.strip() == f'<span class="chip {color}">{name} priority</span>'


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_what_you_accepted_stays_on_the_phones_first_page() -> None:
    found = re.search(r"^function yourWork\(.*?^}$", PHONE, re.M | re.S)
    assert found and NODE
    uses = tuple(f"function {name}(" for name in ("esc", "priority", "when", "to"))
    lines = [x for x in PHONE.splitlines() if x.startswith(uses)]

    cases = [{"id": "c1", "site": "hewie", "triage": "accepted", "title": "title of c1", "data": {"assignee": "jo"}},
             {"id": "c2", "triage": "pending", "title": "title of c2", "data": {}}]  # fmt: skip

    def shown(rows: list[dict[str, Any]], me: str = "jo", cases: list[dict[str, Any]] = cases) -> str:
        said = f"console.log(yourWork({json.dumps(rows)}, {json.dumps(cases)}, {json.dumps(me)}))"
        script = "\n".join([*lines, found.group(), said])
        return subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout

    def step(case: str, **more: Any) -> dict[str, Any]:
        return {"case_id": case, "case": f"title of {case}", "title": "Respond", "priority": "urgent", "assignee": "jo"} | more

    mine = shown([step("c1", due="2020-01-01T00:00:00Z")])
    assert "Your work" in mine and mine.count('href="#/case/c1"') == 1 and "title of c1" in mine and 'class="overdue"' in mine
    assert "hewie" in mine  # two sites can have the same alarm
    seers = shown([])  # what is next is Seer's, so Dispatch lists no step for whoever accepted it
    assert "Your work" in seers and 'href="#/case/c1"' in seers and "No step of it is yours now" in seers
    assert shown([], me="kim").strip() == "" == shown([], me="").strip()
    assert shown([step("c2", assignee=None)], cases=cases[1:]).strip() == ""  # it is in the triage list
    both = shown([step("c1", assignee=None)])  # the next step waits in the queue of a role jo has
    assert "For anyone with your role" in both and both.count('href="#/case/c1"') == 1
    two = shown([step("c1"), step("c1", assignee=None, title="Verify")])
    assert "Your work" in two and "Verify" in two
    free = shown([step("c3", assignee=None)], cases=[])
    assert "For anyone with your role" in free and "Your work" not in free
    offer = {"by": "jo", "person": "kim"}
    assert "offered to kim" in shown([step("c1", offer=offer)])  # still jo's until kim accepts
    assert "offered to kim" in shown([step("c3", assignee=None, offer=offer)], me="pat")  # nobody has it, so pat can still see it
    assert shown([step("c3", offer=offer)], me="kim").strip() == ""  # in the list of what is offered to kim


def test_no_page_on_the_phone_shows_a_bare_priority() -> None:
    assert PHONE.count("${priority(c)}") == 5 and "esc(c.priority)" not in PHONE


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize(("opened", "url", "says"), [
    ("https://conn.example.net/m/", "http://192.168.1.20:8096", True),
    ("https://conn.example.net/m/", "https://relay.example.net", False),
    ("https://conn.example.net/m/", ":8096", False),  # no VPN would help
    ("http://nuc:8110/m/", "http://192.168.1.20:8096", False),
    ("http://nuc:8110/m/", ":8096", False),
])
def test_the_phone_says_when_the_other_pieces_need_a_vpn(opened: str, url: str, says: bool) -> None:
    at, pieces = (re.search(rf"^function {name}\(.*?}}$", PHONE, re.M | re.S) for name in ("at", "pieces"))
    assert at and pieces and NODE
    rows = [{"piece": "conn", "url": "http://192.168.1.20:8110", "ok": True}, {"piece": "relay", "url": url, "ok": True}]
    script = "\n".join([f"const location = new URL({json.dumps(opened)}), esc = s => s;", at.group(), pieces.group(),
                        f"console.log(pieces({json.dumps(rows)}))"])
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=True).stdout
    assert ("over your VPN" in out) is says
    assert out.count("<a ") == 1  # Relay's; Conn doesn't link to itself


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_question_names_what_is_lifted() -> None:
    page = (STATIC / "console.html").read_text()
    act = page[page.index("async function act(") : page.index("/* Live updates")]
    rows = [{"id": "h1", "what": "everything at lake", "by": "kate"},
            {"id": "c1", "name": "Dock light", "action": "light.turn_on"}]
    script = f"""
      const panels = [{{rows: {json.dumps(rows)}}}], asked = [];
      const prompt = x => {{ asked.push(x); return null; }}, toast = () => {{}};
      {act}
      act("lift_hold", "h1").then(() => act("approve_command", "c1")).then(() => console.log(JSON.stringify(asked)));
    """
    assert NODE
    said = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)
    assert said == ["Lift everything at lake, on hold by kate. Why is it safe to go on?",
                    "Approve Dock light: light.turn_on. Note (optional)"]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_case_on_the_phone_leads_to_the_command_its_step_asked_for() -> None:
    asked = {"id": "cmd_7", "state": "pending", "action": "climate.set_temperature", "params": {"temperature": 68},
             "name": "Home <b>"}  # fmt: skip
    script = 'const esc = s => String(s ?? "").replace(/</g, "&lt;"), when = String;\n' + (STATIC / "commands.js").read_text()
    script += f"""\nconst a = {json.dumps(asked)};
      const all = [a, {{...a, state: "running"}}, {{...a, id: null, state: "new"}}, null];
      console.log(JSON.stringify(all.map(askedFor)));"""
    assert NODE
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    waits, runs, new, none = json.loads(out.stdout)
    assert "Home &lt;b>" in waits and "Temperature <b>68</b>" in waits and "It waits for a yes." in waits
    assert 'class="primary wide" id="to-command">Say yes or no<' in waits
    assert 'class="wide" id="to-command">See the command<' in runs
    assert "to-command" not in new and none == ""


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_case_shows_every_step_and_which_one_it_is_at() -> None:
    found = re.search(r"^function steps\(.*?^}$", PHONE, re.M | re.S)
    assert found and NODE
    names = ["triage", "heat", "constructor"]
    case = {"about": "Keep the pipes from freezing", "steps": [{"name": n, "title": n.upper()} for n in names],
            "tasks": [{"step": "triage", "state": "done"}, {"step": "heat", "state": "claimed"}]}  # fmt: skip
    script = f"const esc = String, titleOf = s => s.title;\n{found.group()}\n"
    script += f"const c = {json.dumps(case)};\n"
    script += "const heat = {step: 'heat', state: 'cancelled'};"
    script += "const gone = state => steps({...c, tasks: [{...heat, command: state && {state}}]});"
    script += "\nconsole.log(JSON.stringify([steps(c), steps({...c, steps: undefined}), "
    script += "...['confirmed', 'confirming', 'rejected', null].map(gone)]))"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    shown, older, *gone = json.loads(out.stdout)
    two = [{"name": "look", "title": "LOOK"}, {"name": "a", "title": "A", "branch": "x"},
           {"name": "b", "title": "B", "branch": "y"}, {"name": "c", "title": "C"}]  # fmt: skip
    script = f"const esc = String, titleOf = s => s.title;\n{found.group()}\n"
    script += f"console.log(steps({{steps: {json.dumps(two)}, tasks: []}}))"
    together = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    inside = '<li>At the same time<ul class="steps"><li class="">A</li><li class="">B</li></ul></li>'  # areed145/relay#579
    assert f'<li class="">LOOK</li>{inside}<li class="">C</li>' in together
    # the case closed on the step: because what it asked Helm for worked, or before anything came of it
    assert [re.search("HEAT <[^>]*>([^<]*)", x)[1] for x in gone] == ["done", "sent", "not done", "not done"]  # type: ignore[index]
    assert [re.sub("<[^>]*>", "", x) for x in re.findall("<li.*?</li>", shown)] == ["TRIAGE done", "HEAT now", "CONSTRUCTOR"]
    assert "Keep the pipes from freezing" in shown and older == ""


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize(("tapped", "words", "why", "got"), [
    (1, "", "", {"made": {"decided": "Stay home", "why": ""}}),
    (None, "Call Kate", "She is near", {"made": {"decided": "Call Kate", "why": "She is near"}}),
    (None, "Call Kate", " ", {"missing": "why"}),
    (None, "", "x", {"missing": "what you decided"}),
])  # fmt: skip
def test_a_decision_on_the_phone_is_an_option_or_words_with_a_why(tapped: int | None, words: str, why: str, got: Any) -> None:
    script = f"""{(STATIC / "forms.js").read_text()}
      const tapped = {json.dumps(tapped)}, values = {json.dumps({"#s-decided": words, "#s-because": why})};
      const option = tapped === null ? null : {{dataset: {{option: String(tapped)}}}};
      const el = {{querySelector: q => q in values ? {{value: values[q]}} : option}};
      console.log(JSON.stringify(decidedIn({{options: ["Drive out", "Stay home"]}}, el, "s")));
    """
    assert NODE
    said = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(said) == got


@pytest.mark.skipif(NODE is None, reason="needs node")
@pytest.mark.parametrize("page", [PAGE, PHONE], ids=["web", "phone"])
def test_a_tap_that_a_sign_in_swallowed_is_said(page: str) -> None:
    """The page is back as it was, so without a word a person thinks it was done (#130)."""
    found = page[page.index("const NOT_SENT = ") : page.index("function login() {")].removesuffix("async ")
    script = f"""
      const store = {{}}, said = [], toast = m => said.push(m);
      globalThis.sessionStorage = {{getItem: k => store[k], setItem: (k, v) => store[k] = v, removeItem: k => delete store[k]}};
      const back = async (name, opts) => {{
        said.length = 0;
        const session = Promise.resolve({{name: null}});
        {{ {found} if (opts) wasNotSent(opts); }}
        {{ const session = Promise.resolve({{name}}); {found} await session; await 0; }}
        return said.length;
      }};
      (async () => console.log(JSON.stringify([await back("adam", {{method: "POST"}}), await back("adam"),
        await back("adam", {{}}), await back("adam", {{stay: true}}), await back("adam", {{method: "POST", again: true}}),
        await back(null, {{method: "POST"}}), await back("adam")])))();
    """
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [1, 0, 0, 1, 0, 0, 1]  # once, and only once someone is signed in again
