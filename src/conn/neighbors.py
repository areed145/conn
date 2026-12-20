"""Talking to the other pieces. Each neighbor is optional: one that is missing or down is shown as such, and the rest
of the screen still works."""

from __future__ import annotations

from typing import Any

import httpx

from .settings import Config, Neighbor


class NeighborError(RuntimeError):
    pass


class Neighbors:
    def __init__(self, cfg: Config, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.cfg = cfg
        self._clients: dict[str, httpx.AsyncClient] = {
            name: self._client(n, transport) for name, n in cfg.neighbors.items()}

    @staticmethod
    def _client(n: Neighbor, transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
        headers = {"Authorization": f"Bearer {n.token}"} if n.token else {}
        return httpx.AsyncClient(base_url=n.url.rstrip("/"), headers=headers, timeout=n.timeout, transport=transport)

    def has(self, name: str) -> bool:
        return name in self._clients

    def names(self) -> list[str]:
        return sorted(self._clients)

    async def call(self, name: str, method: str, path: str, **kw: Any) -> Any:
        if name not in self._clients:
            raise NeighborError(f"{name} is not configured")
        try:
            r = await self._clients[name].request(method, path, **kw)
        except httpx.HTTPError as e:
            raise NeighborError(f"{name} did not answer: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise NeighborError(f"{name} answered {r.status_code}: {r.text[:200]}")
        return r.json() if r.content else None

    async def get(self, name: str, path: str, **params: Any) -> Any:
        return await self.call(name, "GET", path, params={k: v for k, v in params.items() if v is not None})

    async def post(self, name: str, path: str, body: dict[str, Any]) -> Any:
        return await self.call(name, "POST", path, json=body)

    async def close(self) -> None:
        for c in self._clients.values():
            await c.aclose()
