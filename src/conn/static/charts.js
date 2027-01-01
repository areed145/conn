/* Conn's header over a view of its Grafana, in place of Grafana's own menus. Conn adds this to the page (charts.py), and it runs
   before Grafana does. Grafana's kiosk mode leaves its menus out and keeps the period and what a view asks for. */
(function () {
  "use strict";
  if (window.top !== window.self) return;
  const root = document.documentElement;

  // Light or dark as Conn is. Grafana takes it from the address, or from the device when that names none.
  let chosen = null;
  try { chosen = localStorage.getItem("theme"); } catch (e) { /* as the device */ }
  if (chosen !== "light" && chosen !== "dark") chosen = null;
  const first = new URL(location.href);
  if (first.searchParams.get("theme") !== chosen) {
    if (chosen) first.searchParams.set("theme", chosen); else first.searchParams.delete("theme");
    location.replace(first);
    return;
  }
  if (chosen) root.dataset.theme = chosen;

  const plain = (to) => {
    const url = new URL(to, location.href);
    if (!url.searchParams.has("kiosk")) url.search += (url.search ? "&" : "?") + "kiosk";
    return url.pathname + url.search + url.hash;
  };
  history.replaceState(history.state, "", plain(location.href));
  // Grafana changes the address without loading a page, and follows the browser's back and forward.
  function follow() { window.dispatchEvent(new PopStateEvent("popstate", {state: history.state})); }
  function go(to) { history.pushState(null, "", plain(to)); follow(); }

  let pages = null, last = location.href;
  function moved() {
    if (location.href === last) return;
    last = location.href;
    if (!new URL(last).searchParams.has("kiosk")) { history.replaceState(history.state, "", plain(last)); last = location.href; follow(); }
    if (pages) pages.mark();
  }
  for (const m of ["pushState", "replaceState"]) {
    const was = history[m].bind(history);
    history[m] = (...args) => { was(...args); queueMicrotask(moved); };
  }
  window.addEventListener("popstate", () => queueMicrotask(moved));

  function build() {
    const header = document.createElement("header");
    header.className = "conn-header";
    header.innerHTML = `<a class="brand" href="/web"><img src="/static/logo.svg" alt="">Conn</a><form id="me" method="post" action="/logout" hidden></form>`;
    document.body.prepend(header);
    root.classList.add("conn-on");
    siteMenu(header);
    connPages(header.querySelector(".brand"), {go}).then((p) => { pages = p; });
    connMenu(header, [{label: "Settings", href: "/m/#/settings"}], {themed: () => location.reload()});
    for (const l of document.querySelectorAll('link[rel~="icon"], link[rel="apple-touch-icon"]')) l.remove();
    document.head.insertAdjacentHTML("beforeend", '<link rel="icon" href="/static/favicon.svg">');
    const title = () => { const t = document.title.replace(/(^| - )Grafana$/, "$1Conn"); if (t !== document.title) document.title = t; };
    new MutationObserver(title).observe(document.head, {childList: true, subtree: true, characterData: true});
    title();
  }
  if (document.body) build(); else document.addEventListener("DOMContentLoaded", build);
})();
