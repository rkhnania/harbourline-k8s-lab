"use strict";
/* Plimsoll Portal - view: inbound
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// ---------------------------------------------------------------- inbound
views.inbound = {
  title: "Inbound", sub: "Receive goods against expected loads",
  async load() {
    const [list, skus, stock, locs] = await Promise.all([get("/api/receipts"), skuMap(), get("/api/stock"), locList()]);
    const details = await Promise.all(list.map(r => get(`/api/receipts/${encodeURIComponent(r.id)}`)));
    return { list, details, skus, stock, locs };
  },

  // Where received stock should go. The rules a putaway supervisor would
  // give, in order - and never more than a location has room for (the
  // database refuses overfill since migration 003, so a plan that ignored
  // capacity would only produce refusals):
  //   1. the pick face already holding this SKU - saves a replenishment trip
  //   2. bulk already holding this SKU - keeps it together, most room first
  //   3. any other bulk location, most room first
  // Dangerous goods go only to a bay for their class, and nothing else goes
  // there (dgProblem in api.js; the database refuses it since migration 006).
  // One shared view of free space across all lines, so two lots are never
  // planned into the same space. A plan, not a reservation: Core decides.
  putawayPlan(stock, locs, skus) {
    const total = {}, holds = {};
    stock.lines.filter(l => l.qty > 0).forEach(l => {
      total[l.location] = (total[l.location] || 0) + l.qty; (holds[l.location] ||= new Set()).add(l.sku); });
    const free = {}; locs.forEach(l => { free[l.code] = Math.max(0, l.capacity - (total[l.code] || 0)); });
    const locOf = Object.fromEntries(locs.map(l => [l.code, l]));
    const okFor = (sku, code) => !dgProblem(skus[sku], locOf[code]);
    const zoneOf = Object.fromEntries(locs.map(l => [l.code, l.zone]));
    return stock.lines.filter(l => l.zone === "RECV" && l.qty > 0).map(l => {
      const has = code => (holds[code] || new Set()).has(l.sku);
      const byRoom = (a, b) => free[b] - free[a];
      const tiers = [
        // Only a face that holds nothing but this SKU: one SKU per pick face.
        ["pick face", locs.filter(x => x.zone === "PICK" && has(x.code) && holds[x.code].size === 1).map(x => x.code)],
        ["with this SKU", locs.filter(x => x.zone === "BULK" && has(x.code)).map(x => x.code).sort(byRoom)],
        ["bulk", locs.filter(x => x.zone === "BULK" && !has(x.code)).map(x => x.code).sort(byRoom)],
      ];
      let need = l.qty; const to = [];
      for (const [why, codes] of tiers) for (const code of codes) {
        if (need <= 0) break;
        if (!free[code] || !okFor(l.sku, code)) continue;
        const take = Math.min(need, free[code]);
        to.push({ loc: code, qty: take, why: locOf[code].dg_class ? `class ${locOf[code].dg_class} bay` : why }); free[code] -= take; need -= take;
        (holds[code] ||= new Set()).add(l.sku);
      }
      return { sku: l.sku, from: l.location, qty: l.qty, to, short: need, zone: zoneOf[l.location] };
    });
  },
  paint(d) {
    const plan = this.putawayPlan(d.stock, d.locs, d.skus);
    const waiting = plan.length ? `<section class="card putaway" id="putaway">
        <div class="card-head"><div><h2>${ic("sparkle")}Waiting to be put away</h2>
          <div class="sub">${plural(plan.reduce((n, x) => n + x.qty, 0), "unit")} in the receiving bays · suggested by room, SKU and dangerous-goods rules</div></div></div>
        <ul class="pa-list">${plan.map(x => { const s = d.skus[x.sku] || {}, first = x.to[0];
          return `<li>
            <div class="pa-item"><div class="sku">${esc(x.sku)}${haz(s.hazard_class, s.dg_class)}</div><div class="desc">${esc(s.description || "")}</div></div>
            <div class="pa-from"><span class="loc">${esc(x.from)}</span><b>${fmt(x.qty)}</b></div>
            <div class="pa-to">${x.to.map(t => `<span class="pa-chip"><span class="loc">${esc(t.loc)}</span> ×${fmt(t.qty)} <small>${esc(t.why)}</small></span>`).join("")}
              ${x.short ? `<span class="pa-short">${ic("alert")}No room for ${fmt(x.short)}</span>` : ""}</div>
            <div class="pa-act">${first ? `<button type="button" class="btn btn-primary btn-sm" data-action="move" data-sku="${esc(x.sku)}" data-loc="${esc(x.from)}"
                data-qty="${x.qty}" data-to="${esc(first.loc)}" data-default="${first.qty}">${ic("move")}Put away</button>` : ""}</div>
          </li>`; }).join("")}</ul>
      </section>` : "";
    if (!d.details.length) return `<div class="stack docs-v3"><div class="doc-tabs"><span></span>${createButton("delivery")}</div>` + waiting + `<section class="card">${emptyState("inbound", "info", "No inbound loads",
      "New delivery adds what a carrier is bringing. It appears here, ready to receive line by line.")}</section></div>`;
    // What is still to come first, soonest on top; finished deliveries below.
    const left = r => r.status === "CANCELLED" ? 2 : r.lines.some(l => l.qty_received < l.qty_expected) ? 0 : 1;
    const inOrder = [...d.details].sort((a, b) => left(a) - left(b) || (a.expected_on || "9999").localeCompare(b.expected_on || "9999"));
    return `<div class="stack docs-v3">${ART_DEFS}<div class="doc-tabs"><span></span>${createButton("delivery")}</div>${waiting}${inOrder.map(r => {
      if (r.status === "CANCELLED") return cancelledCard(r, r.carrier, "qty_expected");
      const exp = r.lines.reduce((n, l) => n + l.qty_expected, 0);
      const got = r.lines.reduce((n, l) => n + l.qty_received, 0);
      const p = pct(got, exp), st = got >= exp ? "ok" : got > 0 ? "low" : "empty";
      return `<article class="card doc-v3 st-${st}" data-doc="${esc(r.id)}">
        <div class="doc-head">
          <div class="doc-id"><div class="doc-ico t-info">${ic("inbound")}</div>
            <div><div class="doc-title"><span class="id">${esc(r.id)}</span>${pill(RECEIPT_STATUS[r.status], r.status)}</div>
            <div class="doc-meta">${esc(r.carrier)} · ${r.arrived_at ? `arrived ${timeTag(r.arrived_at)}` : "not yet arrived"}${dueTag(r.expected_on, "expected", "Overdue", got > 0)}</div></div></div>
          <div class="doc-progress"><div class="dp-art art box" role="progressbar" aria-label="${esc(r.id)} received" aria-valuenow="${Math.round(p)}" aria-valuemin="0" aria-valuemax="100">${containerSvg(p / 100, st)}<span class="pct">${pctText(p)}</span></div>
            <div class="dp-top"><span>Received</span><b>${fmt(got)} of ${fmt(exp)}</b></div></div>
        </div>
        <div class="tbl-wrap"><table class="tbl rec">
          <thead><tr><th>Line</th><th>Item</th><th class="num">Expected</th><th class="num">Received</th><th class="act">Receive</th></tr></thead>
          <tbody>${r.lines.map(l => { const s = d.skus[l.sku] || {}; const left = l.qty_expected - l.qty_received;
            return `<tr>
              <td data-label="Line"><span class="loc">#${l.line_no}</span></td>
              <td class="full" data-label="Item"><div class="sku">${esc(l.sku)}${haz(s.hazard_class, s.dg_class)}</div><div class="desc">${esc(s.description || "")}</div></td>
              <td class="num" data-label="Expected">${fmt(l.qty_expected)}</td>
              <td class="num" data-label="Received"><span class="qty">${fmt(l.qty_received)}</span></td>
              <td class="act">${left > 0
                ? `<span class="qty-ctl"><input class="input" type="number" inputmode="numeric" min="1" max="${left}" value="${left}" aria-label="Quantity to receive on line ${l.line_no}">
                   <button type="button" class="btn btn-primary btn-sm" data-action="receive" data-id="${esc(r.id)}" data-line="${l.line_no}" data-max="${left}">${ic("check")}Receive</button></span>`
                : `<span class="done">${ic("check")}Fully received</span>`}</td>
            </tr>`; }).join("")}</tbody></table></div>
        ${got > 0 && !plan.length ? "" : got > 0 ? `<div class="doc-foot"><span class="hint">${ic("move")}Received stock lands in <span class="loc">RECV-01</span> — see <b>Waiting to be put away</b> above.</span></div>` : mayCreate() ? `<div class="doc-foot"><span class="hint">${ic("clock")}Receive each line as it comes off the truck.</span>${cancelButton("delivery", r.id)}</div>` : ""}
      </article>`; }).join("")}</div>`;
  },
};
