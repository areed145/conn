# How it works

```mermaid
flowchart LR
  P[Person or agent] --> C[Conn<br/><small>panels, actions</small>]
  C -- GET --> L[Lattice]
  C -- GET /api/messages<br/>GET /api/tail --> R[Relay<br/><small>Sigint alerts, every change</small>]
  C -- GET /work, /cases<br/>POST claim, complete --> D[Dispatch]
  C -- GET /commands<br/>POST approve, reject --> H[Helm]
  C -- GET /answers<br/>POST /ask --> S[Seer]
```

Conn holds a list of neighbors and a list of panels. To draw the screen it asks every panel for its rows at once;
each panel asks one neighbor. An action is one call on the owner's API, made with Conn's token for that neighbor and
the viewer's name in the body.

- [Principle and scope](scope.md)
- [Panels](panels.md): what is on the screen, and how a panel is drawn.
- [Actions](actions.md): what a person can do from the screen.
- [Live updates](live.md): how a panel knows to redraw.
