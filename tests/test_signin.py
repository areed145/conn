"""Signing in: through the provider and back, and what a signed-in person's actions carry."""

from __future__ import annotations

import base64
import json
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from conn.actions import ACTIONS, MOVES_COMMANDS
from conn.app import Conn, create_app
from conn.settings import Config
from conn.signin import COOKIE, FLOW, local_path

from .conftest import Fake

ISSUER, URL = "https://id.example.net", "http://testserver"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
APPROVE = {"action": "approve_command", "target": "cmd_1"}


class Provider:
    """Pocket ID, as far as Conn sees it."""

    def __init__(self) -> None:
        self.claims: dict[str, Any] = {}
        self.form: dict[str, str] = {}
        self.key, self.status, self.down = KEY, 200, False

    def token(self, **over: Any) -> str:
        t = int(time.time())
        claims = {"iss": ISSUER, "aud": "conn-id", "sub": "u1", "iat": t, "exp": t + 3600, "preferred_username": "bea",
                  "groups": ["house"]} | self.claims | over
        return jwt.encode({k: v for k, v in claims.items() if v is not None}, self.key, algorithm="RS256", headers={"kid": "k1"})

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        if req.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": ISSUER, "jwks_uri": f"{ISSUER}/jwks", "token_endpoint": f"{ISSUER}/token",
                                             "authorization_endpoint": f"{ISSUER}/authorize"})
        if req.url.path == "/jwks":
            return httpx.Response(200, json={"keys": [json.loads(RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k1"}]})
        self.form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
        return httpx.Response(self.status, json={"id_token": self.token(), "access_token": "x"})


@pytest.fixture
def provider() -> Provider:
    return Provider()


@pytest.fixture
def c(cfg: Config, conn: Conn, provider: Provider) -> TestClient:
    raw = cfg.model_dump()
    raw["sign_in"] = {"issuer": ISSUER, "client_id": "conn-id", "client_secret": "s3", "url": URL}
    raw["http"]["token"] = "shared"
    raw["neighbors"]["helm"] |= {"sign_in": True, "token": "conn-t"}
    raw["neighbors"]["dispatch"]["token"] = "conn-d"
    full = Config.model_validate(raw)
    conn.cfg = conn.neighbors.cfg = full
    for n in ("helm", "dispatch"):
        conn.neighbors._clients[n].headers["Authorization"] = f"Bearer {full.neighbors[n].token}"
    return TestClient(create_app(full, conn, transport=httpx.MockTransport(provider)), follow_redirects=False,
                      headers={"Origin": URL})


def sign_in(c: TestClient, provider: Provider, next: str = "/m/#/command/cmd_1", **callback: str) -> httpx.Response:
    r = c.get("/login", params={"next": next})
    assert r.status_code == 303
    q = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
    assert q["redirect_uri"] == f"{URL}/login/callback" and q["code_challenge_method"] == "S256"
    provider.claims.setdefault("nonce", q["nonce"])
    return c.get("/login/callback", params={"code": "abc", "state": q["state"]} | callback)


def test_sign_in_and_back_to_the_page(c: TestClient, provider: Provider) -> None:
    assert c.get("/api/session").json() == {"sign_in": True, "name": None}
    assert c.get("/api/overview").status_code == 401
    r = sign_in(c, provider)
    assert r.status_code == 303 and r.headers["location"] == "/m/#/command/cmd_1"
    assert provider.form["code_verifier"] and provider.form["client_secret"] == "s3"
    cookie = next(h for h in r.headers.get_list("set-cookie") if h.startswith(COOKIE + "="))
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert not [k for k in c.cookies if k.startswith(FLOW)]
    assert c.get("/api/session").json() == {"sign_in": True, "name": "bea"}
    assert c.get("/api/info").json()["viewer"] == "bea"
    assert "Signed out" in c.post("/logout").text and c.get("/api/overview").status_code == 401


def test_an_action_carries_the_persons_own_sign_in(c: TestClient, provider: Provider, fake: Fake) -> None:
    sign_in(c, provider)
    assert c.post("/api/act", json=APPROVE).status_code == 200
    assert fake.calls[-1] == ("helm", "POST", "/commands/cmd_1/approve", {"by": "bea", "note": ""})
    assert fake.auth[-1] == f"Bearer {c.cookies[COOKIE]}"
    c.post("/api/act", json={"action": "claim_task", "target": "tsk_1"})  # Dispatch doesn't check sign-ins yet
    assert fake.calls[-1][3] == {"person": "bea"} and fake.auth[-1] == "Bearer conn-d"
    c.get("/api/panels/commands")  # what they read is asked as them too
    assert fake.auth[-1] == f"Bearer {c.cookies[COOKIE]}"
    c.get("/api/panels/commands", headers={"Authorization": "Bearer shared"})
    assert fake.auth[-1] == "Bearer conn-t"
    r = c.post("/api/act", json=APPROVE | {"viewer": "adam"})
    assert r.status_code == 403 and r.json()["detail"] == "you are signed in as bea, so you can't act as adam"


def test_only_a_signed_in_person_acts(c: TestClient, fake: Fake) -> None:
    shared = {"Authorization": "Bearer shared"}
    assert c.get("/api/overview", headers=shared).status_code == 200
    before = len(fake.calls)
    assert c.post("/api/act", json=APPROVE | {"viewer": "adam"}, headers=shared).status_code == 403
    assert c.post("/api/act", json=APPROVE).status_code == 401
    assert len(fake.calls) == before


@pytest.mark.parametrize("origin", ["https://evil.example", "http://testserver:9999", "null", None])
def test_another_page_cannot_act_with_the_cookie(c: TestClient, provider: Provider, fake: Fake, origin: str | None) -> None:
    sign_in(c, provider)
    del c.headers["Origin"]
    before = len(fake.calls)
    r = c.post("/api/act", json=APPROVE, headers={"Origin": origin} if origin else {})
    assert r.status_code == 403 and len(fake.calls) == before


@pytest.mark.parametrize("claims", [{"nonce": "another"}, {"aud": "another-app"}, {"iss": "https://evil.example"},
                                    {"preferred_username": None}, {"exp": 1}, {"groups": ["g" * 40] * 100}],
                         ids=["nonce", "audience", "issuer", "no name", "expired", "too big"])
def test_a_sign_in_that_proves_nothing_sets_no_cookie(c: TestClient, provider: Provider, claims: dict[str, Any]) -> None:
    provider.claims = claims
    r = sign_in(c, provider)
    assert r.status_code == 401 and COOKIE not in c.cookies and "not accepted" in r.text


def test_a_callback_nobody_started_or_the_provider_refused(c: TestClient, provider: Provider) -> None:
    assert c.get("/login/callback", params={"code": "abc", "state": "x"}).status_code == 400
    assert sign_in(c, provider, state="another").status_code == 400
    r = sign_in(c, provider, code="", error="access_denied", error_description="<b>no</b>")
    assert r.status_code == 401 and "&lt;b&gt;no" in r.text
    provider.status = 400
    assert sign_in(c, provider).status_code == 401
    assert COOKIE not in c.cookies


def test_two_tabs_sign_in_at_once(c: TestClient, provider: Provider) -> None:
    tabs = [parse_qs(urlsplit(c.get("/login", params={"next": f"/{i}"}).headers["location"]).query) for i in (1, 2)]
    for i, q in enumerate(tabs, 1):
        provider.claims["nonce"] = q["nonce"][0]
        r = c.get("/login/callback", params={"code": "abc", "state": q["state"][0]})
        assert r.status_code == 303 and r.headers["location"] == f"/{i}"


def test_signing_in_starts_at_the_address_it_comes_back_to(c: TestClient) -> None:
    r = c.get("http://192.168.1.5:8090/login", params={"next": "/m/#/case/1"})
    assert r.headers["location"] == f"{URL}/login?next=%2Fm%2F%23%2Fcase%2F1&moved=1" and "set-cookie" not in r.headers
    r = c.get("http://hidden/login", params={"moved": "1"})  # a proxy that hides the address doesn't make a loop
    assert r.headers["location"].startswith(ISSUER)


def test_odd_input_is_refused_not_a_crash(c: TestClient, provider: Provider) -> None:
    for flow in ("e30=", "W10=", "!", base64.urlsafe_b64encode(b'{"state": "aaaaaaaa"}').decode()):
        r = c.get("/login/callback", params={"code": "x", "state": "aaaaaaaa"}, headers={"Cookie": f"{FLOW}aaaaaaaa={flow}"})
        assert r.status_code == 400
    sign_in(c, provider)
    assert c.post("/api/act", json=APPROVE, headers={"Origin": "http://["}).status_code == 403
    provider.claims = {"preferred_username": "agent:seer"}
    assert sign_in(c, provider).status_code == 401


def test_forged_and_expired_cookies(c: TestClient, provider: Provider) -> None:
    provider.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    for bad in (provider.token(), "garbage"):
        assert c.get("/api/overview", headers={"Cookie": f"{COOKIE}={bad}"}).status_code == 401
    provider.key = KEY
    old = {"Cookie": f"{COOKIE}={provider.token(exp=int(time.time()) - 3600)}"}
    assert c.get("/api/overview", headers=old).status_code == 401
    assert c.get("/api/session", headers=old).json()["name"] is None


def test_a_provider_that_is_down(c: TestClient, provider: Provider) -> None:
    provider.down = True
    assert c.get("/login").status_code == 503
    cookie = {"Cookie": f"{COOKIE}={provider.token()}"}
    assert c.get("/api/session", headers=cookie).json() == {"sign_in": True, "name": None}  # so the page asks for no token
    assert c.get("/api/overview", headers=cookie).status_code == 503
    assert c.get("/api/overview", headers={"Authorization": "Bearer shared"}).status_code == 200


def test_next_stays_on_this_site() -> None:
    assert local_path("/m/#/case/1") == "/m/#/case/1"
    for bad in ("https://evil.example", "//evil.example", "/\\evil.example", "", "/a\nb", "m/"):
        assert local_path(bad) == "/"


def test_without_sign_in_nothing_changes(cfg: Config, conn: Conn, fake: Fake) -> None:
    c = TestClient(create_app(cfg, conn))
    assert c.get("/api/session").json() == {"sign_in": False, "name": None}
    assert c.get("/login").status_code == 404
    assert c.post("/api/act", json=APPROVE | {"viewer": "sam"}).status_code == 200
    assert fake.calls[-1][3]["by"] == "sam"


@pytest.fixture
def partly(cfg: Config, conn: Conn, provider: Provider) -> TestClient:
    """Only Helm's actions take a sign-in."""
    raw = cfg.model_dump()
    raw["sign_in"] = {"issuer": ISSUER, "client_id": "conn-id", "client_secret": "s3", "url": URL, "only_for": ["helm"]}
    raw["neighbors"]["helm"] |= {"sign_in": True, "token": "conn-t"}
    full = Config.model_validate(raw)
    conn.cfg = conn.neighbors.cfg = full
    conn.neighbors._clients["helm"].headers["Authorization"] = "Bearer conn-t"
    return TestClient(create_app(full, conn, transport=httpx.MockTransport(provider)), follow_redirects=False,
                      headers={"Origin": URL})


HELMS = sorted({a for a, (piece, _) in ACTIONS.items() if piece == "helm"} | set(MOVES_COMMANDS))


def test_a_case_takes_no_sign_in_when_it_is_only_for_helm(partly: TestClient, cfg: Config, fake: Fake) -> None:
    assert partly.get("/api/overview").status_code == 200
    assert partly.post("/api/act", json={"action": "claim_task", "target": "tsk_1"}).status_code == 200
    assert fake.calls[-1][3] == {"person": cfg.viewer}


@pytest.mark.parametrize("action", HELMS)
def test_nothing_goes_to_helm_without_a_sign_in(partly: TestClient, fake: Fake, provider: Provider, action: str) -> None:
    fields = {"on": "command", "action": "light.turn_on", "note": "n", "reason": "r"}
    act = {"action": action, "target": "cmd_1", "fields": fields}
    for headers in ({}, {"Authorization": "Bearer conn-t"}, {"Cookie": f"{COOKIE}={provider.token(exp=1)}"}):
        before = len(fake.calls)
        r = partly.post("/api/act", json=act | {"viewer": "adam"}, headers=headers)
        assert r.status_code == 401 and len(fake.calls) == before


def test_a_signed_in_persons_command_is_theirs(partly: TestClient, provider: Provider, fake: Fake) -> None:
    assert partly.get("/api/thing/ent_1").json()["sign_in"] is True
    sign_in(partly, provider)
    assert partly.get("/api/thing/ent_1").json()["sign_in"] is False
    assert partly.post("/api/act", json=APPROVE).status_code == 200
    assert fake.calls[-1][3]["by"] == "bea" and fake.auth[-1] == f"Bearer {partly.cookies[COOKIE]}"
    partly.post("/api/act", json={"action": "claim_task", "target": "tsk_1"})
    assert fake.calls[-1][3] == {"person": "bea"}
    r = partly.post("/api/act", json=APPROVE, headers={"Origin": "https://elsewhere.example"})
    assert r.status_code == 403


def test_a_provider_that_is_down_stops_no_case(partly: TestClient, provider: Provider, fake: Fake) -> None:
    provider.down = True
    cookie = {"Cookie": f"{COOKIE}={provider.token()}"}
    assert partly.post("/api/act", json={"action": "claim_task", "target": "tsk_1"}, headers=cookie).status_code == 200
    before = len(fake.calls)
    r = partly.post("/api/act", json=APPROVE, headers=cookie)  # said, and not a sign-in that can't work
    assert r.status_code == 503 and "did not answer" in r.json()["detail"] and len(fake.calls) == before
    shown = cookie | {"Conn-Signed-In": "bea"}
    assert partly.get("/api/overview", headers=shown).status_code == 200  # reading goes on
    r = partly.post("/api/act", json={"action": "claim_task", "target": "tsk_1"}, headers=shown)
    assert r.status_code == 503 and "did not answer" in r.json()["detail"]


def test_without_a_sign_in_nobody_is_anyone_but_the_viewer(partly: TestClient, cfg: Config, fake: Fake) -> None:
    before = len(fake.calls)
    claim = {"action": "claim_task", "target": "tsk_1"}
    assert partly.post("/api/act", json=claim | {"viewer": "bea"}).status_code == 401
    assert partly.post("/api/act", json=claim, headers={"Conn-Signed-In": "bea"}).status_code == 401  # hers ran out
    assert partly.get("/api/reach", params={"viewer": "bea"}).status_code == 401
    assert len(fake.calls) == before
    assert partly.post("/api/act", json=claim | {"viewer": cfg.viewer}, headers={"Conn-Signed-In": cfg.viewer}).status_code == 200


def test_the_terminal_console_has_no_token_to_need(partly: TestClient) -> None:
    assert partly.get("/").status_code == 200


@pytest.mark.parametrize(("change", "says"), [
    ({"only_for": ["helm", "nobody"]}, "nobody"), ({"only_for": ["dispatch", "helm"]}, "dispatch"),
    ({"token": "t"}, "http.token"),
    ({"only_for": ["dispatch"], "dispatch": True}, "helm checks sign-ins")])
def test_a_config_that_would_guard_less_than_it_says(cfg: Config, change: dict[str, Any], says: str) -> None:
    raw = cfg.model_dump()
    raw["sign_in"] = {"issuer": ISSUER, "client_id": "c", "url": URL, "only_for": change.get("only_for", ["helm"])}
    raw["neighbors"]["helm"]["sign_in"] = True
    raw["neighbors"]["dispatch"]["sign_in"] = change.get("dispatch", False)
    raw["http"]["token"] = change.get("token")
    with pytest.raises(ValueError, match=says):
        Config.model_validate(raw)
