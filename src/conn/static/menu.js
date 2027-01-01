/* The deployment's own menu of sites (`menu` in the config), at the left of a page's header. Its script gives the page
   KKSwitcher.mount(header, "conn"). Without one, or before someone signs in, the header stays as it is. */
async function siteMenu(header) {
  try {
    const {sign_in} = await (await fetch("/api/session")).json();
    const token = sign_in ? "" : localStorage.getItem("conn-token") || "";
    const r = await fetch("/api/menu", {headers: token ? {Authorization: "Bearer " + token} : {}, redirect: "manual"});
    if (r.status !== 200) return;
    const s = document.createElement("script");
    s.textContent = await r.text();
    document.head.append(s);
    KKSwitcher.mount(header, "conn");
  } catch (e) { console.warn("no menu of sites:", e.message); }
}
/* Conn's own menu, at the right of the same header (site-menu.js): `actions`, the docs and the code, light or dark, who is signed in,
   and the version. Signing out submits the page's own form, `#me`. */
function connMenu(header, actions, more) {
  const code = "https://github.com/areed145/conn";
  const menu = window.KKSiteMenu && KKSiteMenu.mount(header, {name: "Conn", actions, docs: "https://areed145.github.io/conn/", repo: code, ...more});
  if (!menu) return null;
  fetch("/api/session").then(r => r.json()).then(s => {
    if (s.name) menu.update({account: {name: s.name, signOut: () => document.getElementById("me").requestSubmit()}});
  }).catch(() => {});
  fetch("/healthz").then(r => r.json()).then(h => { if (h.commit) menu.update({version: {commit: h.commit, repo: code}}); }).catch(() => {});
  return menu;
}
