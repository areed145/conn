"""What went wrong when a Conn, or a piece behind it, was asked for something. Apart from the consoles, because the server, which
needs no terminal, tells a save's outcome by them too (:mod:`conn.alarm_draft`)."""

from __future__ import annotations

from typing import Any

Row = dict[str, Any]


class Unreachable(Exception):
    """Conn didn't answer, or not as it should; the message is for the reader."""

    status: int | None = None  # what it answered with, when it did


class Refused(Unreachable):
    """Conn, or the piece an action went to, understood and said no: nothing was done."""
