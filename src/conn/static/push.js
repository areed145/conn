/* Notifications on this device (areed145/conn#59): what this browser needs before it can get them, turning them on, and going
   where one leads. Loaded before the page's own script. sw.js shows them; Relay keeps where to send them and sends them. */
const LANDING = "conn-landing", LANDING_MS = 10 * 60 * 1000;
const b64url = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const fromB64url = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
const apple = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const onHomeScreen = () => !!navigator.standalone || matchMedia("(display-mode: standalone)").matches;

/* Why notifications can't be turned on here, in words that say what to do, or "". */
function noPush() {
  if (!window.isSecureContext) return "Open Conn at its https address first. Browsers allow notifications nowhere else.";
  if (apple() && !onHomeScreen()) return "Add Conn to your Home Screen first: in Safari, tap Share, then Add to Home Screen. Open it from there and come back here.";
  if (!("serviceWorker" in navigator && "PushManager" in window && "Notification" in window)) return "This browser can't show notifications from a web page. Try another one.";
  if (Notification.permission === "denied") return "Notifications from Conn are turned off on this device. Allow them in its settings, then come back here.";
  return "";
}
function deviceName() {
  const ua = navigator.userAgent, os = /iPhone/.test(ua) ? "iPhone" : apple() ? "iPad" : /Android/.test(ua) ? "Android" : /Mac/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : "Computer";
  const browser = /Edg/.test(ua) ? "Edge" : /Firefox/.test(ua) ? "Firefox" : /Chrome/.test(ua) ? "Chrome" : /Safari/.test(ua) ? "Safari" : "";
  return onHomeScreen() || !browser ? os : `${browser} on ${os}`;
}
const worker = () => navigator.serviceWorker.register("/m/sw.js", {scope: "/m/"});

/* This browser's subscription, or null. It never asks for anything. */
async function subscription() {
  if (!("serviceWorker" in navigator && "PushManager" in window)) return null;
  const reg = await navigator.serviceWorker.getRegistration("/m/").catch(() => null);
  return reg ? reg.pushManager.getSubscription().catch(() => null) : null;
}
const madeFor = (sub, key) => b64url(sub.options.applicationServerKey) === key;  // or for one Relay no longer has
/* The push services' addresses this browser has had, so a way kept for one that is gone is still known as this device's: a browser
   gets a new address before Relay has it, and can lose one by itself. */
const HAD = "push-had";
const hadHere = () => { try { return JSON.parse(localStorage.getItem(HAD)) || []; } catch (e) { return []; } };
const noteHere = all => { try { localStorage.setItem(HAD, JSON.stringify([...new Set(all)].slice(-20))); } catch (e) {} };
const sentTo = (way, endpoint) => way.address.startsWith(endpoint + "#");
/* Asks for permission, so it has to be called straight from a tap. Gives the address Relay sends to. */
async function turnOnPush(key, afresh) {
  if (await Notification.requestPermission() !== "granted") throw new Error("Notifications weren't allowed, so nothing changed");
  await worker();
  const reg = await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (sub && (afresh || !madeFor(sub, key))) { noteHere([...hadHere(), sub.endpoint]); await sub.unsubscribe(); sub = null; }
  sub = sub || await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: fromB64url(key)});
  noteHere([...hadHere(), sub.endpoint]);
  return `${sub.endpoint}#k=${b64url(sub.getKey("p256dh"))}&a=${b64url(sub.getKey("auth"))}&n=${encodeURIComponent(deviceName())}`;
}

/* Where a tapped notification leads, once, or where the page was when a sign-in ran out. */
let leaving = false;  // on the way to a sign-in, so nothing reads the landing before the page is back
let tapped = null;  // the notification that led here, until this leaves: what to answer comes up over the case
async function keepLanding(hash) {
  try {
    const kept = await caches.open(LANDING), r = await kept.match("/m/landing");
    if (r && Date.now() - (await r.json()).at < LANDING_MS) return;  // a tap says where to, and this page hasn't gone there yet
    await kept.put("/m/landing", new Response(JSON.stringify({hash, tap: tapped && tapped.hash === hash ? tapped.how : "", at: Date.now()})));
  } catch (e) { /* it opens on the first page */ }
}
/* Who signed in here last, for the worker: it answers as them or, once that sign-in ran out, not at all. */
async function keepName(name) {
  try { const kept = await caches.open(LANDING); await (name ? kept.put("/m/signed-in", new Response(encodeURIComponent(name))) : kept.delete("/m/signed-in")); }
  catch (e) { /* not on https, where there are no notifications either */ }
}
async function landing() {
  try {
    const kept = await caches.open(LANDING), r = await kept.match("/m/landing");
    if (!r) return "";
    await kept.delete("/m/landing");
    const {hash, tap, at} = await r.json();
    if (Date.now() - at >= LANDING_MS || !hash.startsWith("#/")) return "";
    tapped = tap ? {hash, how: tap} : null;
    return hash;
  } catch (e) { return ""; }  // not on https, where there are no notifications either
}
/* A page goes there when it is loaded, whatever its address says, and when it is shown again. */
async function firstPage(draw) {
  const go = to => { if (to && to !== (location.hash || "#/")) location.hash = to; else draw(); };  // a new hash draws it
  go(await landing());
  const look = async () => { const to = leaving ? "" : await landing(); if (to) go(to); };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); });
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message", e => { if (e.data === "landing") look(); });
    // So it stays up to date, and on a Home Screen also says when Conn can't be reached.
    if (onHomeScreen() || window.Notification && Notification.permission === "granted") worker().catch(() => {});
  }
}
