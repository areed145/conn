# Draw charts with Grafana

Conn can have a [Grafana](https://grafana.com/oss/grafana/) of its own for views with charts. It is at `/charts/` of Conn's address. Its views are
in the header of Conn's pages, and Conn's header is over them. In the terminal `W` opens it in a browser. It is optional, and Conn works the same without it.

## Turn it on

`deploy/grafana` is its image: Grafana, unchanged, with its settings, what it reads from and a first view. Run it on a network that only Conn is on,
because it lets in whoever reaches it. In Compose, `deploy/docker-compose.charts.yml` adds it to a file that has Conn:

```yaml
services:
  conn:
    environment:
      CONN_GRAFANA: http://grafana:3000
    networks: [default, charts]
  grafana:
    build: ./grafana          # deploy/grafana of this repo
    networks: [charts]
    restart: unless-stopped
networks:
  charts: {internal: true}
```

It takes up to 500 MB of memory and publishes no port. Take the variable out to turn the charts off.

## Who sees what

- **There is no second sign-in.** Conn lets in whoever it would let in anyway, to look. Nobody can change a view in the browser.
- **A view shows a person what Conn would.** It asks Conn's API from the browser, with the person's own sign-in. Grafana holds no key and isn't told who is looking.
- A browser has to get in by [signing in](sign-in.md), or Conn has to be open to whoever reaches it. A Conn with only a token has nothing to open `/charts/` with.

## The view it starts with

**Readings** shows the readings of one thing in Lattice, a chart for each unit that has any in the period. Type in **Thing** to look for another. Before you type it offers what `trends` in
[the config](../reference/configuration.md) has, or the things of the project that send numbers. It opens on one in alarm, or else on one that an alarm watches and that changed in the last day. Sigint gives the last 31 days.

## Charts beside the work

A thing's page and a case's page have up to three charts of the last day, without anything to set up. On a wide screen they are beside the page, and on a
phone under its buttons. A case's are of the first thing it is about.
When a chart can't be drawn, one line says why in its place. It tries again each minute and comes back by itself.

A closed case has the charts of its time: from a little before its alarm began to a little after it closed, with the reading that was in alarm first. They go back as far
as the historian does, and a case that was open for longer than 30 days has its last 30.

- A reading in alarm, or past a limit, has a chart to itself, first, with its alarms' limits as dashed lines.
- One that stopped is drawn for the day before its last reading, and its title says when that was. When that is more than four weeks ago, or not known, a line
  says so instead.
- The others share a chart for each unit, six at most. What moved lately comes first, then what an alarm watches. Those that kept one value all day are last.
- **Open** has the thing in **Readings**.

There are none when Sigint has no number for the thing, or when the image beside Conn is older than this: build it again after you update Conn.

## Add your own

A view is a dashboard as a JSON file. Mount the folder that has yours at `/etc/grafana/site`; a folder in it is a group in Conn's header, with a list of its views.
A folder with one view is a tab for that view, and views in no folder are under **Charts**. A new or changed file shows within a minute.

```yaml
  grafana:
    volumes: ["./views:/etc/grafana/site:ro"]
```

Its queries go to the data source `conn`, of the type `opsos-conn-datasource`, and have one of these:

| In a query | Draws |
|---|---|
| `"tags": ["lake/sensor.chest_freezer_temperature"]` | Those readings, as Sigint names them |
| `"thing": "ha_area=lake/garage"` | What is in a thing, 12 readings at most. Also `"<namespace>|<Lattice id>"`, and with `"unit": "°F"` only the readings in that unit |

A view with the tag `in-page` is only for frames, and isn't in Conn's header.

A variable's query is `things <words>`, `things $__searchFilter` for one to type in, or `units <thing>`.

A chart worked out in Grafana is only a picture. When an alarm or a case needs the number, work it out in Sigint or with a method in Seer. Alerts are off in
this Grafana for the same reason.

!!! warning "Another data source"

    You can add one, such as a historian, under `/etc/grafana/provisioning/datasources`. Whoever Conn lets in can then ask it for anything it has, whatever they
    may see in Conn.

## Show one chart on Conn's first page

Name it as a [widget](show-a-widget.md), by its path:

```yaml
widgets:
  - title: Garage
    url: "/charts/d-solo/readings/x?panelId=1&var-thing=%7Cha_area%3Dlake/garage&var-unit=%C2%B0F&theme={theme}"
    link: /charts/d/readings
```
