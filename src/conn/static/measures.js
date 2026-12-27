/* How well alarms are handled (areed145/relay#64), as GET /api/measures words it: each number beside its target. Loaded before the
   page's own script, whose main, api, esc and turn it uses. */
const DAYS = [[1, "Day"], [7, "Week"], [30, "Month"]];
function measureRow(r) {
  const mark = r.ok === null ? "" : r.ok ? `<span class="chip">meets its target</span>` : `<span class="chip normal">misses its target</span>`;
  return `<div class="val"><span>${esc(r.measure)}${[r.target && `aim: ${r.target}`, r.note].filter(Boolean).map(x => `<span class="label">${esc(x)}</span>`).join("")}</span>
    <span class="measured"><b>${esc(r.value)}</b>${mark}</span></div>`;
}
function measuresPage(m) {
  const part = p => `<h2>${esc(p.title)}</h2>${p.error ? `<p class="err">${esc(p.error)}</p>` : ""}${p.rows.length ? `<div class="card">${p.rows.map(measureRow).join("")}</div>` : ""}`;
  const all = m.parts.flatMap(p => p.rows), missed = all.filter(r => r.ok === false).length, judged = all.filter(r => r.ok !== null).length;
  const part_of = m.parts.some(p => p.error) ? " Some of it couldn't be counted." : "";
  return `<h1>How alarms are handled</h1><p class="meta">${!judged ? "Nothing to judge yet." : missed ? `${missed} of ${judged} miss their target.` : judged === 1 ? "The one with something to judge meets its target." : `All ${judged} meet their target.`}${part_of}</p>
    <div class="picks three">${DAYS.map(([d, x]) => `<button data-days="${d}" aria-pressed="${d === m.days}">${x}</button>`).join("")}</div>${m.parts.map(part).join("")}`;
}
async function measuresView(days) {
  main.innerHTML = `<h1>How alarms are handled</h1><p class="meta">Counting…</p>`;
  const here = turn, m = await api("/api/measures?days=" + (+days || 7));
  if (here !== turn) return;  // something else was opened meanwhile
  main.innerHTML = measuresPage(m);
  main.querySelectorAll("[data-days]").forEach(b => b.onclick = () => { location.hash = "#/measures/" + b.dataset.days; });
}
