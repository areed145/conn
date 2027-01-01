# Getting started

Conn needs Python 3.11 or newer and at least one other piece to look at. It needs no database and no NATS.

```bash
pip install "conn-console[all] @ git+https://github.com/areed145/conn"
```

## Point it at the pieces

`examples/conn.local.yaml` lists every piece at its default port on one machine. Keep the ones you run:

```yaml
site: local
viewer: adam
neighbors:
  dispatch: {url: "http://localhost:8100", token: "${DISPATCH_TOKEN}"}
  helm:     {url: "http://localhost:8102", token: "${HELM_TOKEN}"}
  seer:     {url: "http://localhost:8104", token: "${SEER_TOKEN}"}
  relay:    {url: "http://localhost:8096", token: "${RELAY_TOKEN}"}
```

```bash
conn -c conn.yaml check       # the neighbors and panels it will use
conn -c conn.yaml overview    # every panel, printed
conn -c conn.yaml serve       # the terminal console on http://localhost:8090, the web pages on /web
```

To try it with something on screen, start Dispatch, Helm and Seer from their own examples, open a case, request a
command that needs approval and ask Seer a question. Each shows up in its panel, and the **Claim** and **Approve**
buttons on the web page work against the real services. The terminal console only shows things until Conn has a
`CONN_TOKEN`; see [Console](../reference/console.md).

## Keys

| Key | Does |
|---|---|
| `1`–`9` | Focus a panel |
| `j` / `k` | Move through its rows; the selected row's JSON shows below |
| `r` | Refresh every panel. With [live updates](../explanation/live.md) the menu at the right of the header says **Live** and a panel redraws when its piece announces a change; without them every panel refreshes every 30 seconds. |
| `t` | Light or dark |

Next: [Configuration](../reference/configuration.md).
