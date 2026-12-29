"""Notes and reminders on a case or on the shift, on the phone and in the terminal (areed145/relay#580)."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from textual.widgets import Input

from conn.app import Conn, create_app
from conn.notes import Notes
from conn.tui import Ask

from . import conftest
from .conftest import Fake
from .test_aside import NODE, STATIC, needs_node
from .test_tui import console, settle, shown  # noqa: F401 - a fixture

AT = "2026-12-28T20:00:00Z"
WATER = {"id": "note_1", "text": "The water is off <until> the plumber leaves", "by": "adam", "at": AT, "holder": "adam",
         "case_id": None, "case_title": None, "remind": "2026-12-28T21:00:00Z", "reminded": None, "done": None}  # fmt: skip
ROUGH = WATER | {"id": "note_2", "text": "Unit B sounds rough", "by": "kate", "case_id": "case_9", "case_title": "Freezer warm",
                 "remind": None}  # fmt: skip

BATTERIES = ROUGH | {"id": "note_3", "case_id": None, "case_title": None, "entity": "lt-1", "entity_name": "Bedroom"}


@pytest.fixture
def client(conn: Conn) -> Iterator[TestClient]:
    with TestClient(create_app(conn.cfg, conn)) as c:
        yield c


@pytest.mark.parametrize(
    ("action", "target", "fields", "path", "body"),
    [
        ("write_note", None, {"text": "x", "remind": "20m"}, "/notes", {"by": "adam", "text": "x", "remind": "20m"}),
        ("write_note", "case_9", {"text": "x"}, "/cases/case_9/notes", {"by": "adam", "text": "x", "remind": None}),
        (
            "write_note",
            None,
            {"text": "Batteries are ordered", "remind": "Friday", "entity": "lt-1", "entity_name": "Bedroom"},
            "/notes",
            {"by": "adam", "text": "Batteries are ordered", "remind": "Friday", "entity": "lt-1", "entity_name": "Bedroom"},
        ),
        ("remind_note", "note_1", {"remind": "15:00"}, "/notes/note_1/remind", {"by": "adam", "remind": "15:00"}),
        ("finish_note", "note_1", {}, "/notes/note_1/done", {"person": "adam"}),
    ],
)
def test_each_is_one_call_on_dispatch(
    client: TestClient, fake: Fake, action: str, target: str | None, fields: dict[str, Any], path: str, body: dict[str, Any]
) -> None:
    r = client.post("/api/act", json={"action": action, "target": target, "fields": fields})
    assert r.status_code == 200, r.text
    assert fake.calls[-1] == ("dispatch", "POST", path, body)


def test_an_empty_note_goes_nowhere(client: TestClient) -> None:
    assert client.post("/api/act", json={"action": "write_note", "fields": {"text": " "}}).status_code == 422


def rows_of(client: TestClient, entity: str) -> list[dict[str, Any]]:
    return [{"about": n["entity"]} for n in client.get("/api/notes", params={"entity": entity}).json()["notes"]]


async def test_the_list(client: TestClient, conn: Conn, fake: Fake) -> None:
    fake.notes = [ROUGH, WATER, BATTERIES]
    assert client.get("/api/notes").json() == {"viewer": "adam", "notes": [ROUGH, WATER, BATTERIES]}
    assert [r["about"] for r in rows_of(client, "lt-1")] == ["lt-1"]
    rows = await Notes().rows(conn.neighbors, "adam")
    assert [r["id"] for r in rows] == ["note_1", "note_2", "note_3"], "what reminds comes first"
    fake.notes = None  # a Dispatch that keeps none answers 404
    assert client.get("/api/notes").json()["notes"] is None and await Notes().rows(conn.neighbors, "adam") == []


def js(expr: str) -> Any:
    script = f"""const esc = x => String(x ?? "").replace(/</g, "&lt;"), when = x => "@" + x;
      {(STATIC / "notes.js").read_text()}
      console.log(JSON.stringify({expr}))"""
    out = subprocess.run([str(NODE), "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_the_phone_shows_a_cases_notes_and_takes_one() -> None:
    page = js(f"caseNotes({json.dumps({'state': 'open', 'notes': [WATER, ROUGH | {'done': AT}]})}, false)")
    assert "off &lt;until> the plumber" in page and "reminds adam @2026-12-28T21:00:00Z" in page and f"done @{AT}" in page
    assert 'id="keep-note"' in page and 'data-in="20m"' in page
    assert 'id="keep-note"' not in js(f"caseNotes({json.dumps({'state': 'closed', 'notes': [WATER]})}, false)")
    assert js("caseNotes({state: 'open'}, false)") == "", "an older Dispatch takes none"


@needs_node
def test_a_note_on_a_thing_says_what_it_is_about() -> None:
    thing = WATER | {"entity": "lt-1", "entity_name": "Bedroom <sensor>"}
    assert "Bedroom &lt;sensor>" in js(f"noteLine({json.dumps(thing)})")
    assert '<a href="#/thing/lt-1">Bedroom &lt;sensor></a>' in js(f"noteCard({json.dumps(thing)}, 0)")


def test_its_names_are_its_own() -> None:
    names = r"^(?:async )?(?:const|let|function) (\w+)"
    page = (STATIC / "mobile.html").read_text()
    ours = set(re.findall(names, (STATIC / "notes.js").read_text(), re.M))
    others = [page, *((STATIC / f).read_text() for f in re.findall(r'src="/static/(\w+\.js)"', page) if f != "notes.js")]
    assert not ours & {name for script in others for name in re.findall(names, script, re.M)}


async def test_one_key_in_the_terminal(console: Any, fake: Fake) -> None:  # noqa: F811
    fake.notes = [WATER]
    fake.cases = [conftest.FREEZER | {"notes": [ROUGH]}]
    app = console(["cases", "notes"], tab="cases")

    async def write(text: str, remind: str, about: str) -> None:
        await p.press("full_stop")
        await settle(app, p)
        assert isinstance(app.screen, Ask) and about in app.screen.about
        for i, value in enumerate((text, remind)):
            app.screen.query_one(f"#field-{i}", Input).value = value
        await p.press("enter")
        await settle(app, p)

    async with app.run_test(size=(140, 60)) as p:
        await settle(app, p)
        await write("Off till four", "20m", "On the shift")  # its own note is highlighted, which is no case
        await p.press("d")
        await settle(app, p)
        await p.press("enter")
        await settle(app, p)
        await p.press("down")
        await settle(app, p)
        assert "Unit B sounds rough" in shown(app, "#cases-detail")
        await write("Loose hinge", "", "On the case: ")
    sent = [(path, b.get("text"), b.get("remind")) for _, verb, path, b in fake.calls if verb == "POST"]
    assert sent == [("/notes", "Off till four", "20m"), ("/notes/note_1/done", None, None),
                    ("/cases/case_9/notes", "Loose hinge", None)]  # fmt: skip
