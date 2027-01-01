"""What documents say about a thing (#303): what Conn reads from Dossier, passes on and draws."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

import conn
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

from .test_alarms import Owners, c, owners  # noqa: F401  (fixtures)

NODE = shutil.which("node")
STATIC = Path(conn.__file__).parent / "static"
AT = "/api/thing/lt-k/documents"


def fact(doc: str, n: int, text: str, kind: str = "row", **spot: Any) -> dict[str, Any]:
    return {"id": f"fact_{doc}{n}", "document_id": f"doc_{doc}", "version_id": f"ver_{doc}", "site": "field", "kind": kind,
            "text": text, "spot": {"page": None, "box": None, "row": None} | spot, "cite": f"{doc}, version 1", "data": {},
            "names": [{"entity": None, "entity_name": None}, {"entity": "lt-k", "entity_name": "K <1>"}]}  # fmt: skip


FACTS = [fact("pid", 1, "K-1", "tag", page=2, box=[0.1, 0.2, 0.3, 0.25])]
FACTS += [fact("wo", n, f"number: {n}; title: <b>seal</b>") for n in range(1, 6)]


@pytest.fixture
def both(owners: Owners) -> TestClient:  # noqa: F811
    cfg = Config.model_validate({"site": "lake", "viewer": "adam", "neighbors": {"dossier": {"url": "http://dossier"}}})
    png = {"content-type": "image/png"}
    owners.answers |= {
        ("GET", "dossier/api/facts"): httpx.Response(200, json={"items": FACTS, "total": 9}),
        ("GET", "dossier/api/documents/doc_pid"): httpx.Response(200, json={"title": "P&ID 7", "type": "drawing"}),
        ("GET", "dossier/api/versions/ver_pid/pages/2"): httpx.Response(200, content=b"png", headers=png),
    }
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, transport=httpx.MockTransport(owners)))))


def test_by_document_as_dossier_has_it(both: TestClient, owners: Owners) -> None:  # noqa: F811
    got = both.get(AT).json()
    assert owners.calls[0][:3] == ("GET", "dossier/api/facts", {"entity": "lt-k", "limit": "300"})
    assert (got["id"], got["name"], got["total"]) == ("lt-k", "K <1>", 9)
    pid, wo = got["documents"]
    assert (pid["title"], pid["type"], pid["version"]) == ("P&ID 7", "drawing", "ver_pid")
    said = {"id": "fact_pid1", "kind": "tag", "text": "K-1", "cite": "pid, version 1"}
    assert pid["says"] == [said | {"page": 2, "box": [0.1, 0.2, 0.3, 0.25]}]
    assert wo["title"] is None and len(wo["says"]) == 5, "a document that is gone since keeps what it said"


def test_without_a_dossier_there_is_nothing(c: TestClient) -> None:  # noqa: F811
    assert c.get(AT).json() == {"id": "lt-k", "name": None, "documents": None, "total": 0}


def test_when_dossier_fails_it_says_so(both: TestClient, owners: Owners) -> None:  # noqa: F811
    owners.answers["GET", "dossier/api/facts"] = httpx.Response(500, json={"detail": "disk"})
    assert both.get(AT).status_code == 502


def test_a_page_is_the_picture_dossier_serves(both: TestClient, owners: Owners) -> None:  # noqa: F811
    got = both.get("/api/document-page/ver_pid/2")
    assert got.content == b"png" and got.headers["content-type"] == "image/png" and "private" in got.headers["cache-control"]
    assert both.get("/api/document-page/ver_pid/3").status_code == 404
    page = httpx.Response(200, text="<html>", headers={"content-type": "text/html"})
    owners.answers["GET", "dossier/api/versions/ver_pid/pages/2"] = page
    assert both.get("/api/document-page/ver_pid/2").status_code == 502, "a sign-in page isn't passed on"


def drawn(call: str, answer: Any) -> str:
    """The HTML of a part that ``call`` draws."""
    assert NODE
    script = f"""{(STATIC / "documents.js").read_text()}
      const esc = x => String(x ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
      const unfolded = new Set(), turn = 1, answer = {json.dumps(answer)};
      const api = async (path, o = {{}}) => {{
        if (answer.fails) throw new Error(answer.fails); return o.picture ? "blob" : answer; }};
      URL.createObjectURL = () => "blob:1";
      const el = () => ({{innerHTML: "", dataset: {{}}, querySelectorAll: () => [], querySelector: () => ({{}})}});
      const at = el(), main = el();
      globalThis.location = {{hash: "#/paper/ver_pid/2/lt-k"}};
      globalThis.document = {{getElementById: id => id === "papers-of" ? at : main.innerHTML ? el() : null}};
      {call}.then(() => console.log(JSON.stringify(at.innerHTML + main.innerHTML)));"""
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got: str = json.loads(out.stdout)
    return got


needs_node = pytest.mark.skipif(NODE is None, reason="needs node")


@needs_node
def test_a_things_page_has_its_lines_and_links_its_drawing(both: TestClient) -> None:
    html = drawn('drawPapers("lt-k")', both.get(AT).json())
    assert '<a href="#/paper/ver_pid/2/lt-k">See it there</a>' in html and "P&amp;ID 7" in html
    assert html.index("number: 5") < html.index("number: 3") < html.index("2 more") < html.index("number: 2")
    assert "&lt;b>seal" in html and "<b>seal" not in html, "a document's text is never markup"
    assert "first 6 of 9" in html
    assert "2 documents about K &lt;1>" in drawn('drawPapers("lt-k", true)', both.get(AT).json())


@needs_node
def test_nothing_to_say_draws_nothing() -> None:
    for none in ({"documents": None, "total": 0}, {"documents": [], "total": 0}):
        assert drawn('drawPapers("lt-k")', none) == ""
    assert "Can't get what documents say: dossier is out" in drawn('drawPapers("lt-k")', {"fails": "dossier is out"})


@needs_node
def test_a_drawing_has_the_thing_marked(both: TestClient) -> None:
    html = drawn('paperView("ver_pid", "2", "lt-k")', both.get(AT).json())
    assert 'src="blob:1"' in html and "named once here" in html and "left:10.000%;top:20.000%;width:20.000%;height:5.000%" in html
