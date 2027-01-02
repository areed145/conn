"""Talking to the other pieces. Each neighbor is optional: one that is missing or down is shown as such, and the rest
of the screen still works."""

from __future__ import annotations

import copy
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx

from .by_project import TAKES, Only
from .settings import Config, Neighbor

log = logging.getLogger("conn.neighbors")

# What an owner answers when it understood the request and won't do it. A 401 is not one: it means Conn's own token is
# wrong, which the person asking can't put right by signing in to Conn again.
REFUSALS = {400, 403, 404, 409, 422, 429}
# Dispatch's 503 is a refusal too, when it says why: the site that works the case can't be reached, so nothing was changed.
# Its 504 isn't one, because the site may have done it.
AWAY = ("dispatch", 503)
# How long an idle connection is kept. It has to be less than the 5 seconds a piece keeps its end (uvicorn's default), or
# a question can go out as the piece hangs up, and is lost.
IDLE_S = 2.0


# The owners that check whom each request is from, and know who is made up. Somebody who is reaches no other.
CHECKS = ("dispatch", "helm")


class NeighborError(RuntimeError):
    """A neighbor didn't do what was asked. ``status`` and ``detail`` are set when it refused, in its own words."""

    def __init__(self, message: str, status: int | None = None, detail: Any = None) -> None:
        super().__init__(message)
        self.status, self.detail = status, detail


class NoAnswer(NeighborError):
    """A neighbor said nothing in time, or couldn't be reached: the same question may well be answered in a moment."""


class Partly(NeighborError):
    """One neighbor answered and another it goes with didn't: the ``rows`` there are, and why they lack something."""

    def __init__(self, message: str, rows: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.rows = rows


def _refusal(name: str, r: httpx.Response) -> NeighborError:
    try:
        detail = r.json()["detail"]
    except (ValueError, KeyError, TypeError):
        detail = None
    message = f"{name} answered {r.status_code}: {(detail if isinstance(detail, str) else r.text)[:200]}"
    if r.status_code not in REFUSALS and not ((name, r.status_code) == AWAY and isinstance(detail, str)):
        return NeighborError(message)
    if detail is None:
        detail = r.text[:200] or message
    return NeighborError(message, r.status_code, detail)


def _locked_out(name: str, n: Neighbor, person: bool, caller: str | None = None) -> str:
    """What to do about a piece that answers 401, for whoever set Conn up."""
    if caller:
        return f"{name} answered 401: {caller} has to be one of its http.callers too, with the token they have here"
    if person:
        return f"{name} answered 401: it didn't accept this sign-in"
    if n.token:
        return f"{name} answered 401: it doesn't accept the token Conn has for it, neighbors.{name}.token"
    if n.unset:
        return f"{name} answered 401: it needs a token, and {n.unset} is not set where Conn runs"
    return f"{name} answered 401: it needs a token, so set neighbors.{name}.token in Conn's config"


@dataclass
class Lists:
    """Whether a piece was seen to list what takes two people to change, and when to look again."""

    some: bool = False
    ask_at: float = 0.0
    old: bool = False  # it has no such lists


class Neighbors:
    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.cfg = cfg
        self.lists = {x: Lists() for x in ("sigint", "dispatch", "helm")}  # the same ones in every copy
        self._person: str | None = None
        self._made_up: str | None = None  # whose token that is, when they are one of ``http.callers`` for exercises only
        self.only: Only | None = None  # the project they are asked about; None: every one
        for name, n in cfg.neighbors.items():
            if n.unset:
                log.warning("%s is not set, so Conn asks %s without a token", n.unset, name)
        self._clients: dict[str, httpx.AsyncClient] = {
            name: self._client(n, transport) for name, n in cfg.neighbors.items()}

    @staticmethod
    def _client(n: Neighbor, transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
        headers = {"Authorization": f"Bearer {n.token}"} if n.token else {}
        limits = httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=IDLE_S)
        return httpx.AsyncClient(
            base_url=n.url.rstrip("/"), headers=headers, timeout=n.timeout, transport=transport, limits=limits
        )

    def as_person(self, token: str | None) -> Neighbors:
        """The same neighbors, asked by a signed-in person: an owner that checks sign-ins gets ``token``, the person's
        own, in place of Conn's, so it knows who is asking and which roles they have. Conn's own token never speaks for
        somebody who is made up for an exercise."""
        if not token:
            return self
        mine = copy.copy(self)
        mine._person = token
        mine._made_up = next((c.name for c in self.cfg.http.callers if c.exercises and c.token == token), None)
        return mine

    def about(self, only: Only) -> Neighbors:
        """The same neighbors, asked about one project: the lists that take it are of that one."""
        theirs = copy.copy(self)
        theirs.only = only
        return theirs

    def has(self, name: str) -> bool:
        return name in self._clients

    def names(self) -> list[str]:
        return sorted(self._clients)

    def _for_them(self, name: str) -> None:
        if self._made_up and name not in CHECKS:
            why = f"{self._made_up} is for exercises only, and {name} can't tell what is part of one"
            raise NeighborError(why, 403, why)

    async def _send(self, name: str, method: str, path: str, **kw: Any) -> httpx.Response:
        self._for_them(name)
        if name not in self._clients:
            raise NeighborError(f"{name} is not configured")
        person = bool(self._person and (self._made_up or self.cfg.neighbors[name].sign_in))
        if person:
            kw["headers"] = {"Authorization": f"Bearer {self._person}"}
        try:
            r = await self._clients[name].request(method, path, **kw)
        except httpx.HTTPError as e:
            raise NoAnswer(f"{name} did not answer: {type(e).__name__}") from e
        if r.status_code == 401:
            caller = next((c.name for c in self.cfg.http.callers if person and c.token == self._person), None)
            raise NeighborError(_locked_out(name, self.cfg.neighbors[name], person, caller))
        if r.status_code >= 400:
            raise _refusal(name, r)
        return r

    async def call(self, name: str, method: str, path: str, **kw: Any) -> Any:
        r = await self._send(name, method, path, **kw)
        if not r.content and method != "GET":  # nothing to add about something it did; a question needs an answer
            return None
        try:
            return r.json()
        except ValueError as e:
            raise NeighborError(f"{name} answered {path} with something that isn't JSON: {r.text[:80]!r}") from e

    async def picture(self, name: str, path: str) -> bytes:
        """A picture that a piece serves, such as a page of a drawing."""
        r = await self._send(name, "GET", path)
        if not r.headers.get("content-type", "").startswith("image/png"):
            raise NeighborError(f"{name} answered {path} with something that isn't a picture")
        return r.content

    async def health(self, name: str) -> dict[str, Any]:
        """What a piece's ``/healthz`` says. Every piece answers with a JSON object but Lattice, which answers ``ok``
        as text. Any other answer, such as a proxy's sign-in page, says nothing about the piece."""
        r = await self._send(name, "GET", "/healthz")
        if r.text.strip().lower() == "ok":
            return {"ok": True}
        try:
            said = r.json()
        except ValueError:
            said = None
        if not isinstance(said, dict):
            raise NeighborError(f"{name} answered /healthz with something that isn't its health: {r.text[:80]!r}")
        return said

    async def get(self, name: str, path: str, **params: Any) -> Any:
        if self.only and (name, path) in TAKES:
            params = {"project": self.only.name} | params
        return await self.call(name, "GET", path, params={k: v for k, v in params.items() if v is not None})

    async def post(self, name: str, path: str, body: dict[str, Any]) -> Any:
        return await self.call(name, "POST", path, json=body)

    @asynccontextmanager
    async def stream(self, name: str, path: str, *, idle: float = 45.0, **params: Any) -> AsyncIterator[AsyncIterator[str]]:
        """A long-lived GET read line by line, such as Relay's server-sent events. ``idle`` is how long a quiet
        connection may go without a byte (Relay sends a keepalive every 15 seconds) before it counts as dropped."""
        self._for_them(name)
        if name not in self._clients:
            raise NeighborError(f"{name} is not configured")
        timeout = httpx.Timeout(self.cfg.neighbors[name].timeout, read=idle)
        try:
            async with self._clients[name].stream("GET", path, params=params, timeout=timeout) as r:
                if r.status_code >= 400:
                    await r.aread()
                    raise NeighborError(f"{name} answered {r.status_code}: {r.text[:200]}")
                yield r.aiter_lines()
        except httpx.HTTPError as e:
            raise NeighborError(f"{name} stopped answering: {type(e).__name__}") from e

    async def close(self) -> None:
        for c in self._clients.values():
            await c.aclose()
