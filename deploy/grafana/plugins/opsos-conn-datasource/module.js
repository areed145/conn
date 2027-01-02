/* What a view reads: Conn's API, at the address the browser already has open, with the sign-in of whoever is looking. So a view
   shows a person what Conn would, and there is no key here. No build step: Grafana loads this file as it is.

   A query has `tags`, readings as Sigint names them, or `thing`, whose readings it draws, with `unit` for only those in that unit.
   `thing` is "<namespace>|<Lattice id>", as the variables below give it, or a Lattice reference alone.
   A variable's query is "things <words>" or "units <thing>". */
define(["@grafana/data", "@grafana/runtime"], function (data, runtime) {
  "use strict";
  const NO_UNIT = "no unit";
  const LONGEST = 31 * 24;  // hours that Sigint gives at a time
  const MOST = 12;          // readings in one chart

  async function ask(path, params) {
    const r = await fetch(path + "?" + params, {credentials: "same-origin"});
    const got = await r.json().catch(() => ({}));
    if (r.status === 401) { signIn(); throw new Error("Sign in to Conn, then load this again"); }
    if (!r.ok) throw new Error(typeof got.detail === "string" ? got.detail : "Conn answered " + r.status);
    return got;
  }
  // A view that is left open outlives the sign-in. Conn's own pages go through the sign-in and come back, and so does this one.
  let going = false;
  async function signIn() {
    if (going || window.top !== window.self) return;
    going = true;
    const {sign_in} = await fetch("/api/session").then((r) => r.json()).catch(() => ({}));
    if (sign_in) location.assign("/login?next=" + encodeURIComponent(location.pathname + location.search));
    else going = false;
  }
  function of(thing) {
    const i = thing.indexOf("|"), p = new URLSearchParams({entity: thing.slice(i + 1)});
    if (i > 0) p.set("namespace", thing.slice(0, i));
    return p;
  }
  // A view asks for a thing's readings for its units and again for each chart, and Sigint reads a day of them each time.
  const KEEP = 20000;  // ms: less than the time between two refreshes, so that each one reads them again
  const kept = new Map();
  function readings(thing) {
    const had = kept.get(thing);
    if (had && (!had.at || Date.now() - had.at < KEEP)) return had.got;
    const one = {at: 0, got: read(thing)};  // `at` is when the answer came: until then everybody waits for the same one
    kept.set(thing, one);
    one.got.then(() => { one.at = Date.now(); }, () => { if (kept.get(thing) === one) kept.delete(thing); });
    return one.got;
  }
  async function read(thing) {
    const got = ((await ask("/api/trends/things", of(thing))).things || [])[0] || {};
    if (!(got.readings || []).length && got.note) throw new Error(got.note);
    return got.readings || [];
  }
  // A view opens on the first thing: one in alarm, or else the first with a reading that changed in the last day. Flat lines are
  // after those, and things with nothing of the last day to draw are last. Sigint reads them all at once, and the one that opens isn't read again.
  const LOOK = 12;
  async function worthFirst(found) {
    const look = found.slice(0, LOOK), space = (look[0] || {}).namespace, same = look.filter((t) => t.namespace === space);
    if (same.length < 2) return found;
    const p = new URLSearchParams(same.map((t) => ["entity", t.id]));
    if (space) p.set("namespace", space);
    const got = (await ask("/api/trends/things", p).catch(() => ({}))).things || [];
    if (got.length !== same.length) return found;
    const rank = new Map(same.map((t, i) => {
      const has = (got[i].readings || []).filter((r) => typeof r.now === "number" && !(Date.now() - Date.parse(r.at) > 864e5));
      if (has.length) kept.set(t.namespace + "|" + t.id, {at: Date.now(), got: Promise.resolve(got[i].readings)});
      return [t, !has.length ? 3 : has.some((r) => r.stands === "alert" || r.stands === "past") ? 0 : has.some((r) => r.varied !== false) ? 1 : 2];
    }));
    return same.sort((a, b) => rank.get(a) - rank.get(b)).concat(found.filter((t) => !rank.has(t)));
  }
  // The project that is shown in Conn, as its pages keep it in this browser (static/projects.js), or else this node's own.
  async function project() {
    const rows = await ask("/api/projects", "").catch(() => []), own = rows.find((p) => p.own);
    let here = "";
    try { here = (JSON.parse(localStorage.getItem("conn-console-kept")) || {}).project; } catch (e) { /* none is kept */ }
    if (here === "*") return {name: "", own: true};
    const row = rows.find((p) => p.name === here) || own;
    return row ? {name: row.name, own: !!row.own} : {name: "", own: true};
  }

  class Conn extends data.DataSourceApi {
    async query(o) {
      const inPage = o.targets.some((t) => t.readings);
      try {
        const got = await this.read(o);
        if (inPage) tell("", !got.data.some((f) => f.fields[1].values.length));
        return got;
      } catch (e) {
        if (inPage) tell(String((e && e.message) || e));
        throw e;
      }
    }

    async read(o) {
      const from = o.range.from.valueOf(), to = o.range.to.valueOf(), replace = runtime.getTemplateSrv();
      const over = to < Date.now() - 6e5;  // a time that is over has all its points, however long ago
      const hours = Math.max(1, Math.ceil(((over ? to : Date.now()) - from) / 36e5));
      if (hours > LONGEST) throw new Error("Sigint gives 31 days at a time: pick a shorter time");
      const frames = await Promise.all(o.targets.filter((t) => !t.hide).map(async (t) => {
        const fill = (x) => replace.replace(x, o.scopedVars);
        let about = (t.tags || []).map((x) => ({tag: fill(x)}));
        if (t.thing) {
          const thing = fill(t.thing), unit = t.unit ? fill(t.unit) : "";
          if (!thing) return [];
          about = (await readings(thing)).filter((r) => typeof r.now !== "string" && (!unit || (r.unit || NO_UNIT) === unit)).slice(0, MOST);
        }
        // a chart in one of Conn's pages: the page has read which there are, and gives them
        if (t.readings) about = JSON.parse(replace.replace(t.readings, o.scopedVars, "raw") || "[]");
        if (!about.length) return [];
        const p = new URLSearchParams(about.map((r) => ["tag", r.tag]));
        p.set("since", hours + "H");
        if (over) p.set("until", new Date(to).toISOString());
        const named = new Map(about.map((r) => [r.tag, r]));
        const got = await ask("/api/trends", p);
        if (got.note && !(got.tags || []).some((r) => (r.drawn || []).length)) throw new Error(got.note);
        return (got.tags || []).map((r) => {
          const rows = (r.drawn || []).map((d) => [Date.parse(d[0]), d[3]]).filter((d) => d[0] <= to), it = named.get(r.tag) || {};
          const name = it.label ? (it.thing ? it.thing + " " + it.label : it.label) : r.tag.split("/").pop();
          return data.toDataFrame({refId: t.refId, name, fields: [
            {name: "time", type: data.FieldType.time, values: rows.map((d) => d[0])},
            {name: "value", type: data.FieldType.number, config: {displayNameFromDS: name, unit: suffix(r.unit || it.unit), ...(t.readings ? limits(r, it, about.length) : {})}, values: rows.map((d) => d[1])},
          ]});
        });
      }));
      return {data: frames.flat()};
    }

    async metricFindQuery(query, o) {
      // What is typed comes in `searchFilter`. Until then Grafana leaves the text that stands for it as it is.
      const asked = runtime.getTemplateSrv().replace(query.replace(/\$\{?__searchFilter(:\w+)?\}?/g, ""), (o || {}).scopedVars).trim();
      const word = asked.split(" ")[0], rest = asked.slice(word.length).trim();
      if (word === "units") {
        if (!rest) return [];
        const all = (await readings(rest)).filter((r) => typeof r.now !== "string"), from = o && o.range ? o.range.from.valueOf() : 0;
        const drawn = all.filter((r) => r.at && Date.parse(r.at) >= from);  // the others would be empty charts
        const units = new Set((drawn.length ? drawn : all).map((r) => r.unit || NO_UNIT));
        return [...units].map((u) => ({text: u, value: u}));
      }
      if (word === "things") {
        const words = ((o || {}).searchFilter || rest).trim();
        const here = await project();
        const picked = words || !here.own ? [] : ((await ask("/api/info", "")).trends || []).filter((t) => t.entity)
          .map((t) => ({text: t.name, value: (t.namespace || "") + "|" + t.entity}));
        const found = picked.length ? [] : await ask("/api/things", new URLSearchParams(here.name ? {q: words, project: here.name} : {q: words}));
        const rows = words ? found : await worthFirst(found);
        return picked.concat(rows.map((t) => ({text: t.name, value: t.namespace + "|" + t.id})));
      }
      throw new Error("a variable asks for things or units, not " + word);
    }

    async testDatasource() {
      await ask("/api/info", "");
      return {status: "success", message: "Conn answers"};
    }
  }
  // Its alarms' limits, as dashed lines: of the only reading there is, or of each that stands out. All of six would hide the chart.
  function limits(r, it, of) {
    const has = (r.limits || []).filter((l) => !l.held);
    const at = [...new Set(has.flatMap((l) => [l.low, l.high]).filter((v) => typeof v === "number"))].sort((a, b) => a - b);
    if (!at.length || (of > 1 && it.stands !== "alert" && it.stands !== "past")) return {};
    const steps = [{value: -Infinity, color: "red"}].concat(at.map((value) => ({value, color: "red"})));
    return {thresholds: {mode: "absolute", steps}, custom: {thresholdsStyle: {mode: "dashed"}}};
  }
  // Conn's page puts a chart away that can't be drawn or has nothing in it, and says why in its place (static/thing-charts.js).
  function tell(error, empty) {
    if (window.parent !== window) window.parent.postMessage({connChart: {error, empty: !!empty}}, location.origin);
  }
  const suffix = (u) => (u ? "suffix: " + u : undefined);
  return {plugin: new data.DataSourcePlugin(Conn)};
});
