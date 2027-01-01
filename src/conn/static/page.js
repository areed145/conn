/* A page of another site, whole, under Conn's header. Which there are is `pages` in Conn's config. */
(async function () {
  "use strict";
  const header = document.querySelector("header"), main = document.querySelector("main"), says = document.getElementById("says");
  siteMenu(header);
  connPages(header.querySelector(".brand"));
  connMenu(header, [{label: "Settings", href: "/m/#/settings"}]);
  let page;
  try {
    const {sign_in} = await (await fetch("/api/session")).json();
    const token = sign_in ? "" : localStorage.getItem("conn-token") || "";
    const r = await fetch("/api/pages", {headers: token ? {Authorization: "Bearer " + token} : {}});
    if (r.status === 401 && sign_in) { location.href = "/login?next=" + encodeURIComponent(location.pathname); return; }
    if (!r.ok) throw new Error(r.status === 401 ? "open Conn's first page and sign in there" : "Conn answered " + r.status);
    page = (await r.json()).flatMap((p) => p.pages || [p]).find((p) => p.shows && p.url === location.pathname);
  } catch (e) { says.textContent = "This page can't be shown: " + e.message; return; }
  if (!page) { says.textContent = "Conn has no such page."; return; }
  document.title = page.title + " · Conn";
  // The browser doesn't say whether a frame loaded, and a sign-in page refuses to be in one, so the link is always there.
  const open = document.createElement("a"), frame = document.createElement("iframe");
  Object.assign(open, {target: "_blank", rel: "noopener", textContent: "Open by itself ↗", title: "If it is blank here, open it by itself, sign in there, and load this page again"});
  frame.title = page.title;
  const show = () => { open.href = widgetAt(page.shows); frame.src = widgetAt(page.shows); };
  show();
  says.replaceChildren(page.note || "", open);
  main.append(frame);
  if (!page.shows.includes("{theme}")) return;
  let was = widgetTheme();
  const look = () => { if (widgetTheme() !== was) { was = widgetTheme(); show(); } };
  new MutationObserver(look).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", look);
})();
