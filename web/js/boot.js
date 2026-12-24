"use strict";
/* Plimsoll Portal - boot
   Logo, favicon, sign-in completion, first route, timers.
*/

// --------------------------------------------------------------------- boot
const MARK = `<svg viewBox="0 0 64 64" role="img" aria-label="Harbourline logo">
  <g fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round" stroke-width="4.4">
    <circle cx="32" cy="13.6" r="4.6"/><path d="M32 18.2V45"/><path d="M23 24.6h18"/>
    <path d="M17.6 31.6c0 8 6.4 13.4 14.4 13.4s14.4-5.4 14.4-13.4"/></g>
  <path d="M9 54.2c4.6 0 4.6-3.6 9.2-3.6s4.6 3.6 9.2 3.6 4.6-3.6 9.2-3.6 4.6 3.6 9.2 3.6 4.6-3.6 9.2-3.6"
        fill="none" stroke="#fff" stroke-width="3.6" stroke-linecap="round" opacity=".88"/></svg>`;
$$("[data-logo]").forEach(el => { el.innerHTML = MARK; });
$("#favicon").href = "data:image/svg+xml," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
   <stop offset="0" stop-color="#0369a1"/><stop offset="1" stop-color="#0d9488"/></linearGradient></defs>
   <rect width="64" height="64" rx="15" fill="url(#g)"/>${MARK.replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "")}</svg>`);

window.addEventListener("hashchange", () => { window.scrollTo(0, 0); route().then(() => $("#view").focus({ preventScroll: true })); });
// A return from Keycloak (?code=...) is redeemed before anything is fetched,
// so the first requests already carry the token. Signed out, with Keycloak
// beside this host, the gate is all there is.
(OIDC ? auth.completeLogin() : Promise.resolve()).finally(() => {
  if (OIDC && !auth.user()) return void gate.show();
  renderOperator();
  route();
  refreshMeta();
  assistant.start();
});
setInterval(() => { if (!document.hidden) refreshMeta(); }, 20000);
setInterval(stamp, 5000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshMeta(); });
