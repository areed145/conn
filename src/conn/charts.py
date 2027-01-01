"""Conn's own Grafana, at ``/charts/`` of Conn's own address.

Grafana draws the views. Whoever gets past Conn's door gets to it, as someone who can look and change nothing, and nobody reaches
it any other way: it runs beside Conn on a network that only the two share. Conn passes requests on and keeps nothing.

Grafana isn't told who is looking, and never gets the sign-in, which would also open the other pieces. Its views ask Conn's
API for what they show, from the browser, so each person sees what they may see (``deploy/grafana``).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response, StreamingResponse

from .settings import GrafanaConfig
from .signin import Door, viewer_of

log = logging.getLogger("conn.charts")

AT = "/charts"
BODY = 1_000_000  # bytes: a view asks for less
# For one connection alone (RFC 9110), so never passed on.
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection", "te", "trailer",
        "transfer-encoding", "upgrade"}  # fmt: skip
_KEPT_BACK = _HOP | {"authorization", "cookie", "content-length", "x-api-key", "cf-access-jwt-assertion"}
_NOT_BACK = _HOP | {"set-cookie", "x-frame-options", "content-security-policy"}


def mount_charts(app: FastAPI, cfg: GrafanaConfig, door: Door, transport: httpx.AsyncBaseTransport | None = None) -> None:
    base = cfg.url.rstrip("/")

    @app.get(AT, include_in_schema=False)
    async def slash() -> Response:
        return RedirectResponse(f"{AT}/", 307)

    @app.api_route(AT + "/{path:path}", methods=["GET", "HEAD", "POST"], include_in_schema=False)
    async def charts(request: Request, path: str) -> Response:
        try:
            await viewer_of(request)
        except HTTPException as e:
            page = request.method == "GET" and request.headers.get("sec-fetch-dest") == "document"
            if e.status_code == 401 and door.provider is not None and page:
                there = request.url.path + (f"?{request.url.query}" if request.url.query else "")
                return RedirectResponse(f"/login?{urlencode({'next': there})}", 303)
            raise
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > BODY:
                raise HTTPException(413, "too much for a view to ask")
        # as it was sent: decoding the path and encoding it again could make another one of it
        raw = request.scope.get("raw_path") or request.url.path.encode()
        url = httpx.URL(base).copy_with(raw_path=raw.split(b"?")[0] + (b"?" + q if (q := request.scope["query_string"]) else b""))
        headers = [(k, v) for k, v in request.headers.items() if k not in _KEPT_BACK]
        client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=3), transport=transport)
        try:
            got = await client.send(client.build_request(request.method, url, headers=headers, content=body or None), stream=True)
        except httpx.HTTPError as e:
            await client.aclose()
            log.warning("Grafana can't be reached: %s", e or type(e).__name__)
            raise HTTPException(502, "the charts can't be reached: the Grafana beside Conn doesn't answer") from e

        async def rest() -> AsyncIterator[bytes]:
            try:
                async for part in got.aiter_raw():
                    yield part
            finally:
                await got.aclose()
                await client.aclose()

        answer = StreamingResponse(rest(), got.status_code)
        answer.raw_headers = [(k.lower(), v) for k, v in got.headers.raw if k.decode("latin-1").lower() not in _NOT_BACK]
        answer.headers["content-security-policy"] = "frame-ancestors 'self'"  # Conn's own pages, for widgets
        return answer
