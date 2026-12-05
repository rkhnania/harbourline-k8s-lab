"use strict";
/* Plimsoll Portal - view: stock
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// ------------------------------------------------------------------ stock
views.stock = {
  title: "Stock", sub: "On-hand inventory by location",
  async load() {
    const [stock, skus] = await Promise.all([get("/api/stock"), skuMap()]);
    return { stock, skus };
  },
  paint(d) {
    const tot = { ALL: 0 }; d.stock.lines.forEach(l => { tot[l.zone] = (tot[l.zone] || 0) + l.qty; tot.ALL += l.qty; });
    const chip = (z, label) => `<button type="button" class="chip" data-zone="${z}" aria-pressed="${ui.stockZone === z}">${esc(label)} <span class="n">${fmt(tot[z] || 0)}</span></button>`;
    return `<section class="card">
      <div class="toolbar">
        <div class="search">${ic("search")}
          <input class="input" id="stock-q" type="search" placeholder="Search SKU, description or location"
                 value="${esc(ui.stockQuery)}" aria-label="Search stock" autocomplete="off"><kbd>/</kbd></div>
        <div class="chips" role="group" aria-label="Filter by zone">
          ${chip("ALL", "All zones")}${Object.keys(ZONES).map(z => chip(z, ZONES[z].name)).join("")}
        </div>
        <label class="switch"><input type="checkbox" id="stock-empty" ${ui.hideEmpty ? "checked" : ""}><span class="track"></span>Hide empty</label>
      </div>
      <div id="rows">${this.rows(d)}</div>
    </section>`;
  },
  rows(d) {
    const q = ui.stockQuery.trim().toLowerCase();
    const all = d.stock.lines;
    const rows = all.filter(l =>
      (ui.stockZone === "ALL" || l.zone === ui.stockZone) &&
      (!ui.hideEmpty || l.qty > 0) &&
      (!q || [l.sku, l.location, (d.skus[l.sku] || {}).description].join(" ").toLowerCase().includes(q)));
    if (!rows.length) return emptyState("search", "slate", "No stock matches",
      all.length ? "Try a different search, another zone, or show empty locations." : "Nothing is on hand yet. Receive a load to get started.");
    const units = rows.reduce((n, l) => n + l.qty, 0);
    return `<div class="tbl-wrap"><table class="tbl rec">
      <thead><tr><th>Item</th><th>Location</th><th>Zone</th><th class="num">On hand</th><th class="act"><span class="sr-only">Actions</span></th></tr></thead>
      <tbody>${rows.map(l => { const s = d.skus[l.sku] || {};
        return `<tr class="${l.qty ? "" : "is-empty"}">
          <td class="full" data-label="Item"><div class="sku"><button type="button" class="sku-open" data-skupanel="${esc(l.sku)}" title="History and locations for ${esc(l.sku)}">${esc(l.sku)}</button>${haz(s.hazard_class)}</div><div class="desc">${esc(s.description || "")}</div></td>
          <td data-label="Location"><span class="loc">${esc(l.location)}</span></td>
          <td data-label="Zone">${zoneTag(l.zone)}</td>
          <td class="num" data-label="On hand"><span class="qty">${fmt(l.qty)}</span><span class="uom">${esc(s.uom || "")}</span></td>
          <td class="act"><button type="button" class="btn btn-secondary btn-sm" data-action="move"
              data-sku="${esc(l.sku)}" data-loc="${esc(l.location)}" data-qty="${l.qty}" ${l.qty ? "" : "disabled"}>${ic("move")}Move</button></td>
        </tr>`; }).join("")}</tbody></table></div>
      <div class="tbl-foot"><span>Showing <b>${fmt(rows.length)}</b> of ${plural(all.length, "stock line")}</span><span><b>${fmt(units)}</b> units</span></div>`;
  },
};
