/* Running one of Seer's methods (areed145/seer#78): pick one, say which readings it uses and from when, and read what it found with its
   limits. The form is made from the inputs that the method itself says it takes, so a new method needs nothing here. Conn reads the
   readings from Sigint and Seer does the math: no model is asked, and nothing is kept but the form, in this browser tab. Loaded before
   the page's own script, whose main, api, esc, when, toast, turn, typedAt and keepTyped it uses, with readings(), bare() and aboutOf() of alarms.js and spoken() of processes.js. */
const FAR = {"1D": "1 day", "3D": "3 days", "7D": "7 days", "14D": "14 days", "30D": "30 days"};
/* What an input takes: its kind, and what the schema says of it. One that this form has no way to fill in is "other". */
function inputOf(p, defs = {}) {
  const real = x => x && x.$ref ? {...defs[x.$ref.split("/").pop()], ...x} : x || {};
  const some = (p.anyOf || []).filter(x => x.type !== "null"), x = {...real(some.length === 1 ? some[0] : p), description: p.description, default: p.default};
  const series = y => !!(real(y).properties || {}).tag && !!(real(y).properties || {}).readings;
  const kind = p.anyOf && some.length !== 1 ? "other" : series(x) ? "series" : x.enum ? "one of" : x.type === "boolean" ? "yes or no"
    : x.type === "number" || x.type === "integer" ? "number" : x.type === "string" ? x.format === "date-time" ? "time" : "text"
    : x.type === "array" && (x.items || {}).prefixItems ? "pairs"
    : x.type === "object" && x.additionalProperties && series(x.additionalProperties) ? "many series"
    : x.type === "object" && (x.additionalProperties || {}).type === "array" && ((x.additionalProperties.items || {}).type === "string") ? "lists" : "other";
  return {kind, says: x.description || "", now: x.default, choices: x.enum, whole: x.type === "integer", low: x.minimum, high: x.maximum, times: kind === "lists" && x.additionalProperties.items.format === "date-time"};
}
const inputsOf = m => Object.entries(m.inputs.properties || {}).map(([name, p]) => ({name, must: (m.inputs.required || []).includes(name), ...inputOf(p, m.inputs.$defs)}));
const asTime = t => { const d = new Date(t); if (isNaN(d)) throw new Error(`${t} isn't a date and a time`); return d.toISOString(); };
const asNumber = (t, name) => { const x = String(t).trim() === "" ? NaN : +t; if (!isFinite(x)) throw new Error(`${spoken(name)}: ${t} isn't a number`); return x; };
const lines = t => String(t).split("\n").map(x => x.trim()).filter(Boolean);
/* The form as Seer takes it. What was left empty isn't sent, so Seer's own default counts. */
function asInputs(fields, said) {
  const out = {};
  const series = r => ({tag: r.tag, since: r.since});
  for (const f of fields) {
    const v = said[f.name];
    if (v == null || v === "" || Array.isArray(v) && !v.length) { if (f.must) throw new Error(`${spoken(f.name)} is missing`); continue; }
    if (f.kind === "series") out[f.name] = series(v[0]);
    else if (f.kind === "many series") {
      const names = v.map(r => r.called.trim());
      if (names.some(n => !n) || new Set(names).size < names.length) throw new Error(`${spoken(f.name)}: give each its own name`);
      out[f.name] = Object.fromEntries(v.map((r, i) => [names[i], series(r)]));
    }
    else if (f.kind === "number") out[f.name] = asNumber(v, f.name);
    else if (f.kind === "yes or no") out[f.name] = v === "yes";
    else if (f.kind === "time") out[f.name] = asTime(v);
    else if (f.kind === "pairs") out[f.name] = lines(v).map(l => {
      const two = l.split(/[\s,;]+/).filter(Boolean);
      if (two.length !== 2) throw new Error(`${spoken(f.name)}: “${l}” isn't two numbers`);
      return two.map(x => asNumber(x, f.name));
    });
    else if (f.kind === "lists") out[f.name] = Object.fromEntries(lines(v).map(l => {
      const at = l.indexOf(":"), rest = l.slice(at + 1).split(",").map(x => x.trim()).filter(Boolean);
      if (at < 1) throw new Error(`${spoken(f.name)}: “${l}” needs a name and a colon first`);
      return [l.slice(0, at).trim(), f.times ? rest.map(asTime) : rest];
    }));
    else out[f.name] = v;
  }
  return out;
}

/* -- which there are -- */
function methodsPage(rows) {
  const own = rows.filter(m => !m.package), trade = rows.filter(m => m.package);
  const list = (title, all) => all.length ? `<h2>${title}</h2>` + all.map(m => `<a class="case card" href="#/method/${encodeURIComponent(m.name)}"><p><b>${esc(m.title)}</b></p><p class="label">Needs: ${esc(m.needs)}</p></a>`).join("") : "";
  return `<h1>Run a method</h1><p class="meta">Calculations on your readings. No model is asked, and nothing is changed.</p>` +
    (rows.length ? list("For this work", trade) + list(trade.length ? "For any equipment" : "All of them", own) : `<p class="note">Seer has no methods for this project.</p>`);
}
async function methodsView() {
  const here = turn, rows = await api("/api/methods");
  if (here !== turn) return;
  main.innerHTML = methodsPage(rows); scrollTo(0, 0);
}

/* -- the form -- */
function methodField(f, said) {
  const v = said[f.name], id = `in-${f.name}`, usual = f.now == null || f.now === "" ? "" : f.kind === "yes or no" ? f.now ? "yes" : "no" : f.now;
  const label = `<label for="${esc(id)}"><b>${esc(spoken(f.name))}</b>${f.says ? `<span class="label">${esc(f.says)}</span>` : ""}</label>`;
  const attrs = `id="${esc(id)}" data-in="${esc(f.name)}" autocomplete="off"`, hint = usual === "" ? "" : ` placeholder="${esc(usual)}, unless you say otherwise"`;
  const pick = (map, first) => `<select ${attrs}><option value="">${esc(first)}</option>${map.map(k => `<option${k === v ? " selected" : ""}>${esc(k)}</option>`).join("")}</select>`;
  const box = {
    "series": () => `<div data-series="${esc(f.name)}"></div>`,
    "many series": () => `<div data-series="${esc(f.name)}" data-many="1"></div>`,
    "number": () => `<input ${attrs} inputmode="${f.low >= 0 ? "decimal" : "text"}" value="${esc(v)}"${hint}>`,
    "text": () => `<input ${attrs} autocapitalize="off" value="${esc(v)}"${hint}${/time zone/i.test(f.says) ? ` list="my-zone"` : ""}>`,
    "time": () => `<input ${attrs} type="datetime-local" value="${esc(v)}"><button class="me" data-now="${esc(f.name)}">Now</button>`,
    "yes or no": () => pick(["yes", "no"], usual ? `${usual}, unless you say otherwise` : "Pick one"),
    "one of": () => pick(f.choices, usual ? `${usual}, unless you say otherwise` : "Pick one"),
    "pairs": () => `<textarea ${attrs} rows="4" placeholder="Two numbers on each line:&#10;0, 120&#10;50, 110">${esc(v)}</textarea>`,
    "lists": () => `<textarea ${attrs} rows="4" placeholder="${f.times ? "A name, then when:&#10;P-101: 2026-03-04 06:30, 2026-08-19 14:00" : "A name, then the list:&#10;A1: 06:40, 08:10"}">${esc(v)}</textarea>`,
  }[f.kind];
  return `<div class="field">${label}${box ? box() : `<p class="note">This can't be filled in here.</p>`}</div>`;
}
function methodPage(m, fields, said) {
  const must = fields.filter(f => f.must), more = fields.filter(f => !f.must && f.kind !== "other");
  const no = must.find(f => f.kind === "other"), all = x => x.map(f => methodField(f, said)).join("");
  return `<p><a href="#/methods">‹ All methods</a></p><h1>${esc(m.title)}</h1><p class="meta">Needs: ${esc(m.needs)}</p>
    <datalist id="my-zone"><option>${esc(Intl.DateTimeFormat().resolvedOptions().timeZone)}</option></datalist>
    ${no ? `<p class="err">${esc(spoken(no.name))} can't be filled in on this page, so run this one with Seer itself.</p>` : `${all(must)}
    ${more.length ? `<details${more.some(f => said[f.name] && said[f.name].length) ? " open" : ""}><summary>More you can say</summary>${all(more)}</details>` : ""}
    <p class="err" id="why-not" hidden></p><div class="actions"><button class="wide primary" id="run">Run it</button></div>
    <div id="found-out" aria-live="polite" style="scroll-margin-top:72px"></div>`}
    <details><summary>When it holds</summary><p>${esc(m.holds)}</p><p class="label">Follows: ${esc(m.standard)}</p></details>`;
}

/* -- what it found -- */
const figure = x => typeof x === "number" ? x.toLocaleString([], {maximumSignificantDigits: 4}) : String(x);
const isTime = x => typeof x === "string" && /^\d{4}-\d\d-\d\dT\d\d:/.test(x);
const plainly = x => x === true ? "yes" : x === false ? "no" : isTime(x) ? when(x) : x === null ? "none" : typeof x === "object" ? Array.isArray(x) ? x.map(plainly).join(", ") || "none"
  : Object.entries(x).filter(([, y]) => y != null).map(([k, y]) => `${esc(k.replaceAll("_", " "))} ${plainly(y)}`).join(", ") : esc(figure(x));
/* What Seer found. `picked` has the tag that each input was read from: Seer was handed the readings, and only knows how many. */
function foundPage(r, picked) {
  const unit = r.unit ? " " + esc(r.unit) : "", sure = r.level ? `, right about ${Math.round(r.level * 100)} times in 100` : "";
  const range = r.low == null && r.high == null ? "" : `${r.low == null ? "up to " : r.high == null ? "at least " : ""}${r.low == null ? "" : esc(figure(r.low))}${r.low == null || r.high == null ? "" : " to "}${r.high == null ? "" : esc(figure(r.high))}${unit}`;
  const val = (name, x) => x === "" ? "" : `<div class="val"><span>${name}</span><span class="measured"><b>${x}</b></span></div>`;
  const used = Object.entries(r.used || {}).filter(([k]) => picked[k]), detail = Object.entries(r.detail || {}).filter(([, x]) => x != null);
  return `<h2>${r.refused ? "It can't say" : "What it found"}</h2><div class="card"><p class="said"><b>${esc(r.says)}</b></p>${r.flag ? `<p><span class="chip normal">worth a look</span></p>` : ""}
    ${r.refused ? "" : val("Result", r.value == null ? "" : esc(figure(r.value)) + unit) + val("Expected", r.expected == null ? "" : esc(figure(r.expected)) + unit) + val(`Range<span class="label">${r.expected == null ? "of the result" : "of what was expected"}${sure}</span>`, range)}</div>
    ${r.basis ? `<div class="card"><p class="label">How it was worked out, and what that assumes</p><p>${esc(r.basis.replace(/^./, c => c.toUpperCase()))}</p></div>` : ""}
    ${used.length ? `<div class="card"><p class="label">Readings it used</p>${used.map(([k, u]) => `<p>${esc(picked[k])}<span class="label">${u.readings === 1 ? `1 reading, ${when(u.last)}` : `${(u.readings || 0).toLocaleString()} readings${u.first ? `, ${when(u.first)} to ${when(u.last)}` : ""}`}</span></p>`).join("")}</div>` : ""}
    ${detail.length ? `<details><summary>The other numbers</summary><div class="card">${detail.map(([k, x]) => `<p><span class="label">${esc(spoken(k))}</span>${plainly(x)}</p>`).join("")}</div></details>` : ""}`;
}

async function methodView(name) {
  main.innerHTML = `<p class="note">Loading…</p>`;
  const here = turn, m = await api("/api/methods/" + encodeURIComponent(name));
  if (here !== turn) return;
  const at = "method " + name, said = typedAt(at), fields = inputsOf(m), newest = () => here === turn;
  const keep = () => { keepTyped(at, said); const old = document.getElementById("found-out"); if (old) old.innerHTML = ""; };  // what it found was for the form as it was
  main.innerHTML = methodPage(m, fields, said); scrollTo(0, 0);
  main.querySelectorAll("[data-in]").forEach(x => x.oninput = () => { said[x.dataset.in] = x.value; keep(); });
  main.querySelectorAll("[data-now]").forEach(b => b.onclick = () => {
    const d = new Date(), x = document.getElementById("in-" + b.dataset.now);
    x.value = new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); x.oninput();
  });
  main.querySelectorAll("[data-series]").forEach(box => seriesBox(box, said, keep, newest, unit => {  // the unit of the readings, where the method asks for one
    const f = fields.find(x => x.name === "unit"), x = document.getElementById("in-unit");
    if (f && x && unit && !x.value && (f.kind === "text" || (f.choices || []).includes(unit))) { x.value = unit; x.oninput(); }
  }));
  const run = document.getElementById("run"), why = document.getElementById("why-not"), out = document.getElementById("found-out");
  if (run) run.onclick = async () => {
    why.hidden = true; out.innerHTML = "";
    let inputs;
    try { inputs = asInputs(fields, said); } catch (e) { why.textContent = e.message; why.hidden = false; return; }
    const picked = {}, sent = JSON.stringify(inputs);
    for (const f of fields) for (const r of said[f.name] && /series/.test(f.kind) ? said[f.name] : []) picked[f.kind === "series" ? f.name : `${f.name}.${r.called.trim()}`] = `${r.name}: ${r.tag}`;
    run.disabled = true; run.textContent = "Reading and working it out…";
    try {
      const r = await api("/api/methods/" + encodeURIComponent(name), {method: "POST", body: JSON.stringify({inputs})});
      let same = false;
      try { same = JSON.stringify(asInputs(fields, said)) === sent; } catch (e) {}  // changed since, to something that can't be sent
      if (newest() && same) { out.innerHTML = foundPage(r, picked); out.scrollIntoView({behavior: "smooth", block: "start"}); }
    } catch (e) { if (newest()) { why.textContent = e.message; why.hidden = false; } }
    run.disabled = false; run.textContent = "Run it";
  };
}

/* The readings of one input: those picked, each with how far back and what there is in that time, and a search for another. */
function seriesBox(box, said, keep, newest, unitIs) {
  const name = box.dataset.series, many = !!box.dataset.many, rows = said[name] || [];
  const set = to => { if (to.length) said[name] = to; else delete said[name]; keep(); if (newest()) seriesBox(box, said, keep, newest, unitIs); };
  box.innerHTML = rows.map((r, i) => `<div class="card"><p><b>${esc(r.name)}</b><span class="label">${esc(r.tag)}</span></p>
      ${many ? `<label class="label">Called<input data-called="${i}" value="${esc(r.called)}" autocomplete="off"></label>` : ""}
      <label class="label">From when<select data-since="${i}">${Object.entries(FAR).map(([k, x]) => `<option value="${k}"${k === r.since ? " selected" : ""}>The last ${x}</option>`).join("")}</select></label>
      <p class="label" data-there="${i}">Looking at what there is…</p><button class="me" data-off="${i}">Take it off</button></div>`).join("") +
    (many || !rows.length ? `<input type="search" autocomplete="off" aria-label="Find a thing to read" placeholder="${rows.length ? "Add another: " : ""}a thing's name"><div data-found></div>` : "");
  box.querySelectorAll("[data-called]").forEach(x => x.oninput = () => { rows[+x.dataset.called].called = x.value; said[name] = rows; keep(); });
  box.querySelectorAll("[data-since]").forEach(x => x.onchange = () => set(rows.map((r, i) => i === +x.dataset.since ? {...r, since: x.value} : r)));
  box.querySelectorAll("[data-off]").forEach(x => x.onclick = () => set(rows.filter((_, i) => i !== +x.dataset.off)));
  rows.forEach(async (r, i) => {
    const line = box.querySelector(`[data-there="${i}"]`);
    let text;
    try { text = whatThereIs(await api(`/api/trends?tag=${encodeURIComponent(r.tag)}&since=${r.since}`)); } catch (e) { text = e.message; }
    line.textContent = text;
  });
  const q = box.querySelector("[type=search]"), found = box.querySelector("[data-found]");
  if (!q) return;
  let search = 0, wait;
  const show = async () => {
    const mine = ++search, text = q.value.trim(), current = () => mine === search && newest();
    if (text.length < 2) { found.innerHTML = ""; return; }
    let things;
    try { things = (await api("/api/things?q=" + encodeURIComponent(text))).filter(ofThisProject); } catch (e) { if (current()) found.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    if (!current()) return;
    found.innerHTML = things.length ? things.map((t, i) => `<button class="pick" data-i="${i}">${esc(bare(t.name))}<span class="label">${esc(aboutOf(t))}</span></button>`).join("") : `<p class="note">Nothing in this project is called that.</p>`;
    found.querySelectorAll("[data-i]").forEach(b => b.onclick = async () => {
      const t = things[+b.dataset.i];
      found.innerHTML = `<p class="note">Reading ${esc(bare(t.name))}…</p>`;
      let v;
      try { v = await readings(t.id, t.namespace); } catch (e) { if (current()) found.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
      if (!current()) return;
      const its = v.readings.filter(r => r.tag);
      found.innerHTML = `<h2>${esc(bare(v.name || t.name))}</h2>` + (its.length ? its.map((r, i) => `<button class="pick" data-i="${i}">${esc(spoken(r.role))}<span class="label">${r.now == null ? "nothing read lately" : `${esc(figure(r.now))}${r.unit ? " " + esc(r.unit) : ""} now`}</span></button>`).join("") : `<p class="note">It has no readings of its own. Pick a sensor or device instead.</p>`);
      found.querySelectorAll("[data-i]").forEach(b => b.onclick = () => {
        const r = its[+b.dataset.i], thing = bare(v.name || t.name);
        set([...rows, {tag: r.series || r.tag, since: rows.length ? rows[rows.length - 1].since : "30D", name: `${thing}, ${spoken(r.role).toLowerCase()}`, called: thing}]);
        unitIs(r.unit);
      });
    });
  };
  q.oninput = () => { clearTimeout(wait); wait = setTimeout(show, 250); };
}
/* Lattice finds things of every project. One that another project has isn't for a method of this one. */
const ofThisProject = t => projects.here === EVERY || !t.namespace || t.namespace === projects.here || !projects.rows.some(p => p.name === t.namespace);
function whatThereIs(got) {
  const t = (got.tags || [])[0] || {}, drawn = t.drawn || [];
  if (got.note) return `Sigint has no readings to give: ${got.note}`;
  if (drawn.length) return `Has readings from ${when(drawn[0][0])} to ${when(t.at || drawn[drawn.length - 1][0])}. The last is ${figure(t.now ?? drawn[drawn.length - 1][3])}${t.unit ? " " + t.unit : ""}.`;
  return t.before ? `Said nothing in that time. It was ${figure(t.before.value)}${t.unit ? " " + t.unit : ""} since ${when(t.before.at)}, so that is used.` : "Has no readings in that time.";
}
