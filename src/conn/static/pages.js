/* Conn's pages and the views of its Grafana (`/api/pages`), in the header of each of them: a tab for a page, and a list under a
   tab for a group of views. It goes after `brand`; with `own` it is a row by itself, and elsewhere it is one on a narrow screen.
   `go` opens a view without loading the page again, where the page can. The colors are the page's own. */
(function () {
  "use strict";
  const CSS = `
* { box-sizing: border-box; }
:host { display: flex; flex: 1 1 0; min-width: 160px; font: 500 15px/1.2 "DM Sans", system-ui, -apple-system, "Segoe UI", sans-serif; }
:host(.own) { flex: none; min-width: 0; margin-top: 6px; }
nav { display: flex; gap: 4px; align-items: center; min-width: 0; overflow-x: auto; scrollbar-width: none; }
nav::-webkit-scrollbar { display: none; }
a, button { display: flex; align-items: center; flex: none; padding: 8px 12px; border: 0; border-radius: 999px; background: none; color: var(--muted);
  font: inherit; text-decoration: none; white-space: nowrap; cursor: pointer; }
a:hover, button:hover, button[aria-expanded="true"] { color: var(--fg); }
.on, [aria-current] { background: var(--accent-soft); color: var(--accent); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
button::after { content: ""; width: 5px; height: 5px; margin: -3px 2px 0 8px; border: solid currentColor; border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); }
.where:not(:empty)::before { content: "·"; margin: 0 5px; }
.list { position: fixed; inset: auto; margin: 0; padding: 8px; min-width: 168px; max-width: calc(100vw - 24px); overflow: auto; background: var(--surface); color: var(--fg);
  border: 1px solid var(--line); border-radius: 10px; box-shadow: 0 6px 20px rgba(0,0,0,.35); font: inherit; }
.list a { min-height: 36px; border-radius: 6px; color: var(--fg); }
.list a:hover, .list a[aria-current] { background: var(--accent-soft); color: var(--accent); }
@media (max-width: 1024px) { :host(:not(.own)) { order: 3; flex: 0 0 100%; min-width: 0; } }
@media (max-width: 760px) { nav { gap: 0; } a, button { min-height: 40px; padding: 8px 9px; font-size: 14px; } .where { display: none; } .list a { min-height: 44px; } }`;

  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    e.append(...kids);
    return e;
  }
  // The phone's page holds several of them, told apart by what follows the #.
  const phone = (hash) => /^#\/(alarm|make|site-alarm|rule)/.test(hash) ? "/m/#/alarms" : /^#\/(place|thing)/.test(hash) ? "/m/#/places"
    : /^#\/(settings|measures)/.test(hash) ? "" : "/panels";
  function here(url) {
    const at = location.pathname;
    if (at === "/m/") return phone(location.hash) === url;
    return at === url || url.startsWith("/charts/d/") && at.startsWith(url + "/");
  }

  window.connPages = async function (brand, opts) {
    const o = opts || {};
    let pages;
    try {
      const {sign_in} = await (await fetch("/api/session")).json();
      const token = sign_in ? "" : localStorage.getItem("conn-token") || "";
      const r = await fetch("/api/pages", {headers: token ? {Authorization: "Bearer " + token} : {}, redirect: "manual"});
      if (r.status !== 200) return;
      pages = await r.json();
    } catch (e) { console.warn("no list of pages:", e.message); return; }

    const host = el("conn-pages", o.own ? {class: "own"} : {}), root = host.attachShadow({mode: "open"}), sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS);
    root.adoptedStyleSheets = [sheet];
    const links = [], groups = [], narrow = matchMedia("(max-width: 760px)");
    const link = (p) => {
      const a = el("a", {href: p.url}, p.title);
      // The phone has its own first page.
      if (p.url === "/panels") { const first = () => { a.href = narrow.matches ? "/m/" : "/panels"; }; first(); narrow.addEventListener("change", first); }
      if (o.go && p.url.startsWith("/charts/")) a.addEventListener("click", (e) => {
        if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault(); o.go(p.url);
      });
      links.push([a, p]);
      return a;
    };
    const tab = (p) => {
      if (!p.pages) return link(p);
      const where = el("span", {class: "where"}), button = el("button", {type: "button", "aria-expanded": "false"}, p.title, where);
      const list = el("div", {class: "list", popover: "auto", role: "group", "aria-label": p.title}, ...p.pages.map(link));
      button.popoverTargetElement = list;
      const place = () => {
        const b = button.getBoundingClientRect();
        list.style.top = b.bottom + 8 + "px";
        list.style.left = Math.max(12, Math.min(b.left, innerWidth - list.offsetWidth - 12)) + "px";
        list.style.maxHeight = innerHeight - b.bottom - 20 + "px";
      };
      list.addEventListener("toggle", (e) => {
        const open = e.newState === "open";
        button.setAttribute("aria-expanded", String(open));
        if (open) { place(); addEventListener("resize", place); } else removeEventListener("resize", place);
      });
      list.addEventListener("click", (e) => { if (e.target.closest("a")) list.hidePopover(); });
      groups.push([button, where, p.pages]);
      return el("span", {}, button, list);
    };
    const nav = el("nav", {"aria-label": "Pages"}, ...pages.map(tab));
    function mark() {
      for (const [a, p] of links) if (here(p.url)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      for (const [button, where, list] of groups) {
        const at = list.find((p) => here(p.url));
        button.classList.toggle("on", !!at);
        where.textContent = at ? at.title : "";
      }
    }
    mark();
    addEventListener("hashchange", mark);
    root.append(nav);
    brand.after(host);
    const on = nav.querySelector(":scope > [aria-current], .on");
    if (on) nav.scrollLeft = on.offsetLeft - nav.offsetLeft - 24;
    return {mark};
  };
})();
