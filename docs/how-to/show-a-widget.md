# Show a page of another service

A **widget** is a page of another service in a frame, such as one chart of the Grafana you already have. The web page shows widgets after its
panels, and the phone under **Widgets**. A terminal can't show a page, so `W` there lists them and opens one in a browser.

Conn never reads the page. What is on it, and who may see it, is up to the service it comes from. For charts of what the pieces know, Conn can have [a Grafana of its own](charts.md), which needs none of steps 2 and 3. To show rows that a piece of Ops OS
has, [add a panel](add-a-panel.md) instead.

## 1. Name it in the config

```yaml
widgets:
  - title: Room temperatures
    url: "https://charts.example.net/d-solo/climate/?panelId=2&theme={theme}"
    link: https://charts.example.net/d/climate
```

`{theme}` becomes `light` or `dark`, as Conn is, and the frame follows when you change it. `link` is where **Open** goes; without it, that is `url`.

For Grafana, `url` is its page for one panel. In the panel's menu choose **Share**, then **Share embed**, and take the address from the `src` there.

## 2. Let Conn frame it

Most services refuse to be in a frame, and the widget is then blank. Let in only Conn, by its address:

```
Content-Security-Policy: frame-ancestors https://conn.example.net
```

Grafana has only an on and an off for this (`allow_embedding`), and on lets every site in. Leave it off, and have the proxy in front of Grafana
take out its `X-Frame-Options` and add the header above. In nginx:

```nginx
proxy_hide_header X-Frame-Options;
add_header Content-Security-Policy "frame-ancestors https://conn.example.net" always;
```

## 3. Signing in

The browser asks the service for the page with the person's own sign-in there, not Conn's.

- Browsers usually send a sign-in cookie into a frame only when both are under one domain, such as `conn.example.net` and `charts.example.net`.
- A Conn that is opened over HTTPS can only show pages over HTTPS.
- Most sign-in pages refuse to be in a frame. When somebody's sign-in has run out the widget is blank, and Conn can't tell. **Open** goes to
  the service by itself, to sign in there. Then load Conn again.
