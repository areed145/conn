"""How well alarms are handled, beside the targets for it (#187)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from conn.app import Conn, create_app
from conn.measures import measures, span, took
from conn.neighbors import Neighbors
from conn.settings import Config, MeasuresConfig, seconds

STATIC = Path(__file__).parents[1] / "src/conn/static"
NODE = shutil.which("node")

NO_TIME = {"count": 0, "median_s": None, "longest_s": None}
FREEZER = {"asset": "freezer", "monitor": "limits:temperature", "name": "Freezer", "summary": "Freezer is <warm>",
           "repeating": True}  # fmt: skip
SIGINT = {"alarms": 12, "per_day": 1.71, "by_priority": {"low": 9, "normal": 0, "high": 3, "urgent": 0}, "most_in_10min": 11,
          "in_flood_pct": 0.099, "standing": 1, "longest_standing": [FREEZER | {"summary": "", "name": "Attic"}], "repeating": 1,
          "most_frequent": [FREEZER, FREEZER | {"repeating": False, "summary": "Hall is cold"}], "held": 2}  # fmt: skip
LOW = {"opened": 9, "accepted": {"count": 6, "median_s": 7200.0, "longest_s": 9000.0}, "passed": 3,
       "waiting": 0, "waiting_longest_s": None}
HIGH = {"opened": 3, "accepted": {"count": 2, "median_s": 1260.0, "longest_s": 2400.0}, "passed": 1,
        "waiting": 0, "waiting_longest_s": None}
DISPATCH = {
    "alarms": {"opened": 12, "passed": 4}, "cases": 4, "decided": NO_TIME, "undecided": 0, "steps": 9, "steps_late": 2,
    "by_priority": {"high": HIGH, "low": LOW},
    "pages": {"rings": 14, "busiest": {"person": "adam", "rings": 11}, "unrouted": 0},
    "handovers": {"offered": 3, "written": 2},
}  # fmt: skip
HELM = {"commands": 5, "states": {"succeeded": 4, "expired": 1, "failed": 0},
        "approved": {"count": 1, "median_s": 45.0, "longest_s": 45.0},
        "seen": {"confirmed": 2, "unconfirmed": 1, "waiting": 0, "unknown": 1}}  # fmt: skip


def conn(said: dict[str, Any], **kw: Any) -> Conn:
    """Neighbors that say this; an int is the status they answer with."""
    asked: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        got = said[req.url.host]
        return httpx.Response(got, json={"detail": "Not Found"}) if isinstance(got, int) else httpx.Response(200, json=got)

    cfg = Config.model_validate({"neighbors": {n: {"url": f"http://{n}"} for n in said}, "panels": []} | kw)
    c = Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(answer)))
    c.asked = asked  # type: ignore[attr-defined]
    return c


def by_name(got: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["measure"]: r for p in got["parts"] for r in p["rows"]}


async def test_each_number_stands_beside_its_target() -> None:
    c = conn({"sigint": SIGINT, "dispatch": DISPATCH, "helm": HELM})
    got = await measures(c.neighbors, 30)
    assert sorted(c.asked) == [  # type: ignore[attr-defined]
        "http://dispatch/api/measures?days=30", "http://helm/api/measures?days=30", "http://sigint/ops/measures?days=30"]
    assert [p["owner"] for p in got["parts"]] == ["sigint", "dispatch", "helm"] and not any(p["error"] for p in got["parts"])
    rows = by_name(got)
    assert rows["Alarms a day"] == {"measure": "Alarms a day", "value": "1.7", "target": "10 or fewer", "ok": True,
                                    "note": "12 in all: 3 high, 9 low"}
    assert (rows["Most in 10 minutes"]["ok"], rows["Time in a flood of alarms"]["value"]) == (False, "0.1 %")
    assert rows["Time in a flood of alarms"]["target"] == "1 % or less"
    assert rows["On for more than a day"]["note"] == "Attic limits:temperature"
    assert (rows["Coming and going"]["note"], rows["Coming and going"]["target"]) == ("Freezer is <warm>", "none")
    high = rows["Time to accept, high priority"]
    assert (high["value"], high["target"], high["ok"]) == ("21 min", "within 15 min", None)  # two of them
    assert high["note"] == "the middle of 2, the longest 40 min: too few to go by"
    assert rows["Time to accept, low priority"]["ok"] is True
    assert rows["Over before anyone accepted"]["value"] == "4 of 12" and rows["Over before anyone accepted"]["ok"] is None
    assert (rows["Time to decide"]["value"], rows["Time to decide"]["ok"]) == ("none yet", None)
    assert rows["Times a phone rang"]["note"] == "adam heard the most: 11"
    assert (rows["Handovers with a note"]["value"], rows["Handovers with a note"]["ok"]) == ("2 of 3", False)
    assert rows["Not seen to work"]["note"] == "of 3 that Helm could check"  # one it can't tell about isn't among them
    assert rows["Commands asked for"]["note"] == "4 succeeded, 1 expired" and rows["Time to approve"]["note"] == "only one"


async def test_one_that_is_missing_too_old_or_different_empties_only_its_own_part() -> None:
    parts = (await measures(conn({"sigint": 404, "helm": {"commands": 1}}).neighbors))["parts"]
    assert [(p["owner"], p["rows"], p["error"]) for p in parts] == [
        ("sigint", [], "sigint is too old to count this"), ("dispatch", [], "dispatch is not configured"),
        ("helm", [], "helm counts this in a way Conn doesn't know (KeyError)")]


async def test_a_site_says_what_is_good_enough() -> None:
    mine = {"alarms_per_day": 1, "standing": None, "accept_within": {"high": "30m"}, "handover_notes": False}
    rows = by_name(await measures(conn({"sigint": SIGINT, "dispatch": DISPATCH}, measures=mine).neighbors))
    standing = rows["On for more than a day"]
    assert (rows["Alarms a day"]["ok"], standing["ok"], standing["target"]) == (False, None, "")
    assert rows["Time to accept, low priority"]["target"] == "" and rows["Time to accept, low priority"]["ok"] is None
    assert rows["Handovers with a note"]["ok"] is None
    for wrong in ({"accept_within": {"high": "soon"}}, {"standing": -1}, {"unheard_of": 1}):
        with pytest.raises(ValidationError):
            MeasuresConfig.model_validate(wrong)


async def test_alarms_nobody_has_accepted_yet_are_said_and_miss_the_target_once_they_wait_too_long() -> None:
    quick = {"count": 6, "median_s": 120.0, "longest_s": 300.0}
    of = {"high": HIGH | {"accepted": quick, "waiting": 20, "waiting_longest_s": 172800.0},
          "low": LOW | {"accepted": NO_TIME, "waiting": 1, "waiting_longest_s": 172800.0},
          "normal": LOW | {"accepted": quick, "waiting": 1, "waiting_longest_s": 60.0}}
    rows = by_name(await measures(conn({"dispatch": DISPATCH | {"by_priority": of}}).neighbors))
    high, low, normal = (rows[f"Time to accept, {p} priority"] for p in ("high", "low", "normal"))
    assert (high["value"], high["ok"]) == ("2 min", False)
    assert high["note"] == "the middle of 6, the longest 5 min; 20 not accepted yet, the first for 2 days"
    assert (low["value"], low["ok"], low["note"]) == ("none yet", False, "1 not accepted yet, the first for 2 days")
    assert normal["ok"] is True and "1 not accepted yet" in normal["note"]


async def test_nothing_is_judged_where_nothing_happened() -> None:
    zero = {"alarms": 0, "per_day": 0.0, "by_priority": {}, "most_in_10min": 0, "in_flood_pct": 0.0, "standing": 0,
            "longest_standing": [], "repeating": 0, "most_frequent": [], "held": 0}  # fmt: skip
    none = {"alarms": {"opened": 0, "passed": 0}, "cases": 0, "decided": NO_TIME, "undecided": 0, "steps": 0, "steps_late": 0,
            "by_priority": {}, "pages": {"rings": 0, "busiest": None, "unrouted": 0},
            "handovers": {"offered": 0, "written": 0}}  # fmt: skip
    asked = {"commands": 0, "states": {}, "approved": NO_TIME,
             "seen": {"confirmed": 0, "unconfirmed": 0, "waiting": 0, "unknown": 0}}
    got = await measures(conn({"sigint": zero, "dispatch": none, "helm": asked}).neighbors)
    assert not any(p["error"] for p in got["parts"]) and {r["ok"] for r in by_name(got).values()} == {None}


async def test_the_rest_of_a_list_is_counted_from_the_whole() -> None:
    many = [FREEZER | {"summary": f"Room {i}"} for i in range(10)]  # as many as Sigint lists
    said = SIGINT | {"standing": 30, "longest_standing": many, "repeating": 12, "most_frequent": many}
    rows = by_name(await measures(conn({"sigint": said}).neighbors))
    assert rows["On for more than a day"]["note"] == "Room 0, Room 1, Room 2 and 27 more"
    assert rows["Coming and going"]["note"] == "Room 0, Room 1, Room 2 and 9 more"


async def test_a_long_count_is_waited_for() -> None:
    c = conn({"sigint": SIGINT})
    waited: list[Any] = []
    c.neighbors._clients["sigint"].event_hooks["request"].append(lambda r: _note(waited, r))
    await measures(c.neighbors)
    assert waited == [18]


async def _note(waited: list[Any], r: httpx.Request) -> None:
    waited.append(r.extensions["timeout"]["read"])


def test_times_in_words() -> None:
    assert [span(s) for s in (0, 40, 720, 12600, 7200, 172800)] == ["0 s", "40 s", "12 min", "3.5 h", "2 h", "2 days"]
    assert [seconds(x) for x in ("90s", "15m", "2h", "1.5d")] == [90, 900, 7200, 129600]
    many = took("x", {"count": 9, "median_s": 60, "longest_s": 90}, "2m")
    assert many["ok"] and "too few" not in many["note"]
    one = took("x", {"count": 1, "median_s": 600, "longest_s": 600}, "2m")
    assert (one["ok"], one["note"]) == (None, "only one: too few to go by")


def test_the_route() -> None:
    c = conn({"sigint": SIGINT, "dispatch": DISPATCH, "helm": 404})
    http = TestClient(create_app(c.cfg, c))
    assert http.get("/api/measures", params={"days": 1}).json()["days"] == 1
    assert http.get("/api/measures", params={"days": 91}).status_code == 422
    assert http.get("/static/measures.js").status_code == 200


@pytest.mark.skipif(NODE is None, reason="needs node")
async def test_the_phones_page() -> None:
    got = await measures(conn({"sigint": SIGINT, "dispatch": DISPATCH, "helm": 404}).neighbors)
    helpers = next(x for x in (STATIC / "mobile.html").read_text().splitlines() if x.startswith("function esc("))
    script = f"{helpers}\n{(STATIC / 'measures.js').read_text()}\nconsole.log(measuresPage({json.dumps(got)}))"
    assert NODE
    page = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    assert "Freezer is &lt;warm&gt;" in page and "helm is too old to count this" in page
    judged = [r for r in by_name(got).values() if r["ok"] is not None]
    assert f"{sum(not r['ok'] for r in judged)} of {len(judged)} miss their target. Some of it couldn't be counted." in page
    assert '<button data-days="7" aria-pressed="true">Week</button>' in page
