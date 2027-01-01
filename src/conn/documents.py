"""What documents and records say about one thing, such as its work orders and where it is on a drawing (#303).

Dossier reads them and says which thing a name is. Conn groups its answer by document and adds nothing of its own.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

MOST = 300  # facts about one thing


async def about(n: Neighbors, entity: str) -> dict[str, Any]:
    """Each document that names the thing, with what it ``says`` there, in the document's own order. ``documents`` is null without
    a Dossier, and ``total`` counts every fact, also those past the first :data:`MOST`."""
    if not n.has("dossier"):
        return {"id": entity, "name": None, "documents": None, "total": 0}
    got = await n.get("dossier", "/api/facts", entity=entity, limit=MOST)
    by: dict[str, dict[str, Any]] = {}
    name = None
    for f in got["items"]:
        doc = by.setdefault(f["document_id"], {"id": f["document_id"], "version": f["version_id"], "says": []})
        name = name or next((x.get("entity_name") for x in f.get("names") or [] if x.get("entity") == entity), None)
        spot = f.get("spot") or {}
        doc["says"].append({k: f.get(k) for k in ("id", "kind", "text", "cite")} | {k: spot.get(k) for k in ("page", "box")})

    async def called(doc: dict[str, Any]) -> dict[str, Any]:
        try:
            d = await n.get("dossier", f"/api/documents/{quote(doc['id'], safe='')}")
        except NeighborError:  # gone since: what it said, and where, is still true of the version that was read
            d = {}
        return {"title": d.get("title"), "type": d.get("type")} | doc

    return {"id": entity, "name": name, "documents": await asyncio.gather(*map(called, by.values())), "total": got["total"]}


async def page(n: Neighbors, version: str, number: int) -> bytes:
    """One page of a PDF or a picture that Dossier has read, as a PNG."""
    return await n.picture("dossier", f"/api/versions/{quote(version, safe='')}/pages/{number}")
