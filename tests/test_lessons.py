"""What cases teach, as the phone's page draws it and sends it on (areed145/relay#59)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

STATIC = Path(__file__).parents[1] / "src/conn/static"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node")

OVER: dict[str, Any] = {
    "id": "case_5", "state": "closed", "retrospective": None, "retrospective_owed_by": "adam",
    "retrospective_because": ["it held <3> alerts"], "facts": [{"at": None, "text": "Kitchen is <cold>"}],
}  # fmt: skip
WRITTEN = {
    "lesson": "Check the <breaker>", "why": "It tripped", "by": "adam", "at": "2026-12-20T08:00:00Z",
    "follow_ups": [{"title": "Label <it>", "case_id": "case_6"}],
}  # fmt: skip


def run(what: str) -> Any:
    assert NODE
    page = (STATIC / "mobile.html").read_text().splitlines()
    helpers = "\n".join(line for line in page if line.startswith(("function esc(", "function when(")))
    spans = (STATIC / "processes.js").read_text()
    spans = spans[spans.index("const SPANS") : spans.index("const spoken")]
    fakes = """const unfolded = new Set(), els = {}, acts = [], said = [];
      const act = (...a) => acts.push(a), toast = m => said.push(m);
      const el = id => els[id] ||= {value: "", hidden: true, focus() {}}, document = {getElementById: el};"""
    own = (STATIC / "lessons.js").read_text()
    script = f"{helpers}\n{spans}\n{fakes}\n{own}\nconsole.log(JSON.stringify((() => {{ {what} }})()))"
    return json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)


def test_a_case_that_waits_shows_what_happened_and_the_form() -> None:
    page = run(f"return lookBack({json.dumps(OVER)})")
    assert "Kitchen is &lt;cold&gt;" in page and "it held &lt;3&gt; alerts" in page
    assert '<div id="looking-back" >' in page and "Nothing to learn" in page


def test_one_that_was_written_shows_it_and_can_be_written_again() -> None:
    page = run(f"return lookBack({json.dumps(OVER | {'retrospective_owed_by': None, 'retrospective': WRITTEN})})")
    assert "<b>Check the &lt;breaker&gt;</b>" in page and '<a href="#/case/case_6">Label &lt;it&gt;</a>' in page
    assert '<div id="looking-back" hidden>' in page and "Write it again" in page and "Nothing to learn" not in page
    assert ">Check the &lt;breaker&gt;</textarea>" in page


def test_nothing_can_be_written_while_its_site_cant_be_reached() -> None:
    away = OVER | {"copied": {"site": "hewie", "reachable": False}}
    page = run(f"return lookBack({json.dumps(away)})")
    assert "Kitchen is &lt;cold&gt;" in page and "<button" not in page and "<textarea" not in page
    assert "<button" in run(f"return lookBack({json.dumps(away | {'copied': {'site': 'hewie', 'reachable': True}})})")


def test_no_other_case_asks() -> None:
    for c in (OVER | {"state": "open"}, OVER | {"facts": None}):  # still open, or an older Dispatch
        assert run(f"return lookBack({json.dumps(c)})") == ""
    page = run(f"return lookBack({json.dumps(OVER | {'retrospective_owed_by': None})})")
    assert "Looking back" not in page and "Write down what you learned" in page


def test_what_is_sent() -> None:
    steps = """wireLookBack({id: "case_5"}); el("send-lesson").onclick(); el("lesson").value = " Check it ";
      el("left").value = "Label it\\n\\n Buy one ";
      el("send-lesson").onclick(); el("no-lesson").onclick(); return [said, acts];"""
    said, acts = run(steps)
    assert said == ["Say what to do or check first the next time"]
    kept = {"lesson": "Check it", "why": "", "follow_ups": ["Label it", "Buy one"]}
    assert acts == [["write_retrospective", "case_5", kept], ["skip_retrospective", "case_5"]]


def test_the_best_lesson_is_open_and_the_others_folded() -> None:
    one = {"title": "Kitchen <1>", "body": "Check it\n\nWhy: <x>", "source": "case_1", "why": "same alarm"}
    rows = [one, {"title": "B", "body": "Y", "source": "outages.md"}]
    page = run(f"return learned({json.dumps(rows)})")
    assert "<b>Check it</b>" in page and "Why: &lt;x&gt;" in page and '<a href="#/case/case_1">Kitchen &lt;1&gt;</a>' in page
    assert page.count("<a ") == 1, "a lesson can come from something else than a case"
    assert "<summary>1 more</summary>" in page and run("return learned([]) + learned(undefined)") == ""


def test_which_cases_are_big_in_words_and_as_a_form() -> None:
    rule = {"priority": "high", "lasted": "90m", "alerts": 3, "unconfirmed": True}
    says = run(f"return bigSays({json.dumps(rule)})")
    assert "at high priority or above that lasted 90m or more, or with 3 alerts or more, or with a command" in says
    assert run("return bigSays({})") == "No case asks what was learned from it."
    assert '<option value="90m" selected>' in run(f"return bigForm({json.dumps(rule)})"), "one the list doesn't have stays"
    got = run("""el("big-lasted").value = "1h"; el("big-alerts").value = "4"; const one = bigIn(el);
      el("big-priority").value = "high"; el("big-alerts").value = "x"; el("big-unseen").value = "yes";
      return [one, bigIn(el)];""")
    assert got[0] == {"priority": None, "lasted": None, "alerts": 4, "unconfirmed": False}, "how long is about a priority"
    assert got[1] == {"priority": "high", "lasted": "1h", "alerts": "x", "unconfirmed": True}


DRAFT = {
    "id": "lsd_1", "case_id": "case_5", "title": "The <breaker>", "next_time": "Check <it> first", "happened": "It tripped",
    "why": "", "body": "Check <it> first\n\nWhat happened: It tripped",
    "rests_on": {"next_time": ["e2", "e9"], "happened": ["e2"]},
    "evidence": [{"key": "e2", "text": "jean reset <it>"}],
}  # fmt: skip


def test_a_draft_shows_what_it_rests_on_and_what_is_sent() -> None:
    page = run(f"return drafted({json.dumps(DRAFT)})")
    assert "<b>Check &lt;it&gt; first</b>" in page and page.count("jean reset &lt;it&gt;") == 2 and "Why it happened" not in page
    assert run("return drafted(null) + toCheck([])") == ""
    said, acts = run(f"""wireDrafted(null); wireDrafted({json.dumps(DRAFT)});
      el("accept-lesson").onclick(); el("send-words").onclick();
      el("lesson-title").value = "A "; el("lesson-body").value = "B"; el("send-words").onclick();
      el("lesson-why").value = " No "; el("send-no").onclick(); return [said, acts];""")
    assert said == ["A lesson needs a title and what to do"]
    assert acts == [["accept_lesson", "lsd_1"], ["accept_lesson", "lsd_1", {"title": "A", "body": "B"}],
                    ["decline_lesson", "lsd_1", {"why": "No"}]]  # fmt: skip
    page = run(f"return toCheck({json.dumps([DRAFT] * 6)})")
    assert page.count('href="#/case/case_5"') == 5 and "And 1 more" in page


PAGE: dict[str, Any] = {
    "entity": "ent_VALVE", "name": "Main <valve>", "by": "adam", "updated": "2026-12-20T08:00:00Z", "version": 1, "statements": [
        {"id": "stm_1", "text": "It <sticks>", "evidence": [{"key": "1", "text": "Seen <once>"}],
         "doubts": {"1": "it was <removed>"}},
        {"id": "stm_2", "text": "It is loud", "evidence": [{"key": "1", "text": "jean said"}], "doubts": {}}],
}  # fmt: skip
CHANGE = {
    "id": "knd_1", "entity": "ent_VALVE", "name": "Main <valve>", "change": "Oil <it>",
    "evidence": [{"key": "e1", "text": "Manual <4>"}],
    "changes": [{"key": "c1", "do": "add", "text": "Oil <it>", "was": "", "evidence": ["e1", "e7"], "why": "<so>"},
                {"key": "c2", "do": "remove", "text": "", "was": "It <sticks>", "evidence": [], "why": ""}],
}  # fmt: skip


def test_what_is_known_says_what_is_in_doubt_and_what_is_sent() -> None:
    page = run(f"return knownHere({json.dumps(PAGE)}, {json.dumps(CHANGE)})")
    assert "It &lt;sticks&gt;" in page and "it was &lt;removed&gt;" in page and "&lt;so&gt;" in page
    assert "Manual &lt;4&gt;" in page
    assert 'id="holds-0"' in page and 'id="holds-1"' not in page and "Take out: It &lt;sticks&gt;</textarea>" in page
    assert not any(x in page for x in ("<sticks>", "<it>", "<so>", "<4>"))
    assert run("return knownHere(null, null) + knownOfCase([]) + knownOfCase(undefined) + toKnow([])") == ""
    said, acts = run(f"""wireKnown(null, null); wireKnown({json.dumps(PAGE)}, {json.dumps(CHANGE)});
      el("holds-0").onclick(); el("accept-known").onclick(); el("send-known").onclick();
      el("words-c1").value = "Oil it "; el("send-known").onclick();
      el("known-why").value = " No "; el("send-unknown").onclick(); return [said, acts];""")
    assert said == ["Nothing is left of it: decline it instead"]
    assert acts == [["confirm_statement", "ent_VALVE", {"statement": "stm_1"}], ["accept_knowledge", "knd_1"],
                    ["accept_knowledge", "knd_1", {"words": {"c1": "Oil it"}, "without": ["c2"]}],
                    ["decline_knowledge", "knd_1", {"why": "No"}]]  # fmt: skip
    case = run(f"return knownOfCase([{json.dumps(PAGE)}])")
    assert "Known about Main &lt;valve&gt;" in case and 'href="#/thing/ent_VALVE"' in case
    assert case.count("look at this again") == 1
    assert run(f"return toKnow({json.dumps([CHANGE] * 6)})").count('href="#/thing/ent_VALVE"') == 5


def test_a_lesson_of_an_agent_has_a_page_since_it_has_no_case() -> None:
    own = DRAFT | {"case_id": None, "origin": "<x>", "happened": "", "rests_on": {}, "evidence": []}
    assert 'href="#/lesson/lsd_1"' in run(f"return toCheck({json.dumps([own])})")
    page = run(f"return drafted({json.dumps(own)})")
    assert "An agent says that it learned this, from &lt;x&gt;." in page and "this case" not in page
    assert "Seer drafted it from this case." in run(f"return drafted({json.dumps(DRAFT)})")
