/* Conn's service worker: shows a page Relay sent this device as a notification, and opens what it is about (areed145/conn#59).
   It keeps no pages, and only when loading Conn's own page fails does it answer instead (areed145/conn#76), so whatever signs
   people in before Conn works as it does without it. */
const LANDING = "conn-landing";  // the same name as in push.js, which reads it

/* A page's link is made for the site; only where in Conn it leads counts, never which host it names. */
function where(link) {
  try { const u = new URL(link, self.location.origin); return u.pathname === "/m/" ? u.hash : ""; } catch (e) { return ""; }
}

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

/* Said when Conn's page can't be loaded: nothing answered, or what stands before Conn did and couldn't reach it. */
const UNREACHED = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Conn</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
  :root { --bg: #f6f5f3; --fg: #1c1917; --muted: #6f6a65; --accent: #0a63c8; --accent-fg: #ffffff; }
  @media (prefers-color-scheme: dark) { :root { --bg: #111217; --fg: #f3f1ee; --muted: #9fa1ab; --accent: #2e96ff; --accent-fg: #0b0c0f; } }
  body { margin: 0; min-height: 100vh; display: grid; place-content: center; padding: 24px; box-sizing: border-box; text-align: center;
         background: var(--bg); color: var(--fg); font: 16px/1.5 "DM Sans", system-ui, sans-serif; }
  h1 { font-size: 22px; margin: 0 0 6px; } p { margin: 0 0 20px; max-width: 34ch; color: var(--muted); }
  button { min-height: 52px; border: 0; border-radius: 12px; font: inherit; font-weight: 600; background: var(--accent); color: var(--accent-fg); }
</style></head><body><h1>Conn can't be reached</h1>
<p>This device may be offline, or the place where Conn runs is.</p><button id="again">Try again</button>
<script>
  document.getElementById("again").onclick = async function () {
    this.disabled = true; this.textContent = "Trying…";
    try {  // a sign-in may come first, which loses what follows the # in the address; a tapped notification's stays, however long this took
      const kept = await caches.open("${LANDING}"), r = await kept.match("/m/landing"), was = r ? await r.json() : null;
      const to = was && (was.hash === location.hash || Date.now() - was.at < 600000) ? was : {hash: location.hash, tap: ""};
      if (to.hash) await kept.put("/m/landing", new Response(JSON.stringify({hash: to.hash, tap: to.tap, at: Date.now()})));
    } catch (e) { /* it opens on the first page */ }
    location.reload();
  };
  navigator.serviceWorker.addEventListener("message", function () { document.getElementById("again").click(); });  // another one was tapped
</script></body></html>`;
/* A redirect to a sign-in goes back to the browser as it came, and the browser follows it. */
async function load(request) {
  try { const r = await fetch(request); if (r.status < 500) return r; } catch (e) { /* nothing answered */ }
  return new Response(UNREACHED, {status: 503, headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}});
}
self.addEventListener("fetch", e => {
  if (e.request.mode === "navigate" && e.request.method === "GET" && new URL(e.request.url).pathname === "/m/") e.respondWith(load(e.request));
});

/* The buttons for a page about a case, where the browser shows any (an iPhone doesn't). Conn says whether it is still to be
   answered; when that can't be asked, as with a sign-in that ran out, there are none and a tap goes to the case. */
const caseOf = hash => { const m = /^#\/case\/([^/]+)$/.exec(hash); return m && decodeURIComponent(m[1]); };
async function buttons(hash) {
  try {
    if (!(Notification.maxActions >= 2) || !caseOf(hash)) return [];
    const r = await fetch("/api/case/" + encodeURIComponent(caseOf(hash)), {redirect: "manual", signal: AbortSignal.timeout(3000)});
    const c = r.ok ? (await r.json()).case : {};
    return c.state === "open" && c.triage === "pending" ? [{action: "accept", title: "Accept"}, {action: "decline", title: "False alarm"}] : [];
  } catch (e) { return []; }
}

async function show(page, asked) {
  const tag = page.tag || "", hash = where(page.link || ""), title = page.title || "Something needs a look";
  const actions = await asked;
  if (tag) {  // not every browser replaces a notification that has the same tag
    try { (await self.registration.getNotifications({tag})).forEach(n => n.close()); } catch (e) { /* it shows as one more */ }
  }
  // Always something, even for words that can't be read: a browser takes the permission away from a page that shows nothing.
  return self.registration.showNotification(title, {
    body: page.body || "Open Conn to see it.", tag, silent: !!page.quiet, renotify: !!tag && !page.quiet,
    icon: "/static/icon-192.png", data: {hash, title}, ...(actions.length ? {actions} : {}),
  });
}
let showing = Promise.resolve();
self.addEventListener("push", e => {
  let page = {};
  try { page = e.data.json() || {}; } catch (err) { /* shown without its words */ }
  // In the order they came: a page that waits for its buttons isn't shown over a newer one. They are all asked for at once, and
  // one that couldn't be shown doesn't hold up the next.
  const asked = page.quiet ? [] : buttons(where(page.link || ""));
  showing = showing.catch(() => {}).then(() => show(page, asked));
  e.waitUntil(showing);
});

/* Where to go is also kept for the page to read: a sign-in on the way there loses what follows the # in an address. */
async function open(hash, tap) {
  try { await (await caches.open(LANDING)).put("/m/landing", new Response(JSON.stringify({hash, tap, at: Date.now()}))); } catch (e) { /* the address says it too */ }
  const windows = await self.clients.matchAll({type: "window", includeUncontrolled: true});
  const mine = windows.find(w => new URL(w.url).pathname === "/m/");
  if (mine) {
    try { const w = await mine.focus(); (w || mine).postMessage("landing"); return; } catch (e) { /* open another */ }
  }
  await self.clients.openWindow("/m/" + hash);
}
/* As the page does it. What it can't do is left to the page, which says why, and asks for a sign-in. A false alarm goes there
   too, to say what it was. */
async function accept(hash, title, tag) {
  let ok = false;
  try {
    const kept = await (await caches.open(LANDING)).match("/m/signed-in"), who = kept ? await kept.text() : "";
    ok = (await fetch("/api/act", {method: "POST", redirect: "manual", signal: AbortSignal.timeout(5000), headers: {"Content-Type": "application/json", ...(who ? {"Conn-Signed-In": who} : {})},
      body: JSON.stringify({action: "accept_case", target: caseOf(hash), fields: {}})})).ok;
  } catch (e) { /* not sent, or not answered: the case shows which */ }
  const say = (words, silent) => self.registration.showNotification(words, {body: title, tag: tag || "", silent, icon: "/static/icon-192.png", data: {hash, title}});
  if (ok) return say("Accepted", true);
  try { await open(hash, "open"); } catch (e) { await say("Not accepted yet. Tap to open it", false); }  // a browser lets a page open only so long after a tap
}
self.addEventListener("notificationclick", e => {
  const {hash = "", title = ""} = e.notification.data || {};
  e.notification.close();
  e.waitUntil(e.action === "accept" ? accept(hash, title, e.notification.tag) : open(hash, e.action || "open"));
});
