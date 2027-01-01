# Show a page of another site

Conn's header can have pages of other sites, such as a tool your team already uses. Conn shows the page whole, under its own header, and reads nothing from it.
For one chart or a small page beside the panels, use a [widget](show-a-widget.md).

```yaml
pages:
  - title: Map
    group: Field               # a tab that lists the pages of the same group. Leave it out for a tab of its own
    url: "https://field.example.net/#/map"
    note: "These things are the field system's, and aren't in Lattice."
  - title: Search
    group: Field
    url: "https://field.example.net/#/search"
```

| Key | What it is |
|---|---|
| `title` | Its name in the header |
| `url` | The page. `{theme}` in it becomes `light` or `dark`, as Conn is |
| `group` | The tab that lists it, with the others of that group |
| `note` | A line over the page. Say whose things these are when they aren't Conn's |

Restart Conn. Whoever is let in to Conn sees the tab, and the site itself decides what they see on its page.

## What the other site needs

- **It has to allow Conn to frame it.** It sends `Content-Security-Policy: frame-ancestors https://conn.example.net`, with Conn's address, and no `X-Frame-Options`. Otherwise the page is blank.
- **Its sign-in has to work in a frame.** A browser sends its cookie when both sites are under one domain, such as `conn.example.net` and `field.example.net`. Most sign-in
  pages refuse to be in a frame, so when somebody's sign-in there has run out the page is blank, and Conn can't tell. **Open by itself** goes to the site, to sign in there.
- A Conn that is opened over HTTPS can only show pages over HTTPS.

Where somebody goes on the page stays there: Conn's address doesn't change, and loading it again starts at `url`.
