/* Where a thing is (areed145/conn#347): a small drawing of what is around it, from GET /api/thing/<id>/spot. A tap on a shape opens that thing.
   Loaded before the page's own script, whose turn, api, esc, bare and ownedCard it uses. */
const SPOT_NAME = 52, SPOT_LETTER = 27;  // the height of a name, and about how wide a letter is, in the drawing's units
const acrossOf = m => { const miles = m / 1609.344; return miles >= .2 ? `${miles < 10 ? miles.toFixed(1) : Math.round(miles)} mi` : `${Math.round(m * 3.28084 / 10) * 10} ft`; };
function spotMiddle(s) {
  const all = s.lines.flat(), xs = all.map(p => p[0]), ys = all.map(p => p[1]);
  return s.is === "line" ? s.lines[0][s.lines[0].length >> 1] : [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
}
/* The name of the thing first, and then each that still has room. */
function spotNames(shapes, wide, high) {
  const taken = [], out = [];
  for (const s of [...shapes].reverse()) {
    const name = bare(s.name || ""), [x, y] = spotMiddle(s), w = name.length * SPOT_LETTER, from = y + (s.is === "area" ? SPOT_NAME / 3 : SPOT_NAME + 22);
    const at = Math.min(Math.max(x, w / 2 + 10), wide - w / 2 - 10), box = [at - w / 2, from - SPOT_NAME, at + w / 2, from + 10];
    const fits = name && x > 0 && x < wide && box[1] > 0 && box[3] < high && !taken.some(t => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1]);
    if (!fits) continue;
    taken.push(box);
    out.push(`<text x="${Math.round(at)}" y="${Math.round(from)}"${s.it ? ` class="it"` : ""}>${esc(name)}</text>`);
  }
  return out.join("");
}
function spotShape(s) {
  const of = s.is === "point" ? s.lines.map(([[x, y]]) => `<circle cx="${x}" cy="${y}" r="${s.it ? 22 : 13}"/>`).join("")
    : `<path d="${s.lines.map(l => "M" + l.map(p => p.join(" ")).join("L") + (s.is === "area" ? "Z" : "")).join("")}"/>`;
  const all = `<g class="${s.is}${s.it ? " it" : ""}"><title>${esc(bare(s.name || ""))}</title>${of}</g>`;
  return s.it ? all : `<a href="#/thing/${encodeURIComponent(s.id)}">${all}</a>`;
}
function spotCard(v) {
  const {shapes, wide, high, meters} = v.drawing, name = bare(v.name || "");
  return ownedCard("Where it is on the map", "lattice", `${v.at === v.id ? "" : `<p class="note">It is in ${esc(name)}, which is marked.</p>`}
    <svg class="spot" viewBox="0 0 ${wide} ${high}" role="img" aria-label="A drawing of what is around ${esc(name)}">${shapes.map(spotShape).join("")}${spotNames(shapes, wide, high)}</svg>
    <div class="row"><a href="/map#thing=${encodeURIComponent(v.at)}">Open the map</a><span class="label">${acrossOf(meters)} across, north is up</span></div>`);
}
let spotWas = {of: "", html: ""};
const spotPlace = of => `<div id="spot-of">${spotWas.of === of ? spotWas.html : ""}</div>`;  // at once when the page is drawn again
async function drawSpot(entity) {
  const here = turn, v = await api(`/api/thing/${encodeURIComponent(entity)}/spot`).catch(() => null);  // the page is as good without it
  const at = document.getElementById("spot-of");
  if (here !== turn || !at || !v) return;
  spotWas = {of: entity, html: v.drawing ? spotCard(v) : ""};
  if (at.innerHTML !== spotWas.html) at.innerHTML = spotWas.html;
}
