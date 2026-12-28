/* The map of a site (areed145/conn#251): where things are, what is wrong, what it reaches and what is being done about it, as GET
   /api/map joins them. The drawing is Leaflet's. Nothing outside is asked for a picture under it unless Conn's config names one for the
   project that is shown. A link can end in #case=<id> or #thing=<id>. */
const at = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const phone = matchMedia("(max-width: 760px)");

/* -- asking Conn. A sign-in is in a cookie this script can't read; without one, the token is the one the other pages keep. -- */
const session = fetch("/api/session").then(r => r.json()).catch(() => ({}));
async function api(path) {
  const {sign_in} = await session, token = sign_in ? "" : localStorage.getItem("conn-token") || "";
  const r = await fetch(ofProject(path), {redirect: "manual", headers: token ? {Authorization: "Bearer " + token} : {}})
    .catch(() => { throw new Error("Conn can't be reached. Check your connection"); });
  if (r.type === "opaqueredirect") { location.reload(); return new Promise(() => {}); }  // what signs people in before Conn does
  if (r.status === 401 && sign_in) { location.href = "/login?next=" + encodeURIComponent(location.pathname + location.hash); return new Promise(() => {}); }
  if (r.status === 401) { const t = prompt("Conn token"); if (t) { localStorage.setItem("conn-token", t); return api(path); } }
  if (!r.ok) throw new Error(await r.json().then(d => String(d.detail)).catch(() => `Conn answered ${r.status}`));
  return r.json();
}

/* -- what is so of a thing, the worst first: its mark, and the words for it. The same marks as in the terminal console. -- */
const STATES = {alarm: ["▲", "In alarm"], set_off: ["△", "In alarm, set off by something else"], reached: ["△", "Reached by the trouble"], hold: ["‖", "On hold"],
  no_news: ["?", "No news"], "": ["•", ""]};
const RANK = Object.fromEntries(Object.keys(STATES).map((s, i) => [s, i]));
const worst = states => states.reduce((a, b) => RANK[b] < RANK[a] ? b : a, "");
const short = name => String(name || "").split("/").pop();
const words = kind => { const s = String(kind || "thing").replaceAll("_", " "); return s[0].toUpperCase() + s.slice(1); };
const span = s => { s = Math.abs(s); return s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} d`; };
function due(t) {
  if (!t) return "";
  const left = (new Date(t) - Date.now()) / 1000;
  return left < 0 ? `<span class="no">${span(left)} late</span>` : `<span class="${left < 900 ? "late" : ""}">due in ${span(left)}</span>`;
}

let data = null, things = new Map(), inside = new Map(), picked = null, fitted = "", files = {}, looking = 0;
const hidden = new Set(JSON.parse(localStorage.getItem("conn-map-hidden") || "[]"));
const map = L.map("map", {preferCanvas: true, zoomControl: false, zoomSnap: .25, wheelPxPerZoomLevel: 90, maxZoom: 22});
map.setView([0, 0], 2);
map.attributionControl.setPrefix("");
L.control.scale({position: "bottomleft"}).addTo(map);
const under = L.layerGroup().addTo(map), shapes = L.layerGroup().addTo(map), marks = L.layerGroup().addTo(map);
let ground = null;

/* -- shapes -- */
const corners = (c, out = []) => { if (typeof c[0] === "number") out.push(L.latLng(c[1], c[0])); else c.forEach(x => corners(x, out)); return out; };
const boundsOf = ids => L.latLngBounds(ids.map(i => things.get(i)).filter(Boolean).flatMap(t => corners(t.geometry.coordinates)));
function middle(t) {  // a line's is on it, an area's in the middle of its bounds
  const all = corners(t.geometry.coordinates);
  if (!t.geometry.type.endsWith("LineString")) return L.latLngBounds(all).getCenter();
  return all.length % 2 ? all[(all.length - 1) / 2] : L.latLng((all[all.length / 2 - 1].lat + all[all.length / 2].lat) / 2, (all[all.length / 2 - 1].lng + all[all.length / 2].lng) / 2);
}
const isArea = t => t.geometry.type.endsWith("Polygon"), isLine = t => t.geometry.type.endsWith("LineString");
function descendants(id) { const out = []; for (const k of inside.get(id) || []) out.push(k, ...descendants(k)); return out; }
const ROOMY = 70;  // pixels an area needs before the things in it are drawn where they are
const onScreen = t => { const b = L.latLngBounds(corners(t.geometry.coordinates)), a = map.latLngToContainerPoint(b.getNorthWest()), z = map.latLngToContainerPoint(b.getSouthEast()); return Math.max(z.x - a.x, z.y - a.y); };

/* A mark that can be tapped, or reached with Tab and opened with Enter. */
function mark(where, cls, html, size, title, onPick, above = 0) {
  const m = L.marker(where, {icon: L.divIcon({className: cls, html: `<span>${html}</span>`, iconSize: [size, size], iconAnchor: [size / 2, size / 2]}), title, alt: title, keyboard: !!onPick, zIndexOffset: above});
  if (onPick) m.on("click", onPick).on("keypress", e => { if (e.originalEvent.key === "Enter") onPick(e); });
  return m.addTo(marks);
}

function draw() {
  if (!data) return;
  under.clearLayers(); shapes.clearLayers(); marks.clearLayers();
  const line = at("map").classList.contains("photo") ? "#ffffff" : css("--shape"), no = css("--no"), warn = css("--warn"), accent = css("--accent");
  const seen = t => !hidden.has("kind:" + t.properties.kind);
  data.layers.forEach((l, i) => { if (files[l.id] && !hidden.has("file:" + l.id)) drawFile(files[l.id], css(tint(i))); });

  // things too close together to tell apart are drawn as the place that they are in, with the worst that is so of them
  const shut = new Map();
  for (const [id, t] of things) if (!shut.has(id) && inside.has(id) && onScreen(t) < ROOMY) for (const k of descendants(id)) shut.set(k, id);
  const as = id => { let i = id; while (shut.has(i)) i = shut.get(i); return i; };
  const holds = new Map();
  for (const [k] of shut) holds.set(as(k), [...(holds.get(as(k)) || []), k]);
  const color = s => s === "alarm" || s === "set_off" ? no : s === "reached" || s === "hold" ? warn : line;

  if (!hidden.has("links")) {
    const done = new Set();
    for (const [a, b] of data.links) {
      const [x, y] = [as(a), as(b)], key = x + y;
      if (x === y || done.has(key) || !things.has(x) || !things.has(y) || !seen(things.get(x)) || !seen(things.get(y))) continue;
      done.add(key);
      L.polyline([middle(things.get(x)), middle(things.get(y))], {color: line, weight: 1, opacity: .5, dashArray: "2 5", interactive: false}).addTo(under);
    }
  }
  const c = data.cases.find(c => c.id === picked);
  if (c && c.at.length) {
    const from = as(c.at[0]);
    for (const to of new Set(c.reaches.map(as))) if (to !== from) L.polyline([middle(things.get(from)), middle(things.get(to))], {color: warn, weight: 2.5, opacity: .85, dashArray: "7 6", interactive: false}).addTo(under);
  }

  const names = [];
  for (const [id, t] of things) {
    if (shut.has(id) || !seen(t)) continue;
    const own = t.properties.state || "", within = holds.get(id) || [], state = worst([own, ...within.map(k => things.get(k).properties.state || "")]);
    const open = e => { L.DomEvent.stop(e); show(id); }, title = `${short(t.properties.name)}${STATES[state][1] ? ": " + STATES[state][1].toLowerCase() : ""}`;
    const small = isArea(t) && onScreen(t) < 26, ringed = id === picked;
    if (isLine(t) || (isArea(t) && !small)) {
      const style = {color: ringed ? accent : color(state), weight: isLine(t) ? 5 : 2, fillOpacity: state === "alarm" ? .22 : .08, opacity: .95};
      L.geoJSON(t, {style}).on("click", open).addTo(shapes);
      if (state) mark(middle(t), "mark " + state, STATES[state][0], 22, title, open, 100);
      names.push([RANK[state], t, isArea(t) && onScreen(t) >= ROOMY ? "top" : "middle"]);
    } else if (isArea(t) || within.length) {
      const sick = within.filter(k => things.get(k).properties.state).length;
      mark(middle(t), `square ${state}${ringed ? " picked" : ""}`, sick || (state ? STATES[state][0] : ""), 24, sick ? `${title}; ${sick} of the ${within.length} things in it` : title, open, 200 - RANK[state] * 20);
      names.push([RANK[state], t, "point"]);
    } else {
      if (state) mark(middle(t), "mark " + state, STATES[state][0], 24, title, open, 200 - RANK[state] * 20);
      else L.circleMarker(middle(t), {radius: 4.5, color: ringed ? accent : line, weight: ringed ? 3 : 1.5, fillColor: css("--surface"), fillOpacity: 1}).on("click", open).addTo(shapes);
      names.push([RANK[state], t, "point"]);
    }
  }
  const taken = drawCases(as);
  drawNames(names, taken);
}

/* A numbered spot for each open case, as in the list. Cases whose spots would overlap share one, which zooms in to part them. */
function drawCases(as) {
  const groups = [];
  for (const c of hidden.has("cases") ? [] : data.cases) {
    if (!c.at.length) continue;
    const where = middle(things.get(as(c.at[0]))), p = map.latLngToContainerPoint(where), near = groups.find(g => g.p.distanceTo(p) < 30);
    if (near) near.cases.push(c); else groups.push({where, p, cases: [c]});
  }
  return groups.map(g => {
    const one = g.cases.length === 1, c = g.cases.find(c => c.id === picked) || g.cases[0];
    const calm = !g.cases.some(c => ["urgent", "high"].includes(c.priority)) && g.cases.every(c => c.aside);
    const pick = e => { L.DomEvent.stop(e); if (!one && map.getZoom() < 17) map.fitBounds(boundsOf(g.cases.flatMap(c => c.at)).pad(.3), room({maxZoom: map.getZoom() + 3})); choose(c.id, false); };
    // beside what it is about, so that the thing's own mark can be tapped too
    const m = mark(map.containerPointToLatLng(g.p.add([17, -17])), `spot${g.cases.some(c => c.id === picked) ? " picked" : ""}${calm ? " calmer" : ""}`,
      one ? c.n : `${g.cases[0].n}+${g.cases.length - 1}`, one ? 28 : 36, one ? `Case ${c.n}: ${c.title}` : `${g.cases.length} cases: ${g.cases.map(c => c.title).join("; ")}`, pick, 1000);
    return {x: g.p.x + 1, y: g.p.y - 33, w: 36, h: 32, m};
  });
}

/* Names where there is room, what is wrong first. The rest say theirs when they are pointed at or tapped. */
function drawNames(names, taken) {
  const size = map.getSize(), hit = b => taken.some(t => b.x < t.x + t.w && t.x < b.x + b.w && b.y < t.y + t.h && t.y < b.y + b.h);
  const points = names.filter(n => n[2] === "point").map(n => map.latLngToContainerPoint(middle(n[1])));
  const most = phone.matches ? 30 : 90;
  let n = 0;
  for (const [rank, t, how] of names.sort((a, b) => a[0] - b[0] || (inside.get(b[1].id) || []).length - (inside.get(a[1].id) || []).length)) {
    if (n >= most) break;
    const text = short(t.properties.name), w = text.length * 7 + 6, h = 15;
    let p = map.latLngToContainerPoint(middle(t));
    if (how === "top") p = map.latLngToContainerPoint(L.latLngBounds(corners(t.geometry.coordinates)).getNorthWest()).add([w / 2, -9]);
    if (p.x < 0 || p.y < 0 || p.x > size.x || p.y > size.y) continue;
    const tries = how === "top" ? [[0, 0]] : how === "middle" ? [[0, -14], [0, 14]] : [[0, 20], [-w / 2 - 14, 0], [0, -20], [w / 2 + 14, 0]];
    const spot = tries.map(([x, y]) => ({x: p.x + x - w / 2, y: p.y + y - h / 2, w, h})).find(b => !hit(b) && !points.some(q => q !== p && q.x > b.x - 6 && q.x < b.x + w + 6 && q.y > b.y - 5 && q.y < b.y + h + 5));
    if (!spot) continue;
    taken.push(spot); n++;
    L.marker(map.containerPointToLatLng([spot.x + w / 2, spot.y + h / 2]), {icon: L.divIcon({className: `name${rank < RANK[""] ? " loud" : ""}`, html: `<span>${esc(text)}</span>`, iconSize: [w, h]}), interactive: false, keyboard: false}).addTo(marks);
  }
}

/* What a map file holds that isn't a thing: roads, pipelines, lease lines. Dossier says where in the file each came from. */
const tint = i => `--file-${i % 4 + 1}`;  // each file a color of its own; red and amber are only for what is wrong
function drawFile(file, color) {
  L.geoJSON(file, {style: f => ({color, weight: f.geometry.type.endsWith("Polygon") ? 1.5 : 2.5, opacity: .75, fillOpacity: .03, dashArray: f.geometry.type.endsWith("Polygon") ? "6 5" : null}),
    pointToLayer: (f, p) => L.circleMarker(p, {radius: 3, color, weight: 1}),
    onEachFeature: (f, l) => l.on("click", e => {
      L.DomEvent.stop(e);
      const p = f.properties || {}, rows = Object.entries(p).filter(([k, v]) => v !== null && v !== "" && typeof v !== "object" && !["fact_id", "entity", "name", "cite"].includes(k));
      pop(e.latlng, `<b>${esc(p.name || "Not a thing in Lattice")}</b>${rows.map(([k, v]) => `<div>${esc(words(k))}: ${esc(v)}</div>`).join("")}${p.cite ? `<div class="late">${esc(p.cite)}</div>` : ""}`);
    })}).addTo(under);
}

/* -- what moves: what a sensor sees now, such as aircraft (areed145/conn#254). None of it is a thing in Lattice, and Conn knows no kind
   of it: the mark points where heading_deg says, and a tap shows the rest as the sensor sent it. -- */
const nameOf = s => things.has(s.id) ? things.get(s.id).properties.name : s.name;
let sensors = [], moving = new Map(), shownOne = null;
const tails = new Map(), movers = L.layerGroup().addTo(map), STAY = 5;  // seconds that another sensor must be better by
/* One entry for each thing that is seen. Sensors that give the same address see the same one, and the freshest is drawn; the one that was
   drawn last stays unless another is clearly fresher, so that a mark doesn't hop between two sensors that differ a little. */
function joined(sensors, had, stay) {
  const found = new Map();
  for (const s of sensors) for (const f of s.features) {
    const p = f.properties || {}, key = p.address ? "address:" + p.address : `${s.id}/${p.track}`, seen = Number(p.seen_s) || 0;
    if (!found.has(key)) found.set(key, []);
    found.get(key).push({key, id: s.id, sensor: s.called || s.name, old: s.quality !== "good", seen, p, at: f.geometry.coordinates});
  }
  const out = new Map();
  for (const [key, all] of found) {
    const rank = x => (x.old ? 1e6 : 0) + x.seen, best = all.reduce((a, b) => rank(b) < rank(a) ? b : a), last = all.find(x => had.get(key) && x.id === had.get(key).id);
    out.set(key, {...(last && rank(last) <= rank(best) + stay ? last : best), by: all.map(x => x.sensor)});
  }
  return out;
}
const UNITS = {ft: "ft", kt: "kt", fpm: "ft/min", deg: "°", s: "s", m: "m", mps: "m/s", kmh: "km/h", mph: "mph"};
function said(k, v) {  // altitude_ft: 1200 is Altitude: 1,200 ft
  const at = k.lastIndexOf("_"), unit = at > 0 && UNITS[k.slice(at + 1)], n = typeof v === "number" ? v.toLocaleString() : v === true ? "yes" : v === false ? "no" : v;
  return `${esc(words(unit ? k.slice(0, at) : k))}: ${esc(n)}${unit ? (unit === "°" ? "" : " ") + unit : ""}`;
}
const about = m => `<b>${esc(m.p.label || m.p.track)}</b>` + Object.entries(m.p).filter(([k, v]) => v !== null && typeof v !== "object" && !["label", "track", "seen_s"].includes(k)).map(([k, v]) => `<div>${said(k, v)}</div>`).join("") +
  `<div class="${m.old ? "late" : ""}">Seen by ${esc(m.by.map(short).join(" and "))}${m.old ? ", which is late" : ""}</div>`;
function drawMoving() {
  movers.clearLayers();
  const line = css("--move"), named = [];
  for (const m of moving.values()) {
    const where = L.latLng(m.at[1], m.at[0]), tail = tails.get(m.key) || [], turn = Number(m.p.heading_deg), name = m.p.label || "";
    const p = map.latLngToContainerPoint(where), room = !named.some(q => Math.abs(q.y - p.y) < 13 && Math.abs(q.x - p.x) < 80);  // else its name is on its mark
    if (name && room) named.push(p);
    if (tail.length > 1) L.polyline(tail, {color: line, weight: 1.5, opacity: m.old ? .2 : .5, interactive: false}).addTo(movers);
    const shape = Number.isFinite(turn) && m.p.heading_deg != null ? `<svg viewBox="-10 -10 20 20" style="transform: rotate(${turn}deg)"><path d="M0-8 6 7 0 4-6 7Z"/></svg>` : `<svg viewBox="-10 -10 20 20"><circle r="4.5"/></svg>`;
    const title = name || String(m.p.track), open = e => { L.DomEvent.stop(e); pop(where, about(m)); shownOne = m.key; };
    L.marker(where, {icon: L.divIcon({className: "mover" + (m.old ? " old" : ""), html: shape + (name && room ? `<span>${esc(name)}</span>` : ""), iconSize: [24, 24], iconAnchor: [12, 12]}), title, alt: title, zIndexOffset: 1500})
      .on("click", open).on("keypress", e => { if (e.originalEvent.key === "Enter") open(e); }).addTo(movers);
  }
}
function putMoving() {
  moving = joined(sensors.filter(s => !hidden.has("sensor:" + s.id)), moving, STAY);
  for (const [key, m] of moving) {
    const tail = tails.get(key) || [], last = tail.at(-1), here = L.latLng(m.at[1], m.at[0]);
    if (!last || !last.equals(here)) tails.set(key, [...tail, here].slice(-15));
  }
  for (const key of tails.keys()) if (!moving.has(key)) tails.delete(key);
  if (shownOne && !moving.has(shownOne)) map.closePopup();
  else if (shownOne && onePop) onePop.setLatLng(tails.get(shownOne).at(-1)).setContent(`<div class="pop">${about(moving.get(shownOne))}</div>`);  // it goes along
  drawMoving();
}
async function sweep() {
  const mine = looking;
  let got;
  try { got = (await api("/api/map/moving")).sensors; } catch { got = sensors.map(s => ({...s, quality: "uncertain"})); }  // what there was, as late
  if (mine !== looking || !data) return;
  const change = got.map(s => s.id + s.features.length).join() !== sensors.map(s => s.id + s.features.length).join();
  sensors = got.map(s => ({...s, called: nameOf(s)}));
  if (change) chips();
  putMoving();
}

/* -- one thing or one case -- */
let onePop = null;
map.on("popupclose", () => { shownOne = onePop = null; });
const clear = () => at("top").getBoundingClientRect().bottom + 16;  // how far down the panel at the top reaches
function pop(where, html) { onePop = L.popup({maxWidth: 300, autoPanPaddingTopLeft: [20, clear()], autoPanPaddingBottomRight: phone.matches ? [20, innerHeight * .44] : [450, 20]}).setLatLng(where).setContent(`<div class="pop">${html}</div>`); onePop.openOn(map); }
function show(id) {
  const t = things.get(id), p = t.properties, on = data.cases.filter(c => c.at.includes(id)), by = data.cases.filter(c => c.reaches.includes(id));
  const kids = descendants(id), sick = kids.filter(k => things.get(k).properties.state);
  pop(middle(t), `<b>${esc(short(p.name))}</b><div>${esc(words(p.kind))}${p.in && things.has(p.in) ? ` in ${esc(short(things.get(p.in).properties.name))}` : ""}</div>` +
    (p.state ? `<div class="${["alarm", "set_off"].includes(p.state) ? "no" : "late"}">${STATES[p.state][0]} ${STATES[p.state][1]}</div>` : "") +
    (sick.length ? `<div>${sick.length} of the ${kids.length} things in it have something wrong</div>` : "") +
    on.map(c => `<div><a href="/m/#/case/${encodeURIComponent(c.id)}">Case ${c.n}: ${esc(c.title)}</a></div>`).join("") +
    (by.length ? `<div>Reached by case ${by.map(c => c.n).join(", ")}</div>` : "") + `<div><a href="/m/#/thing/${encodeURIComponent(id)}">What it says, and what to ask of it</a></div>`);
}
/* What a fit keeps clear of: the panels that lie over the map. */
function room(more) {
  const [left, right] = phone.matches ? [64, 60] : [40, 460], high = map.getSize().y;
  let top = clear() + 10, bottom = phone.matches ? innerHeight * .42 + 30 : 40;
  const over = Math.max(0, top + bottom + 160 - high), cut = Math.min(over, bottom - 20);  // a low screen with its layers open has no room left between them
  bottom -= cut; top = Math.max(10, top - (over - cut));
  return {paddingTopLeft: [left, top], paddingBottomRight: [right, bottom], maxZoom: 17, ...more};
}
function choose(id, move = true) {
  picked = picked === id && move ? null : id;
  history.replaceState(null, "", picked ? "#case=" + encodeURIComponent(picked) : location.pathname);
  const c = data.cases.find(c => c.id === picked);
  map.closePopup();
  if (c && move) { const b = boundsOf([...c.at, ...c.reaches]); if (b.isValid()) map.fitBounds(b, room()); }
  list(); draw();
}
function whole() { const b = boundsOf([...things.keys()]); if (b.isValid()) map.fitBounds(b, room()); }

/* -- the list -- */
function list() {
  const cases = data.cases.map(c => {
    const s = c.next, who = s ? s.who ? `<span class="who">${esc(s.who)} has it</span>` : `<span class="late">${s.queue ? `waits for ${esc(s.queue)}` : "nobody has it"}</span>` : "";
    const facts = [who, due(s && s.due || c.due), c.loss ? `<span>losing ${Number(c.loss.value).toLocaleString()} ${esc(c.loss.unit)}</span>` : "", c.reached ? `<span>reaches ${c.reached} thing${c.reached > 1 ? "s" : ""}</span>` : "",
      c.at.length ? "" : `<span>no place on the map</span>`, c.no_news_since ? `<span class="late">no news</span>` : ""].filter(Boolean);
    return `<button class="item" data-case="${esc(c.id)}" aria-current="${c.id === picked}"><span class="badge${c.aside ? " quiet" : ""}">${c.n}</span><b>${esc(c.title)}</b>${s ? `<span class="more">${esc(s.title)}</span>` : ""}<span class="more">${facts.join("")}</span></button>` +
      (c.id === picked ? `<div class="open picked"><a href="/m/#/case/${encodeURIComponent(c.id)}">Open the case</a></div>` : "");
  });
  const other = [...data.alerts.map(a => ["▲", a.title, a.reading, a.at]), ...data.holds.map(h => ["‖", h.what, h.by ? `on hold by ${h.by}` : "on hold", h.at])]
    .map(([m, title, more, where]) => `<button class="item" data-at="${esc(where[0] || "")}"><span class="badge quiet">${m}</span><b>${esc(title)}</b>${more ? `<span class="more">${esc(more)}</span>` : ""}</button>`);
  const missing = Object.entries(data.errors).map(([piece, why]) => `<p class="note err">${esc(words(piece))}'s part is missing: ${esc(why)}</p>`).join("");
  at("list").innerHTML = missing + (cases.length ? `<h2>${cases.length} open case${cases.length > 1 ? "s" : ""}</h2>${cases.join("")}` : `<h2>Open cases</h2><p class="note">None. ${data.features.length ? "Nothing here needs you." : ""}</p>`) +
    (other.length ? `<h2>Also</h2>${other.join("")}` : "") + (data.problems.length ? `<p class="note">${data.problems.length} place${data.problems.length > 1 ? "s" : ""} in Lattice can't be read: ${esc(data.problems.slice(0, 3).map(p => `${short(p.name)} (${p.why})`).join("; "))}</p>` : "");
}
at("list").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.case) return choose(b.dataset.case);
  if (things.has(b.dataset.at)) { map.fitBounds(boundsOf([b.dataset.at]), room({maxZoom: Math.max(map.getZoom(), 15)})); show(b.dataset.at); }
});

/* -- the layers -- */
const stroke = color => `<svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="var(${color})" stroke-width="3"/></svg>`;
const sample = {line: stroke("--shape"),
  dash: `<svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="var(--shape)" stroke-width="2" stroke-dasharray="3 3"/></svg>`,
  area: `<svg width="12" height="12" aria-hidden="true"><rect x="1" y="1" width="10" height="10" rx="2" fill="none" stroke="var(--shape)" stroke-width="2"/></svg>`,
  point: `<svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3.8" fill="none" stroke="var(--shape)" stroke-width="1.8"/></svg>`,
  spot: `<svg width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="7" fill="var(--no)"/></svg>`};
function chips() {
  const kinds = new Map();
  for (const t of things.values()) { const k = kinds.get(t.properties.kind) || {n: 0, as: isArea(t) ? "area" : isLine(t) ? "line" : "point"}; k.n++; kinds.set(t.properties.kind, k); }
  const all = [["cases", "Open cases", data.cases.filter(c => c.at.length).length, "spot"], ["links", "What depends on what", null, "dash"],
    ...[...kinds].sort((a, b) => b[1].n - a[1].n).map(([k, v]) => ["kind:" + k, words(k), v.n, v.as]), ...sensors.map(s => ["sensor:" + s.id, "Seen by " + short(nameOf(s)), s.features.length, "--move"]), ...data.layers.map((l, i) => ["file:" + l.id, l.name, l.features, tint(i)])];
  at("layers").innerHTML = all.map(([key, name, n, as]) => `<button class="chip" data-layer="${esc(key)}" aria-pressed="${!hidden.has(key)}">${sample[as] || stroke(as)}${esc(name)}${n === null ? "" : ` <span class="n">${n}</span>`}</button>`).join("");
}
at("layers").addEventListener("click", e => {
  const b = e.target.closest("[data-layer]"); if (!b) return;
  hidden.has(b.dataset.layer) ? hidden.delete(b.dataset.layer) : hidden.add(b.dataset.layer);
  localStorage.setItem("conn-map-hidden", JSON.stringify([...hidden]));
  b.setAttribute("aria-pressed", !hidden.has(b.dataset.layer)); draw();
  if (b.dataset.layer.startsWith("sensor:")) putMoving();
});
at("show-layers").addEventListener("click", () => at("show-layers").setAttribute("aria-expanded", at("layers").classList.toggle("on")));

/* -- the background: only what the config allows for this project, and none until one is allowed -- */
const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; };
const failed = new Set();  // the backgrounds that gave no picture since the page opened
function grounds() {
  const some = data.backgrounds, wanted = localStorage.getItem("conn-map-ground"), works = some.filter(g => !failed.has(g.name));
  const name = wanted === "" ? "" : (works.find(g => g.name === wanted) || works[0] || some.find(g => g.name === wanted) || some[0] || {name: ""}).name;
  at("grounds").hidden = !some.length;
  at("grounds").innerHTML = some.length ? [...some.map(g => g.name), ""].map(x => `<button data-ground="${esc(x)}" aria-pressed="${x === name}">${esc(x || "Plain")}</button>`).join("") : "";
  const g = some.find(g => g.name === name), was = at("map").classList.contains("photo"), photo = !!(g && g.photo);
  at("map").classList.toggle("photo", photo);
  if (was !== photo) draw();  // lines are lighter over a photo
  if ((ground && ground.key) === (g && g.url)) return;
  if (ground) ground.remove();
  ground = null;
  if (!g) return;
  ground = L.tileLayer(g.url, {subdomains: g.hosts || [], maxZoom: 22, maxNativeZoom: g.max_zoom, attribution: /^https?:/.test(g.link || "") ? `<a href="${esc(g.link)}" target="_blank" rel="noopener">${esc(g.attribution)}</a>` : esc(g.attribution), className: g.photo ? "photo-ground" : isDark() ? "dark-ground" : ""});
  ground.key = g.url; ground.called = g.name;
  const mine = ground, instead = some.find(x => x !== g && !failed.has(x.name));
  let came = false, missed = 0;
  ground.on("tileload", () => { if (mine === ground) { came = true; missed = 0; } }).on("tileerror", () => {
    if (mine !== ground || ++missed < (came ? 12 : 3)) return;  // in a row: one that is missing isn't a service that is away
    failed.add(g.name);
    if (instead) grounds();
    says();
  }).addTo(map);
}
at("grounds").addEventListener("click", e => { const b = e.target.closest("[data-ground]"); if (b) { localStorage.setItem("conn-map-ground", b.dataset.ground); failed.clear(); says(); grounds(); } });

let note = "";
function says(text = "") {
  note = text;
  const quiet = data ? data.quiet.map(q => `<span class="no">No news from ${esc(q.site)}${q.since ? ` since ${esc(new Date(q.since).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}))}` : ""}, so this may have changed.</span>`) : [];
  const away = data ? data.backgrounds.filter(g => failed.has(g.name)).map(g => `<span class="late">${esc(g.name)} doesn't load${ground && !failed.has(ground.called) ? `, so this is ${esc(ground.called)}` : ""}.</span>`) : [];
  at("says").innerHTML = [...quiet, ...away, note && `<span class="late">${esc(note)}</span>`, data && !data.features.length ? "Nothing here has a place yet. Lattice keeps them." : ""].filter(Boolean).join(" ");
}

/* -- reading: one at a time for a project, since a busy site asks for the next before a slow answer is here -- */
let reading = null, once_more = false;
async function read() {
  if (reading) { once_more = true; return; }
  const turn = reading = {};
  try { await readIt(); } finally {
    if (reading === turn) reading = null;
    if (once_more && !reading) { once_more = false; setTimeout(read, 1000); }
  }
}
/* Another project: nothing of the last one stays, not on the map either, whatever the answer is and however long it takes. */
function another() {
  looking++; reading = null; once_more = false;
  data = picked = null; fitted = ""; things = new Map(); inside = new Map(); files = {}; sensors = [];
  moving.clear(); tails.clear();
  for (const layer of [under, shapes, marks, movers]) layer.clearLayers();
  map.closePopup(); at("layers").innerHTML = ""; note = ""; says();
  at("list").innerHTML = `<p class="note">Loading…</p>`;
  read();
}
async function readIt() {
  const mine = ++looking;
  await projectsFirst();
  let got;
  try { got = await api("/api/map"); } catch (e) {
    if (mine === looking) { if (data) says(e.message); else at("list").innerHTML = `<p class="note err">${esc(e.message)}</p>`; }
    return;
  }
  if (mine !== looking) return;  // another project was picked meanwhile
  data = got;
  things = new Map(data.features.map(f => [f.id, f])); inside = new Map();
  for (const [id, t] of things) if (things.has(t.properties.in)) inside.set(t.properties.in, [...(inside.get(t.properties.in) || []), id]);
  if (picked && !data.cases.some(c => c.id === picked)) picked = null;
  says(); chips(); list(); grounds();
  const key = String(data.project);
  if (!things.size) { if (fitted !== "none") { fitted = "none"; map.setView([0, 0], 2); } }
  else if (fitted !== key) { fitted = key; files = {}; whole(); land(); }  // a person's own pan and zoom stay after that
  draw();
  sweep();
  for (const l of data.layers) if (!files[l.id]) api("/api/map/layers/" + encodeURIComponent(l.id)).then(f => { files[l.id] = f; draw(); }).catch(e => says(e.message));
}
function land() {  // where a link lands
  const [, what, id] = /^#(case|thing)=(.+)$/.exec(location.hash) || [];
  if (what === "case" && data.cases.some(c => c.id === decodeURIComponent(id))) { picked = null; choose(decodeURIComponent(id)); }
  if (what === "thing" && things.has(decodeURIComponent(id))) { map.fitBounds(boundsOf([decodeURIComponent(id)]), room({maxZoom: 16})); show(decodeURIComponent(id)); }
}
async function follow() {  // Conn says when something changed; without that, the timer does
  const {sign_in} = await session, token = sign_in ? "" : localStorage.getItem("conn-token");
  if (token) return;  // an EventSource can't send one
  let soon = 0;
  new EventSource("/api/live").onmessage = e => { const m = JSON.parse(e.data); if (m.type === "refresh" && !document.hidden) { clearTimeout(soon); soon = setTimeout(read, 800); } };
}

map.on("zoomend resize", () => { draw(); drawMoving(); }); map.on("moveend", () => { if (data) draw(); });
phone.addEventListener("change", draw);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (ground) { ground.remove(); ground = null; } if (data) grounds(); draw(); });
at("in").onclick = () => map.zoomIn(1); at("out").onclick = () => map.zoomOut(1);
at("fit").onclick = () => { picked = null; map.closePopup(); whole(); if (data) { list(); draw(); } };
let me = null;
at("locate").onclick = () => {  // the browser says it to this page alone; Conn isn't told
  if (!navigator.geolocation) return says("This browser doesn't say where it is.");
  navigator.geolocation.getCurrentPosition(({coords}) => {
    const here = L.latLng(coords.latitude, coords.longitude);
    if (me) me.remove();
    me = L.layerGroup([L.circle(here, {radius: coords.accuracy, color: css("--accent"), weight: 1, fillOpacity: .1}), L.circleMarker(here, {radius: 7, color: css("--surface"), weight: 3, fillColor: css("--accent"), fillOpacity: 1})]).addTo(map);
    map.setView(here, Math.max(map.getZoom(), 15));
  }, e => says(e.code === 1 ? "This page isn't allowed to know where you are." : "Where you are couldn't be found."), {enableHighAccuracy: true, timeout: 10000});
};
document.addEventListener("keydown", e => {
  if (e.target.matches("input, select, textarea") || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "f") at("fit").click();
  if (e.key === "Escape" && data && picked) choose(picked);
  if (/^[1-9]$/.test(e.key) && data && data.cases[e.key - 1]) choose(data.cases[e.key - 1].id);
});
pickProjects(another);
read(); follow();
setInterval(() => { if (!document.hidden) read(); }, 30000);
setInterval(() => { if (!document.hidden && data && sensors.length) sweep(); }, 5000);
