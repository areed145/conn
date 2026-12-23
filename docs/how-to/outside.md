# Open Conn from outside

Conn can have an address that works from anywhere, behind a proxy that signs people in before anything reaches it. These steps
are for a Cloudflare Tunnel with Cloudflare Access. Another proxy works too if it does what
[the last section](#what-conn-needs-from-the-proxy) lists.

!!! warning "The sign-in comes first"

    With `http.console_sign_in: false`, whoever reaches Conn sees what it shows. With no `CONN_TOKEN`, or with
    `http.console_act: true`, they can also act as the `viewer`. Then the proxy's sign-in is the only one from outside, and
    nothing but the proxy and your own network may reach Conn's port. Guard the name before anything answers at it.

1. **Guard the name.** In Cloudflare Zero Trust, under **Access controls → Applications**, add the name, such as
   `conn.example.net`, to a self-hosted application whose policy allows only the people who may open Conn. Leave the path
   empty, so it covers every address under the name. Don't add a bypass or a public path: Conn needs none.
2. **Add the route.** Give Conn a tunnel of its own, run beside it, so no other machine needs to reach Conn's port.
   `deploy/docker-compose.lake.yml` has one, off until you start it. Cloudflare finishes making a tunnel only once it has
   connected, so start it, then stop it again before you add the route. Publish the name to `http://conn:<port>`. Under its additional
   settings, turn on **Protect with Access** and pick that application. The tunnel then checks Access's signature itself,
   and refuses a request that came some other way. Leave **HTTP Host Header** empty.
3. **Check from outside** before the tunnel is started. A browser that hasn't signed in must get
   Access's page at `/`, `/m/`, `/web`, `/api/info` and `/terminal/ws`.
4. **Start the tunnel:** put `TUNNEL_TOKEN=...` in `tunnel.env` beside the compose file, readable by you only, and add
   `--profile tunnel` to the `docker compose ... up -d` you start Conn with. Check from outside again.
5. **Sign in** and open `/m/` and `/`. With a `CONN_TOKEN`, the phone's page asks for it once, because a browser keeps it
   per address.

## The links to the other pieces

A bare port in [`OPS_OS_LINKS`](../reference/configuration.md) is on the host the browser has open, and only Conn is at the
outside name. Give addresses in full, such as `relay=http://192.168.1.20:8096`: they open at home, and away from it over a
VPN. Conn's phone page says so when it is opened over `https` and a link isn't.

## What it doesn't do

Access decides who gets in, and Conn isn't told who that was: without [`sign_in`](sign-in.md) everyone acts as the configured
`viewer`. When a sign-in to Access runs out while a page is open, the page shows errors until you reload it. Before Helm is among the `neighbors` of a Conn that can be reached from outside, have people sign in, so that an
approval is somebody's.

## What Conn needs from the proxy

- **The `Host` header as the browser sent it.** The terminal console refuses a WebSocket from any other address.
- **WebSockets**, for the terminal console, and responses passed on as they come, for live updates. Conn sends something on both
  at least every 20 seconds, so an idle limit above that is fine.
- **Every path behind the sign-in.** Conn's pages, API and `/healthz` have no part that must be public.
