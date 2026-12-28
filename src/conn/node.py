"""Health, the web page and the phone's page."""

from __future__ import annotations

from collections.abc import Callable
from importlib.resources import files
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

_JS, _SVG, _PNG = "text/javascript", "image/svg+xml", "image/png"
_STATIC = {
    "alarms.js": _JS,
    "aside.js": _JS,
    "standing.js": _JS,
    "forms.js": _JS,
    "lessons.js": _JS,
    "commands.js": _JS,
    "processes.js": _JS,
    "reach.js": _JS,
    "places.js": _JS,
    "projects.js": _JS,
    "projects.css": "text/css",
    "settings.js": _JS,
    "map.js": _JS,
    "map.css": "text/css",
    "leaflet.js": _JS,
    "leaflet.css": "text/css",
    "leaflet.LICENSE": "text/plain",
    "measures.js": _JS,
    "push.js": _JS,
    "logo.svg": _SVG,
    "favicon.svg": _SVG,
    "icon-180.png": _PNG,
    "icon-192.png": _PNG,
    "icon-512.png": _PNG,
    "conn.webmanifest": "application/manifest+json",
}


def mount_basics(app: FastAPI, health: Callable[[], dict[str, Any]]) -> None:
    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, Any]:
        return health()

    @app.get("/web", response_class=HTMLResponse, include_in_schema=False)
    async def web() -> str:
        return files("conn").joinpath("static/console.html").read_text()

    @app.get("/map", response_class=HTMLResponse, include_in_schema=False)
    async def the_map() -> str:
        return files("conn").joinpath("static/map.html").read_text()

    @app.get("/m/", response_class=HTMLResponse, include_in_schema=False)
    async def phone() -> str:
        """The phone's page: the triage queue, and one case or command from a page's link (``/m/#/case/<id>``)."""
        return files("conn").joinpath("static/mobile.html").read_text()

    @app.get("/m", include_in_schema=False)
    async def phone_slash() -> RedirectResponse:
        return RedirectResponse("/m/")

    @app.get("/m/sw.js", include_in_schema=False)
    async def worker() -> Response:
        """The phone page's service worker. It is here, not under ``/static``, because one can only serve pages below itself."""
        script = files("conn").joinpath("static/sw.js").read_bytes()
        return Response(script, media_type=_JS, headers={"Cache-Control": "no-cache"})

    @app.get("/static/{name}", include_in_schema=False)
    async def static(name: str) -> Response:
        if name not in _STATIC:
            raise HTTPException(404)
        # asked for again each time: the page and its scripts have to be from the same version, through a proxy too
        fresh = {"Cache-Control": "no-cache"} if _STATIC[name] in (_JS, "text/css") else None
        return Response(files("conn").joinpath(f"static/{name}").read_bytes(), media_type=_STATIC[name], headers=fresh)
