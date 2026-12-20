# MCP server

```bash
conn mcp -c /etc/conn/conn.yaml           # stdio
claude mcp add conn -- conn mcp -c /etc/conn/conn.yaml
```

| Tool | Does |
|---|---|
| `overview` | Every panel's rows, as the console shows them. `viewer` is whose work to show. |
| `panel` | One panel by name |

Conn's MCP server only reads. To change anything, an agent uses the owning piece's own MCP server (Dispatch's to
claim a task, Helm's to request a command), so each piece's rules apply to agents as they do to people.
