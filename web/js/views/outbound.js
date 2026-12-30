"use strict";
/* Plimsoll Portal - view: outbound
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// --------------------------------------------------------------- outbound
views.outbound = {
  title: "Outbound", sub: "Pick and dispatch customer orders",
  async load() {
    const [list, skus, stock] = await Promise.all([get("/api/orders"), skuMap(), get("/api/stock")]);
    const details = await Promise.all(list.map(o => get(`/api/orders/${encodeURIComponent(o.id)}`)));
    return { list, details, skus, stock };
  },
  paint(d) {
    const open = d.details.filter(o => o.status !== "DISPATCHED" && o.status !== "CANCELLED"), off = d.details.filter(o => o.status === "CANCELLED");
    if (ui.outTab === "cancelled" && !off.length) ui.outTab = "open";
    const plan = this.plan(open, d.stock);
    const shipped = d.details.filter(o => o.status === "DISPATCHED");
    const tab = (k, label, n) => `<button type="button" role="tab" data-outtab="${k}" aria-selected="${ui.outTab === k}">${label}<span class="n">${fmt(n)}</span></button>`;
    // The one to send first on top; no date, as Core lists them (newest first).
    const list = ui.outTab === "open" ? [...open].sort((a, b) => (a.due_on || "9999").localeCompare(b.due_on || "9999")) : ui.outTab === "cancelled" ? off : shipped;
    const body = list.length
      ? `<div class="stack">${ART_DEFS}${list.map(o => ui.outTab === "open" ? this.openCard(o, d.skus, plan) : ui.outTab === "cancelled" ? cancelledCard(o, o.customer, "qty") : this.shippedCard(o, d.skus)).join("")}</div>`
      : `<section class="card">${ui.outTab === "open"
          ? emptyState("check", "ok", "No open orders", "Every order has been picked and dispatched. New order adds the next one.")
          : emptyState("outbound", "slate", "Nothing shipped yet", "Dispatched orders appear here with their shipment reference.")}</section>`;
    return `<div class="docs-v3"><div class="doc-tabs"><div class="seg" role="tablist" aria-label="Order status">${tab("open", "Open", open.length)}${tab("shipped", "Shipped", shipped.length)}${off.length ? tab("cancelled", "Cancelled", off.length) : ""}</div>${createButton("order")}</div>${body}</div>`;
  },
  // Where each outstanding line will come from, by Core's own rule (the pick
  // face first, then the smallest bulk holding - fulfilment.py), allocated
  // oldest order first against one shared copy of the stock, so two orders
  // never both claim the same units. A plan, not a reservation: Core
  // re-allocates at pick time, and refuses if the stock has gone.
  plan(open, stock) {
    const left = {};
    stock.lines.filter(l => (l.zone === "PICK" || l.zone === "BULK") && l.qty > 0)
      .forEach(l => (left[l.sku] ||= []).push({ loc: l.location, zone: l.zone, qty: l.qty }));
    Object.values(left).forEach(a => a.sort((x, y) => (y.zone === "PICK") - (x.zone === "PICK") || x.qty - y.qty));
    const out = {};
    [...open].sort((a, b) => (parseDate(a.created_at) || 0) - (parseDate(b.created_at) || 0)).forEach(o => o.lines.forEach(l => {
      let need = l.qty - l.qty_picked; const from = [];
      for (const src of left[l.sku] || []) {
        if (need <= 0) break;
        const take = Math.min(need, src.qty); if (!take) continue;
        from.push({ loc: src.loc, qty: take }); src.qty -= take; need -= take;
      }
      out[`${o.id}#${l.line_no}`] = { from, short: Math.max(0, need) };
    }));
    return out;
  },
  openCard(o, skus, plan = {}) {
    const ord = o.lines.reduce((n, l) => n + l.qty, 0), pk = o.lines.reduce((n, l) => n + l.qty_picked, 0), p = pct(pk, ord);
    const ready = o.status === "PICKED", st = ready ? "ok" : pk > 0 ? "low" : "empty";
    return `<article class="card doc-v3 st-${st}" data-doc="${esc(o.id)}">
      <div class="doc-head">
        <div class="doc-id"><div class="doc-ico t-warn">${ic("outbound")}</div>
          <div><div class="doc-title"><span class="id">${esc(o.id)}</span>${pill(ORDER_STATUS[o.status], o.status)}</div>
          <div class="doc-meta">${esc(o.customer)} · created ${timeTag(o.created_at)}${dueTag(o.due_on, "send by", "Late", ready)}</div></div></div>
        <div class="doc-progress"><div class="dp-art art box" role="progressbar" aria-label="${esc(o.id)} picked" aria-valuenow="${Math.round(p)}" aria-valuemin="0" aria-valuemax="100">${containerSvg(p / 100, st)}<span class="pct">${pctText(p)}</span></div>
          <div class="dp-top"><span>Picked</span><b>${fmt(pk)} of ${fmt(ord)}</b></div></div>
      </div>
      <div class="tbl-wrap"><table class="tbl rec">
        <thead><tr><th>Line</th><th>Item</th><th class="num">Ordered</th><th class="num">Picked</th><th class="act">Pick</th></tr></thead>
        <tbody>${o.lines.map(l => { const s = skus[l.sku] || {}; const left = l.qty - l.qty_picked;
          return `<tr>
            <td data-label="Line"><span class="loc">#${l.line_no}</span></td>
            <td class="full" data-label="Item"><div class="sku">${esc(l.sku)}${haz(s.hazard_class, s.dg_class)}</div><div class="desc">${esc(s.description || "")}</div>
              ${left > 0 ? (pl => pl ? `${pl.from.length ? `<div class="plan">Pick from ${pl.from.map(f => `<span><span class="loc">${esc(f.loc)}</span> ×${fmt(f.qty)}</span>`).join("")}</div>` : ""}${pl.short
                ? `<div class="plan short">${ic("alert")}Short by ${fmt(pl.short)} — not enough on the pick face or in bulk</div>` : ""}` : "")(plan[`${o.id}#${l.line_no}`]) : ""}</td>
            <td class="num" data-label="Ordered">${fmt(l.qty)}</td>
            <td class="num" data-label="Picked"><span class="qty">${fmt(l.qty_picked)}</span></td>
            <td class="act">${left > 0
              ? `<span class="qty-ctl"><input class="input" type="number" inputmode="numeric" min="1" max="${left}" value="${left}" aria-label="Quantity to pick on line ${l.line_no}">
                 <button type="button" class="btn btn-primary btn-sm" data-action="pick" data-id="${esc(o.id)}" data-line="${l.line_no}" data-max="${left}">${ic("pick")}Pick</button></span>`
              : `<span class="done">${ic("check")}Picked</span>`}</td>
          </tr>`; }).join("")}</tbody></table></div>
      <div class="doc-foot">
        <span class="hint">${ready ? `${ic("check")}All lines picked — stock is waiting in the despatch lane.`
                                   : `${ic("clock")}Pick every line to enable dispatch. The pick face is used before bulk.`}</span>
        ${pk ? "" : cancelButton("order", o.id)}<button type="button" class="btn ${ready ? "btn-warn" : "btn-secondary"}" data-action="dispatch" data-id="${esc(o.id)}" ${ready ? "" : "disabled"}>${ic("send")}Dispatch order</button>
      </div>
    </article>`;
  },
  shippedCard(o, skus) {
    const units = o.lines.reduce((n, l) => n + l.qty_picked, 0);
    return `<article class="card shipped doc-v3 st-ok" data-doc="${esc(o.id)}">
      <div class="doc-head">
        <div class="doc-id"><div class="doc-ico t-ok">${ic("send")}</div>
          <div><div class="doc-title"><span class="id">${esc(o.id)}</span>${pill(ORDER_STATUS[o.status], o.status)}</div>
          <div class="doc-meta">${esc(o.customer)} · shipment <span class="loc">SHP-${esc(String(o.id).split("-").pop())}</span> · ${plural(units, "unit")}</div></div></div>
      </div>
      <div class="lines-chips">${o.lines.map(l => `<span class="lchip"><b>${fmt(l.qty_picked)}</b>× ${esc(l.sku)}</span>`).join("")}</div>
    </article>`;
  },
};
