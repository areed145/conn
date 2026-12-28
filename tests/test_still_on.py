"""Before a step closes a case whose alarm is still on, Conn says so (areed145/dispatch#153)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from conn.actions import body
from conn.console import case_view, leaves_on

from .test_aside import js, needs_node

LEFT: dict[str, Any] = {
    "alarms": [{"id": "a-1", "title": "Kitchen <cold>", "alarm": "kitchen-cold"}],
    "again_after_s": 3600.0,
    "may_stay_closed": True,
}


def test_the_reason_goes_to_dispatch_only_when_there_is_one() -> None:
    assert body("complete_task", "adam", {"stay_closed": "Shut"})["stay_closed"] == "Shut"
    assert "stay_closed" not in body("complete_task", "adam", {"stay_closed": ""})


@needs_node
def test_the_phone_says_what_is_still_on_and_what_comes_of_it() -> None:
    form = js(f"stillOnForm({json.dumps(LEFT)})")
    assert "Still on: Kitchen &lt;cold>" in form and "still on 1 hour from now, a new case opens and rings" in form
    assert 'id="stays"' in form and 'id="shelve-instead"' in form
    assert 'id="stays"' not in js(f"stillOnForm({json.dumps(LEFT | {'may_stay_closed': False})})")
    never = js(f"stillOnForm({json.dumps(LEFT | {'again_after_s': None})})")
    assert "Nobody hears of it again" in never and 'id="stays"' not in never  # there is nothing to call off
    waits = [js(f"stillOnFor({s})") for s in (60, 2700, 3600, 4500, 7200, 9000)]
    assert waits == ["1 minute", "45 minutes", "1 hour", "75 minutes", "2 hours", "2.5 hours"]
    assert js("[stillOnForm(null), stillOnForm(undefined), closedWithItOn({})]") == ["", "", ""]


OVER = [
    ({"again_of": "case_1"}, "after"),
    ({"again_as": "case_2", "opens_again": None}, "opened"),
    ({"opens_again": "2026-12-28T15:00:00Z"}, "opens again"),
    ({"stay_closed": {"by": "adam", "reason": "Shut"}}, "for good"),
]


@needs_node
@pytest.mark.parametrize(("case", "says"), OVER)
def test_a_case_says_how_it_hangs_together_with_another(case: dict[str, Any], says: str) -> None:
    from io import StringIO

    from rich.console import Console

    assert says in js(f"closedWithItOn({json.dumps(case)})")
    out = Console(file=StringIO(), width=100)
    out.print(case_view({"case": {"id": "case_9", "title": "Cold", "state": "closed"} | case}))
    assert says in out.file.getvalue()  # type: ignore[attr-defined]


def test_an_older_dispatch_says_nothing() -> None:
    assert leaves_on(None) == []
