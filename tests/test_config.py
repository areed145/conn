from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from conn.neighbors import NeighborError, Neighbors
from conn.settings import Config, load_config


def test_an_empty_token_variable_is_the_same_as_an_unset_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "conn.yaml"
    f.write_text("http: {token: from-the-file}")
    monkeypatch.setenv("CONN_TOKEN", "")
    assert load_config(f).http.token == "from-the-file"
    f.write_text('http: {token: "${CONN_TOKEN}"}')
    for value in ("", None):
        monkeypatch.setenv("CONN_TOKEN", value) if value is not None else monkeypatch.delenv("CONN_TOKEN")
        with pytest.raises(ValidationError, match="isn't set"):
            load_config(f)
    monkeypatch.setenv("CONN_TOKEN", "s3")
    assert load_config(f).http.token == "s3"


@pytest.mark.parametrize("text", ["", "http: {port: 8000}", 'http: {token: ""}'])
def test_a_file_that_asks_for_no_token_still_runs_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    f = tmp_path / "conn.yaml"
    f.write_text(text)
    monkeypatch.setenv("CONN_TOKEN", "")
    assert not load_config(f).http.token
    monkeypatch.delenv("CONN_TOKEN")
    assert not load_config(f).http.token


async def test_a_piece_that_asks_for_a_token_says_what_to_set(monkeypatch: pytest.MonkeyPatch, caplog: Any) -> None:
    monkeypatch.setenv("SIGINT_API_KEY", "")
    monkeypatch.setenv("RELAY_TOKEN", "old")
    given = {"sigint": "${SIGINT_API_KEY}", "relay": "${RELAY_TOKEN}", "lattice": None}
    cfg = Config.model_validate({"neighbors": {k: {"url": f"http://{k}", "token": t} for k, t in given.items()}})
    n = Neighbors(cfg, httpx.MockTransport(lambda r: httpx.Response(401, json={"detail": "invalid or missing X-API-Key"})))
    assert caplog.messages == ["SIGINT_API_KEY is not set, so Conn asks sigint without a token"]
    want = {"sigint": "SIGINT_API_KEY is not set", "relay": "doesn't accept the token", "lattice": "set neighbors.lattice.token"}
    for name, said in want.items():
        with pytest.raises(NeighborError, match=said):
            await n.get(name, "/x")


def test_the_lake_gives_every_piece_its_token(monkeypatch: pytest.MonkeyPatch) -> None:
    deploy = Path(__file__).parents[1] / "deploy"
    names = [x.split("=")[0] for x in (deploy / "lake.env.example").read_text().splitlines() if "=" in x and x[0] != "#"]
    for name in names:
        monkeypatch.setenv(name, "t")
    monkeypatch.setenv("CAMERAS_URL", "http://ha")
    cfg = load_config(deploy / "conn.lake.yaml")
    assert [k for k, n in cfg.neighbors.items() if not n.token] == []
    assert cfg.hierarchies == []  # every one there is, in the switch of Places
    assert [(b.name, b.projects) for b in cfg.map.backgrounds] == [("Satellite", ["home"])]


def test_the_lake_lists_only_the_outdoor_cameras_and_none_without_their_address(monkeypatch: pytest.MonkeyPatch) -> None:
    lake = Path(__file__).parents[1] / "deploy" / "conn.lake.yaml"
    monkeypatch.delenv("CAMERAS_URL", raising=False)
    assert load_config(lake).cameras == []
    monkeypatch.setenv("CAMERAS_URL", "http://ha:8123")
    monkeypatch.setenv("CAMERAS_TOKEN", "t")
    shown = load_config(lake).cameras
    assert [c.name for c in shown] == ["Front Yard", "Backyard", "Doorbell"] and {c.token for c in shown} == {"t"}
    assert shown[2].still == "http://ha:8123/api/camera_proxy/camera.doorbell"


@pytest.mark.parametrize("section", [
    "http: {token: SECRET}",
    'neighbors: {helm: {url: "http://h", token: SECRET}}',
    'sign_in: {issuer: "http://i", client_id: conn, url: "http://c", client_secret: SECRET}',
])
@pytest.mark.parametrize("secret", ["p-${SOME_SECRET}", " ${SOME_SECRET} ", "${SOME_SECRET:-}", "${A}${B}", "${SOME_SECRET"])
def test_a_variable_with_anything_around_it_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, section: str, secret: str
) -> None:
    """It used to be taken as text, so the text in the file was the password."""
    monkeypatch.setenv("SOME_SECRET", "s3")
    f = tmp_path / "conn.yaml"
    f.write_text(section.replace("SECRET", f'"{secret}"'))
    with pytest.raises(ValidationError, match="has to be the whole value"):
        load_config(f)


def test_a_named_file_that_isnt_there_stops_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gone = tmp_path / "conn.yaml"
    with pytest.raises(ValueError, match="--config names a config file that isn't there: .*conn.yaml"):
        load_config(gone)
    monkeypatch.setenv("CONN_CONFIG", str(gone))
    with pytest.raises(ValueError, match=r"\$CONN_CONFIG names a config file that isn't there"):
        load_config()
    monkeypatch.setenv("CONN_CONFIG", "")
    assert load_config()


def test_a_refused_config_does_not_print_the_secret(tmp_path: Path) -> None:
    f = tmp_path / "conn.yaml"
    for text in ('http: {token: "hunter2-${NOPE}"}', "htpp: {token: hunter2}"):
        f.write_text(text)
        with pytest.raises(ValidationError) as e:
            load_config(f)
        assert "hunter2" not in str(e.value)
        assert text[:4] in str(e.value)
