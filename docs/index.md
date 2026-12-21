<div class="hero" markdown>

![Conn logo](assets/logo.svg){ .hero-logo }

# Conn

<p class="hero-tag">One screen over all of it.</p>

</div>

<div class="principle" markdown>

**Conn owns one screen over all of it.** **It owns no data of its own.**

[The guiding principle and what's in scope](how-it-works/scope.md)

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

    [Panels](how-it-works/panels.md)

-   :material-gesture-tap-button: **Actions that go to the owner**

    ---

    Claim or complete a task, approve or reject a command, ask Seer. The owner decides; Conn shows the answer.

    [Actions](how-it-works/actions.md)

-   :material-lan-disconnect: **Nothing depends on everything**

    ---

    A piece that is down or not configured empties its own panels. The rest of the screen keeps working.

    [Panels](how-it-works/panels.md#when-a-piece-is-down)

-   :material-robot-outline: **The same overview for agents**

    ---

    `GET /api/overview` and the MCP `overview` tool return what the screen shows.

    [MCP server](reference/mcp.md)

</div>
