/* Charts of what a page is about, from Conn's own Grafana: on a thing's page, and on an open case's for the thing it is about. Sigint says
   which readings there are and which stands out, and that one's chart is first. Nothing here needs setting up, and it is empty where there
   is no Grafana. Loaded before the page's own script, whose main, turn and api it uses, as it does drawWidgets. */
const MOST_CHARTS = 3, MOST_LINES = 6;
const STANDS = ["alert", "past", "moved"];
/* A chart for each reading that is in alarm or past its limit, as beside others its own rise would be a flat line. Then one for the rest of each unit. */
function chartsOf(readings) {
  const rank = r => r.stands ? STANDS.indexOf(r.stands) : (r.watched || []).length ? 5 : 6;
  const charts = new Map(), rows = readings.filter(r => typeof r.now === "number" && !r.states).sort((a, b) => rank(a) - rank(b));
  const key = r => rank(r) < 2 ? r.tag : "unit " + (r.unit || "");
  rows.forEach(r => charts.set(key(r), [...charts.get(key(r)) || [], r]));
  return [...charts.values()].slice(0, MOST_CHARTS).map(u => u.slice(0, MOST_LINES));
}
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
/* `site` is the one a case is of, which says which project its thing is in. */
async function drawCharts(entity, site = "") {
  if (charted.of === entity) return placeCharts();
  if (!charted.box) {
    charted.box = Object.assign(document.createElement("aside"), {id: "charts", hidden: true});
    main.after(charted.box);
    new MutationObserver(placeCharts).observe(main, {childList: true});
    const sizes = new ResizeObserver(placeCharts);
    [main, charted.box, document.body].forEach(e => sizes.observe(e));
  }
  charted.of = entity; charted.box.replaceChildren();
  if (!await canChart()) return;
  if (!projects.rows.length) await readProjects();
  const own = projects.rows.find(p => p.own), of = projects.rows.find(p => (p.sites || []).includes(site)) || projects.rows.find(p => p.name === projects.here) || own;
  let found = [], space = "";
  for (const p of new Set([of, own])) {  // a link can open a thing of this node's own while another project is shown
    space = p ? p.name : "";
    const got = await api(`/api/trends/things?entity=${encodeURIComponent(entity)}${space ? "&namespace=" + encodeURIComponent(space) : ""}`).catch(() => null);
    if (!got) { if (charted.of === entity) charted.of = ""; return; }  // tried again when the page is next drawn
    if ((found = chartsOf((got.things[0] || {}).readings || [])).length) break;
  }
  if (charted.of !== entity || !found.length) return;  // moved on, or there is nothing to draw
  const into = document.createElement("div"), head = document.createElement("h2");
  head.textContent = "Last 24 hours";
  drawWidgets(into, found.map(rows => ({title: chartTitle(rows),
    url: "/charts/d-solo/one-chart/x?" + new URLSearchParams({panelId: 1, "var-readings": JSON.stringify(rows.map(r => ({tag: r.tag, label: r.label, thing: rows.some(x => x.thing !== rows[0].thing) ? r.thing : "", unit: r.unit, stands: r.stands})))}) + "&hideLogo=true&theme={theme}",
    link: "/charts/d/readings?" + new URLSearchParams({"var-thing": `${space}|${entity}`})})));
  charted.box.replaceChildren(head, into);
  placeCharts();
}
