# Roadmap

Conn's work is tracked in Relay's [phase 7 milestone](https://github.com/areed145/relay/milestone/7), with the issues
labeled `conn`. The [Ops OS roadmap](https://areed145.github.io/relay/ops-os/roadmap/) has the order of every phase.

## Where things stand

| Piece | State |
|---|---|
| Neighbors: one HTTP client per piece, tokens from the environment, timeouts | Built, tested |
| Panels: health, alerts, work, cases, commands, answers; plug-in group `conn.panels` | Built; tested against fakes, and against real Dispatch, Helm and Seer |
| Actions: claim, complete, approve, reject, ask | Built; same |
| Console: panel grid, keys, row detail, action buttons, light and dark | Built, a first cut |
| HTTP API, MCP server (`overview`, `panel`), CLI (`serve`, `mcp`, `overview`, `check`) | Built |
| Live updates: Relay's tail redraws only the panels a message touches | Built; tested against a fake tail and in a browser |
| Sign-in shared across the pieces | Not started |
| Running at the houses | Not started |

## Next steps

1. **Entities** ([relay#32](https://github.com/areed145/relay/issues/32)): a Lattice panel (search, recently changed)
   and entity chips that open everything about one entity across the pieces: its alerts, cases, commands and
   lessons.
2. **Forms** ([relay#33](https://github.com/areed145/relay/issues/33)): complete a task with its Dispatch form, and
   request a Helm command with a preview of what policy will say, from the screen.
3. **Approvals** ([relay#23](https://github.com/areed145/relay/issues/23)): approve and reject from Conn, with the
   approval also a Dispatch task for the right role.
4. **Run at home** ([relay#34](https://github.com/areed145/relay/issues/34)): Conn on the lake NUC beside the other
   pieces, then one at the hub that shows every site.
5. **Sign-in** ([relay#35](https://github.com/areed145/relay/issues/35), shared foundations): one identity across the
   pieces. The viewer is a config value today.
