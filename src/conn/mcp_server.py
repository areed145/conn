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
    async def list_projects() -> list[dict[str, Any]]:
        """The projects that the pieces work, this node's own first: name, label (what people call it), sites,
        whether it is an exercise (not real), and how many cases are open there."""
        result: list[dict[str, Any]] = await conn.projects.listed(conn.neighbors)
        return result

    @mcp.tool
    async def overview(viewer: str | None = None, project: str | None = None) -> list[dict[str, Any]]:
        """Every panel's rows, as the console shows them. viewer is whose work to show, and project shows only one of
        list_projects."""
        result: list[dict[str, Any]] = await conn.overview(viewer, project=project)
        return result

    @mcp.tool
    async def panel(name: str, viewer: str | None = None, project: str | None = None) -> dict[str, Any]:
        """One panel, such as health, alerts, work, cases, hierarchy (where things are, with their last values) or answers.
        project shows only one of list_projects."""
        result: dict[str, Any] = await conn.panel(name, viewer, project=project)
        return result

    return mcp
