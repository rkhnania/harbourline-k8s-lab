"use strict";
/* Plimsoll Portal - view: inbound
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// ---------------------------------------------------------------- inbound
views.inbound = {
  title: "Inbound", sub: "Receive goods against expected loads",
  async load() {
    const [list, skus] = await Promise.all([get("/api/receipts"), skuMap()]);
    const details = await Promise.all(list.map(r => get(`/api/receipts/${encodeURIComponent(r.id)}`)));
    return { list, details, skus };
  },
  paint(d) {
    if (!d.details.length) return `<section class="card">${emptyState("inbound", "info", "No inbound loads",
      "When a carrier books a delivery it appears here, ready to receive line by line.")}</section>`;
    return `<div class="stack">${d.details.map(r => {
      const exp = r.lines.reduce((n, l) => n + l.qty_expected, 0);
      const got = r.lines.reduce((n, l) => n + l.qty_received, 0);
      const p = pct(got, exp);
      return `<article class="card" data-doc="${esc(r.id)}">
        <div class="doc-head">
          <div class="doc-id"><div class="doc-ico t-info">${ic("inbound")}</div>
            <div><div class="doc-title"><span class="id">${esc(r.id)}</span>${pill(RECEIPT_STATUS[r.status], r.status)}</div>
            <div class="doc-meta">${esc(r.carrier)} · ${r.arrived_at ? `arrived ${timeTag(r.arrived_at)}` : "not yet arrived"}</div></div></div>
          <div class="doc-progress"><div class="dp-top"><span>Received</span><b>${fmt(got)} / ${fmt(exp)}</b></div>
            <div class="progress ${p >= 100 ? "bar-ok" : ""}" role="progressbar" aria-label="${esc(r.id)} received" aria-valuenow="${Math.round(p)}" aria-valuemin="0" aria-valuemax="100"><span style="width:${p}%"></span></div></div>
        </div>
        <div class="tbl-wrap"><table class="tbl rec">
          <thead><tr><th>Line</th><th>Item</th><th class="num">Expected</th><th class="num">Received</th><th class="act">Receive</th></tr></thead>
          <tbody>${r.lines.map(l => { const s = d.skus[l.sku] || {}; const left = l.qty_expected - l.qty_received;
            return `<tr>
              <td data-label="Line"><span class="loc">#${l.line_no}</span></td>
              <td class="full" data-label="Item"><div class="sku">${esc(l.sku)}${haz(s.hazard_class)}</div><div class="desc">${esc(s.description || "")}</div></td>
              <td class="num" data-label="Expected">${fmt(l.qty_expected)}</td>
              <td class="num" data-label="Received"><span class="qty">${fmt(l.qty_received)}</span></td>
              <td class="act">${left > 0
                ? `<span class="qty-ctl"><input class="input" type="number" inputmode="numeric" min="1" max="${left}" value="${left}" aria-label="Quantity to receive on line ${l.line_no}">
                   <button type="button" class="btn btn-primary btn-sm" data-action="receive" data-id="${esc(r.id)}" data-line="${l.line_no}" data-max="${left}">${ic("check")}Receive</button></span>`
                : `<span class="done">${ic("check")}Fully received</span>`}</td>
            </tr>`; }).join("")}</tbody></table></div>
        ${got > 0 ? `<div class="doc-foot"><span class="hint">${ic("move")}Received stock lands in <span class="loc">RECV-01</span> — put it away from the Stock view.</span>
          <a class="btn btn-secondary btn-sm" href="#stock">${ic("stock")}Go to stock</a></div>` : ""}
      </article>`; }).join("")}</div>`;
  },
};
