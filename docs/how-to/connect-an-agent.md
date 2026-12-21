# Connect an agent

Agents get the same overview a person sees, read-only, over MCP or HTTP.

## Over MCP

```bash
claude mcp add conn -- conn mcp -c /etc/conn/conn.yaml
```

The agent then has two tools: `overview` (every panel's rows; `viewer` says whose work to show) and `panel` (one
panel by name). See [MCP server](../reference/mcp.md).

## Over HTTP

The same rows are at Conn's HTTP API, with the bearer token from `http.token` or `CONN_TOKEN`. See
[HTTP API](../reference/api.md).

## To change something

Conn's MCP server only reads. Connect the agent to the owning piece's own MCP server as well: Dispatch's to claim or
complete a task, Helm's to preview or request a command, Seer's to ask a question. Each piece's rules then apply to
the agent as they do to a person, and an agent can request a Helm command but never approve one.
