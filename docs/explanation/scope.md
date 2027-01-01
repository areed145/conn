# Principle and scope

!!! abstract "The guiding principle"
    **Conn owns one screen over all of it.** **It owns no data of its own.**

## Deciding where something goes

Ask these in order. The first "yes" decides.

1. **Is it what a thing is or how things connect?** Lattice. Conn shows it.
2. **Is it a judgment about behavior from data?** Sigint. Conn shows its alerts.
3. **Is it a case, a task, an owner or a due date?** Dispatch. Conn shows work and forwards claim and complete.
4. **Is it a change to equipment?** Helm. Conn shows what waits for approval and forwards a person's decision.
5. **Is it a lesson or an answer?** Seer. Conn shows answers and forwards a question.
6. **Is it getting a message there?** Relay. Conn reads recent messages from Relay's API.
7. **Is it how all of that is put in front of a person** (panels, layout, keys, one overview for agents)? **It
   belongs in Conn.**

A shorter test: *if Conn were deleted, nothing would be lost but the screen.* Anything that would be lost belongs to
another piece.

How a person arranged the screen is part of the screen. Conn's server still doesn't keep it: a person's
[Trends](../reference/console.md#trends) are in their own browser, or a file of their own.

## Outside Conn

| Belongs elsewhere | Where |
|---|---|
| Who may approve a command, and whether it may run now | Helm |
| Who a task goes to, and when it is late | Dispatch |
| Whether an alert is real | Sigint |
| Which records are the same pump | Lattice |
| Keeping history | Relay's streams, and each piece's own store |
| Keeping pictures, and live video | The recorder or the camera's own app. Conn passes on [a still](../how-to/show-a-camera.md) when somebody looks at a case, or at a camera that may be looked at without one |
| Drawing charts | A [Grafana](../how-to/charts.md) that Conn starts beside it. Its views are files of the site |
| What goes wrong in a [practice](../how-to/practice.md), its answer key and its score | The made-up site's simulator |
| Sign-in and who someone is | The sign-in provider, such as Pocket ID (see [Sign-in](../how-to/sign-in.md)) |
