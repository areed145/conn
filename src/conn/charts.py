"""Conn's own Grafana, at ``/charts/`` of Conn's own address.

Grafana draws the views. Whoever gets past Conn's door gets to it, as someone who can look and change nothing, and nobody reaches
it any other way: it runs beside Conn on a network that only the two share. Conn passes requests on and keeps nothing.

Grafana isn't told who is looking, and never gets the sign-in, which would also open the other pieces. Its views ask Conn's
API for what they show, from the browser, so each person sees what they may see (``deploy/grafana``).

A view opened as a page has Conn's header over it, in place of Grafana's menus (``static/charts.js``). In a frame it has none.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote, urlencode

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from starlette.requests import ClientDisconnect

from .node import versioned
from .settings import GrafanaConfig
from .signin import Door, viewer_of

log = logging.getLogger("conn.charts")

AT = "/charts"
BODY = 1_000_000  # bytes: a view asks for less
# For one connection alone (RFC 9110), so never passed on.
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection", "te", "trailer",
        "transfer-encoding", "upgrade"}  # fmt: skip
_KEPT_BACK = _HOP | {"authorization", "cookie", "content-length", "x-api-key", "cf-access-jwt-assertion"}
HEADER = ('<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">'
          '<link rel="stylesheet" href="/static/charts.css">') + "".join(
    f'<script src="/static/{name}.js"></script>' for name in ("site-menu", "menu", "pages", "charts"))
IN_PAGE = "in-page"  # the tag of a view that is only for frames in Conn's own pages
LISTED = 30  # seconds the list of views is kept, as long as Grafana takes to see a changed file
_NOT_BACK = _HOP | {"set-cookie", "x-frame-options", "content-security-policy"}


class Views:
    """The views that Grafana has, for the pages' headers."""

    def __init__(self, cfg: GrafanaConfig, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base, self.transport = cfg.url.rstrip("/"), transport
        self.until, self.groups = 0.0, [_group("Charts", [])]

    async def listed(self) -> list[dict[str, Any]]:
        """A group for each folder of views, and ``Charts`` first for those in none. Only ``Charts`` while Grafana can't say."""
        if time.monotonic() < self.until:
            return self.groups
        try:
            async with httpx.AsyncClient(timeout=2, transport=self.transport) as client:
                got = await client.get(f"{self.base}{AT}/api/search", params={"type": "dash-db", "limit": 200})
            groups: dict[str, list[dict[str, str]]] = {"Charts": []}
            rows = [v for v in got.raise_for_status().json() if IN_PAGE not in (v.get("tags") or [])]
            for v in sorted(rows, key=lambda v: (v.get("folderTitle", ""), v["title"])):
                view = {"title": str(v["title"]), "url": f"{AT}/d/{quote(v['uid'], safe='')}"}
                groups.setdefault(v.get("folderTitle") or "Charts", []).append(view)
            self.groups = [_group(title, views) for title, views in groups.items() if views] or [_group("Charts", [])]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("the views can't be listed: %s", e or type(e).__name__)
            self.groups = [_group("Charts", [])]
        self.until = time.monotonic() + LISTED
        return self.groups


def _group(title: str, views: list[dict[str, str]]) -> dict[str, Any]:
    """A group of one is that view, and one of none is Grafana's first page."""
    group = {"title": title, "url": views[0]["url"] if len(views) == 1 else f"{AT}/"}
    return group | ({"pages": views} if len(views) > 1 else {})


def mount_charts(app: FastAPI, cfg: GrafanaConfig, door: Door, transport: httpx.AsyncBaseTransport | None = None) -> Views:
    """Serve it, and say which views it has."""
    base, views = cfg.url.rstrip("/"), Views(cfg, transport)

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
        try:
            async for part in request.stream():
                body += part
                if len(body) > BODY:
                    raise HTTPException(413, "too much for a view to ask")
        except ClientDisconnect:  # they left the page while a chart was asking: nobody reads the answer
            return Response(status_code=499)
        # as it was sent: decoding the path and encoding it again could make another one of it
        raw = request.scope.get("raw_path") or request.url.path.encode()
        url = httpx.URL(base).copy_with(raw_path=raw.split(b"?")[0] + (b"?" + q if (q := request.scope["query_string"]) else b""))
        headers = [(k, v) for k, v in request.headers.items() if k not in _KEPT_BACK]
        page = "text/html" in request.headers.get("accept", "") and request.headers.get("sec-fetch-dest") != "iframe"
        if page and not path:  # the first view, by its own address, so that the header can say where this is
            first = (await views.listed())[0]
            if (to := first.get("pages", [first])[0]["url"]) != f"{AT}/":
                query = request.url.query
                return RedirectResponse(to + (f"?{query}" if query else ""), 307, {"Cache-Control": "no-store"})
        if page:  # as it is, to put the header in
            headers = [(k, v) for k, v in headers if k != "accept-encoding"] + [("accept-encoding", "identity")]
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

        back = [(k.lower(), v) for k, v in got.headers.raw if k.decode("latin-1").lower() not in _NOT_BACK]
        answer: Response
        if page and got.headers.get("content-type", "").startswith("text/html") and "content-encoding" not in got.headers:
            html = b"".join([part async for part in rest()]).replace(b"</head>", versioned(HEADER).encode() + b"</head>", 1)
            answer = Response(html, got.status_code)
            back = [(k, v) for k, v in back if k != b"content-length"] + [(b"content-length", str(len(html)).encode())]
        else:
            answer = StreamingResponse(rest(), got.status_code)
        answer.raw_headers = back
        answer.headers["content-security-policy"] = "frame-ancestors 'self'"  # Conn's own pages, for widgets
        return answer

    return views
