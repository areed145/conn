<div class="hero" markdown>

<p class="hero-eyebrow"><a href="#ops-os">Part of Ops OS</a></p>

![Conn logo](assets/logo.svg){ .hero-logo }

# Conn

<p class="hero-tag">One screen over all of it.</p>

</div>

<div class="principle" markdown>

**Conn owns one screen over all of it.** **It owns no data of its own.**

[The guiding principle and what's in scope](explanation/scope.md)

</div>

Each piece of the system has its own console: Lattice for entities, Relay for traffic, Sigint for alerts, Dispatch
for work, Helm for commands, Seer for lessons. That's right for whoever runs a piece, and wrong for the person on
shift, who wants one place that says what is wrong, what is waiting on them, and what needs their approval.

Conn is that place. It reads each piece's API, draws one **panel** per question, and sends the few **actions** a
person takes back to the piece that owns them. It keeps nothing: refresh the page and every row comes fresh from its
owner.

<div class="grid cards" markdown>

-   :material-view-dashboard-outline: **Panels**

    ---

    Pieces up or down, alerts, my work, open cases, commands waiting for approval, Seer's answers. Plug-ins add more.

    [Panels](explanation/panels.md)

-   :material-gesture-tap-button: **Actions that go to the owner**

    ---

    Claim or complete a task, approve or reject a command, ask Seer. The owner decides; Conn shows the answer.

    [Actions](explanation/actions.md)

-   :material-lan-disconnect: **Nothing depends on everything**

    ---

    A piece that is down or not configured empties its own panels. The rest of the screen keeps working.

    [Panels](explanation/panels.md#when-a-piece-is-down)

-   :material-robot-outline: **The same overview for agents**

    ---

    `GET /api/overview` and the MCP `overview` tool return what the screen shows.

    [MCP server](reference/mcp.md)

</div>

## Part of Ops OS { #ops-os }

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
