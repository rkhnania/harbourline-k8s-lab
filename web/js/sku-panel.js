"use strict";
/* Plimsoll Portal - SKU panel
   One SKU: locations, 30-day history, recent movements.
*/

// ------------------------------------------------------------ SKU panel
// Everything about one SKU in one place: where it is, how it has moved, and
// its own on-hand history from the ledger.
async function openSku(sku) {
  if (gate.on) return;
  const dlg = $("#drawer"), body = $("#drawer-body");
  body.innerHTML = `<div class="dr-head"><div><h2 id="drawer-title">${esc(sku)}</h2><p>Loading…</p></div>
    <button type="button" class="icon-btn" data-close aria-label="Close">${ic("x")}</button></div>
    <div class="dr-sec"><div class="sk" style="height:28px;width:40%"></div><div class="sk" style="height:90px;margin-top:14px"></div></div>`;
  if (!dlg.open) dlg.showModal();
  let skus, stock, daily, moves;
  try {
    [skus, stock, daily, moves] = await Promise.all([skuMap(), get(`/api/stock?sku=${encodeURIComponent(sku)}`),
      get(`/reports/daily?days=30&sku=${encodeURIComponent(sku)}`).then(r => r.days, () => null),
      get(`/api/movements?sku=${encodeURIComponent(sku)}&limit=8`)]);
  } catch (e) { body.querySelector(".dr-sec").innerHTML = emptyState("alert", "bad", "Couldn't load this SKU", e.message); return; }
  const s = skus[sku] || {}, lines = stock.lines.filter(l => l.qty > 0);
  body.innerHTML = `<div class="dr-head"><div><h2 id="drawer-title">${esc(sku)}${haz(s.hazard_class, s.dg_class)}</h2><p>${esc(s.description || "")}${s.uom ? ` · ${esc(s.uom)}` : ""}</p></div>
      <button type="button" class="icon-btn" data-close aria-label="Close">${ic("x")}</button></div>
    <div class="dr-sec"><h3>On hand</h3>
      <div class="dr-total">${fmt(stock.on_hand)}<small>${esc(s.uom || "units")} in ${plural(lines.length, "location")}</small></div>
      ${lines.length ? `<ul class="dr-locs" style="margin-top:12px">${lines.map(l => `<li><span><span class="loc">${esc(l.location)}</span> ${zoneTag(l.zone)}</span>
          <span class="q">${fmt(l.qty)}</span>
          <button type="button" class="btn btn-secondary btn-sm" data-action="move" data-sku="${esc(sku)}" data-loc="${esc(l.location)}" data-qty="${l.qty}">${ic("move")}Move</button></li>`).join("")}</ul>` : ""}
    </div>
    <div class="dr-sec"><h3>Last 30 days</h3>
      ${daily ? `<div class="trend" id="sku-trend" tabindex="0" role="img" aria-label="${esc(sku)} on hand over 30 days, from ${fmt(daily[0].on_hand)} to ${fmt(daily[daily.length - 1].on_hand)}"></div>`
              : `<p class="muted" style="margin:0">History unavailable - Insight did not answer.</p>`}</div>
    <div class="dr-sec" style="border-bottom:0"><h3>Recent movements</h3>
      ${moves.length ? `<ul class="dr-moves">${moves.map(m => { const R = REASONS[m.reason] || { tone: "slate", icon: "adjust", label: m.reason };
          return `<li><span class="f-ico t-${R.tone}">${ic(R.icon)}</span>
            <span>${esc(R.label)} <b>${fmt(m.qty)}</b> ${m.from_location ? `<span class="loc">${esc(m.from_location)}</span>` : ""}${m.from_location && m.to_location ? " → " : ""}${m.to_location ? `<span class="loc">${esc(m.to_location)}</span>` : ""}
              <span class="desc" style="display:block">${esc(parseActor(m.actor).who)}</span></span>
            <span class="t">${timeTag(m.occurred_at)}</span></li>`; }).join("")}</ul>
        <p style="margin:14px 0 0"><a class="link" href="#ledger" data-ledger-sku="${esc(sku)}">Full history in the ledger ${ic("chevron")}</a></p>`
        : `<p class="muted" style="margin:0">No movements yet.</p>`}</div>`;
  const t = $("#sku-trend"); if (t && daily) drawTrend(t, daily);
}
$("#drawer").addEventListener("click", e => {
  if (e.target.id === "drawer" || e.target.closest("[data-close]")) return void $("#drawer").close();
  const lk = e.target.closest("[data-ledger-sku]");
  if (lk) { e.preventDefault(); ui.ledgerQuery = lk.dataset.ledgerSku; ui.ledgerRange = "all"; ui.ledgerReason = "ALL";
    $("#drawer").close(); if (current === "ledger") renderView({ quiet: true }); else location.hash = "#ledger"; }
});
