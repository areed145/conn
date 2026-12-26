"""What Seer found, as the phone's case page draws it."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from .conftest import INVESTIGATION

PAGE = (Path(__file__).parents[1] / "src/conn/static/mobile.html").read_text()
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node")


def drawn(v: dict[str, Any] | None) -> str:
    assert NODE
    own = PAGE[PAGE.index("const VERDICTS ="):PAGE.index("function timeline(rows)")]
    helpers = "\n".join(line for line in PAGE.splitlines() if line.startswith(("function esc(", "function when(")))
    script = f"{helpers}\n{own}\nconsole.log(investigation({json.dumps(v)}, 'case_9'))"
    return subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout


def test_each_cause_with_its_facts_and_links() -> None:
    page = drawn(INVESTIGATION)
    assert "Seer's advice" in page and "You decide" in page
    assert page.index("supported") < page.index("ruled out") < page.index("possible")
    assert '<a href="#/case/case_7">Plug, which this depends on, has an open case</a>' in page
    assert "#/case/case_9" not in page  # the page it is on
    assert "The &lt;door&gt; is open" in page and "<door>" not in page
    assert "Not looked at: mode changes (Relay didn&#39;t answer)" in page
    assert '<details id="facts" >' in page  # folded: the causes come first


def test_without_a_cause_the_facts_are_open() -> None:
    page = drawn(INVESTIGATION | {"hypotheses": [], "note": "It didn't weigh them."})
    assert "It didn&#39;t weigh them." in page and '<details id="facts" open>' in page
    assert "nothing that points to a cause" in drawn(INVESTIGATION | {"hypotheses": []})
    assert drawn(None).strip() == ""
