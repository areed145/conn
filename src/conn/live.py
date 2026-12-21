"""Live updates: Conn follows Relay's tail and tells each open console which panels to draw again.

Conn passes on which panels a message touches and the message's subject, never the message: the rows still come
from each owner's API, so a missed or doubled message costs one extra read and nothing else. Conn keeps no history
and holds no consumer on the bus; it reads Relay's ``GET /api/tail`` like any other HTTP client.

The tails run only while at least one console is open, one per distinct subject pattern the panels watch.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator
from typing import Any

from .neighbors import NeighborError, Neighbors
from .panels import Panel, watches
from .settings import LiveConfig


def matches(pattern: str, subject: str) -> bool:
    """NATS wildcard match: ``sigint.*.alert.>`` matches ``sigint.lake.alert.opened``."""
    p, s = pattern.split("."), subject.split(".")
    for i, tok in enumerate(p):
        if tok == ">":
            return len(s) > i
        if i >= len(s) or (tok != "*" and tok != s[i]):
            return False
    return len(p) == len(s)


class Live:
    """Fans Relay's tail out to every open console as ``refresh`` and ``status`` events."""

    def __init__(self, cfg: LiveConfig, n: Neighbors, panels: list[Panel]) -> None:
        self.cfg = cfg
        self.n = n
        shown = [p for p in panels if not p.needs or n.has(p.needs)]  # an empty panel has nothing to redraw
        self.watch: dict[str, list[str]] = {p.name: watches(p, cfg.watch) for p in shown}
        self.patterns: list[str] = sorted({x for pats in self.watch.values() for x in pats})
        self._consoles: set[asyncio.Queue[dict[str, Any]]] = set()
        self._tails: list[asyncio.Task[None]] = []
        self._up: set[str] = set()

    @property
    def enabled(self) -> bool:
        return self.cfg.enabled and self.n.has("relay") and bool(self.patterns)

    @property
    def up(self) -> bool:
        """True while every tail is connected, so a console can trust events instead of its timer."""
        return self.enabled and bool(self._tails) and self._up == set(self.patterns)

    def touched(self, subject: str) -> list[str]:
        return [name for name, pats in self.watch.items() if any(matches(x, subject) for x in pats)]

    def status(self) -> dict[str, Any]:
        return {"type": "status", "live": self.up, "watch": {k: v for k, v in self.watch.items() if v}}

    async def follow(self) -> AsyncGenerator[dict[str, Any], None]:
        """Events for one console, starting with the current status. The tails start with the first console and
        stop with the last."""
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._consoles.add(q)
        if self.enabled and not self._tails:
            self._tails = [asyncio.create_task(self._tail(x)) for x in self.patterns]
        try:
            yield self.status()
            while True:
                yield await q.get()
        finally:
            self._consoles.discard(q)
            if not self._consoles:
                await self.stop()

    async def stop(self) -> None:
        tails, self._tails = self._tails, []
        for t in tails:
            t.cancel()
        for t in tails:
            with contextlib.suppress(asyncio.CancelledError):
                await t
        self._up.clear()

    def _send(self, event: dict[str, Any]) -> None:
        for q in self._consoles:
            if q.full():  # a console that stopped reading gets a full redraw instead of a backlog
                with contextlib.suppress(asyncio.QueueEmpty):
                    while True:
                        q.get_nowait()
                q.put_nowait({"type": "refresh", "panels": list(self.watch), "subject": None})
                continue
            q.put_nowait(event)

    def _mark(self, pattern: str, connected: bool) -> None:
        before = self.up
        (self._up.add if connected else self._up.discard)(pattern)
        if self.up != before:
            self._send(self.status())

    async def _tail(self, pattern: str) -> None:
        while True:
            try:
                async with self.n.stream("relay", "/api/tail", subject=pattern) as lines:
                    async for line in lines:
                        if line.startswith(":"):  # Relay's "connected" and keepalive comments
                            self._mark(pattern, True)
                        elif line.startswith("data:"):
                            self._mark(pattern, True)
                            self._message(line[5:])
            except NeighborError:
                pass
            self._mark(pattern, False)
            await asyncio.sleep(self.cfg.retry)

    def _message(self, data: str) -> None:
        try:
            subject = json.loads(data).get("subject")
        except (ValueError, AttributeError):
            return
        if isinstance(subject, str) and (names := self.touched(subject)):
            self._send({"type": "refresh", "panels": names, "subject": subject})
