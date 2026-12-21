# Configuration

One YAML file (`-c` or `$CONN_CONFIG`), then `CONN_*` environment variables.

```yaml
site: lake
viewer: adam                       # whose work "My work" shows
http: {port: 8090, token: "..."}   # or CONN_TOKEN
neighbors:
  lattice:  {url: "http://lattice.local:8095",  token: "${LATTICE_TOKEN}"}
  relay:    {url: "http://relay.local:8096",    token: "${RELAY_TOKEN}"}
  dispatch: {url: "http://dispatch.local:8100", token: "${DISPATCH_TOKEN}", timeout: 3}
  helm:     {url: "http://helm.local:8102",     token: "${HELM_TOKEN}"}
  seer:     {url: "http://seer.local:8104",     token: "${SEER_TOKEN}"}
panels: [health, alerts, work, cases, commands, answers]
live: {enabled: true, retry: 5}     # follow Relay's tail; see Live updates
```

| Key | Means |
|---|---|
| `site` | The name shown in the header |
| `viewer` | Whose work to show and who is asking when an action is sent. Until there is a shared sign-in, one Conn serves one person; a request may name another with `viewer`. |
| `neighbors` | The pieces Conn reads, by name. Every one is optional. `token` written as `${NAME}` is read from the environment. `timeout` is in seconds. |
| `panels` | Which panels show, in order. See [Panels](../how-it-works/panels.md). |
| `live` | `enabled` (default on when `relay` is a neighbor), `watch` to replace a panel's subject patterns, `retry` in seconds. See [Live updates](../how-it-works/live.md). |

| Variable | Sets |
|---|---|
| `CONN_CONFIG` | The config file |
| `CONN_SITE`, `CONN_PORT`, `CONN_VIEWER` | `site`, `http.port`, `viewer` |
| `CONN_TOKEN` | `http.token`, the bearer token for Conn's own API |
