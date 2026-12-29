"""Which panels a person has in Trends, which project they look at, and where both are kept: in their browser, or in a file of
theirs when the console runs in a shell. A panel is about a thing in Lattice, or is one reading. Conn's server keeps nothing."""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

SPANS = {"1h": "hour", "1D": "day", "7D": "week"}
KEPT = "CONSOLE_KEPT"  # what the browser kept (terminal.py)
KEPT_MOST = 6000  # and how much of it, as terminal.py has it
MOST = 24  # panels: as many as Sigint gives at a time


@dataclass(frozen=True)
class Reading:
    """One reading on a panel: Sigint's tag for it, and what a person calls it."""

    tag: str
    name: str
    unit: str | None = None


    @property
    def key(self) -> str:
        """What tells this panel from the others."""
        return self.tag


@dataclass(frozen=True)
class About:
    """A panel about a thing in Lattice. With ``pins`` it shows only those of its readings."""

    entity: str
    name: str
    namespace: str | None = None
    pins: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return f"thing:{self.namespace or ''}:{self.entity}"


Kept = Reading | About


@dataclass
class Layout:
    """The panels in order, and how far back they go."""

    panels: list[Kept] = field(default_factory=list)
    span: str = "1D"

    def text(self) -> str:
        """As one line, to keep, in plain letters: the console's start takes no others (terminal.py)."""
        rows = [_to_keep(p) for p in self.panels]
        return json.dumps({"span": self.span, "panels": rows}, separators=(",", ":"))

    @classmethod
    def read(cls, text: str | None) -> Layout | None:
        """What was kept, or None when it is nothing, or not a layout: anyone can write in their browser."""
        try:
            got = json.loads(text or "")
            rows = [p for r in got["panels"] if (p := _kept(r))]
            span = got.get("span")
        except (ValueError, KeyError, TypeError):
            return None
        return cls(list({p.key: p for p in rows}.values())[:MOST], span if isinstance(span, str) and span in SPANS else "1D")


def _object(text: str | None) -> dict[str, Any]:
    try:
        got = json.loads(text or "")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _to_keep(p: Kept) -> list[Any]:
    if isinstance(p, Reading):
        return [p.tag, p.name, p.unit] if p.unit else [p.tag, p.name]
    more: dict[str, Any] = ({"in": p.namespace} if p.namespace else {}) | ({"pins": list(p.pins)} if p.pins else {})
    return ["", p.name, {"thing": p.entity} | more]  # a Conn from before these skips one with no tag, and keeps the others


def _kept(row: Any) -> Kept | None:
    if len(row) > 2 and isinstance(row[2], dict):
        got = row[2]
        where, pins = got.get("in"), got.get("pins") or []
        return got["thing"] and About(str(got["thing"]), str(row[1]), where and str(where), tuple(map(str, pins)))
    return Reading(*map(str, row[:3])) if len(row) > 1 and row[0] else None


class Shelf:
    """Where a person's layout and project are kept: in the browser, or, in a shell, in a file with one for each Conn they open.
    The phone's page, the web page and the map read and write the same project (``static/projects.js``)."""

    def __init__(self, url: str, web: bool, open_url: Callable[[str], None]) -> None:
        self.url, self.web, self.open_url = url, web, open_url
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        self.file = Path(base) / "conn" / "trends.json"
        self.browser = _object(os.environ.get(KEPT)) if web else {}  # what it has, as far as this console knows

    def _all(self) -> dict[str, Any]:
        with contextlib.suppress(OSError, ValueError):
            got = json.loads(self.file.read_text())
            return got if isinstance(got, dict) else {}
        return {}

    def load(self) -> Layout | None:
        return Layout.read(json.dumps(self._mine()))

    def project(self) -> str:
        """The project picked last, or "" when nobody has picked one."""
        name = self._mine().get("project")
        return name if isinstance(name, str) else ""

    def save(self, layout: Layout) -> str | None:
        """Keep it. Gives why not, when it can't."""
        return self._keep(json.loads(layout.text()))

    def save_project(self, name: str) -> str | None:
        return self._keep({"project": name})

    def _mine(self) -> dict[str, Any]:
        got = self.browser if self.web else self._all().get(self.url)
        return got if isinstance(got, dict) else {}

    def _keep(self, change: dict[str, Any]) -> str | None:
        mine = self._mine() | change
        if self.web:
            url = "#keep:" + quote(json.dumps(mine, separators=(",", ":")))
            if len(url) > KEPT_MOST:
                return "that is more than the browser keeps: these panels are gone when you close the page"
            self.browser = mine
            self.open_url(url)
            return None
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps(self._all() | {self.url: mine}, indent=1, ensure_ascii=False))
            new.replace(self.file)
        except OSError as e:
            return f"that can't be kept in {self.file}: {e.strerror}"
        return None
