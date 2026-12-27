from __future__ import annotations

import asyncio

import pytest

from conn import neighbors
from conn.neighbors import Neighbors
from conn.settings import Config


async def test_an_idle_connection_goes_before_the_piece_hangs_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """A piece keeps its end for 5 seconds, and what is sent as it hangs up is lost."""
    assert neighbors.IDLE_S < 5
    monkeypatch.setattr(neighbors, "IDLE_S", 0.1)
    opened = 0

    async def piece(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal opened
        opened += 1
        try:
            while await reader.readuntil(b"\r\n\r\n"):
                writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\n{}")
                await writer.drain()
        except asyncio.IncompleteReadError:
            writer.close()

    async with await asyncio.start_server(piece, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        n = Neighbors(Config.model_validate({"neighbors": {"relay": {"url": f"http://127.0.0.1:{port}"}}}))
        try:
            await n.get("relay", "/x")
            await n.get("relay", "/x")
            assert opened == 1  # still kept for the questions of one screen
            await asyncio.sleep(0.2)
            await n.get("relay", "/x")
            assert opened == 2
        finally:
            await n.close()
