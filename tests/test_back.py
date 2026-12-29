"""A case isn't over until what it took down is back, and Conn says how far that is (areed145/relay#578)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from textual.widgets import Input

from conn.actions import body
from conn.console import how_far_back, not_back
from conn.tui import Ask

from . import conftest
from .conftest import Fake
from .test_aside import js, needs_node
from .test_tui import console, settle, shown  # noqa: F401 - a fixture

SINCE = "2026-12-28T06:10:00Z"
WELLS = [{"id": f"W-{i}", "name": f"Hawk <{i}>", "state": "silent" if i == 1 else "down", "since": SINCE} for i in range(1, 10)]
BACK: dict[str, Any] = {"of": 23, "back": 14, "missing": WELLS, "waiting": True, "closes": None, "back_for_s": 900.0,
                        "checked": SINCE, "trouble": None}  # fmt: skip


def test_the_terminal_names_what_isnt_back() -> None:
    first, then = how_far_back(BACK)
    assert first.startswith("14 of 23 back. Not yet: Hawk <1> (silent), Hawk <2>") and first.endswith("and 1 more")
    assert then == "It stays open until they are back"
    assert "closes by itself" in how_far_back(BACK | {"back": 23, "missing": [], "closes": SINCE})[1]
    assert "can't be reached" in how_far_back(BACK | {"trouble": "Sigint can't be reached"})[1]
    quiet = BACK | {"of": 0, "back": 0, "missing": [], "waiting": False}
    assert how_far_back(None) == how_far_back(quiet) == not_back(None) == []


@needs_node
def test_the_phone_names_them_and_asks_why() -> None:
    card = js(f"backCard({json.dumps({'state': 'open', 'recovery': BACK})})")
    assert "14 of 23 back" in card and "Hawk &lt;1>" in card and "3 more" in card and 'id="anyway"' in card
    assert 'id="anyway"' not in js(f"backCard({json.dumps({'state': 'open', 'recovery': BACK})}, true)")  # its site is away
    over = js(f"backCard({json.dumps({'state': 'open', 'recovery': BACK | {'missing': [], 'closes': SINCE}})})")
    assert f"closes by itself @{SINCE}" in over and "Not yet" not in over
    assert js("[backCard({state: 'open'}), backCard({state: 'closed'}), notBackForm(null), notBackForm([])]") == [""] * 4
    assert "Hawk &lt;1>, b, c and 1 more" in js('notBackForm(["Hawk <1>", "b", "c", "d"])')
    kept = {"close_anyway": {"by": "adam", "reason": "Shut <in>", "missing": WELLS[:1]}}
    assert "adam closed it before Hawk &lt;1> was back: Shut &lt;in>" in js(f"closedWithItOn({json.dumps(kept)})")


def test_closing_it_anyway_needs_a_reason() -> None:
    assert body("close_anyway", "adam", {"reason": "Shut in"}) == {"actor": "adam", "close": "closed", "close_anyway": "Shut in"}
    with pytest.raises(ValueError, match="needs fields.reason"):
        body("close_anyway", "adam", {"reason": " "})
    assert body("complete_task", "adam", {"close_anyway": "Shut in"})["close_anyway"] == "Shut in"
    assert "close_anyway" not in body("complete_task", "adam", {"close_anyway": ""})


async def test_a_person_closes_it_from_the_terminal(console: Any, fake: Fake) -> None:  # noqa: F811
    fake.cases = [conftest.FREEZER | {"triage": "accepted", "recovery": BACK}]
    app = console(tab="cases")
    async with app.run_test(size=(140, 60)) as p:
        await settle(app, p)
        await p.press("down", "down")  # past the handover
        await settle(app, p)
        assert "14 of 23 back" in shown(app, "#cases-detail")
        await p.press("e")
        await settle(app, p)
        assert isinstance(app.screen, Ask) and "14 of 23 back" in app.screen.about
        await p.press(*"shut", "enter")
        await settle(app, p)
    assert ("dispatch", "PATCH", "/cases/case_9", {"actor": "adam", "close": "closed", "close_anyway": "shut"}) in fake.calls


async def test_a_step_that_would_close_it_says_so(console: Any, fake: Fake) -> None:  # noqa: F811
    fake.task = conftest.TASK | {"not_back": ["Hawk 1", "Hawk 2"], "form": None}
    app = console(tab="work")
    async with app.run_test(size=(120, 50)) as p:
        await settle(app, p)
        await p.press("d")
        await settle(app, p)
        assert isinstance(app.screen, Ask) and "Not back yet: Hawk 1, Hawk 2" in app.screen.about
        app.screen.query("Input").last(Input).value = "Shut in"
        await p.press("enter")
        await settle(app, p)
    assert [b["close_anyway"] for _, _, path, b in fake.calls if path == "/tasks/tsk_1/complete"] == ["Shut in"]
