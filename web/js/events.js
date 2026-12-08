"use strict";
/* Plimsoll Portal - events
   Event delegation and keyboard shortcuts.
*/

// -------------------------------------------------------------- delegation
document.addEventListener("click", e => {
  const act = e.target.closest("[data-action]");
  if (act) {
    const a = act.dataset.action;
    if (a === "refresh") return void refreshAll();
    if (a === "theme") return void toggleTheme();
    if (a === "operator") return void (auth.user() ? accountMenu() : editOperator(false));
    if (a === "signin") return void auth.login();
    if (a === "find") return void finder.open();
    if (a === "export") return void ledgerExport(act);
    if (a === "more") return void ledgerMore(act);
    if (a === "move" && act.closest("#drawer")) $("#drawer").close();
    if (a === "receive") return void doReceive(act);
    if (a === "pick") return void doPick(act);
    if (a === "move") return void doMove(act);
    if (a === "dispatch") return void doDispatch(act);
  }
  const sp = e.target.closest("[data-skupanel]");
  if (sp) return void openSku(sp.dataset.skupanel);
  const rg = e.target.closest("[data-range]");
  if (rg) { ui.ledgerRange = rg.dataset.range; return void renderView({ quiet: true }); }
  const tr = e.target.closest("[data-trend]");
  if (tr && viewData && viewData.daily) {
    ui.trendDays = Number(tr.dataset.trend);
    $$("[data-trend]").forEach(b => b.setAttribute("aria-selected", String(b === tr)));
    $("#trend-body").innerHTML = views.overview.trendSummary(viewData.daily);
    views.overview.after(viewData); return;
  }
  const fd = e.target.closest("[data-find]");
  if (fd) { e.preventDefault(); return void findStock(fd.dataset.find); }
  const z = e.target.closest("[data-zone]");
  if (z && current === "stock") {
    ui.stockZone = z.dataset.zone;
    $$("[data-zone]").forEach(c => c.setAttribute("aria-pressed", String(c === z)));
    $("#rows").innerHTML = views.stock.rows(viewData); return;
  }
  const r = e.target.closest("[data-reason]");
  if (r && current === "ledger") {
    ui.ledgerReason = r.dataset.reason;
    $$("[data-reason]").forEach(c => c.setAttribute("aria-pressed", String(c === r)));
    $("#rows").innerHTML = views.ledger.rows(viewData); return;
  }
  const t = e.target.closest("[data-outtab]");
  if (t && current === "outbound") {
    ui.outTab = t.dataset.outtab;
    $("#view").innerHTML = `<div>${views.outbound.paint(viewData)}</div>`;
    const sel = $(`[data-outtab="${ui.outTab}"]`); if (sel) sel.focus();
  }
});
document.addEventListener("input", e => {
  if (e.target.id === "stock-q")  { ui.stockQuery = e.target.value;  $("#rows").innerHTML = views.stock.rows(viewData); }
  if (e.target.id === "ledger-q") { ui.ledgerQuery = e.target.value; $("#rows").innerHTML = views.ledger.rows(viewData); }
});
document.addEventListener("change", e => {
  if (e.target.id === "stock-empty") { ui.hideEmpty = e.target.checked; $("#rows").innerHTML = views.stock.rows(viewData); }
  if (e.target.matches('#modal select[name="to"]')) {         // Move: cap at the destination's free space
    const f = Number(e.target.selectedOptions[0].dataset.free), q = $('#modal input[name="qty"]'), avail = Number(q.dataset.avail);
    q.max = Math.min(avail, f); if (Number(q.value) > Number(q.max)) q.value = q.max;
    $("#move-hint").textContent = moveHint($("#move-hint").dataset.from, avail, e.target.value, f);
  }
});
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); if (!$("#palette").open) finder.open(); return; }
  if (e.target.closest("input, select, textarea, dialog") || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") { e.preventDefault(); const s = $("#stock-q, #ledger-q"); s ? s.focus() : finder.open(); }
  if (e.key === "r" || e.key === "R") { e.preventDefault(); refreshAll(); }
});
// Enter in a quantity box performs that row's action.
document.addEventListener("keydown", e => {
  if (e.key !== "Enter" || !e.target.closest(".qty-ctl input")) return;
  e.preventDefault(); const b = e.target.closest(".qty-ctl").querySelector("button"); if (b && !b.disabled) b.click();
});
