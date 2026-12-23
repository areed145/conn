"""Health, the web page and the phone's page."""

from __future__ import annotations

from collections.abc import Callable
from importlib.resources import files
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

_JS, _SVG = "text/javascript", "image/svg+xml"
_STATIC = {"alarms.js": _JS, "forms.js": _JS, "processes.js": _JS, "reach.js": _JS, "places.js": _JS,
           "logo.svg": _SVG, "favicon.svg": _SVG}


def mount_basics(app: FastAPI, health: Callable[[], dict[str, Any]]) -> None:
    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, Any]:
        return health()

    @app.get("/web", response_class=HTMLResponse, include_in_schema=False)
    async def web() -> str:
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
