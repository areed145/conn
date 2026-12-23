"""MCP server: the console's overview for agents, so one call shows the whole picture.

    conn mcp                                   # stdio
"""

from __future__ import annotations

from typing import Any

INSTRUCTIONS = """Conn is the unified console over Lattice, Relay, Sigint, Dispatch, Helm and Seer. overview returns
every panel (piece health, alerts, someone's work, open cases, commands waiting for approval, Seer's latest
answers). Conn holds no data: to change anything, use the owning piece's own MCP server."""


def build_server(conn: Any) -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP(name="conn", instructions=INSTRUCTIONS)

    @mcp.tool
    async def overview(viewer: str | None = None) -> list[dict[str, Any]]:
        """Every panel's rows, as the console shows them. viewer is whose work to show."""
        result: list[dict[str, Any]] = await conn.overview(viewer)
        return result

    @mcp.tool
    async def panel(name: str, viewer: str | None = None) -> dict[str, Any]:
        """One panel, such as health, alerts, work, cases, hierarchy (where things are, with their last values) or answers."""
        result: dict[str, Any] = await conn.panel(name, viewer)
        return result

    return mcp
