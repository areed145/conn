"""Talking to the other pieces. Each neighbor is optional: one that is missing or down is shown as such, and the rest
of the screen still works."""

from __future__ import annotations

import copy
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from .settings import Config, Neighbor

# What an owner answers when it understood the request and won't do it. A 401 is not one: it means Conn's own token is
# wrong, which the person asking can't put right by signing in to Conn again.
REFUSALS = {400, 403, 404, 409, 422}


class NeighborError(RuntimeError):
    """A neighbor didn't do what was asked. ``status`` and ``detail`` are set when it refused, in its own words."""

    def __init__(self, message: str, status: int | None = None, detail: Any = None) -> None:
        super().__init__(message)
        self.status, self.detail = status, detail


def _refusal(name: str, r: httpx.Response) -> NeighborError:
    message = f"{name} answered {r.status_code}: {r.text[:200]}"
    if r.status_code not in REFUSALS:
        return NeighborError(message)
    try:
        detail = r.json()["detail"]
    except (ValueError, KeyError, TypeError):
        detail = r.text[:200] or message
    return NeighborError(message, r.status_code, detail)


class Neighbors:
    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.cfg = cfg
        self._person: str | None = None
        self._clients: dict[str, httpx.AsyncClient] = {
            name: self._client(n, transport) for name, n in cfg.neighbors.items()}

    @staticmethod
    def _client(n: Neighbor, transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
        headers = {"Authorization": f"Bearer {n.token}"} if n.token else {}
        return httpx.AsyncClient(base_url=n.url.rstrip("/"), headers=headers, timeout=n.timeout, transport=transport)

    def as_person(self, token: str | None) -> Neighbors:
        """The same neighbors, asked by a signed-in person: an owner that checks sign-ins gets ``token``, the person's
        own, in place of Conn's, so it knows who is asking and which roles they have."""
        if not token:
            return self
        mine = copy.copy(self)
        mine._person = token
        return mine

    def has(self, name: str) -> bool:
        return name in self._clients

    def names(self) -> list[str]:
        return sorted(self._clients)

    async def _send(self, name: str, method: str, path: str, **kw: Any) -> httpx.Response:
        if name not in self._clients:
            raise NeighborError(f"{name} is not configured")
        if self._person and self.cfg.neighbors[name].sign_in:
            kw["headers"] = {"Authorization": f"Bearer {self._person}"}
        try:
            r = await self._clients[name].request(method, path, **kw)
        except httpx.HTTPError as e:
            raise NeighborError(f"{name} did not answer: {type(e).__name__}") from e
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
        return await self.call(name, "GET", path, params={k: v for k, v in params.items() if v is not None})

    async def post(self, name: str, path: str, body: dict[str, Any]) -> Any:
        return await self.call(name, "POST", path, json=body)

    @asynccontextmanager
    async def stream(self, name: str, path: str, *, idle: float = 45.0, **params: Any) -> AsyncIterator[AsyncIterator[str]]:
        """A long-lived GET read line by line, such as Relay's server-sent events. ``idle`` is how long a quiet
        connection may go without a byte (Relay sends a keepalive every 15 seconds) before it counts as dropped."""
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
