/* Widgets: pages of other services, each in a frame with a link to it. Which there are is `widgets` in Conn's config. */
const widgetTheme = () => document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
const widgetAt = (url) => url.replaceAll("{theme}", widgetTheme());

/* Draw `list` into `into`, which nothing else may redraw: a frame that is put back in the page loads again. */
function drawWidgets(into, list) {
  const follows = [];
  into.replaceChildren(...list.map((w) => {
    const card = document.createElement("section"), head = document.createElement("h2"), open = document.createElement("a"), frame = document.createElement("iframe");
    const opens = () => { open.href = widgetAt(w.link || w.url); };
    opens();
    // The browser doesn't say whether a frame loaded, so the link is always there. Opened by itself, a page can ask who it is.
    Object.assign(open, {target: "_blank", rel: "noopener", textContent: "Open ↗", title: `Open ${w.title} by itself, and sign in there if it is blank here`});
    Object.assign(frame, {src: widgetAt(w.url), title: w.title, loading: "lazy"});
    head.append(w.title, open);
    card.className = "card widget";
    card.append(head, frame);
    follows.push(() => { opens(); if (w.url.includes("{theme}")) frame.src = widgetAt(w.url); });
    return card;
  }));
  let was = widgetTheme();
  const look = () => { const now = widgetTheme(); if (now !== was && into.isConnected) { was = now; follows.forEach((f) => f()); } };
  new MutationObserver(look).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", look);
}
