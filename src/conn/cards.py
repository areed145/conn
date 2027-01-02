"""The cards about one thing: each from the piece that owns what it says, all in the one shape of Relay's docs/reference/cards.md.

Conn asks every piece in its config the same question, ``GET /api/cards?entity=<id>&inside=<id>&namespace=<name>``, and puts the
cards in order. It knows nothing of what is on them, so a new card, or a new piece, shows up here with no change to Conn.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal, get_args

from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from .hierarchy import contents
from .neighbors import NeighborError, Neighbors, NoAnswer

Rank = Literal["act", "know", "reference"]
RANKS = get_args(Rank)
MOST = 1000  # things in it that a piece is asked about


class To(BaseModel):
    """What a tap on a row opens. A screen without a page for that kind shows the row without a link."""

    kind: str
    id: str


class Row(BaseModel):
    text: str
    label: str | None = None
    note: str | None = None
    at: AwareDatetime | None = None
    tone: Literal["good", "warning", "bad"] | None = None
    to: To | None = None


class Card(BaseModel):
    id: str
    title: str
    rank: Rank = "know"
    rows: list[Row] = Field(min_length=1, max_length=200)
    total: int | None = None
    again: int | None = Field(default=None, ge=1, le=60)  # seconds until to ask once more: the piece is still reading


async def _of(n: Neighbors, piece: str, asked: dict[str, Any], errors: dict[str, str], late: list[str]) -> list[dict[str, Any]]:
    """One piece's cards, without those that don't fit the shape. None from a piece too old to have any."""
    try:
        got = await n.get(piece, "/api/cards", **asked)
    except NeighborError as e:
        if e.status != 404:
            errors[piece] = str(e)
        if isinstance(e, NoAnswer):
            late.append(piece)
        return []
    found = got.get("cards") if isinstance(got, dict) else None
    if not isinstance(found, list):
        errors[piece] = f"{piece} answered /api/cards with something that isn't cards"
        return []
    out = []
    for raw in found:
        try:
            out.append({"piece": piece} | Card.model_validate(raw).model_dump(mode="json", exclude_none=True))
        except ValidationError as e:
            at = ".".join(map(str, e.errors()[0]["loc"]))
            errors[piece] = f"{piece} sent a card that can't be shown: {at}: {e.errors()[0]['msg']}"
    return out


async def about(n: Neighbors, entity: str) -> dict[str, Any]:
    """Every piece's cards about a thing, what needs a person first. ``cut`` is whether more is in it than was asked about, and
    ``late`` the pieces that didn't answer, which are worth asking again in a moment."""
    errors: dict[str, str] = {}
    late: list[str] = []
    space, things = await contents(n, entity)
    asked = {"entity": entity, "inside": things[:MOST], "namespace": space}
    found = await asyncio.gather(*(_of(n, p, asked, errors, late) for p in n.cfg.neighbors))
    cards = sorted((c for some in found for c in some), key=lambda c: RANKS.index(c["rank"]))
    return {"id": entity, "cards": cards, "cut": len(things) > MOST, "errors": errors, "late": sorted(late)}
