/* Conn's service worker: shows a page Relay sent this device as a notification, and opens what it is about (areed145/conn#59).
   It answers no requests and keeps no pages, so whatever signs people in before Conn works as it does without it. */
const LANDING = "conn-landing";  // the same name as in push.js, which reads it

/* A page's link is made for the site; only where in Conn it leads counts, never which host it names. */
function where(link) {
  try { const u = new URL(link, self.location.origin); return u.pathname === "/m/" ? u.hash : ""; } catch (e) { return ""; }
}

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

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
    ok = (await fetch("/api/act", {method: "POST", redirect: "manual", signal: AbortSignal.timeout(5000), headers: {"Content-Type": "application/json"},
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
