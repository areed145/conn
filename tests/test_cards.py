"""The cards about one thing (areed145/relay#32): what Conn asks every piece, and how it puts and draws the answers."""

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
from conn import cards
from conn.app import Conn, create_app
from conn.neighbors import Neighbors
from conn.settings import Config

STATIC = Path(conn.__file__).parent / "static"
AT = "/api/cards?entity=lt-k"
OPEN = {"id": "open", "title": "Open cases", "rank": "act", "total": 1,
        "rows": [{"text": "K-1 is <hot>", "note": "high", "tone": "bad", "to": {"kind": "case", "id": "case_1"},
                  "at": "2027-01-01T08:00:00Z"}]}  # fmt: skip
DETAILS = {"id": "details", "title": "Details", "rank": "reference", "total": 40,
           "rows": [{"label": f"Field {i}", "text": str(i)} for i in range(9)]}  # fmt: skip
FORECAST = {"id": "today", "title": "Today", "rows": [{"text": "Wind", "to": {"kind": "forecast", "id": "f1"}, "new": 1}]}


class Pieces:
    """Lattice with one thing and two in it, and whatever each piece answers about it."""

    def __init__(self) -> None:
        self.cards: dict[str, Any] = {"lattice": [DETAILS], "dispatch": [OPEN], "weather": [FORECAST]}
        self.asked: dict[str, list[str]] = {}
        self.spaces: set[str | None] = set()

    def __call__(self, r: httpx.Request) -> httpx.Response:
        host, path = r.url.host, r.url.path
        if path == "/api/cards":
            self.asked[host] = r.url.params.get_list("inside")
            self.spaces.add(r.url.params.get("namespace"))
            assert r.url.params["entity"] == "lt-k"
            got = self.cards.get(host)
            return got if isinstance(got, httpx.Response) else httpx.Response(200 if got else 404, json={"cards": got})
        said = {
            "/api": {"namespaces": [{"name": "field"}]},
            "/api/ns/field/entities/lt-k": {"id": "lt-k", "name": "K-1"},
            "/api/ns/field/hierarchies": {"hierarchies": [
                {"name": "location"}, {"name": "route", "contains": True}, {"name": "flow", "contains": False}]},
            "/api/ns/field/entities/lt-k/tree": {"roots": [{"id": "lt-k", "kind": "unit", "children": [
                {"id": f"lt-{r.url.params.get('hierarchy')}", "kind": "tag", "children": []}]}]},
        }  # fmt: skip
        return httpx.Response(200, json=said[path]) if path in said else httpx.Response(404, json={})


@pytest.fixture
def pieces() -> Pieces:
    return Pieces()


@pytest.fixture
def web(pieces: Pieces) -> TestClient:
    urls = {n: {"url": f"http://{n}"} for n in ("lattice", "dispatch", "helm", "weather")}
    cfg = Config.model_validate({"viewer": "adam", "neighbors": urls, "live": {"enabled": False}, "http": {"console": False}})
    return TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, httpx.MockTransport(pieces)))))


def test_every_piece_is_asked_and_what_needs_a_person_is_first(web: TestClient, pieces: Pieces) -> None:
    got = web.get(AT).json()
    assert [(c["piece"], c["id"]) for c in got["cards"]] == [("dispatch", "open"), ("weather", "today"), ("lattice", "details")]
    assert pieces.asked == dict.fromkeys(("lattice", "dispatch", "helm", "weather"), ["lt-location", "lt-route"])
    assert pieces.spaces == {"field"}
    assert got["errors"] == {} and not got["cut"], "a piece without cards, such as this Helm, isn't a fault"


def test_a_piece_can_say_when_to_ask_again(web: TestClient, pieces: Pieces) -> None:
    pieces.cards["weather"] = [FORECAST | {"again": 2}]
    assert [c.get("again") for c in web.get(AT).json()["cards"]] == [None, 2, None]


@pytest.mark.parametrize("wrong", [httpx.Response(500, json={}), httpx.Response(200, json=[1])])
def test_a_piece_that_fails_takes_no_other_card_with_it(web: TestClient, pieces: Pieces, wrong: httpx.Response) -> None:
    pieces.cards["dispatch"] = wrong
    got = web.get(AT).json()
    assert [c["piece"] for c in got["cards"]] == ["weather", "lattice"]
    assert "dispatch" in got["errors"]


def test_a_card_that_doesnt_fit_is_left_out_and_said(web: TestClient, pieces: Pieces) -> None:
    pieces.cards["dispatch"] = [OPEN | {"rows": [{"label": "no text"}]}, OPEN]
    got = web.get(AT).json()
    assert [c["id"] for c in got["cards"]] == ["open", "today", "details"]
    assert "rows.0.text" in got["errors"]["dispatch"]


def test_without_an_answer_from_lattice_the_others_are_still_asked(pieces: Pieces) -> None:
    def down(r: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if r.url.host == "lattice" else pieces(r)

    urls = {n: {"url": f"http://{n}"} for n in ("lattice", "dispatch")}
    cfg = Config.model_validate({"neighbors": urls, "live": {"enabled": False}, "http": {"console": False}})
    c = TestClient(create_app(cfg, Conn(cfg, Neighbors(cfg, httpx.MockTransport(down)))))
    assert [x["id"] for x in c.get(AT).json()["cards"]] == ["open"]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_they_are_drawn_alike_and_link_to_what_conn_has_a_page_for() -> None:
    script = (STATIC / "cards.js").read_text() + f"""
    const esc = s => String(s ?? "").replace(/</g, "&lt;"), when = String, unfolded = new Set(["card lt-k lattice details"]);
    console.log(JSON.stringify([{json.dumps(OPEN | {"piece": "dispatch"})}, {json.dumps(DETAILS | {"piece": "lattice"})},
      {json.dumps(FORECAST | {"piece": "weather", "rank": "know"})}].map(c => pieceCard(c, "lt-k"))));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    case, details, forecast = json.loads(out.stdout)
    assert '<a href="#/case/case_1">K-1 is &lt;hot></a>' in case and "is-bad" in case and "Dispatch" in case
    assert "5 more" in details and " open>" in details and "Lattice has 31 more" in details
    assert "Wind" in forecast and "<a " not in forecast


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_conns_own_part_gives_way_to_the_card_that_says_the_same_unless_a_person_acts_on_it() -> None:
    def card(piece: str, i: str, rank: str, **to: Any) -> dict[str, Any]:
        return {"piece": piece, "id": i, "title": f"{piece} {i}", "rank": rank, "rows": [{"text": i, **to}]}

    paper = card("dossier", "documents", "reference", to={"kind": "page", "id": "ver_1/2"})
    got = [card("helm", "holds", "act"), card("sigint", "readings", "know"), card("sigint", "trend", "know"), paper]
    script = (STATIC / "cards.js").read_text() + f"""
    const esc = String, when = String, errors = () => "", unfolded = new Set();
    const part = dataset => ({{dataset, innerHTML: "its own"}});
    const parts = {{"[data-own]": [part({{own: "helm:holds"}})], "[data-card]": [],
      "[data-until]": [part({{until: "sigint:readings"}}), part({{until: "helm:past helm:waiting"}}),
        part({{until: "dossier:none dossier:*"}})],
      "[data-cards]": [part({{cards: "act"}}), part({{cards: "know"}}), part({{cards: "reference"}})]}};
    const document = {{querySelectorAll: s => parts[s]}};
    putCards({{cards: {json.dumps(got)}, errors: {{}}}}, "lt-k");
    const all = [...parts["[data-until]"], ...parts["[data-cards]"]];
    console.log(JSON.stringify(all.map(p => p.innerHTML + (p.dataset.given || ""))));"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    readings, commands, papers, act, know, reference = json.loads(out.stdout)
    assert "sigint readings" in readings and commands == "its own" and act == ""
    assert papers == "yes", "emptied for any of the piece's cards, and a part that is drawn later knows it"
    assert "sigint trend" in know and "sigint readings" not in know
    assert '<a href="#/paper/ver_1/2/lt-k">' in reference


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_a_card_that_is_still_being_read_is_asked_for_again_while_its_page_is_open() -> None:
    script = (STATIC / "cards.js").read_text() + """
    const document = {querySelectorAll: () => []}, errors = () => "", unfolded = new Set(), waits = [];
    let turn = 1, asked = 0, left = 2, go = [];
    const card = again => ({piece: "sigint", id: "no-readings", title: "Readings", rank: "know", rows: [{text: "Still"}], ...(again && {again})});
    const api = async () => { asked++; return {cards: [card(left-- > 0 ? 2 : 0), card(0)], errors: {}}; };
    globalThis.setTimeout = (f, ms) => { waits.push(ms); go.push(f); };
    const run = async () => { await drawCards("lt-k"); while (go.length) { go.shift()(); await new Promise(setImmediate); } };
    (async () => {
      const out = [];
      await run(); out.push([asked, [...waits]]);
      asked = 0; left = 99; await run(); out.push(asked);
      asked = 0; await drawCards("lt-k"); turn++; go.shift()(); out.push(asked);
      console.log(JSON.stringify(out));
    })();"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [[3, [2000, 2000]], 5, 1], "until it is there, five times at most, and not for a page left behind"


def test_the_page_of_a_thing_has_a_place_for_each_rank_and_isnt_places(web: TestClient) -> None:
    script = web.get("/static/commands.js").text
    assert all(f'cardsPlace("{rank}")' in script for rank in cards.RANKS)
    assert "/static/cards.js" in web.get("/m/").text and web.get("/static/cards.js").status_code == 200
    assert "place|thing" not in web.get("/static/pages.js").text
