/* Charts of what a page is about, from Conn's own Grafana: on a thing's page, and on an open case's for the thing it is about. Sigint says
   which readings there are and which stands out, and that one's chart is first. Nothing here needs setting up, and it is empty where there
   is no Grafana. Loaded before the page's own script, whose main, turn and api it uses, as it does drawWidgets. */
const MOST_CHARTS = 3, MOST_LINES = 6, DAY = 864e5, FARTHEST = 29 * DAY;  // Sigint gives 31 days, and a day before it stopped is drawn too
const STANDS = ["alert", "past", "moved"];
/* A chart for each reading that is in alarm or past its limit, as beside others its own rise would be a flat line. Then one for the rest of
   each unit, those with a reading that changed in the day first: the others are flat lines. An older Sigint doesn't say which did. */
const urgent = r => r.stands === "alert" || r.stands === "past";
const quietSince = (r, now = Date.now()) => r.at ? (now - Date.parse(r.at) > DAY ? r.at : null) : null;
function chartsOf(readings, now = Date.now()) {
  const rank = r => r.stands ? STANDS.indexOf(r.stands) : ((r.watched || []).length ? 5 : 6) + (r.varied === false ? 2 : 0);
  const fits = r => typeof r.now === "number" && !r.states && !(quietSince(r, now) && (!urgent(r) || now - Date.parse(r.at) > FARTHEST));
  const charts = new Map(), rows = readings.filter(fits).sort((a, b) => rank(a) - rank(b));
  const key = r => urgent(r) ? r.tag : "unit " + (r.unit || "");
  rows.forEach(r => charts.set(key(r), [...charts.get(key(r)) || [], r]));
  return [...charts.values()].slice(0, MOST_CHARTS).map(u => u.slice(0, MOST_LINES));
}
/* One in alarm that has nothing to draw: it stopped longer ago than Sigint draws, or nobody knows when. So the page says so. */
const silentOf = (readings, now = Date.now()) => readings.filter(r => urgent(r) && !r.states && (r.now == null || !!quietSince(r, now) && now - Date.parse(r.at) > FARTHEST));
const silence = r => `${chartTitle([r])}: ${r.at ? `last heard ${when(r.at)}` : `no reading to draw${(r.alert || {}).start ? `, and in alarm since ${when(r.alert.start)}` : ""}`}`;
function chartTitle(rows) {
  const names = [...new Set(rows.map(r => r.label || r.tag))], text = names.slice(0, 2).join(", ") + (names.length > 2 ? ` and ${names.length - 2} more` : "");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
/* The Grafana can be missing, older than this page, or closed to a browser that has only a token. */
let hasCharts = null;
const canChart = () => hasCharts ??= fetch("/charts/api/dashboards/uid/one-chart", {redirect: "manual"}).then(r => r.ok).catch(() => false);

/* They stay as they are when the page is drawn again, every 30 seconds: a frame that is put back loads again. So they are beside <main>, not in
   it, and lie over the place that the page keeps for them (#charts-of). On a wide screen they have a column of their own. */
const charted = {of: "", box: null};
function placeCharts() {
  const {box, of} = charted, at = document.getElementById("charts-of");
  if (!box) return;
  const shown = !!at && at.dataset.of === of && box.childElementCount > 0, wide = shown && matchMedia("(min-width: 1100px)").matches;
  box.hidden = !shown;
  document.body.classList.toggle("beside", wide);
  if (!shown) return;
  const by = (wide ? main : at).getBoundingClientRect();
  box.style.top = by.top + scrollY + "px";
  box.style.left = (wide ? by.right + 8 : by.left) + "px";
  box.style.width = wide ? "" : by.width + "px";
  document.body.style.setProperty("--charts", wide ? "0px" : box.offsetHeight + "px");
}
const chartsPlace = of => `<div id="charts-of" data-of="${esc(of)}"></div>`;
/* A frame says whether its chart could be drawn (the plug-in in deploy/grafana). One that couldn't is put away, and a line says why.
   It asks again each minute, and comes back once it can. */
function heardFromChart(e) {
  const says = e.origin === location.origin && e.data && e.data.connChart, {box} = charted;
  const frame = says && box && [...box.querySelectorAll("iframe")].find(f => f.contentWindow === e.source);
  if (!frame) return;
  const card = frame.closest("section"), line = box.querySelector(".cant");
  card.hidden = !!says.error;
  if (says.error) card.dataset.why = says.error; else delete card.dataset.why;
  const away = [...box.querySelectorAll("section[data-why]")];
  line.hidden = !away.length;
  line.textContent = cantDraw(away.map(x => [x.querySelector("iframe").title, x.dataset.why]), box.querySelectorAll("iframe").length);
}
/* `away` has the title and the reason of each, and `all` is how many charts there are. A proxy's error page is no reason to read. */
function cantDraw(away, all) {
  if (!away.length) return "";
  const why = away[0][1].split("<")[0].replace(/[\s:]+$/, "");
  const what = away.length === all ? (all > 1 ? "The charts" : "The chart") : away.map(([title]) => `“${title}”`).join(" and ");
  return `${what} can't be drawn just now: ${why}. Trying again each minute.`;
}
async function drawCharts(entity) {
  if (charted.of === entity) return placeCharts();
  if (!charted.box) {
    charted.box = Object.assign(document.createElement("aside"), {id: "charts", hidden: true});
    main.after(charted.box);
    addEventListener("message", heardFromChart);
    new MutationObserver(placeCharts).observe(main, {childList: true});
    const sizes = new ResizeObserver(placeCharts);
    [main, charted.box, document.body].forEach(e => sizes.observe(e));
  }
  charted.of = entity; charted.box.replaceChildren();
  if (!await canChart()) return;
  const got = await api(`/api/trends/things?entity=${encodeURIComponent(entity)}`).catch(() => null);
  if (!got) { if (charted.of === entity) charted.of = ""; return; }  // tried again when the page is next drawn
  const readings = (got.things[0] || {}).readings || [], found = chartsOf(readings), silent = silentOf(readings);
  if (charted.of !== entity || !(found.length || silent.length)) return;  // moved on, or there is nothing to draw
  const into = document.createElement("div"), head = document.createElement("h2");
  head.textContent = found.some(rows => !quietSince(rows[0])) ? "Last 24 hours" : "Readings";
  const stopped = rows => quietSince(rows[0]);  // it has the chart to itself, for the day before it stopped and a little after
  const from = rows => stopped(rows) ? {from: Date.parse(stopped(rows)) - DAY, to: Date.parse(stopped(rows)) + DAY / 4} : {};
  drawWidgets(into, found.map(rows => ({title: chartTitle(rows) + (stopped(rows) ? `, last heard ${when(stopped(rows))}` : ""),
    url: "/charts/d-solo/one-chart/x?" + new URLSearchParams({panelId: 1, ...from(rows), "var-readings": JSON.stringify(rows.map(r => ({tag: r.tag, label: r.label, thing: rows.some(x => x.thing !== rows[0].thing) ? r.thing : "", unit: r.unit, stands: r.stands})))}) + "&hideLogo=true&theme={theme}",
    link: "/charts/d/readings?" + new URLSearchParams({"var-thing": `${got.namespace || ""}|${entity}`, ...from(rows)})})));
  const says = silent.map(r => Object.assign(document.createElement("p"), {className: "err", textContent: silence(r)}));
  const cant = Object.assign(document.createElement("p"), {className: "note cant", hidden: true});
  charted.box.replaceChildren(head, ...says, cant, into);
  placeCharts();
}
