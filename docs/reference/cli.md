# Command line

```
conn [-c CONFIG] [--url URL] [--viewer NAME] [--tab NAME] [--no-splash]   # the terminal console
conn [-c CONFIG] serve | mcp | overview | check
```

With no command, `conn` opens the [terminal console](console.md) on the Conn at `--url` (default `$CONN_URL`, else this
machine's port in the config), with `CONN_TOKEN` as its token. It needs the `tui` extra.

| Option | Means |
|---|---|
| `--viewer sam` | Whose work to show and who is acting. The default is that Conn's own `viewer`. |
| `--tab cases` | Open on that [tab](console.md): `cases`, `alerts`, `places`, `approvals`, `system` or `answers`. A panel's name opens the tab that has it |
| `--read-only` | Only show things: offer no actions |
| `--no-approvals` | Don't offer to approve, reject or pause commands, or to lift a hold |
| `--no-splash` | Skip the banner |

| Command | Does |
|---|---|
| `serve` | Serve the terminal console at `/`, the web page at `/web`, the phone's page at `/m/` and the [HTTP API](api.md). `--host`, `--port` |
| `mcp` | Run the [MCP server](mcp.md) on stdio |
| `overview` | Print every panel. `--viewer` |
| `check` | Load the config and list the neighbors and panels |
