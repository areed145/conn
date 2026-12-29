/* What each way to respond would cost, side by side, where a person decides (areed145/relay#635). Loaded before the page's own script,
   whose esc and unfolded it uses. The site wrote the estimates on the step in Dispatch, and Seer worked out the comparison: nothing is
   worked out here. Without Seer the estimates still show, with no totals. */

/* As the console and Seer round, a half to the even digit, so one card never has two numbers for one sum. */
const digits = (x, n) => Number(new Intl.NumberFormat("en-US", {maximumSignificantDigits: n, roundingMode: "halfEven", useGrouping: false}).format(x));
const inMoney = (x, unit) => { const n = digits(Number(x), 3), says = Math.abs(n) >= 100 || Number.isInteger(n) ? Math.round(n).toLocaleString("en-US") : String(n);
  return [...(unit || "")].length === 1 ? `${unit}${says}` : `${says} ${unit || ""}`.trim(); };
const inTime = h => h < 1.5 ? `${Math.max(1, Math.round(h * 60))} min` : h < 48 ? `${digits(h, 2)} h` : `${digits(h / 24, 2)} days`;
const oftenSays = p => p === 1 ? "always works" : `works ${Math.round(p * 100)}% of the time`;

/* The options of a step, as Seer compared them, or as Dispatch has them. Without
   estimates, only those that aren't safe now. */
function optionsOf(step, compared) {
  const d = (step || {}).decision || {};
  if (!d.estimates) return Object.entries((step || {}).unsafe || {}).map(([name, unsafe]) => ({name, unsafe}));  // no costs, and still not safe
  if (compared && compared.task_id === step.id) return compared.options;
  const unsafe = step.unsafe || {};
  return (d.options || []).map(name => ({name, estimate: d.estimates[name] || null, opens: (d.opens || {})[name] || (d.opens || {})["*"] || null,
    unsafe: unsafe[name] || [], falls_back_on: unsafe[name] ? null : fallsBackOn(name, d.estimates, unsafe)}));
}
/* The unsafe option that a safe one can end in, when what follows it fails: it has no price without Seer either. */
function fallsBackOn(name, estimates, unsafe) {
  for (let then = (estimates[name] || {}).otherwise; then; then = (estimates[then] || {}).otherwise) if (unsafe[then]) return then;
  return null;
}
function optionsCard(step, compared) {
  const rows = optionsOf(step, compared);
  if (!rows.length) return "";
  const c = compared && compared.task_id === step.id ? compared : null, worth = step.decision.worth || {}, money = x => esc(inMoney(x, worth.money));
  const most = Math.max(...rows.map(o => o.expected || 0)), wide = x => most ? (100 * x / most).toFixed(1) : 0;
  const one = (o, i) => {
    const e = o.estimate, name = `<b>${esc(o.name)}</b>`;
    if ((o.unsafe || []).length) return `<button type="button" class="option unsafe" data-choose="${i}"><span class="top">${name}<b class="risk">Not safe now</b></span>
      ${o.unsafe.map(x => `<span class="risk">${esc(x.title)}. ${esc(x.why)}.</span>`).join("")}<span class="label">${e ? "No price while that stands. " : ""}Whoever does it all the same says why.</span></button>`;
    if (o.falls_back_on) return `<button type="button" class="option" data-choose="${i}"><span class="top">${name}<span class="label">no price now</span></span>
      <span class="risk">When it fails, what follows isn't safe now: ${esc(o.falls_back_on)}</span></button>`;
    if (!e) return `<button type="button" class="option" data-choose="${i}"><span class="top"><b>${esc(o.name)}</b><span class="label">no estimate</span></span></button>`;
    const total = o.expected != null, best = o.cheapest && !(c && c.result.flag === "close");
    return `<button type="button" class="option${best ? " best" : ""}" data-choose="${i}">
      <span class="top"><b>${esc(o.name)}</b>${total ? `<b class="sum">${money(o.expected)}</b>` : ""}</span>${e.risk ? `<span class="risk">${esc(e.risk)}</span>` : ""}
      ${total ? `<span class="bar" aria-hidden="true"><i class="spent" style="width:${wide(o.spent)}%"></i><i class="lost" style="width:${wide(o.lost)}%"></i></span>
        <span class="label">${best ? "Costs least. " : ""}${money(o.spent)} to do${e.otherwise ? ", with what may follow" : ""}, ${money(o.lost)} lost meanwhile. From ${money(o.low)} to ${money(o.high)}.</span>` : `<span class="label">${money(e.costs)} to do.</span>`}
      <span class="label">${o.hours != null ? `Over in about ${inTime(o.hours)}` : `Takes ${esc(e.takes)}`}, ${oftenSays(e.works)}${e.otherwise ? `, or else: ${esc(e.otherwise)}` : ""}.</span>
      ${(e.needs || []).length ? `<span class="label">Needs: ${e.needs.map(esc).join(", ")}</span>` : ""}</button>`;
  };
  const inputs = rows.filter(o => o.estimate && !(o.unsafe || []).length && !o.falls_back_on).map(o => { const e = o.estimate, between = e.at_least || e.at_most ? ` (${esc(e.at_least || e.takes)} to ${esc(e.at_most || e.takes)})` : "";
    return `<li>${esc(o.name)}: ${esc(e.takes)}${between}, ${money(e.costs)}, ${oftenSays(e.works)}</li>`; }).join("");
  const losing = c && c.losing ? `${esc(c.losing.value.toLocaleString("en-US"))} ${esc(c.losing.unit)} ${c.losing_said_by === "site" ? "is what the site expects a case like this to lose. Its own alarms don't say as much yet." : "is being lost now."}` : c ? "The case doesn't say what is being lost." : "";
  if (!step.decision.estimates) return `<h2>Not safe now</h2><div class="card options">${rows.map(o => one(o, step.decision.options.indexOf(o.name))).join("")}</div>`;
  return `<h2>What each would cost</h2><div class="card options">${c ? `<p>${esc(c.result.says)}</p>` : `<p class="err">Seer hasn't compared these, so there are no totals.</p>`}${rows.map(one).join("")}
    <details id="worked-out" ${unfolded.has("worked-out") ? "open" : ""}><summary>How this was worked out</summary>
      <p>${losing} One ${esc(worth.unit)} lost for ${esc(worth.every)} is worth ${money(worth.value)}.</p><ul class="facts">${inputs}</ul>
      ${c && c.result.basis ? `<p class="label">It adds up ${esc(c.result.basis)}.</p>` : ""}<p class="label">The site wrote these estimates down beforehand. Only money is counted.</p></details></div>`;
}
/* A tap on an option opens the step's form with that option chosen. Nothing is sent before Done. */
function wireOptions(open) {
  const folded = document.getElementById("worked-out");
  if (folded) folded.ontoggle = () => folded.open ? unfolded.add("worked-out") : unfolded.delete("worked-out");
  document.querySelectorAll("[data-choose]").forEach(b => b.onclick = () => {
    open();
    const pick = document.querySelector(`#fill [data-option="${b.dataset.choose}"]`);
    if (pick) { pick.click(); pick.scrollIntoView({block: "center"}); }
  });
}
/* What the decision went by, to be kept with it. Dispatch and Seer both change their numbers later. */
function wentBy(step, compared, decided) {
  const o = optionsOf(step, compared).find(x => x.name === decided), worth = ((step || {}).decision || {}).worth || {}, money = x => inMoney(x, worth.money);
  const against = ((step || {}).unsafe || {})[decided] || (o && o.unsafe) || [];
  if (against.length) return [];  // Dispatch keeps itself what made it unsafe, and no price goes with that
  if (!compared || compared.task_id !== step.id || compared.result.refused) return [];
  const own = o && o.expected != null ? `${o.name} was expected to cost ${money(o.expected)}, from ${money(o.low)} to ${money(o.high)}. ` : "";
  const lost = compared.losing ? `${compared.losing.value} ${compared.losing.unit} was ${compared.losing_said_by === "site" ? "expected to be" : "being"} lost. ` : "";
  return [{kind: "comparison", source: "seer", text: `${own}${lost}${compared.result.says}`}];
}
