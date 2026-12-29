"""Signing in: through the provider and back, and what a signed-in person's actions carry."""

from __future__ import annotations

import base64
import json
import re
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from conn.actions import ACTIONS
from conn.app import Conn, create_app
from conn.id_token import LEEWAY
from conn.settings import Config
from conn.signin import COOKIE, FLOW, FOR_EXERCISES, SIGNED_OUT, local_path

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


def test_only_a_person_signs_in_again_after_a_sign_out(c: TestClient, provider: Provider) -> None:
    """The provider may still know them, and a console in another tab goes to sign in by itself (#190)."""
    assert "prompt" not in c.get("/login").headers["location"]
    begun = parse_qs(urlsplit(c.get("/login").headers["location"]).query)
    sign_in(c, provider)
    c.post("/logout")
    r = c.get("/login", params={"next": "/m/#/case/1"})  # what an open page does
    assert r.status_code == 200 and "Signed out" in r.text and 'href="/login?next=%2Fm%2F%23%2Fcase%2F1&amp;fresh=1"' in r.text
    r = c.get("/login/callback", params={"code": "abc", "state": begun["state"][0]})  # one that was under way
    assert r.status_code == 401 and COOKIE not in c.cookies
    c.cookies.set(COOKIE, provider.token())  # one whose answer comes after the sign-out's
    assert c.get("/api/overview").status_code == 401 and c.get("/api/session").json()["name"] is None
    early = parse_qs(urlsplit(c.get("/login", params={"fresh": "1"}).headers["location"]).query)
    c.post("/logout")  # once more, while that one is under way
    assert c.get("/login/callback", params={"code": "abc", "state": early["state"][0]}).status_code == 401
    r = c.get("/login", params={"next": "/m/#/case/1", "fresh": "1"})
    q = parse_qs(urlsplit(r.headers["location"]).query)
    assert q["prompt"] == ["login"]  # whoever sits there now shows who they are
    provider.claims["nonce"] = q["nonce"][0]
    r = c.get("/login/callback", params={"code": "abc", "state": q["state"][0]})
    assert r.status_code == 303 and r.headers["location"] == "/m/#/case/1" and c.get("/api/info").json()["viewer"] == "bea"
    assert "prompt" not in c.get("/login", params={"fresh": "1"}).headers["location"]  # and it is as before


def test_signing_in_after_a_sign_out_works_behind_a_proxy_that_hides_the_address(c: TestClient) -> None:
    c.cookies.set(SIGNED_OUT, "x")
    for host in ("http://hidden", URL):
        r = c.get(f"{host}/login", params={"next": "/m/", "fresh": "1"}, headers={"Cookie": f"{SIGNED_OUT}=x"})
        if host != URL:
            assert "fresh=1" in r.headers["location"] and "moved=1" in r.headers["location"]
            r = c.get(f"{host}/login?" + urlsplit(r.headers["location"]).query, headers={"Cookie": f"{SIGNED_OUT}=x"})
        assert r.headers["location"].startswith(ISSUER) and "prompt=login" in r.headers["location"]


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


def test_a_sign_in_that_takes_a_while_or_fails_still_leads_to_the_case(c: TestClient, provider: Provider) -> None:
    """A case opened at night may wait for its passkey until somebody is awake (#167)."""
    r = c.get("/login", params={"next": "/m/#/case/1"})
    assert "Max-Age=3600" in r.headers["set-cookie"]
    q = parse_qs(urlsplit(r.headers["location"]).query)
    r = c.get("/login/callback", params={"error": "access_denied", "state": q["state"][0]})
    assert r.status_code == 401 and 'href="/login?next=%2Fm%2F%23%2Fcase%2F1"' in r.text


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


async def test_the_terminal_console_is_the_signed_in_persons(c: TestClient, cfg: Config, provider: Provider,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """It gets their own sign-in and never the shared token, and may do what they may (#134)."""
    assert c.get("/terminal/session").json() == {"ok": False, "login": "/login", "name": None}
    assert c.post("/terminal/session", json={"token": "shared"}).status_code == 403
    sign_in(c, provider)
    assert c.get("/terminal/session").json()["name"] == "bea"
    seen: dict[str, Any] = {}
    monkeypatch.setattr("conn.terminal.mount", lambda app, **kw: seen.update(kw))
    create_app(c.app.state.conn.cfg, c.app.state.conn, transport=httpx.MockTransport(provider))  # type: ignore[attr-defined]
    assert seen["env"] == {} and not {"--read-only", "--no-approvals"} & set(seen["command"])
    token = provider.token()
    person = await seen["people"].who({COOKIE: token})
    exp = jwt.decode(token, options={"verify_signature": False})["exp"]
    assert person.name == "bea" and person.env == {"CONN_TOKEN": token} and person.until == exp + LEEWAY
    for nobody in ({}, {COOKIE: "x"}, {COOKIE: provider.token(exp=1)}):
        assert await seen["people"].who(nobody) is None


def test_how_someone_is_reached_is_only_theirs_to_see(c: TestClient, provider: Provider, fake: Fake) -> None:
    before = len(fake.calls)
    shared = {"Authorization": "Bearer shared"}
    for q in ({}, {"viewer": "bea"}):
        r = c.get("/api/reach", params=q, headers=shared)
        assert r.status_code == 403 and "sign in" in r.json()["detail"]
    sign_in(c, provider)
    assert c.get("/api/reach", params={"viewer": "adam"}).status_code == 403 and len(fake.calls) == before
    c.get("/api/reach")
    assert [call[:3] for call in fake.calls[before:]] == [("relay", "GET", "/api/reach/bea")]


def test_an_alarm_is_saved_as_whoever_signed_in(c: TestClient, provider: Provider, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    async def save(n: Any, viewer: str, *rest: Any) -> dict[str, Any]:
        asked.append(viewer)
        return {}

    monkeypatch.setattr("conn.app.alarm_saving.save", save)
    sign_in(c, provider)
    draft = {"role": "temperature", "summary": "Cold", "thing": {"entity": "lt-1"}, "severity": "major"}
    r = c.post("/api/alarms/save", json={"draft": draft, "step": "check", "stage": "draft"})
    assert (r.status_code, asked) == (200, ["bea"]), r.text


@pytest.fixture
def crew(c: TestClient) -> TestClient:
    """A Conn that people sign in to, where nora comes with a token of her own."""
    conn: Conn = c.app.state.conn  # type: ignore[attr-defined]
    raw = conn.cfg.model_dump()
    raw["http"]["callers"] = [{"name": "nora", "token": "nora-t"}, {"name": "omar", "token": "${NOT_SET}"}]
    full = Config.model_validate(raw)
    conn.cfg = conn.neighbors.cfg = full
    return TestClient(create_app(full, conn))


NORA = {"Authorization": "Bearer nora-t"}


def test_a_caller_acts_with_a_token_of_their_own_and_as_nobody_else(crew: TestClient, fake: Fake) -> None:
    """Somebody the provider doesn't know, such as one made up for an exercise (areed145/relay#492)."""
    assert crew.post("/api/act", json=APPROVE, headers=NORA).status_code == 200
    assert fake.calls[-1][3]["by"] == "nora" and fake.auth[-1] == "Bearer nora-t"
    crew.post("/api/act", json={"action": "claim_task", "target": "tsk_1", "viewer": "nora"}, headers=NORA)
    assert fake.calls[-1][3] == {"person": "nora"} and fake.auth[-1] == "Bearer conn-d"
    before = len(fake.calls)
    for who in ("bea", "omar"):
        r = crew.post("/api/act", json=APPROVE | {"viewer": who}, headers=NORA)
        assert r.status_code == 403 and "you are signed in as nora" in r.json()["detail"]
    for bad in ("nora", "", "${NOT_SET}", "None"):
        assert crew.post("/api/act", json=APPROVE, headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    assert len(fake.calls) == before


@pytest.fixture
def practice(c: TestClient) -> TestClient:
    """The same, where nora is made up for the exercise at field, and Dispatch doesn't take sign-ins."""
    conn: Conn = c.app.state.conn  # type: ignore[attr-defined]
    raw = conn.cfg.model_dump()
    raw["http"]["callers"] = [{"name": "nora", "token": "nora-t", "exercises": ["field"]}]
    full = Config.model_validate(raw)
    conn.cfg = conn.neighbors.cfg = full
    return TestClient(create_app(full, conn))


def test_an_owner_always_hears_who_is_made_up(practice: TestClient, fake: Fake) -> None:
    """Conn's own token would do for them what it may do itself (#282)."""
    for action, target in (("claim_task", "tsk_1"), ("approve_command", "cmd_1"), ("check_in", "visit_1")):
        practice.post("/api/act", json={"action": action, "target": target}, headers=NORA)
        assert fake.auth[-1] == "Bearer nora-t", action
    practice.get("/api/visits", headers=NORA)
    assert set(fake.auth) == {"Bearer nora-t"}


def test_what_somebody_made_up_asks_leaves_the_projects_of_others_alone(practice: TestClient, fake: Fake) -> None:
    practice.get("/api/visits?project=home", headers=NORA)
    assert not [path for _, _, path, _ in fake.calls if path == "/api/projects"]


def test_somebody_made_up_reaches_no_owner_that_cant_tell(practice: TestClient, fake: Fake) -> None:
    fields = {"question": "why", "text": "x", "version": 1, "alarm": {}, "change": {}, "reach": {}, "take": True, "value": 1,
              "channel": "a", "address": "b", "test": "t", "statement": "s"}
    for action, (owner, _) in ACTIONS.items():
        if owner not in ("dispatch", "helm"):
            r = practice.post("/api/act", json={"action": action, "target": "a", "fields": fields}, headers=NORA)
            assert r.status_code == 403 and "for exercises only" in r.json()["detail"], action
    assert not fake.calls


def test_somebody_made_up_reads_nothing_else(practice: TestClient, fake: Fake) -> None:
    for route in practice.app.routes:  # type: ignore[attr-defined]
        path = getattr(route, "path", "")
        for how in (getattr(route, "methods", None) or set()) - {"HEAD"}:
            if path.startswith("/api/") and (how, path) not in FOR_EXERCISES and path != "/api/session":
                url = re.sub(r"\{\w+(:path)?\}", "x", path)
                assert practice.request(how, url, headers=NORA).status_code == 403, (how, path)
    assert not fake.calls


def test_an_owner_that_does_not_have_the_caller_is_what_to_put_right(crew: TestClient, fake: Fake) -> None:
    fake.answer = httpx.Response(401, json={"detail": "a valid bearer token is required"})
    r = crew.post("/api/act", json=APPROVE, headers=NORA)
    assert r.status_code == 502 and "nora has to be one of its http.callers too" in r.json()["detail"]


def test_with_callers_alone_nobody_else_gets_in(cfg: Config, conn: Conn, fake: Fake) -> None:
    full = Config.model_validate(cfg.model_dump() | {"http": {"callers": [{"name": "nora", "token": "nora-t"}]}})
    c = TestClient(create_app(full, conn))
    assert c.get("/api/overview").status_code == 401 and not fake.calls
    assert c.get("/api/info", headers=NORA).json()["person"] == "nora"


@pytest.mark.parametrize(("callers", "why"), [
    ([{"name": "nora", "token": "a"}, {"name": "nora", "token": "b"}], "same name"),
    ([{"name": "nora", "token": "a"}, {"name": "omar", "token": "a"}], "same token"),
    ([{"name": "nora", "token": "shared"}], "has http.token"),
    ([{"name": "agent:seer", "token": "a"}], "no person's name"),
])  # fmt: skip
def test_callers_that_could_be_taken_for_each_other_are_refused(callers: list[dict[str, str]], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        Config.model_validate({"http": {"token": "shared", "callers": callers}})
