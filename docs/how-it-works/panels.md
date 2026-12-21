# Panels

A panel answers one question from one neighbor's API. It returns rows and the columns to show; Conn adds nothing to
the data, so every row is the owner's own.

| Panel | Asks | Shows |
|---|---|---|
| `health` | every neighbor's `/healthz` | Which pieces are up, and their site |
| `alerts` | Relay `GET /api/messages?subject=sigint.*.alert.>` | Sigint's latest alerts, newest first |
| `work` | Dispatch `GET /work?for=<viewer>` | Tasks waiting on the viewer, with **Claim** and **Done** |
| `cases` | Dispatch `GET /cases?state=open` | Open cases |
| `commands` | Helm `GET /commands?state=pending` | Commands waiting for approval, with **Approve** and **Reject** |
| `answers` | Seer `GET /answers` | Seer's latest answers and the lessons they cite |

Choose which show, and in what order, with `panels:` in the config.

## When a piece is down

Every panel is drawn at once and on its own. A panel whose neighbor isn't configured says so (`add helm under
neighbors to see this`); one whose neighbor doesn't answer shows the error. The other panels are unaffected, and the
`health` panel shows the piece as down.

## Adding a panel

A panel type is a class with `name`, `title`, `needs` (the neighbor it reads, or `None`), `columns`, and an async
`rows(neighbors, viewer)`. An optional `watches` lists the Relay subject patterns whose messages change its rows, so
it redraws [live](live.md). Register it in your package's `pyproject.toml`:

```toml
[project.entry-points."conn.panels"]
entities = "mypkg.panels:Entities"
```

```python
class Entities:
    name, title, needs = "entities", "Recently changed", "lattice"
    columns = ["name", "kind", "site", "updated"]
    watches = ["lattice.*.entity.>"]

    async def rows(self, n, viewer):
        return await n.get("lattice", "/entities", sort="-updated", limit=20)
```

Then add `entities` to `panels:`.
