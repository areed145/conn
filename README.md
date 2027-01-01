<p align="center">
  <img src="docs/assets/logo.svg" alt="Conn" width="96">
</p>

<h1 align="center">Conn</h1>

<p align="center">One screen over all of it.</p>

Conn is the unified console for a stack of small services (Lattice, Relay, Sigint, Dispatch, Helm, Seer, Conn), at
two houses and in an oil and gas operations center alike:

- **Panels:** which pieces are up, Sigint's latest alerts (through Relay), the work waiting on you and the open cases
  (Dispatch), commands waiting for approval (Helm), and Seer's latest answers. Panel types are plug-ins.
- **Actions** that go to the owner: claim or complete a task, approve or reject a command, ask Seer. The owner
  decides; Conn shows its answer or its refusal.
- **An overview for agents** over HTTP and MCP, so one call shows the whole picture.
- **A map** of each site, the first page on the web, with where the trouble is, what it affects, who is on it and what needs you.
- **A terminal console**, also in the browser and on a phone, with a tab for each question a person asks and the same actions.

Conn keeps no data. Every row on the screen belongs to the piece that shows it, and a piece that is down or not
configured empties only its own panels.

## The guiding principle

> **Conn owns one screen over all of it.** **It owns no data of its own.**

See [Principle and scope](docs/explanation/scope.md).

## Part of Ops OS

Conn is one of the seven pieces of **Ops OS**, a small operating system of services where each piece owns one
question:

| Piece | Owns |
|---|---|
| [Lattice](https://areed145.github.io/lattice/) | What things exist, which records are the same thing, and how they connect |
| [Relay](https://areed145.github.io/relay/) | How the pieces reach each other: events on NATS, requests over HTTP |
| [Sigint](https://areed145.github.io/sigint/) | What's normal, what changed, why, and what comes next |
| [Dispatch](https://areed145.github.io/dispatch/) | Who does what about it, and by when |
| [Helm](https://areed145.github.io/helm/) | Changing the world safely, with approvals, interlocks, limits and a record of every command |
| [Seer](https://areed145.github.io/seer/) | Reasoning over the other pieces, and memory of lessons |
| **Conn** (this one) | One screen over all of it |

The pieces connect through Relay, with events on NATS and requests over HTTP, never by importing each other's code.
Lattice ids are the only keys they share.

How they work together, with one alert followed end to end: [Ops OS architecture](https://areed145.github.io/relay/ops-os/).

Conn reads each piece's HTTP API, Relay's included, and draws a panel per question. It forwards a person's claim and
complete to Dispatch, approve and reject to Helm, and questions to Seer. It has no database and no Relay connection of
its own.

## Quick start

```bash
pip install "conn-console[all] @ git+https://github.com/areed145/conn"
conn -c examples/conn.local.yaml check       # neighbors and panels
conn -c examples/conn.local.yaml overview    # every panel, in the terminal
conn -c examples/conn.local.yaml serve       # terminal console on http://localhost:8090, web pages at /web
conn                                         # the same console in this shell
```

Each neighbor's token is read from the environment (`DISPATCH_TOKEN`, `HELM_TOKEN` and so on).

## Docs

- **Tutorials:** [Getting started](docs/tutorials/index.md)
- **How-to guides:** [Add a panel](docs/how-to/add-a-panel.md) · [Connect an agent](docs/how-to/connect-an-agent.md)
- **Reference:** [Console](docs/reference/console.md) · [Command line](docs/reference/cli.md) · [Configuration](docs/reference/configuration.md) · [HTTP API](docs/reference/api.md) · [MCP server](docs/reference/mcp.md)
- **Explanation:** [Principle and scope](docs/explanation/scope.md) · [Panels](docs/explanation/panels.md) · [Actions](docs/explanation/actions.md) · [Live updates](docs/explanation/live.md)
- **Project:** [Plan](docs/project/plan.md) · [Roadmap](docs/project/roadmap.md) · [Gaps](docs/project/gaps.md)

The styled site is at [areed145.github.io/conn](https://areed145.github.io/conn/). Run `mkdocs serve` to preview it.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,docs]"
pytest -q && ruff check . && mypy
```

Tests need no other piece running.
