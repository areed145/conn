# Live updates

When `relay` is a neighbor, a panel redraws when its piece announces a change, instead of waiting for a timer.

```mermaid
sequenceDiagram
  participant D as Dispatch
  participant R as Relay
  participant C as Conn
  participant B as Console
  D->>R: work.lake.task.claimed
  R-->>C: GET /api/tail?subject=work.*.task.>
  C-->>B: GET /api/live: refresh ["work"]
  B->>C: GET /api/panels/work
  C->>D: GET /work?for=adam
```

Conn follows Relay's `GET /api/tail` (server-sent events), one connection per subject pattern the panels watch, and
tells every open console which panels a message touched. The console then reads just those panels again, from their
owners, the same way it reads them at first. The message itself goes no further than Conn: no rows travel on the live
feed, so a missed or doubled message costs one extra read and nothing else. Conn keeps no history and holds no
consumer on the bus.

| Panel | Watches |
|---|---|
| `alerts` | `sigint.*.alert.>`, and `work.*.case.>` because an alert says which case it is on |
| `work` | `work.*.task.>`, `work.*.handover.>`, and a site going quiet or coming back |
| `on_call` | `work.*.rota.>` (a shift that changes by the clock shows at the next full redraw) |
| `cases` | `work.*.case.>` |
| `commands` | `control.*.command.>` |
| `answers` | `agents.*.answer.>` |
| `hierarchy` | `lattice.*.entity.>`, `relay.*.source.>`, and a site going quiet or coming back. Values are read with each redraw, not at each message |
| `health` | nothing: it is read every 30 seconds |

A panel whose neighbor isn't configured isn't watched. A burst of messages becomes one read per panel.

## When the tail drops

The tails run only while a console is open, and stop when the last one closes. If one drops, Conn tries again every
`live.retry` seconds (default 5) and tells the consoles. The menu at the right of the header then says **Polling every 30 seconds** instead of **Live**, and
the console goes back to redrawing every panel every 30 seconds. When the tail is back, it redraws everything once, to
catch what it missed. Even while live, it redraws everything every 5 minutes, and a panel with a case or a step whose site
can't be reached every 30 seconds, because Dispatch finds out for itself when the site is back.

## Configuration

```yaml
live:
  enabled: true        # default; off without a relay neighbor
  retry: 5             # seconds between attempts to follow the tail again
  watch:               # replace a panel's patterns; [] turns live updates off for it
    alerts: ["sigint.lake.alert.>"]
    entities: ["lattice.*.entity.>"]   # a plug-in panel without its own watches
```

A plug-in panel can declare its own `watches`; see [Panels](../how-to/add-a-panel.md).
