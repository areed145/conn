# MCP server

```bash
conn mcp -c /etc/conn/conn.yaml           # stdio
claude mcp add conn -- conn mcp -c /etc/conn/conn.yaml
```

| Tool | Does |
|---|---|
| `list_projects` | The projects that the pieces work, whether each is an exercise, and how many cases are open there |
| `overview` | Every panel's rows, as the console shows them. `viewer` is whose work to show, and `project` shows only one project's. |
| `panel` | One panel by name, of every project or one |

Conn's MCP server only reads. To change anything, an agent uses the owning piece's own MCP server (Dispatch's to
claim a task, Helm's to request a command), so each piece's rules apply to agents as they do to people.
