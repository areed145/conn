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
PAGE = (Path(conn.__file__).parent / "static" / "console.html").read_text()


def pressed(action: str, answer: str | None) -> list[dict[str, Any]]:
    """What the page sends when a person presses ``action`` and answers its prompt; None is Cancel."""
    found = re.search(r"^async function act\(.*?^}$", PAGE, re.M | re.S)
    assert found and NODE
    script = f"""
      const sent = [], prompt = () => {json.dumps(answer)}, toast = () => {{}}, load = () => {{}};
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
