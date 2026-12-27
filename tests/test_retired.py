"""What a case is about can be retired in Lattice while it is open: the case says so (areed145/relay#381)."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console

import conn
from conn.console import case_view
from conn.views import _line

NODE = shutil.which("node")
PHONE = (Path(conn.__file__).parent / "static" / "mobile.html").read_text()
GONE = {"id": "lt-1", "name": "Porch <sensor>", "kind": "device", "by": "adam", "why": "Taken down", "at": "2026-12-20T08:00:00Z"}
BY_ITS_SOURCE = {"id": "lt-2", "name": None, "by": None, "why": None, "at": "2026-12-20T08:00:00Z"}


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_phone_says_what_was_retired_by_whom_and_why() -> None:
    assert NODE
    drawn = re.search(r"^function retired\(rows\) \{.*?^\}", PHONE, re.S | re.M)
    assert drawn and "${retired(c.retired)}" in PHONE
    escape = next(x for x in PHONE.splitlines() if x.startswith("function esc("))
    shown = f"[retired({json.dumps([GONE, BY_ITS_SOURCE])}), retired([]), retired(undefined)]"
    script = f"{escape}\nconst when = x => '@' + x;\n{drawn[0]}\nconsole.log(JSON.stringify({shown}))"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    both, none, older = json.loads(out)
    assert "Porch &lt;sensor&gt; was retired in Lattice @2026-12-20T08:00:00Z by adam: Taken down</p>" in both
    assert "lt-2 was retired in Lattice @2026-12-20T08:00:00Z</p>" in both
    assert none == older == ""  # an older Dispatch doesn't say


def test_the_terminal_says_it_too() -> None:
    drawn = Console(file=io.StringIO(), width=120)
    drawn.print(case_view({"case": {"id": "case_9", "title": "Porch is cold", "retired": [GONE, BY_ITS_SOURCE]}}))
    page = drawn.file.getvalue()  # type: ignore[attr-defined]
    assert "Porch <sensor> was retired in Lattice" in page and "by adam: Taken down" in page and "lt-2 was retired" in page


@pytest.mark.parametrize(("message", "says"), [("retired", "was retired"), ("returned", "is back")])
def test_what_happened_names_the_thing(message: str, says: str) -> None:
    data: dict[str, Any] = {"message": message, "data": {"entity": "lt-1", "name": "Porch sensor", "by": "adam"}}
    line = _line({"kind": "work.case.message", "data": data, "source": {"service": "dispatch"}})
    assert (line["what"], line["by"]) == (f"Porch sensor {says} in Lattice", "adam")
    data["data"] = {"entity": "lt-1"}
    assert _line({"kind": "work.case.message", "data": data, "source": {"service": "dispatch"}})["by"] == "dispatch"


def test_an_alarm_that_ended_with_its_sensor_did_not_clear() -> None:
    data = {"message": "cleared", "data": {"alert_id": "a-1", "reason": "retired"}}
    said = _line({"kind": "work.case.message", "data": data, "source": {"service": "dispatch"}})["what"]
    assert said == "An alarm ended because what it watched was retired in Lattice"
