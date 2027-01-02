# Configuration

One YAML file (`-c` or `$CONN_CONFIG`), then `CONN_*` environment variables.

```yaml
site: lake
viewer: adam                       # whose work "My work" shows
http:
  port: 8090
  token: "..."                     # or CONN_TOKEN
  console: true                    # serve the terminal console at /; when false, / is the web page
  console_sign_in: true            # a browser gives the token once to open it; CONN_CONSOLE_SIGN_IN
  console_act: false               # whether a console opened without a sign-in or a token may change things, as viewer
  consoles: 8                      # how many can be open at once, about 80 MB each
  callers:                         # people with a token of their own in place of a sign-in
    - {name: nora, token: "${NORA_TOKEN}"}
sign_in:                           # optional; see Sign people in
  issuer: https://id.example.net
  client_id: "..."
  client_secret: "${CONN_CLIENT_SECRET}"
  url: https://conn.example.net
neighbors:
  lattice:  {url: "http://lattice.local:8095",  token: "${LATTICE_TOKEN}"}
  relay:    {url: "http://relay.local:8096",    token: "${RELAY_TOKEN}"}
  dispatch: {url: "http://dispatch.local:8100", token: "${DISPATCH_TOKEN}", timeout: 3}
  sigint:   {url: "http://sigint.local:8000",   token: "${SIGINT_API_KEY}"}
  helm:     {url: "http://helm.local:8102",     token: "${HELM_TOKEN}"}
  seer:     {url: "http://seer.local:8104",     token: "${SEER_TOKEN}"}
panels: [health, alerts, work, cases, commands, answers]
live: {enabled: true, retry: 5}     # follow Relay's tail; see Live updates
```

| Key | Means |
|---|---|
| `site` | The name shown in the header |
| `viewer` | Whose work to show and who is asking when an action is sent. Without `sign_in`, one Conn serves one person; a request may name another with `viewer`. |
| `http.callers` | People who come with a token of their own, such as the made-up ones of an exercise: `name` and `token`. Each is themself, as someone who signed in is: an action in anybody else's name is refused (`403`). An owner marked `sign_in: true` is asked with their token, so they have to be in its `http.callers` too, with the same one. No two share a token, and none has `http.token`. One whose variable isn't set can't get in. With `exercises`, a list of sites, they are there for those exercises only: Dispatch and Helm are always asked with their token, no other piece is asked anything for them, and all they may use is `POST /api/act` and `GET /api/visits`. |
| `sign_in` | The OpenID Connect provider people [sign in](../how-to/sign-in.md) with: `issuer`, `client_id`, `client_secret` (leave out for a public client) and `url`, where people open Conn. Also `scopes` (`[openid, profile, groups]`), `name_claim` (`preferred_username`) and `timeout` in seconds (5). |
| `neighbors` | The pieces Conn reads, by name. Every one is optional. `token` written as `${NAME}` is read from the environment; if it is unset, the log says so at start, and the screen says which variable is missing when the piece asks for it. `timeout` is in seconds. `sign_in: true` marks an owner that checks sign-ins itself: what a signed-in person reads and does there goes with their own sign-in, not Conn's token. |
| `panels` | Which panels show, in order. See [Panels](../explanation/panels.md). |
| `hierarchies` | Which of Lattice's hierarchies the `hierarchy` panel has, in order, such as `[location]`. One shows at a time, the first until a person picks another. A namespace with nothing in any of them has its own, such as the equipment of another site. Left out, it has every one a namespace declares, the one Lattice calls `physical` first: it says what is part of what. Name them when one isn't about places (a network, say). |
| `map.backgrounds` | Pictures under the [map](console.md#the-map), such as streets or photos from above, from an outside service. None by default. See [Map backgrounds](#map-backgrounds). |
| `trends` | What the console's [Trends](console.md#trends) starts with, for whoever has arranged nothing there: `[{entity: ha_area=lake/garage, name: Garage}, {tag: lake/sensor.outdoor_temperature, name: Outdoor}]`, 24 at most. `entity` is a Lattice reference or id, for a panel about that thing (`namespace` when it isn't the one Sigint reads). `tag` is for one reading, as Sigint has it, which `GET /api/readings` says, and `unit` is only for one that Sigint has none for. |
| `grafana` | `url`: where Conn reaches [a Grafana of its own](../how-to/charts.md), such as `http://grafana:3000`. Conn shows it at `/charts/`. None by default |
| `widgets` | [Pages of other services](../how-to/show-a-widget.md), such as one chart of a Grafana, shown in frames after the panels: `[{title: Room temperatures, url: "https://charts.example.net/d-solo/climate/?panelId=2&theme={theme}"}]`, 24 at most. `{theme}` becomes `light` or `dark`, as Conn is. `link` is where its **Open** goes, when that isn't `url`. Conn never reads the page. For a chart of Conn's own Grafana, give a path that starts with `/charts/`. None by default |
| `cameras` | [Cameras whose stills a case may show](../how-to/show-a-camera.md), 100 at most, each with its `name`, `entity`, `namespace` and `still`, and, if you like, `then`, `token`, `live`, `sees` and `page`, which lets its own page show it without a case. None by default, and then no case shows a picture |
| `watch` | The Lattice kinds an alarm can be about, such as `[device, entity]`. One that is part of another of these kinds shows as that one, so each thing is listed once with what it has, and other kinds (a room) are left out. A namespace with nothing of these kinds, such as another site's, has all of its things listed. Left out, a search lists everything Lattice finds. |
| `menu` | A file with a menu of your own sites, whose button Conn puts at the left of the header of its web page, map and phone page. It is a script that sets `window.KKSwitcher` to an object with `mount(header, here)`, and Conn calls that with `here` as `conn`. It runs in the pages, so name only a file you trust. Only someone who is let in gets it, and it is read again for each page. None by default |
| `practice` | The simulators of made-up sites where people can [practice](../how-to/practice.md), each by its site: `{northfield: {url: "${SIMS_URL}:8830", token: "${SIMS_PRACTICE_TOKEN}"}}`. `token` is what the simulator's own `simulator.yaml` has as `practice`, and `timeout` is in seconds (10). Here a variable may be a part of a value, and one that isn't set turns only that site off. A site is offered only when the pieces say that it is an exercise's. None by default, and then the page isn't offered |
| `measures` | The targets that [how alarms are handled](../explanation/measures.md#targets) is held against |
| `live` | `enabled` (default on when `relay` is a neighbor), `watch` to replace a panel's subject patterns, `retry` in seconds. See [Live updates](../explanation/live.md). |

| Variable | Sets |
|---|---|
| `CONN_CONFIG` | The config file. Conn doesn't start when it isn't there; leave it empty to run without one |
| `CONN_SITE`, `CONN_PORT`, `CONN_VIEWER` | `site`, `http.port`, `viewer` |
| `CONN_TOKEN` | `http.token`, the bearer token for Conn's own API |
| `OPS_OS_LINKS` | Where a person opens each piece's console: `conn=:8110,relay=:8096,helm=https://helm.example.net`. A bare port is on the host the browser already has open, so give addresses in full when Conn is also [opened from outside](../how-to/outside.md). This is apart from `neighbors`, which is where Conn itself reads them. [Every piece takes the same value](https://areed145.github.io/relay/reference/console/#going-to-another-piece) |
| `CONN_MENU` | `menu` |
| `CONN_GRAFANA` | `grafana.url`. Empty: no charts |
| `CONN_CONSOLE_SIGN_IN` | `http.console_sign_in`: `false` lets anyone who can reach Conn open the [console](console.md#in-the-browser) |
| `CONN_URL` | The Conn that `conn` with no command opens |

An empty `CONN_TOKEN` is the same as an unset one: it never turns off the token the file asks for. To run without a token, leave `http.token` out of the file. With `token: "${NAME}"`, Conn won't start if that variable isn't set. A variable has to be the whole value, here and in a neighbor's `token` and `sign_in.client_secret`: with anything around it, or with a default, Conn won't start.

## Map backgrounds

The map draws what Lattice and Dossier have, on a plain ground. A background under it comes from an outside service that serves
tiles, and **that service sees which area is looked at**. So Conn asks nobody until its config names a service, and then only
for the projects named with it. On a screen over all projects a background shows only when every one of them is named. `["*"]` is
every project, also one that is added later: then the map has the same backgrounds everywhere, and the service sees every place in Lattice.

```yaml
map:
  backgrounds:
    - name: Satellite
      url: "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"
      attribution: "USDA, USGS The National Map: Orthoimagery"
      max_zoom: 16
      photo: true
      projects: [field, airfield]
    - name: Streets
      url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      attribution: "© OpenStreetMap contributors"
      link: "https://www.openstreetmap.org/copyright"
      projects: [field, airfield]
```

The first one shows until a person picks another. Their browser remembers it, also in another project that has one of that name. When nothing of it loads, the map shows
the next one in the list and says so, for that project, so put one that you can count on last. Opening the page again, changing the project or
picking one tries it again. Where a service has no closer tile, such as photos of the open sea, the map stretches the last one it has there.

| Key | Default | What it is |
|---|---|---|
| `name` | required | What the map's switch calls it |
| `url` | required | Where its tiles are, with `{x}`, `{y}` and `{z}` |
| `hosts` | | What `{s}` in the `url` stands for, such as `[a, b, c]`, for a service that is spread over several hosts. The browser asks them in turn |
| `attribution` | required | What the service asks to be shown. It is always on the map |
| `link` | | Where that text leads, such as the service's page about its license |
| `max_zoom` | `19` | The closest it has tiles for. Closer than that, the last ones are stretched |
| `photo` | `false` | Pictures from above: names and lines are drawn light over them |
| `projects` | required | The projects it may be asked for: Lattice namespaces, or `["*"]` for every one |

Each service has its own terms, so read them first. OpenStreetMap's allow
[light use in a browser](https://operations.osmfoundation.org/policies/tiles/), with its name on the map, and no downloading ahead. The
USGS has photos of the United States only. For a place that nobody outside should learn of, serve the tiles yourself and give that address.
