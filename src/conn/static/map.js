/* The first page of Conn on the web (areed145/conn#251, areed145/relay#731): the map of a site, with where things are, what is wrong,
   what it reaches, who has it and who is out there, as GET /api/map joins them. Over it lie the main figures, which also pick what is
   shown, and what needs the viewer. The drawing is Leaflet's. Nothing outside is asked for a picture under it unless Conn's config names one for the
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

/* -- the two panels, which fold. This device keeps how a person left them. On a phone both start folded. -- */
const FOLDS = "conn-map-folds";
const folds = () => { try { return JSON.parse(localStorage.getItem(FOLDS)) || {}; } catch { return {}; } };
const foldKey = name => name + (phone.matches ? "-phone" : "");
const opened = {};  // by a tap on the map, until the page is left
let many = false;  // a long list of layers would cover the map, so it starts folded
const isOpen = name => opened[name] ?? folds()[foldKey(name)] ?? !(phone.matches || name === "layers" && many);
function setFolds() {
  for (const [name, button] of [["layers", "show-layers"], ["needs", "needs-head"]]) {
    at(name).hidden = !isOpen(name); at(button).setAttribute("aria-expanded", isOpen(name));
  }
  document.body.classList.toggle("needs-shut", !isOpen("needs"));
}
function fold(name) {
  const open = !isOpen(name);
  delete opened[name]; localStorage.setItem(FOLDS, JSON.stringify({...folds(), [foldKey(name)]: open})); setFolds();
}
function unfold(name) { if (!isOpen(name)) { opened[name] = true; setFolds(); } }

let data = null, things = new Map(), inside = new Map(), picked = null, fitted = "", files = {}, looking = 0;
let place = null, only = "open", yours = null, loose = [], known = null, fresh = new Map(), long = new Set();
const hidden = new Set(JSON.parse(localStorage.getItem("conn-map-hidden") || "[]"));
const map = L.map("map", {preferCanvas: true, zoomControl: false, zoomSnap: .25, wheelPxPerZoomLevel: 90, maxZoom: 22});
map.setView([0, 0], 2);
map.attributionControl.setPrefix("");
L.control.scale({position: "bottomleft"}).addTo(map);
const under = L.layerGroup().addTo(map), shapes = L.layerGroup().addTo(map), marks = L.layerGroup().addTo(map), rings = L.layerGroup().addTo(map);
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
/* Whether the first lies on the second here, or so near that their marks would meet. What is far from the place it is in is never folded into it. */
function beside(a, b) {
  const [p, q] = [a, b].map(t => L.bounds(corners(t.geometry.coordinates).map(c => map.latLngToContainerPoint(c))));
  return p.min.x > q.min.x - 24 && p.min.y > q.min.y - 24 && p.max.x < q.max.x + 24 && p.max.y < q.max.y + 24;
}
const ROOMY = 70;  // pixels an area needs before the things in it are drawn where they are
const onScreen = t => { const b = L.latLngBounds(corners(t.geometry.coordinates)), a = map.latLngToContainerPoint(b.getNorthWest()), z = map.latLngToContainerPoint(b.getSouthEast()); return Math.max(z.x - a.x, z.y - a.y); };

/* What a tap means. A finger covers far more than a dot, so the closest that is drawn within reach of it is meant, also by its name. An area
   that the tap is in gives way to what lies near the tap in it, the more so the larger it is, and the smallest of several is meant. */
const reachOf = e => (e.pointerType ? e.pointerType !== "mouse" : matchMedia("(pointer: coarse)").matches) ? 24 : 6;  // pixels
function nearest(p, targets, reach) {
  const far = (a, b) => {  // from p to the line from a to b
    const dx = b.x - a.x, dy = b.y - a.y, long = dx * dx + dy * dy, t = long ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / long)) : 0;
    return Math.hypot(a.x + t * dx - p.x, a.y + t * dy - p.y);
  };
  const edge = path => path.length === 1 ? far(path[0], path[0]) : Math.min(...path.slice(1).map((b, i) => far(path[i], b)));
  const around = path => path.reduce((odd, b, i) => { const a = path.at(i - 1); return (a.y > p.y) !== (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x ? !odd : odd; }, false);
  let best = null, least = Infinity, size = Infinity;
  for (const t of targets) {
    const xs = t.paths.flat().map(q => q.x), ys = t.paths.flat().map(q => q.y), wide = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
    const within = t.as === "area" && t.paths.filter(around).length % 2 === 1, d = within ? 0 : Math.min(...t.paths.map(edge)) - (t.radius || 0);
    if (d > reach) continue;
    const score = within ? Math.min(reach, wide / 4) : t.as === "area" ? reach + d : t.as === "point" ? d - 8 : d;
    if (score < least || score === least && wide < size) [best, least, size] = [t, score, wide];
  }
  return best;
}
const onPaper = (c, out = []) => {  // the paths of a geometry, in pixels
  if (typeof c[0] === "number") out.push([map.latLngToContainerPoint([c[1], c[0]])]);
  else if (typeof c[0]?.[0] === "number") out.push(c.map(x => map.latLngToContainerPoint([x[1], x[0]])));
  else c.forEach(x => onPaper(x, out));
  return out;
};
const sortOf = g => g.type.endsWith("Polygon") ? "area" : g.type.endsWith("LineString") ? "line" : "point";
let drawn = [], labels = [];  // what can be tapped: each thing as it is drawn, and its name
function tapped(e) {
  if (!data) return;
  const p = e.containerPoint, reach = reachOf(e.originalEvent);
  const name = labels.map(({id, x, y, w, h}) => ({id, as: "area", paths: [[{x, y}, {x: x + w, y}, {x: x + w, y: y + h}, {x, y: y + h}]]}));
  const hit = nearest(p, [...drawn.map(({id, mark}) => {
    const t = things.get(id);
    return mark ? {id, as: "point", radius: mark, paths: [[map.latLngToContainerPoint(middle(t))]]} : {id, as: sortOf(t.geometry), paths: onPaper(t.geometry.coordinates)};
  }), ...name], reach);
  if (hit) return show(hit.id);
  const shape = nearest(p, data.layers.filter(l => files[l.id] && !hidden.has("file:" + l.id))
    .flatMap(l => files[l.id].features.filter(f => f.geometry?.coordinates?.length && ownShape(f)).map(f => ({l, f, as: sortOf(f.geometry), paths: onPaper(f.geometry.coordinates)}))), reach);
  if (shape) pop(e.latlng, aboutShape(shape.f.properties || {}, shape.l));
}
map.on("click", tapped);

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
  drawn = []; labels = [];
  const seen = t => !hidden.has("kind:" + t.properties.kind);
  data.layers.forEach((l, i) => { if (files[l.id] && !hidden.has("file:" + l.id)) drawFile(files[l.id], css(tint(i))); });

  // things too close together to tell apart are drawn as the place that they are in, with the worst that is so of them
  const shut = new Map();
  for (const [id, t] of things) if (!shut.has(id) && inside.has(id) && onScreen(t) < ROOMY) for (const k of descendants(id)) if (beside(things.get(k), t)) shut.set(k, id);
  const as = id => { let i = id; while (shut.has(i)) i = shut.get(i); return i; };
  const holds = new Map();
  for (const [k] of shut) holds.set(as(k), [...(holds.get(as(k)) || []), k]);
  const color = s => s === "alarm" || s === "set_off" ? no : s === "reached" || s === "hold" ? warn : line;

  const c = shown().find(c => c.id === picked);
  if (!hidden.has("links")) {
    // on a phone they would cover the map, so only those of what is picked are there
    const done = new Set(), of = phone.matches && new Set([...(place ? [place, ...descendants(place)] : []), ...(c ? c.at : [])].map(as));
    for (const [a, b] of data.links) {
      const [x, y] = [as(a), as(b)], key = x + y;
      if (x === y || done.has(key) || !things.has(x) || !things.has(y) || !seen(things.get(x)) || !seen(things.get(y)) || of && !of.has(x) && !of.has(y)) continue;
      done.add(key);
      L.polyline([middle(things.get(x)), middle(things.get(y))], {color: line, weight: 1, opacity: .5, dashArray: "2 5", interactive: false}).addTo(under);
    }
  }
  if (c && c.at.length) {
    const from = as(c.at[0]);
    for (const to of new Set(c.reaches.map(as))) if (to !== from) L.polyline([middle(things.get(from)), middle(things.get(to))], {color: warn, weight: 2.5, opacity: .85, dashArray: "7 6", interactive: false}).addTo(under);
  }

  const names = [];
  for (const [id, t] of things) {
    if (shut.has(id) || !seen(t)) continue;
    const own = t.properties.state || "", within = holds.get(id) || [], state = worst([own, ...within.map(k => things.get(k).properties.state || "")]);
    const open = e => { L.DomEvent.stop(e); show(id); }, title = `${short(t.properties.name)}${STATES[state][1] ? ": " + STATES[state][1].toLowerCase() : ""}`;
    const small = isArea(t) && onScreen(t) < 26, ringed = id === place;
    if (isLine(t) || (isArea(t) && !small)) {
      const style = {color: ringed ? accent : color(state), weight: isLine(t) ? 5 : 2, fillOpacity: state === "alarm" ? .22 : .08, opacity: .95};
      L.geoJSON(t, {style}).addTo(shapes);
      drawn.push({id});
      if (state) mark(middle(t), "mark " + state, STATES[state][0], 22, title, open, 100);
      names.push([RANK[state], t, isArea(t) && onScreen(t) >= ROOMY ? "top" : "middle"]);
    } else if (isArea(t) || within.length) {
      const sick = within.filter(k => things.get(k).properties.state).length;
      mark(middle(t), `square ${state}${ringed ? " picked" : ""}`, sick || (state ? STATES[state][0] : ""), 24, sick ? `${title}; ${sick} of the ${within.length} things in it` : title, open, 200 - RANK[state] * 20);
      drawn.push({id, mark: 12});
      names.push([RANK[state], t, "point"]);
    } else {
      if (state) mark(middle(t), "mark " + state, STATES[state][0], 24, title, open, 200 - RANK[state] * 20);
      else L.circleMarker(middle(t), {radius: 4.5, color: ringed ? accent : line, weight: ringed ? 3 : 1.5, fillColor: css("--surface"), fillOpacity: 1}).addTo(shapes);
      drawn.push({id, mark: state ? 12 : 4.5});
      names.push([RANK[state], t, "point"]);
    }
  }
  const taken = [...drawCases(as), ...drawPeople(as)];
  drawNames(names, taken);
}

/* A numbered spot for each open case, as in the list. Cases whose spots would overlap share one with how many they are, larger for more,
   which zooms in to part them. Its color is the most urgent one's, and a clock says that one of them is late. */
const URGENCY = {urgent: 0, high: 0, normal: 1, low: 2};
const band = c => ["", " calmer", " low"][URGENCY[c.priority] ?? 1];
function drawCases(as) {
  const groups = [];
  for (const c of hidden.has("cases") ? [] : shown()) {
    if (!c.at.length) continue;
    const where = middle(things.get(as(c.at[0]))), p = map.latLngToContainerPoint(where), near = groups.find(g => g.p.distanceTo(p) < 34);
    if (near) near.cases.push(c); else groups.push({where, p, cases: [c]});
  }
  return groups.map(g => {
    const many = g.cases.length, one = many === 1, c = g.cases.find(c => c.id === picked) || g.cases[0], late = g.cases.some(isLate);
    const top = g.cases.reduce((a, b) => (URGENCY[b.priority] ?? 1) < (URGENCY[a.priority] ?? 1) ? b : a), size = one ? 28 : Math.min(56, 34 + 4 * Math.log2(many));
    const pick = e => {
      L.DomEvent.stop(e);
      if (one) return choose(c.id, false);
      const b = boundsOf(g.cases.flatMap(c => c.at)), same = new Set(g.cases.map(c => c.at[0])).size === 1;
      if (same) return show(g.cases[0].at[0]);  // all at one place: no zoom parts them, so the place lists them
      map.fitBounds(b.pad(.3), room({maxZoom: map.getZoom() + 3}));
    };
    // beside what it is about, so that the thing's own mark can be tapped too
    const off = size / 2 + 3;
    mark(map.containerPointToLatLng(g.p.add([off, -off])), `spot${band(top)}${one ? "" : " many"}${g.cases.some(c => c.id === picked) ? " picked" : ""}${g.cases.every(c => c.aside) ? " aside" : ""}`,
      (one ? c.n : "×" + many) + (late ? `<i class="clock"></i>` : ""), size, (one ? `Case ${c.n}: ${c.title}` : `${many} cases: ${g.cases.slice(0, 5).map(c => c.title).join("; ")}${many > 5 ? "…" : ""}`) + (late ? " (late)" : ""), pick, 1000);
    return {x: g.p.x + 1, y: g.p.y - 2 * off, w: size + 8, h: size + 4};
  });
}

/* Who said that they are out, at the place they said, on its other side. */
function drawPeople(as) {
  const at = new Map();
  for (const v of hidden.has("people") ? [] : data.visits || []) if (v.at.length) { const i = as(v.at[0]); at.set(i, [...(at.get(i) || []), v]); }
  return [...at].map(([id, all]) => {
    const p = map.latLngToContainerPoint(middle(things.get(id))), late = all.some(v => v.late || v.missed);
    mark(map.containerPointToLatLng(p.add([-18, -16])), "person" + (late ? " late" : ""), all.length > 1 ? all.length : esc(first(all[0].person)), 28,
      `${all.map(v => v.person).join(", ")} out here${late ? ", and late to check in" : ""}`, e => { L.DomEvent.stop(e); show(all[0].at[0]); }, 900);
    return {x: p.x - 32, y: p.y - 30, w: 28, h: 28};
  });
}
const first = name => [...String(name || "?").replace(/^Exercise: /, "")][0].toUpperCase();

/* A ring around where something is: while a row is pointed at, and for a few seconds when it is new. */
let ringing = 0;
function ring(ids, seconds = 0) {
  clearTimeout(ringing); rings.clearLayers();
  const t = ids.map(i => things.get(i)).find(Boolean);
  if (!t) return;
  L.marker(middle(t), {icon: L.divIcon({className: "ring", iconSize: [64, 64]}), interactive: false, keyboard: false, zIndexOffset: 2000}).addTo(rings);
  if (seconds) ringing = setTimeout(() => rings.clearLayers(), seconds * 1000);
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
    taken.push(spot); labels.push({id: t.id, ...spot}); n++;
    L.marker(map.containerPointToLatLng([spot.x + w / 2, spot.y + h / 2]), {icon: L.divIcon({className: `name${rank < RANK[""] ? " loud" : ""}`, html: `<span>${esc(text)}</span>`, iconSize: [w, h]}), interactive: false, keyboard: false}).addTo(marks);
  }
}

/* What a map file holds that isn't a thing: roads, pipelines, lease lines. Dossier says where in the file each came from. */
const tint = i => `--file-${i % 4 + 1}`;  // each file a color of its own; red and amber are only for what is wrong
const ownShape = f => !things.has(f.properties?.entity);  // Dossier knows some as things, and Lattice's shape is drawn for those
function drawFile(file, color) {
  L.geoJSON(file, {filter: ownShape, style: f => ({color, weight: f.geometry.type.endsWith("Polygon") ? 1.5 : 2.5, opacity: .75, fillOpacity: .03, dashArray: f.geometry.type.endsWith("Polygon") ? "6 5" : null}),
    pointToLayer: (f, p) => L.circleMarker(p, {radius: 3, color, weight: 1})}).addTo(under);
}

/* A shape goes by its own name, which a file keeps under a word of its own, such as LEASE: Dossier's cite ends in it. */
function aboutShape(p, layer) {
  const facts = Object.entries(p).filter(([k, v]) => v !== null && v !== "" && typeof v !== "object" && !["fact_id", "entity", "cite"].includes(k));
  const own = facts.find(([k]) => k === "name") || facts.find(([, v]) => String(p.cite || "").endsWith(" " + v)) || facts.find(([k]) => k.toLowerCase() === "name");
  const say = k => words(k.replace(/_+$/, "").toLowerCase()), what = own && own[0].toLowerCase() !== "name" ? say(own[0]) : "";
  return `<b>${esc(own ? own[1] : "A shape with no name")}</b>${what ? `<div>${esc(what)}</div>` : ""}${facts.filter(f => f !== own).map(([k, v]) => `<div>${esc(say(k))}: ${esc(v)}</div>`).join("")}<div class="dim">From the map file ${esc(layer.name)}</div>`;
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
/* A place that is chosen is told at the top of the list, with what is open at it and in it. */
function show(id) {
  place = id; map.closePopup();
  unfold("needs"); list(); draw();
  at("needs").scrollTop = 0;
  const {paddingTopLeft, paddingBottomRight} = room();
  map.panInside(middle(things.get(id)), {paddingTopLeft, paddingBottomRight});
}
function away() { place = null; list(); draw(); }
function placeCard() {
  const t = place && things.get(place);
  if (!t) return "";
  const p = t.properties, kids = descendants(place), all = new Set([place, ...kids]), on = data.cases.filter(c => c.at.some(i => all.has(i)));
  const by = data.cases.filter(c => c.reaches.some(i => all.has(i)) && !on.includes(c)), sick = kids.filter(k => things.get(k).properties.state);
  const there = (data.visits || []).filter(v => v.at.some(i => all.has(i))), late = on.filter(isLate).length, free = on.filter(isFree).length, more = on.some(c => !c.next_known) ? "+" : "";
  const counts = on.length ? [`${on.length} open`, late && `<span class="no">${late}${more} late</span>`, free && `<span class="late">${free}${more} that nobody has</span>`].filter(Boolean).join(" · ") : "No open case";
  return `<div class="card"><button id="away" aria-label="Close ${esc(short(p.name))}">×</button><b>${esc(short(p.name))}</b><div class="dim">${esc(words(p.kind))}${p.in && things.has(p.in) ? ` in <button class="link" data-place="${esc(p.in)}">${esc(short(things.get(p.in).properties.name))}</button>` : ""}</div>` +
    (p.state ? `<div class="${["alarm", "set_off"].includes(p.state) ? "no" : "late"}">${STATES[p.state][0]} ${STATES[p.state][1]}</div>` : "") +
    (sick.length ? `<div>${sick.length} of the ${kids.length} things in it have something wrong</div>` : "") + `<div>${counts}</div>` +
    on.slice(0, 5).map(c => `<div><span class="badge${band(c)}">${c.n}</span> <a href="/m/#/case/${encodeURIComponent(c.id)}">${esc(c.title)}</a></div>`).join("") + (on.length > 5 ? `<div class="dim">and ${on.length - 5} more</div>` : "") +
    (by.length ? `<div>Reached by case ${by.map(c => c.n).join(", ")}</div>` : "") + there.map(v => `<div>${person(v)}</div>`).join("") +
    `<div><a href="/m/#/thing/${encodeURIComponent(place)}">What it says, and what to ask of it</a></div></div>`;
}
const person = v => `${esc(v.person)} is out here${v.missed ? `, <span class="no">and missed a check-in</span>` : v.due ? new Date(v.due) < Date.now() ? `, <span class="no">${span((new Date(v.due) - Date.now()) / 1000)} late to check in</span>` : `, checks in within ${span((new Date(v.due) - Date.now()) / 1000)}` : ""}`;
/* What a fit keeps clear of: the panels that lie over the map. */
function room(more) {
  const needs = isOpen("needs"), [left, right] = phone.matches ? [64, 60] : [40, needs ? 460 : 90], high = map.getSize().y;
  let top = clear() + 10, bottom = phone.matches ? (needs ? innerHeight * .42 : 64) + 30 : 40;
  const over = Math.max(0, top + bottom + 160 - high), cut = Math.min(over, bottom - 20);  // a low screen with its layers open has no room left between them
  bottom -= cut; top = Math.max(10, top - (over - cut));
  return {paddingTopLeft: [left, top], paddingBottomRight: [right, bottom], maxZoom: 17, ...more};
}
function choose(id, move = true) {
  picked = picked === id && move ? null : id;
  history.replaceState(null, "", picked ? "#case=" + encodeURIComponent(picked) : location.pathname);
  const c = data.cases.find(c => c.id === picked);
  map.closePopup(); place = null;
  if (c && !shown().includes(c)) { only = "open"; figures(); }
  if (c) unfold("needs");
  if (c && move) { const b = boundsOf([...c.at, ...c.reaches]); if (b.isValid()) map.fitBounds(b, room()); }
  list(); draw();
  const row = c && at("list").querySelector('[aria-current="true"]');
  if (row) row.scrollIntoView({block: "nearest"});
}
function whole() { const b = boundsOf([...things.keys()]); if (b.isValid()) map.fitBounds(b, room()); }

/* -- the main figures. Each is a count of the open cases, and a tap leaves only those on the map and in the list. -- */
const isLate = c => { const t = c.next && c.next.due || c.due; return !!(c.next && c.next.late) || !!t && new Date(t) < Date.now(); };
const isFree = c => !!c.next && !c.next.who;
const isYours = c => !!yours && yours.has(c.id);
const FIGURES = [["open", "Open cases", () => true], ["mine", "Yours", isYours], ["high", "Urgent or high", c => URGENCY[c.priority] === 0], ["late", "Late", isLate],
  ["free", "Nobody has it", isFree], ["triage", "To triage", c => c.triage === "pending"]];
const shown = () => data.cases.filter((FIGURES.find(f => f[0] === only) || FIGURES[0])[2]);
function figures() {
  const unsure = data.cases.some(c => !c.next_known), bad = {high: "no", late: "no", free: "late"};  // Dispatch says the step of the first ones only
  const said = data.errors.dispatch ? "?" : null;
  at("figures").innerHTML = FIGURES.map(([key, name, fits]) => {
    const n = data.cases.filter(fits).length, more = unsure && ["late", "free"].includes(key) ? "+" : "";
    return `<button class="figure" data-only="${key}" aria-pressed="${only === key}"><span>${name}</span><b class="${n ? bad[key] || "" : "none"}">${said || (key === "mine" && !yours ? "…" : n + more)}</b></button>`;
  }).join("") + (data.visits ? `<a class="figure" href="/m/#/out"><span>Out there</span><b class="${data.visits.some(v => v.late || v.missed) ? "no" : data.visits.length ? "" : "none"}">${data.visits.length}</b></a>` : "");
}
at("figures").addEventListener("click", e => {
  const b = e.target.closest("[data-only]"); if (!b || !data) return;
  only = only === b.dataset.only ? "open" : b.dataset.only;
  if (picked && !shown().some(c => c.id === picked)) picked = null;
  map.closePopup(); figures(); list(); draw();
  at("figures").querySelector(`[data-only="${b.dataset.only}"]`).focus();
});

/* -- what needs the viewer: the place that is chosen, then their own work, what waits for a yes, and the rest that is open -- */
let listed = "";
const MANY = 12;  // rows of a part before it folds
const isFresh = id => (fresh.get(id) || 0) > Date.now() - 120000;
function caseRow(c) {
  const s = c.next, own = yours && yours.get(c.id), who = own ? own.offered ? `<span class="late">offered ${esc(own.offered)}</span>` : own.assignee ? `<span class="who">you have it</span>` : `<span class="late">yours to claim</span>`
    : s ? s.who ? `<span class="who">${esc(s.who)} has it</span>` : `<span class="late">${s.queue ? `waits for ${esc(s.queue)}` : "nobody has it"}</span>` : "";
  const facts = [isFresh(c.id) ? `<span class="who">new</span>` : "", who, due(own && own.due || s && s.due || c.due), c.triage === "pending" ? "<span>to triage</span>" : "", c.loss ? `<span>losing ${Number(c.loss.value).toLocaleString()} ${esc(c.loss.unit)}</span>` : "", c.reached ? `<span>reaches ${c.reached} thing${c.reached > 1 ? "s" : ""}</span>` : "",
    c.at.length ? "" : `<span>no place on the map</span>`, c.no_news_since ? `<span class="late">no news</span>` : ""].filter(Boolean), step = own && own.title || s && s.title;
  return `<button class="item${isLate(c) ? " behind" : ""}${isFresh(c.id) ? " fresh" : ""}" data-case="${esc(c.id)}" aria-current="${c.id === picked}"><span class="badge${band(c)}${c.aside ? " quiet" : ""}">${c.n}</span><b>${esc(c.title)}</b>${step ? `<span class="more">${esc(step)}</span>` : ""}<span class="more">${facts.join("")}</span></button>` +
    (c.id === picked ? `<div class="open picked"><a href="/m/#/case/${encodeURIComponent(c.id)}">Open the case</a></div>` : "");
}
function part(key, name, rows, n = rows.length) {
  if (!rows.length) return "";
  const all = long.has(key) || rows.length <= MANY + 3;
  return `<h2>${name} <span class="n">${n}</span></h2>${(all ? rows : rows.slice(0, MANY)).join("")}${all ? "" : `<button class="rest" data-long="${key}">Show all ${rows.length}</button>`}`;
}
function list() {
  const cases = shown(), row = (mark, title, more, where, url) => url ? `<a class="item" href="${esc(url)}" data-at="${esc(where[0] || "")}"><span class="badge quiet">${mark}</span><b>${esc(title)}</b>${more ? `<span class="more">${more}</span>` : ""}</a>`
    : `<button class="item" data-at="${esc(where[0] || "")}"><span class="badge quiet">${mark}</span><b>${esc(title)}</b>${more ? `<span class="more">${esc(more)}</span>` : ""}</button>`;
  const caseOf = id => `/m/#/case/${encodeURIComponent(id)}`, all = only === "open", own = cases.filter(isYours), rest = cases.filter(c => !isYours(c));
  const other = all ? [...data.alerts.map(a => row("▲", a.title, a.reading, a.at)), ...data.holds.map(h => row("‖", h.what, h.by ? `on hold by ${h.by}` : "on hold", h.at))] : [];
  const extra = all ? loose.map(t => row("•", t.case || t.title, `<span>${esc(t.case ? t.title : "")}</span>${due(t.due)}`, [], t.case_id ? caseOf(t.case_id) : "/panels")) : [];
  const yes = all ? data.waiting.map(w => row("?", `${words(w.action)}: ${w.name || ""}`, esc([w.requested_by && `asked for by ${w.requested_by}`, w.reason].filter(Boolean).join(" · ")), w.at, `/m/#/command/${encodeURIComponent(w.id)}`)).concat((data.changes || []).map(w => row("?", w.title, esc([`asked for by ${w.by}`, w.why].filter(Boolean).join(" · ")), [], "/m/#/commands"))) : [];
  const missing = Object.entries(data.errors).map(([piece, why]) => `<p class="note err">${esc(words(piece))}'s part is missing: ${esc(why)}</p>`).join("");
  const none = data.errors.dispatch ? "" : !data.cases.length ? `<h2>Open cases</h2><p class="note">None. ${data.features.length ? "Nothing here needs you." : ""}</p>` : !cases.length ? `<p class="note">None of the ${data.cases.length} open cases.</p>` : "";
  const waits = data.cases.filter(isYours).length + loose.length + data.waiting.length + (data.changes || []).length;
  at("needs-n").textContent = waits || "";
  const html = placeCard() + missing + part("own", "Your work", [...own.map(caseRow), ...extra]) + part("yes", "Waiting for a yes", yes) + part("rest", own.length || yes.length ? "Other open cases" : "Open cases", rest.map(caseRow)) + none +
    part("other", "Also", other) + (data.problems.length ? `<p class="note">${data.problems.length} place${data.problems.length > 1 ? "s" : ""} in Lattice can't be read: ${esc(data.problems.slice(0, 3).map(p => `${short(p.name)} (${p.why})`).join("; "))}</p>` : "");
  if (html !== listed) at("list").innerHTML = listed = html;  // one that is the same keeps what has the focus
}
/* The viewer's own steps, each on its case. Without them the map is still worth showing. */
async function ownWork(turn) {
  const got = await api("/api/panels/work").catch(e => ({error: e.message}));
  if (turn !== looking || !data) return;
  if (!got.error) {
    const open = new Set(data.cases.map(c => c.id));
    yours = new Map(); loose = [];
    for (const t of got.rows) if (!open.has(t.case_id)) loose.push(t); else if (!yours.has(t.case_id)) yours.set(t.case_id, t);
  }
  figures(); list(); draw();
}
/* A case that wasn't there at the last look is new, and its place is ringed for a few seconds. */
function arrivals() {
  const ids = data.cases.map(c => c.id), came = known ? data.cases.filter(c => !known.has(c.id)) : [];
  known = new Set([...(known || []), ...ids]);
  for (const c of came) fresh.set(c.id, Date.now());
  const where = came.find(c => c.at.length);
  if (where) ring(where.at, 8);
}
const whereIs = row => row && (row.dataset.case ? (data.cases.find(c => c.id === row.dataset.case) || {at: []}).at : [row.dataset.at]);
for (const [on, off] of [["mouseover", "mouseout"], ["focusin", "focusout"]]) {
  at("list").addEventListener(on, e => { const r = e.target.closest(".item"); if (r && data) ring(whereIs(r)); });
  at("list").addEventListener(off, e => { if (e.target.closest(".item")) ring([]); });
}
at("list").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.id === "away") return away();
  if (b.dataset.place) return show(b.dataset.place);
  if (b.dataset.long) { long.add(b.dataset.long); return list(); }
  if (b.dataset.case) return choose(b.dataset.case);
  if (things.has(b.dataset.at)) { map.fitBounds(boundsOf([b.dataset.at]), room({maxZoom: Math.max(map.getZoom(), 15)})); show(b.dataset.at); }
});

/* -- the layers -- */
const stroke = color => `<svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="var(${color})" stroke-width="3"/></svg>`;
const sample = {line: stroke("--shape"),
  dash: `<svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="var(--shape)" stroke-width="2" stroke-dasharray="3 3"/></svg>`,
  area: `<svg width="12" height="12" aria-hidden="true"><rect x="1" y="1" width="10" height="10" rx="2" fill="none" stroke="var(--shape)" stroke-width="2"/></svg>`,
  point: `<svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3.8" fill="none" stroke="var(--shape)" stroke-width="1.8"/></svg>`,
  person: `<svg width="14" height="14" aria-hidden="true"><path d="M7 1 13.5 13H.5Z" fill="var(--accent)"/></svg>`,
  spot: `<svg width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="7" fill="var(--no)"/></svg>`};
function chips() {
  const kinds = new Map();
  for (const t of things.values()) { const k = kinds.get(t.properties.kind) || {n: 0, as: isArea(t) ? "area" : isLine(t) ? "line" : "point"}; k.n++; kinds.set(t.properties.kind, k); }
  const all = [["cases", "Open cases", data.cases.filter(c => c.at.length).length, "spot"], ...(data.visits ? [["people", "People", data.visits.filter(v => v.at.length).length, "person"]] : []), ["links", "What depends on what", null, "dash"],
    ...[...kinds].sort((a, b) => b[1].n - a[1].n).map(([k, v]) => ["kind:" + k, words(k), v.n, v.as]), ...sensors.map(s => ["sensor:" + s.id, "Seen by " + short(nameOf(s)), s.features.length, "--move"]), ...data.layers.map((l, i) => ["file:" + l.id, l.name, l.features, tint(i)])];
  if (many !== all.length > 12) { many = !many; setFolds(); }
  at("layers").innerHTML = all.map(([key, name, n, as]) => `<button class="chip" data-layer="${esc(key)}" aria-pressed="${!hidden.has(key)}">${sample[as] || stroke(as)}${esc(name)}${n === null ? "" : ` <span class="n">${n}</span>`}</button>`).join("");
}
at("layers").addEventListener("click", e => {
  const b = e.target.closest("[data-layer]"); if (!b) return;
  hidden.has(b.dataset.layer) ? hidden.delete(b.dataset.layer) : hidden.add(b.dataset.layer);
  localStorage.setItem("conn-map-hidden", JSON.stringify([...hidden]));
  b.setAttribute("aria-pressed", !hidden.has(b.dataset.layer)); draw();
  if (b.dataset.layer.startsWith("sensor:")) putMoving();
});
at("show-layers").addEventListener("click", () => fold("layers"));
at("needs-head").addEventListener("click", () => fold("needs"));
phone.addEventListener("change", setFolds); setFolds();

/* -- the background: only what the config allows for this project, and none until one is allowed -- */
const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; };
const failed = new Set();  // the backgrounds that gave no picture at all for this project
/* The tile so many levels further out that a tile lies in, how much larger it is then, and where in it the tile lies. */
function outer({x, y, z}, up) {
  const larger = 2 ** up;
  return {x: Math.floor(x / larger), y: Math.floor(y / larger), z: z - up, larger, left: x % larger, top: y % larger};
}
/* Tiles that show the closest picture there is. A service can lack the last zooms of some places, such as the open sea, and then answers 404. */
const OUT = 8, AGAIN = 60000;  // levels to look further out, and how long one that is missing isn't asked for again
const Ground = L.TileLayer.extend({
  createTile(coords, done) {
    const tile = document.createElement("div"), img = tile.appendChild(new Image()), size = this.getTileSize(), missing = this.missing ??= new Map();
    let up = -1, key = "";
    const next = () => {
      const t = outer(coords, ++up);
      if (up > OUT || t.z < 0) { tile.complete = true; img.remove(); return done(new Error("no picture"), tile); }
      key = `${t.z}/${t.x}/${t.y}`;
      if (missing.get(key) > Date.now() - AGAIN) return next();
      Object.assign(img.style, {position: "absolute", width: size.x * t.larger + "px", height: size.y * t.larger + "px", left: -t.left * size.x + "px", top: -t.top * size.y + "px"});
      img.src = L.Util.template(this._url, {...this.options, x: t.x, y: t.y, z: t.z, s: this._getSubdomain(t)});
    };
    tile.style.overflow = "hidden"; img.alt = "";
    img.onload = () => { tile.complete = true; done(null, tile); };
    img.onerror = () => { missing.set(key, Date.now()); next(); };
    setTimeout(next);  // done is for after this has returned
    return tile;
  },
});
function grounds() {
  const some = data.backgrounds, wanted = localStorage.getItem("conn-map-ground"), works = some.filter(g => !failed.has(g.name));
  const name = (works.find(g => g.name === wanted) || works[0] || some.find(g => g.name === wanted) || some[0] || {name: ""}).name;
  at("grounds").hidden = some.length < 2;
  at("grounds").innerHTML = some.length ? some.map(g => g.name).map(x => `<button data-ground="${esc(x)}" aria-pressed="${x === name}">${esc(x)}</button>`).join("") : "";
  const g = some.find(g => g.name === name), was = at("map").classList.contains("photo"), photo = !!(g && g.photo);
  at("map").classList.toggle("photo", photo);
  if (was !== photo) draw();  // lines are lighter over a photo
  const key = g && `${data.project} ${g.url}`;
  if ((ground && ground.key) === key) return;
  if (ground) ground.remove();
  ground = null;
  if (!g) return;
  ground = new Ground(g.url, {subdomains: g.hosts || [], maxZoom: 22, maxNativeZoom: g.max_zoom, attribution: /^https?:/.test(g.link || "") ? `<a href="${esc(g.link)}" target="_blank" rel="noopener">${esc(g.attribution)}</a>` : esc(g.attribution), className: g.photo ? "photo-ground" : isDark() ? "dark-ground" : ""});
  ground.key = key; ground.called = g.name;
  const mine = ground, instead = some.find(x => x !== g && !failed.has(x.name));
  let came = false, missed = 0;
  ground.on("tileload", () => { came = true; }).on("tileerror", () => {
    if (mine !== ground || came || ++missed < 3) return;  // one that gave any picture here isn't away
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
  looking++; reading = null; once_more = false; failed.clear();
  data = picked = place = known = null; only = "open"; yours = null; loose = []; fresh = new Map(); long.clear(); ring([]); fitted = ""; things = new Map(); inside = new Map(); files = {}; sensors = [];
  moving.clear(); tails.clear();
  for (const layer of [under, shapes, marks, movers]) layer.clearLayers();
  map.closePopup(); at("layers").innerHTML = at("figures").innerHTML = at("needs-n").textContent = ""; note = ""; says();
  at("list").innerHTML = listed = `<p class="note">Loading…</p>`;
  read();
}
async function readIt() {
  const mine = ++looking;
  await projectsFirst();
  let got;
  try { got = await api("/api/map"); } catch (e) {
    if (mine === looking) { if (data) says(e.message); else at("list").innerHTML = listed = `<p class="note err">${esc(e.message)}</p>`; }
    return;
  }
  if (mine !== looking) return;  // another project was picked meanwhile
  data = got;
  things = new Map(data.features.map(f => [f.id, f])); inside = new Map();
  for (const [id, t] of things) if (things.has(t.properties.in)) inside.set(t.properties.in, [...(inside.get(t.properties.in) || []), id]);
  if (picked && !data.cases.some(c => c.id === picked)) picked = null;
  if (place && !things.has(place)) place = null;
  arrivals(); says(); chips(); figures(); list(); grounds();
  const key = String(data.project);
  if (!things.size) { if (fitted !== "none") { fitted = "none"; map.setView([0, 0], 2); } }
  else if (fitted !== key) { fitted = key; files = {}; whole(); land(); }  // a person's own pan and zoom stay after that
  draw();
  sweep();
  ownWork(mine);
  for (const l of data.layers) if (!files[l.id]) api("/api/map/layers/" + encodeURIComponent(l.id)).then(f => { files[l.id] = f; draw(); }).catch(e => says(e.message));
}
function land() {  // where a link lands
  const [, what, id] = /^#(case|thing)=(.+)$/.exec(location.hash) || [];
  if (what === "case" && data.cases.some(c => c.id === decodeURIComponent(id))) { picked = null; choose(decodeURIComponent(id)); }
  if (what === "thing" && things.has(decodeURIComponent(id))) { unfold("needs"); map.fitBounds(boundsOf([decodeURIComponent(id)]), room({maxZoom: 16})); show(decodeURIComponent(id)); }
}
async function follow() {  // Conn says when something changed; without that, the timer does
  const {sign_in} = await session, token = sign_in ? "" : localStorage.getItem("conn-token");
  if (token) return;  // an EventSource can't send one
  let soon = 0;
  const live = new EventSource("/api/live");
  // The browser gives up for good after an answer such as 502, which is what a Conn that restarts gives.
  live.onerror = () => { if (live.readyState === EventSource.CLOSED) setTimeout(() => { if (data && !document.hidden) read(); follow(); }, 15000); };
  live.onmessage = e => { const m = JSON.parse(e.data); if (m.type === "refresh" && !document.hidden) { clearTimeout(soon); soon = setTimeout(read, 800); } };
}

map.on("zoomend resize", () => { draw(); drawMoving(); }); map.on("moveend", () => { if (data) draw(); });
phone.addEventListener("change", draw);
const themed = () => { if (ground) { ground.remove(); ground = null; } if (data) grounds(); draw(); drawMoving(); };
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", themed); addEventListener("themed", themed);
at("in").onclick = () => map.zoomIn(1); at("out").onclick = () => map.zoomOut(1);
at("fit").onclick = () => { picked = place = null; map.closePopup(); whole(); if (data) { list(); draw(); } };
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
  if (e.key === "Escape" && data && place) return away();
  if (e.key === "Escape" && data && picked) choose(picked);
  if (/^[1-9]$/.test(e.key) && data && data.cases[e.key - 1]) choose(data.cases[e.key - 1].id);
  if (e.key === "l") fold("layers");
  if (e.key === "w") fold("needs");
});
pickProjects(another);
read(); follow();
setInterval(() => { if (!document.hidden) read(); }, 30000);
setInterval(() => { if (!document.hidden && data && sensors.length) sweep(); }, 5000);
