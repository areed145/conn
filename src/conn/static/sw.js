/* Conn's service worker: shows a page Relay sent this device as a notification, and opens what it is about (areed145/conn#59).
   It answers no requests and keeps no pages, so whatever signs people in before Conn works as it does without it. */
const LANDING = "conn-landing";  // the same name as in push.js, which reads it

/* A page's link is made for the site; only where in Conn it leads counts, never which host it names. */
function where(link) {
  try { const u = new URL(link, self.location.origin); return u.pathname === "/m/" ? u.hash : ""; } catch (e) { return ""; }
}

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

async function show(page) {
  const tag = page.tag || "";
  if (tag) {  // not every browser replaces a notification that has the same tag
    try { (await self.registration.getNotifications({tag})).forEach(n => n.close()); } catch (e) { /* it shows as one more */ }
  }
  // Always something, even for words that can't be read: a browser takes the permission away from a page that shows nothing.
  return self.registration.showNotification(page.title || "Something needs a look", {
    body: page.body || "Open Conn to see it.", tag, silent: !!page.quiet, renotify: !!tag && !page.quiet,
    icon: "/static/icon-192.png", data: {hash: where(page.link || "")},
  });
}
self.addEventListener("push", e => {
  let page = {};
  try { page = e.data.json() || {}; } catch (err) { /* shown without its words */ }
  e.waitUntil(show(page));
});

/* Where to go is also kept for the page to read: a sign-in on the way there loses what follows the # in an address. */
async function open(hash) {
  try { await (await caches.open(LANDING)).put("/m/landing", new Response(JSON.stringify({hash, at: Date.now()}))); } catch (e) { /* the address says it too */ }
  const windows = await self.clients.matchAll({type: "window", includeUncontrolled: true});
  const mine = windows.find(w => new URL(w.url).pathname === "/m/");
  if (mine) {
    try { const w = await mine.focus(); (w || mine).postMessage("landing"); return; } catch (e) { /* open another */ }
  }
  await self.clients.openWindow("/m/" + hash);
}
self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(open((e.notification.data || {}).hash || ""));
});
