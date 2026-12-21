"""Bearer-token auth, health and the console page."""

from __future__ import annotations

import hmac
from collections.abc import Callable
from importlib.resources import files
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.params import Depends as DependsParam
from fastapi.responses import HTMLResponse, RedirectResponse, Response

_STATIC = {"logo.svg": "image/svg+xml", "favicon.svg": "image/svg+xml"}


def guard(token: str | None) -> list[DependsParam]:
    def auth(request: Request) -> None:
        if not token:
            return
        got = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(got, token):
            raise HTTPException(401, "a valid bearer token is required")

    return [Depends(auth)]


def mount_basics(app: FastAPI, health: Callable[[], dict[str, Any]]) -> None:
    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, Any]:
        return health()

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def console() -> str:
        return files("conn").joinpath("static/console.html").read_text()

    @app.get("/m/", response_class=HTMLResponse, include_in_schema=False)
    async def phone() -> str:
        """The phone's page: the triage queue, and one case or command from a page's link (``/m/#/case/<id>``)."""
        return files("conn").joinpath("static/mobile.html").read_text()

    @app.get("/m", include_in_schema=False)
    async def phone_slash() -> RedirectResponse:
        return RedirectResponse("/m/")

    @app.get("/static/{name}", include_in_schema=False)
    async def static(name: str) -> Response:
        if name not in _STATIC:
            raise HTTPException(404)
        return Response(files("conn").joinpath(f"static/{name}").read_bytes(), media_type=_STATIC[name])
