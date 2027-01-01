/* A still from the nearest camera, on a case's page (areed145/relay#746), or from a camera on its own page, in its #cameras. It comes after the page, which waits for none.
   The one from when the alarm went off shows by itself, where something recorded it. One from now is only fetched when a person asks.
   Loaded before the page's own script, whose turn, api, esc and when it uses. Pictures stay in this tab, for the page that is open. */
let looked = {at: null, hash: "", list: null, got: {}};
function forgetStills() { Object.values(looked.got).forEach(x => x.src && URL.revokeObjectURL(x.src)); looked = {at: null, hash: "", list: null, got: {}}; }
window.addEventListener("hashchange", () => { if (looked.at !== null && location.hash !== looked.hash) forgetStills(); });
const cameraClock = t => new Date(t).toLocaleTimeString([], {timeStyle: "short"});
/* What is shown of one camera: the newest picture there is, or why there is none. */
function cameraCard(x, i, list, got) {
  const then = got[i + " then"], now = got[i + " now"], shown = now && now.src ? now : then && then.src ? then : null;
  const says = shown ? (shown === now ? `Now, at ${cameraClock(now.at)}` : `When the alarm went off, ${when(list.at)}`) : x.then || !list.at ? "" : "It keeps no picture from when the alarm went off.";
  const picture = shown ? `<img src="${shown.src}" alt="${esc(x.name)}, ${esc(says)}">` : "";
  const failed = [then, now].filter(s => s && s.why).map(s => `<p class="err">${esc(s.why)}</p>`).join("");
  const waits = [then, now].some(s => s && s.waits);
  return `<div class="card camera"><p><b>${esc(x.name)}</b>${says ? `<span class="label">${esc(says)}</span>` : ""}</p>
    ${picture && x.live ? `<a href="${esc(x.live)}" target="_blank" rel="noopener" aria-label="${esc(x.name)}, live">${picture}</a>` : picture}
    ${failed}${waits ? `<p class="meta">Getting the picture…</p>` : ""}
    ${then && then.why ? `<div class="actions"><button class="wide" data-then="${i}">Ask again for the one from then</button></div>` : ""}
    ${list.now || x.live ? `<div class="actions">${list.now ? `<button data-now="${i}"${now && now.waits ? " disabled" : ""}${x.live ? "" : ` class="wide"`}>${now && now.src ? "Take another look" : "See it now"}</button>` : ""}${x.live ? `<button data-live="${i}"${list.now ? "" : ` class="wide"`}>Live video</button>` : ""}</div>` : ""}</div>`;
}
function putCameras(mine) {
  const at = document.getElementById("cameras");
  if (!at || looked !== mine || !(mine.list.cameras || []).length) return;
  at.innerHTML = `<h2>${!mine.list.at ? "What it sees" : mine.list.cameras.length > 1 ? "Nearest cameras" : "Nearest camera"}</h2>` + mine.list.cameras.map((x, i) => cameraCard(x, i, mine.list, mine.got)).join("");
  at.querySelectorAll("[data-now]").forEach(b => b.onclick = () => getStill(mine, +b.dataset.now, "now"));
  at.querySelectorAll("[data-then]").forEach(b => b.onclick = () => getStill(mine, +b.dataset.then, "then"));  // a recorder may save it a moment later
  at.querySelectorAll("[data-live]").forEach(b => b.onclick = () => window.open(mine.list.cameras[+b.dataset.live].live, "_blank", "noopener"));
}
async function getStill(mine, i, moment) {
  const key = `${i} ${moment}`, had = mine.got[key] || {};
  mine.got[key] = {...had, why: "", waits: true};
  putCameras(mine);
  let next;
  try {
    const blob = await api(`${mine.at}/cameras/${encodeURIComponent(mine.list.cameras[i].name)}/${moment}`, {picture: true});
    next = {src: URL.createObjectURL(blob), at: Date.now()};
  } catch (e) { next = {why: e.message}; }  // an old picture under a failed look would pass for a new one
  if (had.src) URL.revokeObjectURL(had.src);
  if (looked !== mine) { if (next.src) URL.revokeObjectURL(next.src); return; }
  mine.got[key] = next;
  putCameras(mine);
}
async function drawCameras(id, of = "case") {
  const at = `/api/${of}/${encodeURIComponent(id)}`;
  if (looked.at === at && looked.list) return putCameras(looked);  // drawn again: nobody is asked twice for the same picture
  if (looked.at !== at) forgetStills();
  const mine = looked = {at, hash: location.hash, list: null, got: {}};
  let list;
  try { list = await api(`${at}/cameras`); }
  catch (e) {
    const place = document.getElementById("cameras");
    if (place && looked === mine) place.innerHTML = `<p class="err">Can't tell which camera ${of === "case" ? "is nearest" : "this is"}: ${esc(e.message)}</p>`;
    return;
  }
  if (looked !== mine) return;
  mine.list = list;
  putCameras(mine);
  list.cameras.forEach((x, i) => { if (x.then) getStill(mine, i, "then"); });
}
