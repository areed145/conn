"""Who is looking: people sign in to Conn with an OpenID Connect provider, such as Pocket ID at home or Microsoft at
work, and each action they take goes to its owner with that sign-in.

Conn keeps no data, so it keeps no sessions either. The provider's signed ID token is the session: it sits in a cookie
the page's scripts can't read, Conn checks it against the provider's published keys on every request, and it lasts as
long as the provider made it last. When it runs out, the page goes back through the provider, which usually needs no tap.

With ``only_for``, only an action on those neighbors takes a sign-in, and the rest is open to whoever reaches Conn.

Without ``sign_in`` in the config nothing here applies: the viewer is the configured one, or whoever a request names.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import Annotated, Any
from urllib.parse import quote, unquote, urlencode, urlsplit

import httpx
import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .settings import Config, SignInConfig

log = logging.getLogger("conn.signin")

# Signatures made with a private key only: an HMAC "signed" with a public key must never pass.
ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"]
LEEWAY = 30  # seconds of clock difference allowed between the provider and this host
REFETCH = 60  # seconds between two looks at the provider's keys for a key id nobody has seen
RETRY = 5  # seconds to leave a provider alone after it failed to answer
FRESH = 3600  # seconds after which the keys are read again, so one the provider withdrew stops counting
COOKIE = "conn_sign_in"
FLOW = "conn_sign_in_flow_"  # what a sign-in under way must come back with
FLOW_S = 600
COOKIE_MAX = 3900  # browsers drop a cookie over 4096 bytes, name and attributes included


class SignInError(ValueError):
    """A token that doesn't prove who someone is."""


@dataclass(frozen=True)
class Viewer:
    """Who is looking. ``name`` is None when only the shared token (or nothing) vouches for the request, and ``token``
    is a signed-in person's own, to pass on to an owner that checks it. ``unchecked`` is why a sign-in couldn't be checked."""

    name: str | None = None
    token: str | None = None
    unchecked: str | None = None


class Provider:
    """The OpenID Connect provider: its addresses and keys, fetched once and kept."""

    def __init__(self, cfg: SignInConfig, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.cfg = cfg
        self._transport = transport
        self._doc: dict[str, Any] = {}
        self._keys: dict[str | None, jwt.PyJWK] = {}
        self._read = self._next = float("-inf")
        self._failed = False
        self._lock = asyncio.Lock()

    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.cfg.timeout, transport=self._transport)

    async def _fetch(self) -> None:
        base = self.cfg.issuer.rstrip("/")
        async with self.http() as http:
            found = await http.get(f"{base}/.well-known/openid-configuration")
            found.raise_for_status()
            doc = found.json()
            if str(doc.get("issuer", "")).rstrip("/") != base:
                raise ValueError(f"it calls itself {doc.get('issuer')!r}")
            got = await http.get(doc["jwks_uri"])
            got.raise_for_status()
        keys: dict[str | None, jwt.PyJWK] = {}
        for raw in got.json()["keys"]:
            try:
                keys[raw.get("kid")] = jwt.PyJWK(raw)
            except jwt.PyJWTError:  # a kind of key this library doesn't know; the others still work
                log.info("skipped the sign-in key %s", raw.get("kid"))
        self._doc, self._keys = doc, keys

    async def _look(self, have: Callable[[], bool]) -> bool:
        """Whether ``have()`` holds, once the provider has been asked if need be. 503 if it can't be asked."""
        # What is already here never waits for a provider that is slow or down.
        if have() and (self._lock.locked() or time.monotonic() - self._read < FRESH):
            return True
        async with self._lock:
            now = time.monotonic()
            if now >= self._next and (not have() or now - self._read >= FRESH):
                try:
                    await self._fetch()
                    self._read = time.monotonic()
                    self._next, self._failed = self._read + REFETCH, False
                except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
                    self._next, self._failed = time.monotonic() + RETRY, True
                    log.warning("can't read the sign-in settings of %s: %s", self.cfg.issuer, e)
        if not have() and self._failed:
            raise HTTPException(503, f"can't sign anyone in: {self.cfg.issuer} did not answer")
        return have()

    async def endpoint(self, name: str) -> str:
        if not await self._look(lambda: name in self._doc):
            raise HTTPException(503, f"can't sign anyone in: {self.cfg.issuer} has no {name}")
        return str(self._doc[name])

    async def person(self, token: str) -> tuple[str, dict[str, Any]]:
        """The person an ID token names, and all it says about them."""
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            if not await self._look(lambda: kid in self._keys):
                raise SignInError("it is signed with a key the provider doesn't have")
            claims: dict[str, Any] = jwt.decode(
                token,
                self._keys[kid],
                algorithms=ALGORITHMS,
                audience=self.cfg.client_id,
                leeway=LEEWAY,
                options={"require": ["exp", "iat", "iss", "aud", "sub"], "verify_iss": False},
            )
        except jwt.PyJWTError as e:
            raise SignInError(str(e)) from e
        if str(claims["iss"]).rstrip("/") != self.cfg.issuer.rstrip("/"):
            raise SignInError("another provider issued it")
        name = claims.get(self.cfg.name_claim)
        if not isinstance(name, str) or not name.strip():
            raise SignInError(f"it has no {self.cfg.name_claim}")
        if name.strip().lower().partition(":")[0].strip() in ("agent", "service"):
            raise SignInError(f"{name!r} is not a name a person can have here")
        return name.strip(), claims


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _origin(url: str) -> tuple[str, str] | None:
    try:
        u = urlsplit(url)
    except ValueError:
        return None
    return u.scheme, u.netloc.lower()


def local_path(path: str) -> str:
    """Where to go after signing in: a page of this Conn, never another site."""
    fine = path.startswith("/") and not path.startswith("//") and "\\" not in path and path.isprintable()
    return path if fine else "/"


class Door:
    """Lets a request in and says who is looking."""

    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.token = cfg.http.token
        self.cfg = cfg.sign_in
        self.provider = Provider(cfg.sign_in, transport) if cfg.sign_in else None
        self.partly = bool(cfg.sign_in and cfg.sign_in.only_for)  # who hasn't signed in may come in; the app says what for
        self.viewer = cfg.viewer

    async def who(self, request: Request) -> Viewer:
        if not self.token and self.provider is None:
            return Viewer()
        got = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if got and self.token and _same(got, self.token):
            return Viewer()
        if self.provider is None:
            raise HTTPException(401, "a valid bearer token is required")
        if not got:
            got = request.cookies.get(COOKIE, "")
            if got and request.method != "GET":
                self._from_our_page(request)
        if not got:
            if self.partly:
                return self._nobody(request)
            raise HTTPException(401, "sign in first")
        try:
            name, _ = await self.provider.person(got)
        except SignInError as e:
            if self.partly:
                return self._nobody(request)
            raise HTTPException(401, f"sign in again: {e}") from e
        except HTTPException as e:  # the provider can't be asked, which must not stop what needs no sign-in
            if self.partly:
                return self._nobody(request, str(e.detail))
            raise
        return Viewer(name, got)

    def _nobody(self, request: Request, unchecked: str | None = None) -> Viewer:
        """Someone who hasn't signed in where that is only for some things: the configured viewer, and never anyone else. The
        page says in ``Conn-Signed-In`` whose name it shows, so that when their sign-in ran out nothing is done as the viewer."""
        shown = request.headers.get("conn-signed-in", "") if request.method != "GET" else ""
        for name in (request.query_params.get("viewer"), unquote(shown)):
            if name and name != self.viewer:
                why = unchecked or f"sign in first: without a sign-in this is {self.viewer}'s"
                raise HTTPException(503 if unchecked else 401, why)
        return Viewer(unchecked=unchecked)

    def _from_our_page(self, request: Request) -> None:
        """A cookie goes along with any page's request to this host, so an action must come from Conn's own page."""
        assert self.cfg is not None
        origin = request.headers.get("origin")
        if origin is None or _origin(origin) != _origin(self.cfg.url):
            raise HTTPException(403, f"actions are only taken from Conn's own page at {self.cfg.url}")


async def _viewer(request: Request) -> Viewer:
    door: Door = request.app.state.door
    return await door.who(request)


Looking = Annotated[Viewer, Depends(_viewer)]


def _page(title: str, text: str, status: int) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Conn</title><style>body {{ background: #111217; color: #f3f1ee; font: 16px/1.5 "DM Sans", sans-serif; margin: 15vh auto;
max-width: 420px; padding: 0 20px; }} p {{ color: #9fa1ab; }} a {{ color: #36e8ff; }}</style>
<h1>{escape(title)}</h1><p>{escape(text)}</p><p><a href="/login">Sign in</a></p></html>""",
        status_code=status,
    )


def mount_sign_in(app: FastAPI, door: Door) -> None:
    @app.get("/api/session")
    async def session(request: Request) -> dict[str, Any]:
        """Whether people sign in to this Conn, and who is signed in here. Needs no token, so a page can ask first."""
        name = None
        if door.provider is not None and (token := request.cookies.get(COOKIE)):
            try:
                name, _ = await door.provider.person(token)
            except (SignInError, HTTPException):  # not signed in, or no telling while the provider is down
                pass
        return {"sign_in": door.provider is not None, "name": name}

    if door.provider is None or door.cfg is None:
        return
    provider, cfg = door.provider, door.cfg
    home = cfg.url.rstrip("/")
    callback = f"{home}/login/callback"
    secure = home.startswith("https://")

    def keep(r: Response, name: str, value: str, age: int, path: str) -> None:
        r.set_cookie(name, value, max_age=age, path=path, secure=secure, httponly=True, samesite="lax")

    @app.get("/login", include_in_schema=False)
    async def login(request: Request, next: str = "/web") -> Response:
        next = local_path(next)
        if request.url.netloc.lower() != urlsplit(home).netloc.lower() and "moved" not in request.query_params:
            # The provider comes back to ``url``, so the sign-in has to start there too. ``moved`` stops a loop behind a
            # proxy that hides the address the person opened.
            return RedirectResponse(f"{home}/login?{urlencode({'next': next, 'moved': '1'})}", 303)
        flow = {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24),
                "verifier": secrets.token_urlsafe(48), "next": next if len(quote(next)) <= 1000 else "/"}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(flow["verifier"].encode()).digest()).rstrip(b"=").decode()
        where = await provider.endpoint("authorization_endpoint")
        query = urlencode({"response_type": "code", "client_id": cfg.client_id, "redirect_uri": callback,
                           "scope": " ".join(cfg.scopes), "state": flow["state"], "nonce": flow["nonce"],
                           "code_challenge": challenge, "code_challenge_method": "S256"})
        r = RedirectResponse(f"{where}{'&' if '?' in where else '?'}{query}", 303)
        # One cookie per sign-in under way, so that two tabs signing in at once don't undo each other.
        keep(r, FLOW + flow["state"][:8], base64.urlsafe_b64encode(json.dumps(flow).encode()).decode(), FLOW_S, "/login")
        return r

    async def token_for(code: str, verifier: str) -> str:
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": callback, "code_verifier": verifier,
                "client_id": cfg.client_id}
        if cfg.client_secret:
            form["client_secret"] = cfg.client_secret
        where = await provider.endpoint("token_endpoint")
        try:
            async with provider.http() as http:
                got = await http.post(where, data=form, headers={"Accept": "application/json"})
            if got.status_code >= 400:
                log.warning("the sign-in provider refused a code: %s %s", got.status_code, got.text[:300])
                raise SignInError("the sign-in provider refused it")
            return str(got.json()["id_token"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            if isinstance(e, SignInError):
                raise
            raise SignInError("the sign-in provider gave no usable answer") from e

    @app.get("/login/callback", include_in_schema=False)
    async def back(request: Request, code: str = "", state: str = "", error: str = "", error_description: str = "") -> Response:
        mine = FLOW + state[:8]
        try:
            flow = json.loads(base64.urlsafe_b64decode(request.cookies.get(mine, "")))
            begun = _same(state, flow["state"]) and {"nonce", "verifier", "next"} <= flow.keys()
        except (ValueError, KeyError, TypeError, AttributeError):
            begun = False
        if not begun:
            r: Response = _page("That sign-in didn't start here", f"Start again from {home}, in the same browser.", 400)
        elif error or not code:
            r = _page("Not signed in", error_description or error or "The sign-in provider sent no code.", 401)
        else:
            try:
                token = await token_for(code, str(flow["verifier"]))
                _, claims = await provider.person(token)
                if not _same(str(claims.get("nonce", "")), str(flow["nonce"])):
                    raise SignInError("it answers another sign-in")
                if len(token) > COOKIE_MAX:
                    raise SignInError("it is too big for a cookie: have the provider send only the groups Ops OS uses")
                r = RedirectResponse(local_path(str(flow["next"])), 303)
                keep(r, COOKIE, token, max(int(claims["exp"] - time.time()), 1), "/")
            except SignInError as e:
                log.warning("a sign-in was not accepted: %s", e)
                r = _page("Not signed in", f"That sign-in was not accepted: {e}.", 401)
        if begun:
            r.delete_cookie(mine, path="/login")
        return r

    @app.post("/logout", include_in_schema=False)
    async def logout() -> Response:
        """Forget the sign-in in this browser. The provider may still remember it."""
        r = _page("Signed out", "This browser is signed out of Conn.", 200)
        r.delete_cookie(COOKIE, path="/")
        return r
