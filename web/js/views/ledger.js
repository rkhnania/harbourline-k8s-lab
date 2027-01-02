"use strict";
/* Plimsoll Portal - view: ledger
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// ----------------------------------------------------------------- ledger
views.ledger = {
  title: "Ledger", sub: "Every stock movement, append-only",
  async load() {
    const [moves, skus] = await Promise.all([get(`/api/movements?limit=${LEDGER_PAGE}${ledgerSince()}`), skuMap()]);
    return { moves, skus, more: moves.length === LEDGER_PAGE };
  },
  paint(d) {
    const n = { ALL: d.moves.length }; d.moves.forEach(m => { n[m.reason] = (n[m.reason] || 0) + 1; });
    const chip = (r, label) => `<button type="button" class="chip" data-reason="${r}" aria-pressed="${ui.ledgerReason === r}">${esc(label)} <span class="n">${fmt(n[r] || 0)}</span></button>`;
    // v3 (19 Dec 2026): what the loaded period adds up to, before the rows.
    const sum = k => d.moves.filter(m => m.reason === k).reduce((t, m) => t + m.qty, 0);
    const stat = (icon, tone, label, val) => `<div class="l-stat"><span class="l-ic t-${tone}">${ic(icon)}</span><span><b>${val}</b>${label}</span></div>`;
    return `<section class="card panel ledger-v3">
      <div class="card-head"><div><h2>${ic("ledger")}Movements</h2>
          <div class="sub">${esc(LEDGER_RANGE_LABEL[ui.ledgerRange])} · append-only: a movement is never edited or deleted, only answered by another</div></div>
        <div class="ledger-tools">
          <div class="seg sm" role="tablist" aria-label="Period">${[["1", "Today"], ["7", "7d"], ["30", "30d"], ["all", "All"]].map(([k, l]) =>
            `<button type="button" role="tab" data-range="${k}" aria-selected="${ui.ledgerRange === k}">${l}</button>`).join("")}</div>
          <button type="button" class="btn btn-secondary btn-sm" data-action="export">${ic("ledger")}Export CSV</button>
        </div></div>
      <div class="l-stats">
        ${stat("inbound", "info", "received", `+${fmt(sum("RECEIPT"))}`)}
        ${stat("move", "violet", "put away", fmt(sum("PUTAWAY")))}
        ${stat("pick", "teal", "picked", fmt(sum("PICK")))}
        ${stat("send", "warn", "dispatched", `−${fmt(sum("DISPATCH"))}`)}
        ${stat("adjust", "slate", "movements", fmt(d.moves.length))}
      </div>
      <div class="toolbar">
        <div class="search">${ic("search")}
          <input class="input" id="ledger-q" type="search" placeholder="Search SKU, location or operator"
                 value="${esc(ui.ledgerQuery)}" aria-label="Search the ledger" autocomplete="off"><kbd>/</kbd></div>
      </div>
      <div class="chips" role="group" aria-label="Filter by movement type">
        ${chip("ALL", "All")}${Object.keys(REASONS).map(r => chip(r, REASONS[r].label)).join("")}
      </div>
      <div id="rows">${this.rows(d)}</div>
      ${d.more ? `<div class="more"><button type="button" class="btn btn-ghost btn-sm" data-action="more">Load older movements</button></div>` : ""}
    </section>`;
  },
  rows(d) {
    const q = ui.ledgerQuery.trim().toLowerCase();
    const rows = d.moves.filter(m =>
      (ui.ledgerReason === "ALL" || m.reason === ui.ledgerReason) &&
      (!q || [m.sku, m.from_location, m.to_location, parseActor(m.actor).who, m.actor].join(" ").toLowerCase().includes(q)));
    if (!rows.length) return emptyState("ledger", "slate", "No movements match",
      d.moves.length ? "Try another movement type or a different search." : "Nothing has moved yet.");
    const end = (loc, word) => loc ? `<span>${esc(loc)}</span>` : `<span class="ext">${word}</span>`;
    return `<div class="tbl-wrap"><table class="tbl rec">
      <thead><tr><th>When</th><th>Movement</th><th>Item</th><th>Route</th><th class="num">Qty</th><th>By</th></tr></thead>
      <tbody>${rows.map(m => { const R = REASONS[m.reason]; const s = d.skus[m.sku] || {};
        const sign = !m.from_location ? "plus" : !m.to_location ? "minus" : "";
        return `<tr>
          <td data-label="When">${timeTag(m.occurred_at)}<div class="desc">#${m.id}</div></td>
          <td data-label="Movement">${pill(R, m.reason)}${m.correction ? `<div class="desc">${esc(WRONG[m.correction] || m.correction)}</div>` : ""}</td>
          <td class="full" data-label="Item"><div class="sku">${esc(m.sku)}${haz(s.hazard_class, s.dg_class)}</div><div class="desc">${esc(s.description || "")}</div></td>
          <td data-label="Route"><span class="route">${end(m.from_location, m.reason === "RECEIPT" ? "Supplier" : m.correction ? "Correction" : "Count")}${ic("arrow")}${end(m.to_location, m.correction ? "Correction" : "Customer")}</span></td>
          <td class="num" data-label="Qty"><span class="qty ${sign}">${sign === "plus" ? "+" : sign === "minus" ? "−" : ""}${fmt(m.qty)}</span></td>
          <td data-label="By">${whoCell(m.actor)}${m.reported_by && m.reported_by !== m.actor ? `<div class="desc">reported by ${esc(parseActor(m.reported_by).who)}</div>` : ""}</td>
        </tr>`; }).join("")}</tbody></table></div>
      <div class="tbl-foot"><span>Showing <b>${fmt(rows.length)}</b> of ${plural(d.moves.length, "movement")}${d.more ? " loaded" : ""}</span><span>${esc(LEDGER_RANGE_LABEL[ui.ledgerRange])} · newest first · append-only</span></div>`;
  },
};
