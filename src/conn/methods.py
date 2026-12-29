"""Running one of Seer's methods from a screen (areed145/seer#78): a person picks one, says which readings it uses, and reads what
it found. No model is asked and nothing is kept.

The methods, what each needs and the math are Seer's. Conn reads the picked readings from Sigint as the person who looks, and
hands them to Seer. So Seer needs no way into Sigint for this, and nobody gets a result from readings they may not see.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

from .neighbors import NeighborError, Neighbors

POINTS = 1000  # of each tag: enough for any method, and what Seer itself asks for
ONCE = 24  # tags in one question, which is Sigint's most
SINCE = "30D"  # Seer's own, for a tag that doesn't say how far back
PATIENCE = 30.0  # seconds: a month of many tags takes Sigint a while


async def listing(n: Neighbors) -> Any:
    """The methods that a project is offered, or all of them."""
    try:
        return await n.get("seer", "/methods")
    except NeighborError as e:
        raise _too_old(e) from e


async def one(n: Neighbors, name: str) -> Any:
    """One method, with its inputs as a JSON Schema."""
    return await n.get("seer", f"/methods/{quote(name, safe='')}")


async def run(n: Neighbors, name: str, inputs: dict[str, Any]) -> Any:
    """What the method says. Each ``{"tag", "since"}`` in ``inputs`` is read first."""
    picked = list(_tags(inputs))
    wanted: dict[str, list[str]] = defaultdict(list)
    for at in picked:
        if at["tag"] not in wanted[_since(at)]:
            wanted[_since(at)].append(at["tag"])
    asked = [(since, tags[i : i + ONCE]) for since, tags in wanted.items() for i in range(0, len(tags), ONCE)]
    got = await asyncio.gather(*(_read(n, tags, since) for since, tags in asked))
    said = {(since, tag): rows for (since, _), page in zip(asked, got, strict=True) for tag, rows in page.items()}
    if none := sorted({at["tag"] for at in picked if not said.get((_since(at), at["tag"]))}):
        why = f"Sigint has no readings of {', '.join(none)}"
        raise NeighborError(why, status=422, detail=why)
    where = f"/methods/{quote(name, safe='')}"
    params = {"project": n.only.name} if n.only else {}
    return await n.call("seer", "POST", where, params=params, json={"inputs": _filled(inputs, said)}, timeout=PATIENCE)


async def _read(n: Neighbors, tags: list[str], since: str) -> dict[str, list[dict[str, Any]]]:
    """What each tag last said in every thousandth of the time. One that only reports a change and said nothing in that time is
    still what it said before, at the time it did."""
    params = {"tag": tags, "since": since, "points": POINTS}
    got = await n.call("sigint", "GET", "/ops/history", params=params, timeout=PATIENCE)
    if got.get("note"):
        raise NeighborError(f"Sigint has no readings to give: {got['note']}")
    out = {}
    for t in got["tags"]:
        rows = [{"at": d[0], "value": d[3]} for d in t["drawn"]]
        before = t.get("before")
        out[t["tag"]] = rows or ([{"at": before["at"], "value": before["value"]}] if before else [])
    return out


def _is_tag(x: Any) -> bool:
    return isinstance(x, dict) and isinstance(x.get("tag"), str) and x.keys() <= {"tag", "since"}


def _since(at: dict[str, Any]) -> str:
    return str(at.get("since") or SINCE)


def _tags(x: Any) -> Iterator[dict[str, Any]]:
    """Every reading that was picked, wherever it is in the inputs."""
    if _is_tag(x):
        yield x
    elif isinstance(x, dict | list):
        for v in x.values() if isinstance(x, dict) else x:
            yield from _tags(v)


def _filled(x: Any, said: dict[tuple[str, str], list[dict[str, Any]]]) -> Any:
    if _is_tag(x):
        return {"readings": said[_since(x), x["tag"]]}
    if isinstance(x, dict):
        return {k: _filled(v, said) for k, v in x.items()}
    return [_filled(v, said) for v in x] if isinstance(x, list) else x


def _too_old(e: NeighborError) -> NeighborError:
    return NeighborError("this Seer is too old to have methods: update it") if e.status == 404 else e
