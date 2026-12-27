/* How to reach me (areed145/relay#223): the viewer's own ways, a test page through each, and saying it arrived. Loaded before the
   page's own script, whose main, api, esc, when and toast it uses, and alarms.js, whose send, field, picks and options it uses.
   Relay keeps the ways and sends the test. Each change is saved as it is made. */
const WHENS = {always: "Every page", failed: "If the ones above fail", unanswered: "If nobody answers"};
const HOW = {confirmed: "works", untested: "not tested", failing: "not working"};
const channelName = n => ({conn: "Conn", homeassistant: "Home Assistant phone", teams: "Teams"})[n] || n;  // as the site named it, or what it is
let asking = false;  // a change or a test is on its way, so the page's timer waits
let sent = {};  // test pages sent from here, by the way they went
const wayKey = w => w.channel + " " + w.address;

/* The first way is for every page, so what moves up there becomes that. */
function tidy(ways) { return ways.map((w, i) => ({channel: w.channel, address: w.address, when: i ? w.when : "always"})); }
/* Whether taking a way out leaves nothing a page was seen to arrive on. One for when nobody answers doesn't get the first page. */
function lastThatWorks(ways, i) {
  const left = ways.filter((_, n) => n !== i);
  return ways[i].state === "confirmed" && !tidy(left).some((w, n) => w.when !== "unanswered" && left[n].state === "confirmed");
}
function wayCard(w, i, mine, here) {
  const key = wayKey(w), waiting = sent[key] && !(w.confirmed && w.confirmed > sent[key].at);
  const how = w.state === "failing" ? `<p class="err">${esc(w.problem)}${w.failed ? `<span class="label">${when(w.failed)}</span>` : ""}</p>`
    : w.state === "confirmed" ? `<p class="label">A test arrived ${when(w.confirmed)}</p>`
    : `<p class="err">${w.confirmed ? `The newest test hasn't arrived. One did ${when(w.confirmed)}` : "Nobody has seen a page arrive here yet"}.</p>`;
  return `<div class="card" data-way="${i}"><p class="top"><b>${esc(channelName(w.channel))}</b><span class="chip ${w.state === "failing" ? "high" : w.state === "untested" ? "normal" : ""}">${HOW[w.state]}</span></p>
    <p class="address">${esc(w.name || w.address)}${here ? " (this device)" : ""}</p>
    ${i && mine ? `<select data-when="${i}" aria-label="When ${esc(w.channel)} is used">${options(WHENS, w.when)}</select>` : `<p class="label">${WHENS[w.when]}</p>`}${how}
    <div class="actions">${waiting ? `<button class="primary wide" data-arrived="${i}">It arrived</button>` : ""}
      <button class="${waiting ? "" : "primary"}${mine ? "" : " wide"}" data-test="${i}">Send ${waiting ? "another" : "a test"}</button>${mine ? `<button data-remove="${i}">Remove</button>` : ""}</div></div>`;
}
async function reachView() {
  const here = turn, [v, sub] = await Promise.all([api("/api/reach"), subscription()]);
  if (here !== turn) return;
  const mine = v.set_by === "self", site = v.set_by === "site", keep = mine || site ? v.ways : [];
  const now = w => !!sub && sentTo(w, sub.endpoint), onThis = w => now(w) || hadHere().some(e => sentTo(w, e));  // where this device is reached, or was
  if (keep.some(now)) noteHere([...hadHere(), sub.endpoint]);  // one turned on before addresses were noted, or on another visit
  const channels = Object.fromEntries(v.channels.map(c => [c.name, c]));
  main.innerHTML = `<h1>How to reach me</h1>
    <p class="meta"><span>Pages for <b>${esc(v.person)}</b></span>${mine && v.changed ? `<span>changed ${when(v.changed.at)}</span>` : ""}</p>
    ${v.problem ? `<div class="card"><p class="err"><b>Pages can't reach you now.</b><br>${esc(v.problem)}</p></div>` : ""}
    ${site ? `<p class="note">This is how the site is set up. Change it and it is yours.</p>` : v.set_by === "everyone" ? `<p class="note">Pages for you go where everyone's go. Add your own to change that.</p>` : ""}
    ${v.ways.map((w, i) => wayCard(w, i, mine || site, onThis(w))).join("")}
    ${v.channels.length ? `<h2>Add a way</h2><div id="add">${field("Through", picks("channel", Object.fromEntries(v.channels.map(c => [c.name, esc(channelName(c.name))])), ""))}<div id="where"></div></div>` : ""}
    ${mine ? `<p class="note"><a href="#" id="back">Go back to how the site has it</a></p>` : ""}`;
  const busy = on => { asking = on; main.querySelectorAll("button, select").forEach(b => b.disabled = on); };
  const redraw = () => { asking = false; if (location.hash === "#/reach") return route(); };
  const attempt = async f => { busy(true); try { await f(); } catch (e) { toast(e.message); if (e.status !== 409) { busy(false); return; } } await redraw(); };
  const keepWays = async (ways, said) => { await send("save_reach", null, {reach: {ways: tidy(ways)}, version: v.version}); toast(said); };
  const save = (ways, said) => attempt(() => keepWays(ways, said));
  const each = (name, on, f) => main.querySelectorAll(`[data-${name}]`).forEach(b => b[on] = () => f(+b.dataset[name], b));
  each("test", "onclick", i => attempt(async () => {
    const w = v.ways[i], at = new Date().toISOString(), got = await send("test_reach", null, {channel: w.channel, address: w.address});
    if (got.sent === false) return toast("It wasn't sent: " + got.problem);
    sent[wayKey(w)] = {test: got.test, at};
    toast(got.sent ? "Sent. Tap it when it arrives" : got.problem);
  }));
  each("arrived", "onclick", i => attempt(async () => { await send("confirm_reach", null, {test: sent[wayKey(v.ways[i])].test}); delete sent[wayKey(v.ways[i])]; toast("Good: pages reach you there"); }));
  each("remove", "onclick", (i, b) => {
    if (keep.length === 1) return toast("That is the only way to reach you. Add another first");
    if (lastThatWorks(keep, i) && !b.dataset.sure) {
      b.dataset.sure = "yes"; b.textContent = "Remove anyway";
      return toast("Nobody has seen a page arrive through what is left. Send a test there first");
    }
    attempt(async () => {
      await keepWays(keep.filter((_, n) => n !== i), "Removed");
      if (now(v.ways[i])) await sub.unsubscribe().catch(() => {});  // only now: until Relay lets go of it, pages still come here
    });
  });
  each("when", "onchange", (i, b) => save(keep.map((w, n) => n === i ? {...w, when: b.value} : w), "Saved"));
  const back = document.getElementById("back");
  if (back) back.onclick = e => { e.preventDefault(); attempt(async () => { await send("clear_reach", null, {version: v.version}); toast("Back to how the site has it"); }); };
  main.querySelectorAll('[data-set="channel"]').forEach(b => b.onclick = () => {
    turn++;  // a redraw still on its way must not wipe the form
    const c = channels[b.dataset.to], taken = keep.filter(w => w.channel === c.name).map(w => w.address), left = c.addresses.filter(a => !taken.includes(a));
    main.querySelectorAll('[data-set="channel"]').forEach(x => x.setAttribute("aria-pressed", x === b));
    const timing = keep.length ? field("When", `<select id="when">${options(WHENS, "always")}</select>`) : "";
    const chosen = () => (document.getElementById("when") || {}).value || "always";
    if (c.type === "webpush") {
      // One that stopped working is replaced where it stands, so it can be the only way too.
      const at = keep.findIndex(now), old = at < 0 ? keep.findIndex(onThis) : at, works = keep.some(w => now(w) && w.state !== "failing") && madeFor(sub, c.key);
      const no = works ? "This device gets them already." : noPush();
      document.getElementById("where").innerHTML = no ? `<p class="note" id="no-push">${no}</p>`
        : `${old < 0 ? timing : ""}<div class="actions"><button class="primary wide" id="save-way">Turn on notifications ${old < 0 ? "" : "again "}on this device</button></div>`;
      if (!no) document.getElementById("save-way").onclick = () => {
        // The browser's own address goes only if it is the one that stopped: someone else who signs in here may be reached on it.
        const on = turnOnPush(c.key, at >= 0), w = old < 0 ? chosen() : keep[old].when;  // at once: a browser lets a page ask only while it answers a tap
        attempt(async () => {
          const way = {channel: c.name, address: await on, when: w};
          await keepWays(old < 0 ? [...keep, way] : keep.map((x, n) => n === old ? way : x).filter(x => x === way || !onThis(x)), "They are on. Now send a test");
        });
      };
      return;
    }
    document.getElementById("where").innerHTML = field(esc(c.address_is), left.length ? `<select id="address">${options(Object.fromEntries(left.map(a => [a, a])), left[0])}</select>`
      : `<input id="address" type="${c.type === "email" ? "email" : "text"}" autocapitalize="off" autocorrect="off" autocomplete="${c.type === "email" ? "email" : "off"}" spellcheck="false">`) +
      timing + `<div class="actions"><button class="primary wide" id="save-way">Add it</button></div>`;
    document.getElementById("save-way").onclick = () => {
      const address = document.getElementById("address").value.trim();
      if (!address) return toast("Where should it go?");
      save([...keep, {channel: c.name, address, when: chosen()}], "Added. Now send it a test");
    };
  });
}
/* Where a test page's link lands: opening it says it arrived, once. */
async function arrived(test) {
  const here = turn;
  await api("/api/session");  // signs in again first if that ran out: what follows isn't sent twice
  const got = await api("/api/act", {method: "POST", again: true, body: JSON.stringify({action: "confirm_reach", target: null, fields: {test}})});
  sent = {};
  toast(got.state === "confirmed" ? `It arrived: pages reach you through ${channelName(got.channel)}` : `It arrived, but ${channelName(got.channel)} has had a problem since`);
  if (here !== turn) return;
  history.replaceState(null, "", "#/reach");
  await reachView();
}

/* On the first page: who is on call and might not be reached, each person once with their roles. Yours comes first, with the way to
   put it right; the others' are folded, since only they can. Drawn again at once, as the pieces are. */
let whoIsOn = {rows: [], viewer: ""}, othersOpen = false;
function mightNotArrive(rows, viewer) {
  const people = new Map();
  for (const r of rows) for (const [who, why] of Object.entries(r.doubts || {})) people.set(who, {why, roles: [...(people.get(who) || {roles: []}).roles, r.role]});
  const mine = people.get(viewer);
  people.delete(viewer);
  const others = [...people].map(([who, x]) => `<p><b>${esc(who)}</b>: ${esc(x.why)}<span class="label">on call as ${esc(x.roles.join(", "))}</span></p>`);
  return (mine ? `<h2>A page to you might not arrive</h2><div class="card"><p class="err">${esc(mine.why)}<span class="label">you are on call as ${esc(mine.roles.join(", "))}</span></p>
      <p><a href="#/reach">Change or test how you are reached</a></p></div>` : "") +
    (others.length ? `<details id="others-reach" class="card"${othersOpen ? " open" : ""}><summary>A page to ${others.length === 1 ? "1 other person" : `${others.length} others`} on call might not arrive</summary>${others.join("")}</details>` : "");
}
/* What was last heard goes up at once, and what is heard now takes its place. The list stays open once it was opened. */
function onCallWarning(viewer) {
  const show = () => {
    const d = document.getElementById("on-call");
    if (!d) return;
    d.innerHTML = mightNotArrive(whoIsOn.rows, whoIsOn.viewer);
    const others = document.getElementById("others-reach");
    if (others) others.ontoggle = () => { othersOpen = others.open; };
  };
  show();
  api("/api/on-call").then(rows => { whoIsOn = {rows, viewer}; show(); }).catch(() => {});
}
