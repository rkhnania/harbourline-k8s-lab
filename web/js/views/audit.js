"use strict";
/* Plimsoll Portal - view: audit
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// ------------------------------------------------------------------ audit
views.audit = {
  title: "Audit", sub: "Stock re-derived from the ledger and reconciled",
  async load() {
    const [rec, thr] = await Promise.all([get("/reports/reconciliation"), get("/reports/throughput")]);
    return { rec, thr, at: new Date() };
  },
  paint(d) {
    const ok = d.rec.balanced;
    const reasons = Object.entries(d.thr.by_reason || {});
    const maxR = Math.max(1, ...reasons.map(([, v]) => v.units));
    const actors = Object.entries(d.thr.by_actor || {});
    const maxA = Math.max(1, ...actors.map(([, v]) => v.units));
    return `<div class="audit-v3">
      <section class="verdict ${ok ? "ok" : "bad"}">
        <div class="v-badge ${ok ? "t-ok" : "t-bad"}">${ic(ok ? "audit" : "audit-bad")}</div>
        <div class="v-body">
          <div class="v-eyebrow">Ledger vs balance</div>
          <h2 class="v-title">${ok ? "In balance" : `Out of balance — ${plural(d.rec.discrepancy_count, "discrepancy", "discrepancies")}`}</h2>
          <p class="v-text">${ok
            ? "Every unit on hand is accounted for by a movement. Stock is re-derived from the append-only ledger and compared with the balance table, and they agree."
            : "The balance table holds stock the ledger cannot explain. Something changed stock without writing a movement — a manual fix, a migration, or a service that skipped the ledger. Count the locations below."}</p>
          <div class="v-meta">${ic("clock")} Checked ${esc(dtf.format(d.at))} · answered by Insight on <span class="loc">${esc(d.rec.host || "—")}</span></div>
        </div>
        <button type="button" class="btn btn-secondary" data-action="refresh">${ic("refresh")}Re-run check</button>
      </section>

      ${ok ? "" : `<section class="card panel a-count">
        <div class="card-head"><div><h2>Locations to count</h2><div class="sub">Where the balance and the ledger disagree</div></div></div>
        <div class="tbl-wrap"><table class="tbl rec">
          <thead><tr><th>Item</th><th>Location</th><th class="num">Balance</th><th class="num">Ledger</th><th class="num">Difference</th></tr></thead>
          <tbody>${d.rec.discrepancies.map(x => `<tr>
            <td class="full" data-label="Item"><span class="sku">${esc(x.sku)}</span></td>
            <td data-label="Location"><span class="loc">${esc(x.location)}</span></td>
            <td class="num" data-label="Balance">${fmt(x.balance)}</td>
            <td class="num" data-label="Ledger">${fmt(x.ledger)}</td>
            <td class="num" data-label="Difference"><span class="qty" style="color:var(--bad)">${x.difference > 0 ? "+" : ""}${fmt(x.difference)}</span></td>
          </tr>`).join("")}</tbody></table></div>
      </section>`}

      <div class="two-col">
        <section class="card panel">
          <div class="card-head"><div><h2>${ic("layers")}Throughput by movement</h2><div class="sub">Units moved, all time</div></div></div>
          ${reasons.length ? `<div class="bars">${reasons.map(([k, v]) => { const R = REASONS[k] || { label: k, tone: "slate" };
            return `<div class="bar-row"><div class="lab">${pill(R, k)}</div>
              <div class="progress bar-${R.tone === "teal" ? "teal" : R.tone === "slate" ? "info" : R.tone}"><span style="width:${pct(v.units, maxR)}%"></span></div>
              <div class="val">${fmt(v.units)}<small>${plural(v.movements, "move")}</small></div></div>`; }).join("")}</div>`
            : emptyState("layers", "slate", "No movements yet", "Throughput appears once stock starts moving.")}
        </section>
        <section class="card panel">
          <div class="card-head"><div><h2>${ic("user")}Throughput by operator</h2><div class="sub">Attribution survives the session that did the work</div></div></div>
          ${d.thr.by_actor_role ? emptyState("user", "slate", "For managers", "How much each person moved is shown to managers. The ledger still shows who made each movement.")
            : actors.length ? `<div class="bars">${actors.map(([k, v]) => { const a = parseActor(k);
            return `<div class="bar-row"><div class="lab">${whoCell(k)}</div>
              <div class="progress ${a.sys ? "bar-info" : ""}"><span style="width:${pct(v.units, maxA)}%"></span></div>
              <div class="val">${fmt(v.units)}<small>units</small></div></div>`; }).join("")}</div>`
            : emptyState("user", "slate", "No operators yet", "Every movement records who made it.")}
        </section>
      </div></div>`;
  },
};
