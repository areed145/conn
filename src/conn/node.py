"""Health, the web page and the phone's page."""

from __future__ import annotations

import re
from collections.abc import Callable
from hashlib import sha256
from importlib.resources import files
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

_JS, _SVG, _PNG = "text/javascript", "image/svg+xml", "image/png"
_STATIC = {
    "alarms.js": _JS,
    "aside.js": _JS,
    "notes.js": _JS,
    "visits.js": _JS,
    "ahead.js": _JS,
    "standing.js": _JS,
    "second.js": _JS,
    "forms.js": _JS,
    "lessons.js": _JS,
    "spot.js": _JS,
    "options.js": _JS,
    "limits.js": _JS,
    "cameras.js": _JS,
    "cards.js": _JS,
    "documents.js": _JS,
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
    "menu.js": _JS,
    "site-menu.js": _JS,
    "widgets.js": _JS,
    "thing-charts.js": _JS,
    "pages.js": _JS,
    "charts.js": _JS,
    "charts.css": "text/css",
    "methods.js": _JS,
    "practice.js": _JS,
    "push.js": _JS,
    "logo.svg": _SVG,
    "favicon.svg": _SVG,
    "icon-180.png": _PNG,
    "icon-192.png": _PNG,
    "icon-512.png": _PNG,
    "conn.webmanifest": "application/manifest+json",
}


def versioned(html: str) -> str:
    """``html`` whose scripts and styles have what is in them in their address (``map.js?v=1f2e3d4c``). A proxy may tell browsers
    to keep a file for hours whatever Conn says, as Cloudflare does (#269). A changed file is then another one."""

    def named(m: re.Match[str]) -> str:
        return f"{m[0]}?v={sha256(files('conn').joinpath(f'static/{m[1]}').read_bytes()).hexdigest()[:8]}"

    return re.sub(r"(?<=[\"'])/static/([\w.-]+\.(?:js|css))(?=[\"'])", named, html)


def _page(name: str) -> HTMLResponse:
    page = files("conn").joinpath(f"static/{name}").read_text()
    return HTMLResponse(versioned(page), headers={"Cache-Control": "no-cache"})


def mount_basics(app: FastAPI, health: Callable[[], dict[str, Any]], first: str = "/map") -> None:
    """``first`` is the page that ``/web``, the address of every piece's web page, goes to."""

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, Any]:
        return health()

    @app.get("/web", include_in_schema=False)
    async def web() -> RedirectResponse:
        return RedirectResponse(first, headers={"Cache-Control": "no-cache"})

    @app.get("/panels", response_class=HTMLResponse, include_in_schema=False)
    async def panels() -> HTMLResponse:
        return _page("console.html")

    @app.get("/map", response_class=HTMLResponse, include_in_schema=False)
    async def the_map() -> HTMLResponse:
        return _page("map.html")

    @app.get("/m/", response_class=HTMLResponse, include_in_schema=False)
    async def phone() -> HTMLResponse:
        """The phone's page: the triage queue, and one case or command from a page's link (``/m/#/case/<id>``)."""
        return _page("mobile.html")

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
