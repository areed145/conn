/* Where things are, each with its last value (areed145/conn#54): Lattice's hierarchy and Relay's last values, as GET /api/hierarchy
   joins them. What is open is kept in this browser tab, and everything else is read again each time. */
let openPlaces = JSON.parse(sessionStorage.getItem("conn-places") || "null");  // ids; null: as Conn opens it
function since(s) { return s < 90 ? `${Math.round(s)}s` : s < 5400 ? `${Math.round(s / 60)}m` : s < 172800 ? `${Math.round(s / 3600)}h` : `${Math.round(s / 86400)}d`; }
function holds(c) {  // what is inside a closed place: how many values, and what a person might look for
  const live = (c.good || 0) + (c.uncertain || 0) + (c.bad || 0);
  return [live && `${live} with a value`, c.bad && `<span class="q-bad">${c.bad} bad</span>`, c.uncertain && `<span class="q-uncertain">${c.uncertain} uncertain</span>`,
    c.stale && `${c.stale} no news`, c.none && `${c.none} no value yet`].filter(Boolean).join(" · ");
}
function placeRow(r) {
  const inside = r.open !== null, many = r.values.length > 1;
  const left = v => v.quality === "stale" ? `no news for ${since(v.age_s)}` : `${since(v.age_s)} ago`;
  const notes = [inside && holds(r.counts), r.quality === "none" && "no value yet",
    ...(many ? [] : r.values.map(v => esc(left(v)) + (v.why ? ` · <span class="q-uncertain">${esc(v.why)}</span>` : "")))].filter(Boolean);
  const one = v => `<b class="q-${esc(v.quality)}">${esc(v.value)}</b>`;
  const name = !inside && r.id && hasHelm ? `<a href="#/thing/${encodeURIComponent(r.id)}">${esc(r.name)}</a>` : esc(r.name);  // what can be asked of it
  const head = `<span class="what"><span class="${inside ? "holds" : ""}">${name}</span>${notes.map(x => `<span class="label">${x}</span>`).join("")}</span>
    ${many || !r.values.length ? "" : one(r.values[0])}`;
  const each = many ? r.values.map(v => `<div class="place part" style="--deep:${r.depth + 1}"><span class="what">${esc(v.component)}<span class="label">${esc(left(v))}${v.why ? ` · ${esc(v.why)}` : ""}</span></span>${one(v)}</div>`).join("") : "";
  return (inside ? `<button class="place" style="--deep:${r.depth}" data-id="${esc(r.id)}" aria-expanded="${r.open}"><i class="turn"></i>${head}</button>`
    : `<div class="place" style="--deep:${r.depth}"><i class="turn"></i>${head}</div>`) + each;
}
async function placesView() {
  const here = turn;
  const p = await api("/api/hierarchy" + (openPlaces ? "?" + (openPlaces.length ? openPlaces : [""]).map(x => "open=" + encodeURIComponent(x)).join("&") : ""));
  await helmHere();
  if (here !== turn) return;  // something else was opened meanwhile
  const at = document.activeElement && document.activeElement.dataset.id;
  main.innerHTML = `<h1>Where things are</h1><p class="meta">Each thing with its last value and when it came. Many only send one when it changes.</p>
    ${p.error ? `<p class="err">${p.rows.length ? "No values now: " : ""}${esc(p.error)}</p>` : ""}
    ${p.rows.length ? `<div class="card places">${p.rows.map(placeRow).join("")}</div>` : p.error ? "" : `<p class="note">There is nothing in Lattice's hierarchies here.</p>`}`;
  const opened = new Set(p.rows.filter(r => r.open).map(r => r.id));
  main.querySelectorAll("button.place").forEach(b => {
    if (b.dataset.id === at) b.focus({preventScroll: true});
    b.onclick = () => {
      const now = new Set(openPlaces || opened);
      now.has(b.dataset.id) ? now.delete(b.dataset.id) : now.add(b.dataset.id);
      openPlaces = [...now];
      sessionStorage.setItem("conn-places", JSON.stringify(openPlaces));
      b.setAttribute("aria-busy", "true");
      route();
    };
  });
}
