/* What is coming in the next 12 hours (areed145/relay#581, #/ahead): a strip of the time ahead, and the same as a list. Loaded before the page's own
   script, whose main, api, esc, when and turn it uses. Relay has what a source outside expects, such as the weather, and Dispatch the rest. */
const HOUR_AHEAD = 3600e3, WIDE = 340, EDGE = 6;
const hourSays = t => new Date(t).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
/* "02:15", with the day when that isn't today: a strip read at night crosses midnight. */
const dayOf = t => new Date(t).toDateString();
const sayWhen = (t, now) => hourSays(t) + (dayOf(t) === dayOf(now) ? "" : `<span class="label">${new Date(t).toLocaleDateString([], {weekday: "short"})}</span>`);
const fromNow = (t, now) => { const m = Math.max(1, Math.round((Date.parse(t) - now) / 60e3)); return m < 60 ? `in ${m} min` : `in ${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`; };
const badWeather = r => r.severity === "severe" || r.severity === "extreme";
/* What lasts is a bar, each on a line of its own where two overlap, and what happens at a moment is a dot below them. */
function strip(v) {
  const now = Date.parse(v.now), end = Date.parse(v.until), at = t => EDGE + (WIDE - 2 * EDGE) * (Math.min(end, Math.max(now, Date.parse(t))) - now) / (end - now);
  const lanes = [], bars = v.rows.filter(r => r.until).map(r => {
    let lane = lanes.findIndex(x => x <= Date.parse(r.at));
    if (lane < 0) lane = lanes.length;
    lanes[lane] = Date.parse(r.until);
    return `<rect class="k-outlook${badWeather(r) ? " bad" : ""}" x="${at(r.at)}" y="${4 + lane * 14}" width="${Math.max(4, at(r.until) - at(r.at))}" height="10" rx="4"/>`;
  });
  const y = 14 + lanes.length * 14, dots = v.rows.filter(r => !r.until).map(r => `<circle class="k-${esc(r.kind)}" cx="${at(r.at)}" cy="${y}" r="5"/>`);
  const first = new Date(now), hours = [];
  first.setMinutes(0, 0, 0);
  for (let t = +first + HOUR_AHEAD; t <= end; t += HOUR_AHEAD) if (new Date(t).getHours() % 3 === 0) hours.push(t);
  const ticks = hours.map(t => { const x = at(new Date(t).toISOString());
    return `<line class="axis" x1="${x}" x2="${x}" y1="0" y2="${y + 10}"/><text x="${x}" y="${y + 23}" text-anchor="${x > WIDE - 24 ? "end" : x < 24 ? "start" : "middle"}">${esc(new Date(t).toLocaleTimeString([], {hour: "numeric"}))}</text>`; });
  return `<div class="card strip"><svg viewBox="0 0 ${WIDE} ${y + 28}" aria-hidden="true">${ticks.join("")}<line class="axis" x1="0" x2="${WIDE}" y1="${y + 10}" y2="${y + 10}"/>${bars.join("")}${dots.join("")}</svg></div>`;
}
const LEADS = {shift: "handover", shelved: "aside", repair: "aside", visit: "out", note: "notes"};
function comingRow(r, now) {
  const on = Date.parse(r.at) <= now, to = r.case_id ? `case/${encodeURIComponent(r.case_id)}` : LEADS[r.kind];
  const time = r.late ? `<span class="overdue">${sayWhen(r.at, now)}</span>` : on ? "Now" : sayWhen(r.at, now);
  const until = r.until ? `until ${hourSays(r.until)}${dayOf(r.until) === dayOf(now) ? "" : ` ${new Date(r.until).toLocaleDateString([], {weekday: "short"})}`}` : "";
  const more = [r.late ? "late" : on ? "" : fromNow(r.at, now), until, r.site && esc(r.site)].filter(Boolean).join(" · ");
  const body = `<time datetime="${esc(r.at)}">${time}</time><span class="what"><b><svg viewBox="0 0 10 10" aria-hidden="true"><circle class="k-${esc(r.kind)}${badWeather(r) ? " bad" : ""}" cx="5" cy="5" r="5"/></svg>${r.exercise ? "Exercise: " : ""}${esc(r.what)}</b>${badWeather(r) ? ` <span class="chip high">${esc(r.severity)}</span>` : ""}
    ${r.about ? `<span class="label">${esc(r.about)}</span>` : ""}<span class="label">${more}</span></span>`;
  return to ? `<a class="coming" href="#/${to}">${body}</a>` : `<div class="coming">${body}</div>`;
}
/* What an empty list doesn't say by itself: that something couldn't be read, or that nobody here says what the weather will do. */
function aheadDoubts(v) {
  const wrong = [...Object.entries(v.errors).map(([what, why]) => `Can't read ${esc(what)}: ${esc(why)}`),
    ...v.outlooks.filter(s => s.quality !== "good").map(s => `The forecast from ${esc(s.name)} at ${esc(s.site)} may be out of date. It is from ${when(s.time)}${s.why ? `: ${esc(s.why)}` : ""}`)];
  const none = !v.outlooks.length && !v.errors["what is expected"] ? `<p class="note">No weather forecast comes in here.</p>` : "";
  return (wrong.length ? `<p class="err">${wrong.join("<br>")}</p>` : "") + none;
}
async function aheadView() {
  const here = turn, v = await api("/api/ahead");
  if (here !== turn) return;
  const now = Date.parse(v.now);
  main.innerHTML = `<h1>The next ${v.hours} hours</h1>${strip(v)}${v.rows.length ? `<div class="card">${v.rows.map(r => comingRow(r, now)).join("")}</div>`
    : `<p class="note">${Object.keys(v.errors).length ? "Nothing that could be read." : "Nothing is coming that anybody here knows of."}</p>`}${aheadDoubts(v)}`;
}
/* On the first page, beside the way to it: the first of what matters most, which is weather before a shift, and real before made up. */
const pressing = rows => rows.find(r => r.late) || rows.find(badWeather) || rows.find(r => r.kind === "outlook") || rows[0];
async function aheadLink() {
  const v = await api("/api/ahead").catch(() => null), label = document.querySelector(`main .pieces.go [href="#/ahead"] .label`);
  if (!v || !label) return;
  const now = Date.parse(v.now), first = pressing(v.rows.filter(r => !r.exercise)) || pressing(v.rows);
  if (first) label.textContent = `${first.exercise ? "Exercise: " : ""}${first.what.length > 26 ? first.what.slice(0, 25) + "…" : first.what} ${first.late ? "late" : Date.parse(first.at) <= now ? "now" : hourSays(first.at)} ›`;
}
