# Add a panel

A panel answers one question from one neighbor's API. This guide adds a "Recently changed" panel that reads Lattice
and redraws when Lattice announces a change. Conn's own code doesn't change: a panel type is a plug-in.

## 1. Write the panel

A panel type is a class with `name`, `title`, `needs` (the neighbor it reads, or `None`), `columns`, and an async
`rows(neighbors, viewer)`. An optional `watches` lists the Relay subject patterns whose messages change its rows, so
it redraws [live](../explanation/live.md).

```python
class Entities:
    name, title, needs = "entities", "Recently changed", "lattice"
    columns = ["name", "kind", "site", "updated"]
    watches = ["lattice.*.entity.>"]

    async def rows(self, n, viewer):
        return await n.get("lattice", "/entities", sort="-updated", limit=20)
```

Return the owner's rows as they are. Conn adds nothing to the data, so every row stays the owner's own.

Where the pieces work several [projects](../reference/console.md#projects), Conn shows the rows whose `site` is in the one a person picked, and
those without a `site`. Set `every_project = True` on a panel whose rows are the same for all of them.

## 2. Register it

In your package's `pyproject.toml`:

```toml
[project.entry-points."conn.panels"]
entities = "mypkg.panels:Entities"
```

Install the package next to Conn.

## 3. Show it

Add `entities` to `panels:` in the config, and make sure `lattice` is under `neighbors:`:

```yaml
neighbors:
  lattice: {url: "http://lattice.local:8095", token: "${LATTICE_TOKEN}"}
panels: [health, alerts, work, entities]
```

```bash
conn -c conn.yaml check       # the panel should be listed, with its neighbor
```

On the web page it is where `panels:` puts it. In the terminal console it has a tab of its own, after Conn's.

A panel whose neighbor isn't configured says so on screen; one whose neighbor doesn't answer shows the error. The
other panels keep working either way. To change which subjects a panel watches without changing its code, use
`live.watch` ([Configuration](../reference/configuration.md)).
