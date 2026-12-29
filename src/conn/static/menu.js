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
