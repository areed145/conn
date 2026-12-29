"""What each way to respond would cost, as Conn shows it where a person decides (areed145/relay#635)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from rich.console import Console

from conn import console as C
from conn.app import Conn, create_app
from conn.console import case_view, went_by
from conn.settings import Config

from . import conftest
from .conftest import Fake

STATIC = Path(__file__).parents[1] / "src/conn/static"
NODE = shutil.which("node")

START, SEND, ELSE = "Start it <here>", "Send a mechanic", "Something else"
ESTIMATES: dict[str, Any] = {
    START: {"takes": "45m", "at_most": "2h", "costs": 0, "works": 0.6, "otherwise": SEND, "needs": ["Gas"], "risk": "It trips"},
    SEND: {"takes": "4h", "costs": 900, "works": 1, "needs": [], "risk": ""},
}
WORTH = {"unit": "bbl/d", "value": 60, "money": "$", "every": "1d"}
STEP: dict[str, Any] = {
    "id": "tsk_1", "title": "What do we do?", "state": "claimed", "assignee": "adam", "case_id": "case_9",
    "decision": {"options": [START, SEND, ELSE], "estimates": ESTIMATES, "worth": WORTH, "opens": {START: "start"}},
}  # fmt: skip
NONE = {k: None for k in ("spent", "lost", "expected", "low", "high", "hours")}
COMPARED: dict[str, Any] = {
    "case_id": "case_9", "task_id": "tsk_1", "title": "What do we do?", "losing": {"value": 400, "unit": "bbl/d"}, "worth": WORTH,
    "options": [
        {"name": START, "estimate": ESTIMATES[START], "opens": "start", "spent": 360, "lost": 2558.33, "expected": 2918.33,
         "low": 750, "high": 6900, "hours": 2.55833, "cheapest": True},
        {"name": SEND, "estimate": ESTIMATES[SEND], "opens": None, "spent": 900, "lost": 4000, "expected": 4900,
         "low": 4900, "high": 4900, "hours": 4, "cheapest": False},
        {"name": ELSE, "estimate": None, "opens": None, **NONE, "cheapest": False},
    ],
    "result": {"method": "compare_options", "refused": None, "flag": None, "basis": "each option's own cost",
               "says": f"{START} costs least: about $2,920, against $4,900 for {SEND}."},
}  # fmt: skip


# -- the case
def test_a_case_asks_seer_only_when_its_step_has_estimates(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    assert c.get("/api/case/case_9").json()["options"] is None
    assert not [x for x in fake.calls if x[2] == "/cases/case_9/options"]
    fake.cases = [conftest.FREEZER | {"tasks": [STEP]}]
    v = c.get("/api/case/case_9").json()
    assert v["options"] is None and "seer" not in v["errors"], "an older Seer compares nothing"
    fake.options = COMPARED
    assert c.get("/api/case/case_9").json()["options"] == COMPARED
    fake.down = {"seer"}
    v = c.get("/api/case/case_9").json()
    assert v["options"] is None and v["errors"]["seer"], "the step's own estimates still show"


# -- the terminal console
def shown(v: dict[str, Any]) -> str:
    out = Console(width=100, record=True, file=open("/dev/null", "w"))  # noqa: SIM115
    out.print(case_view(v))
    return " ".join(out.export_text().split())


def test_the_console_shows_them_side_by_side() -> None:
    v: dict[str, Any] = {"case": conftest.FREEZER | {"tasks": [STEP]}, "options": COMPARED}
    says = shown(v)
    assert "What each would cost" in says and "costs least: about $2,920" in says
    assert f"about $2,920 ($750 to $6,900), over in about 2.6 h, works 60% of the time, or else: {SEND}" in says
    assert "needs Gas It trips" in says and "Something else no estimate" in says
    says = shown(v | {"options": None})
    assert "no totals" in says and "$900 to do, takes 4h, always works" in says
    assert "What each would cost" not in shown(v | {"case": conftest.FREEZER})


def test_a_decision_keeps_what_it_went_by() -> None:
    [e] = went_by(STEP, COMPARED, SEND)
    assert (e["kind"], e["source"]) == ("comparison", "seer")
    assert e["text"].startswith(f"{SEND} was expected to cost $4,900, from $4,900 to $4,900. 400 bbl/d was being lost. {START}")
    assert went_by(STEP, COMPARED, "Pray")[0]["text"].startswith("400 bbl/d was being lost.")
    assert went_by(STEP, None, SEND) == [] and went_by(STEP | {"id": "tsk_2"}, COMPARED, SEND) == []
    assert went_by(STEP, COMPARED | {"result": COMPARED["result"] | {"refused": "missing_input"}}, SEND) == []


def test_money_and_time_are_short() -> None:
    assert [C.in_money(x, "$") for x in (0, 2918.33, 12.34)] == ["$0", "$2,920", "$12.3"]
    assert C.in_money(1500, "EUR") == "1,500 EUR"
    assert [C.in_time(h) for h in (0, 0.75, 2.558, 60)] == ["1 min", "45 min", "2.6 h", "2.5 days"]


# -- the phone's page
def run(what: str) -> Any:
    assert NODE
    page = (STATIC / "mobile.html").read_text().splitlines()
    helpers = "\n".join(line for line in page if line.startswith("function esc("))
    own = (STATIC / "options.js").read_text()
    script = f"{helpers}\nconst unfolded = new Set();\n{own}\nconsole.log(JSON.stringify((() => {{ {what} }})()))"
    return json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")


@needs_node
def test_the_phone_shows_each_option_with_its_total_and_what_went_in() -> None:
    page = run(f"return optionsCard({json.dumps(STEP)}, {json.dumps(COMPARED)})")
    assert '<b class="sum">$2,920</b>' in page and "$360 to do, with what may follow, $2,560 lost" in page
    assert "From $750 to $6,900." in page
    assert page.count('class="option best"') == 1 and page.count("data-choose=") == 3 and "Start it &lt;here&gt;" in page
    assert "400 bbl/d is being lost now. One bbl/d lost for 1d is worth $60." in page and "Needs: Gas" in page
    close = COMPARED | {"result": COMPARED["result"] | {"flag": "close"}}
    assert "option best" not in run(f"return optionsCard({json.dumps(STEP)}, {json.dumps(close)})"), "too close to call"


@needs_node
def test_the_phone_does_without_seer_and_without_estimates() -> None:
    page = run(f"return optionsCard({json.dumps(STEP)}, null)")
    assert "no totals" in page and "$900 to do." in page and "class=\"sum\"" not in page
    assert run(f"return optionsCard({json.dumps(STEP | {'decision': {'options': [SEND]}})}, null)") == ""
    assert run("return optionsCard(undefined, null)") == ""


@needs_node
def test_the_phone_and_the_console_round_the_same_way() -> None:
    money, hours = [0, 12.34, 1125, 1135, 2918.33, 180_000.4], [0.75, 2.558, 4.25, 60, 100]
    got = run(f"return [{money}.map(x => inMoney(x, '$')), {hours}.map(inTime)]")
    assert got == [[C.in_money(x, "$") for x in money], [C.in_time(h) for h in hours]]


@needs_node
def test_the_phone_and_the_console_keep_the_same_words() -> None:
    for decided, by in ((SEND, "case"), (START, "case"), ("Pray", "site")):
        seen = COMPARED | {"losing_said_by": by}
        said = run(f"return wentBy({json.dumps(STEP)}, {json.dumps(seen)}, {json.dumps(decided)})")
        assert said == went_by(STEP, seen, decided) and ("expected to be lost" in said[0]["text"]) == (by == "site")
    assert run("return [0, 2918.33, 12.34].map(x => inMoney(x, '$'))") == ["$0", "$2,920", "$12.3"]
    assert run("return [0, 0.75, 2.558, 60].map(inTime)") == ["1 min", "45 min", "2.6 h", "2.5 days"]
