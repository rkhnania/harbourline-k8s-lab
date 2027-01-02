"use strict";
/* Plimsoll Portal - view: stock
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.

   v3 (19 Dec 2026): two ways to read the same lines. CARDS - each stock line
   as a bay drawn filled to its level (js/art.js), the way the Overview and
   Floor draw them - for phones, iPads and a glance. TABLE - the dense list,
   for a desk and for comparing. The default follows the screen (cards under
   1100 px), and a choice is remembered per browser. Filters, search and every
   action are the same in both; only the presentation changes.
*/

const STOCK_VIEW_KEY = "plimsoll.stockView";

// ------------------------------------------------------------------ stock
views.stock = {
  title: "Stock", sub: "On-hand inventory by location",
  async load() {
    const [stock, skus, locs, corrections] = await Promise.all([get("/api/stock"), skuMap(), locList(), get("/api/corrections").catch(() => null)]);   // null: that tab is left out, the stock still shows
    return { stock, skus, locs, corrections };
  },
  view() {
    const v = ui.stockView || store.get(STOCK_VIEW_KEY);
    return v === "cards" || v === "table" ? v : (innerWidth < 1100 ? "cards" : "table");
  },
  paint(d) {
    const tot = { ALL: 0 }; d.stock.lines.forEach(l => { tot[l.zone] = (tot[l.zone] || 0) + l.qty; tot.ALL += l.qty; });
    const chip = (z, label) => `<button type="button" class="chip" data-zone="${z}" aria-pressed="${ui.stockZone === z}">${esc(label)} <span class="n">${fmt(tot[z] || 0)}</span></button>`;
    const v = this.view(), lines = d.stock.lines.filter(l => l.qty > 0).length;
    const seg = (k, icon, label) => `<button type="button" role="tab" data-sview="${k}" aria-selected="${v === k}">${ic(icon)}${label}</button>`;
    if (ui.stockTab === "corrections" && !d.corrections) ui.stockTab = "hand";
    if (ui.stockTab === "corrections") return `<div class="docs-v3">${stockTabs(d)}${correctionsTab(d)}</div>`;
    if (ui.stockTab === "products") return `<div class="docs-v3">${stockTabs(d)}${productsCard(d)}</div>`;
    return `<div class="docs-v3">${stockTabs(d)}<section class="card panel stock-v3">
      <div class="card-head"><div><h2>${ic("stock")}On hand by location</h2>
          <div class="sub">${plural(lines, "line")} on hand · ${fmt(tot.ALL)} units across the building</div></div>
        <div class="seg sm view-seg" role="tablist" aria-label="Show stock as">${seg("cards", "layers", "Cards")}${seg("table", "ledger", "Table")}</div></div>
      <div class="toolbar">
        <div class="search">${ic("search")}
          <input class="input" id="stock-q" type="search" placeholder="Search SKU, description or location"
                 value="${esc(ui.stockQuery)}" aria-label="Search stock" autocomplete="off"><kbd>/</kbd></div>
        <label class="switch"><input type="checkbox" id="stock-empty" ${ui.hideEmpty ? "checked" : ""}><span class="track"></span>Hide empty</label>
      </div>
      <div class="chips" role="group" aria-label="Filter by zone">
        ${chip("ALL", "All zones")}${Object.keys(ZONES).map(z => chip(z, ZONES[z].name)).join("")}
      </div>
      <div id="rows">${this.rows(d)}</div>
    </section></div>`;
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
    const foot = `<div class="tbl-foot"><span>Showing <b>${fmt(rows.length)}</b> of ${plural(all.length, "stock line")}</span><span><b>${fmt(units)}</b> units</span></div>`;
    const move = (l, cls) => `<button type="button" class="${cls}" data-action="move"
              data-sku="${esc(l.sku)}" data-loc="${esc(l.location)}" data-qty="${l.qty}" ${l.qty ? "" : "disabled"}>${ic("move")}Move</button>`;
    if (this.view() === "cards") return this.cards(d, rows, move) + foot;
    const dgOf = Object.fromEntries((d.locs || []).map(l => [l.code, l.dg_class]));
    return `<div class="tbl-wrap"><table class="tbl rec">
      <thead><tr><th>Item</th><th>Location</th><th>Zone</th><th class="num">On hand</th><th class="act"><span class="sr-only">Actions</span></th></tr></thead>
      <tbody>${rows.map(l => { const s = d.skus[l.sku] || {};
        return `<tr class="${l.qty ? "" : "is-empty"}">
          <td class="full" data-label="Item"><div class="sku"><button type="button" class="sku-open" data-skupanel="${esc(l.sku)}" title="History and locations for ${esc(l.sku)}">${esc(l.sku)}</button>${haz(s.hazard_class, s.dg_class)}</div><div class="desc">${esc(s.description || "")}</div></td>
          <td data-label="Location"><span class="loc">${esc(l.location)}</span></td>
          <td data-label="Zone">${zoneTag(l.zone)}${dgOf[l.location] ? ` <span class="uom">class ${esc(dgOf[l.location])} only</span>` : ""}</td>
          <td class="num" data-label="On hand"><span class="qty">${fmt(l.qty)}</span><span class="uom">${esc(s.uom || "")}</span></td>
          <td class="act">${correctButton(l, "btn btn-secondary btn-sm")} ${move(l, "btn btn-secondary btn-sm")}</td>
        </tr>`; }).join("")}</tbody></table></div>${foot}`;
  },
  // Each line as its bay: the drum is the LOCATION's fill (everything held
  // there against its capacity), coloured by what it needs - red over the
  // line, orange a pick face at 10% or less, graphite empty, green otherwise.
  cards(d, rows, move) {
    const cap = Object.fromEntries((d.locs || []).map(l => [l.code, l.capacity]));
    const dgOf = Object.fromEntries((d.locs || []).map(l => [l.code, l.dg_class]));
    const held = {}; d.stock.lines.forEach(l => { held[l.location] = (held[l.location] || 0) + l.qty; });
    return `${ART_DEFS}<ul class="bay-cards">${rows.map(l => {
      const s = d.skus[l.sku] || {}, c = cap[l.location] || 0, h = held[l.location] || 0, raw = c ? h / c * 100 : 0;
      const st = !l.qty ? "empty" : raw > 100 ? "over" : l.zone === "PICK" && raw <= 10 ? "low" : "ok";
      const art = drumSvg(Math.min(raw, 100) / 100, st), chipAt = Math.max(16, Math.min(80, art.top * 100));
      return `<li class="bay st-${st}">
        <div class="b-top"><span class="b-code">${esc(l.location).replace(/-/g, "-<wbr>")}</span>
          <button type="button" class="dots" data-skupanel="${esc(l.sku)}" aria-label="History and locations for ${esc(l.sku)}" title="History and locations"><i></i><i></i><i></i></button></div>
        <div class="art drum">${art.svg}${l.qty && c ? `<span class="pct" style="top:${chipAt.toFixed(0)}%">${pctText(raw)}</span>` : ""}${!l.qty ? `<span class="tag">Empty</span>` : raw > 100 ? `<span class="tag">Over</span>` : ""}</div>
        <div class="b-sku"><button type="button" class="sku-open" data-skupanel="${esc(l.sku)}">${esc(l.sku)}</button>${haz(s.hazard_class, s.dg_class)}</div>
        <div class="b-desc">${esc(s.description || "")}</div>
        <div class="b-meta"><b>${fmt(l.qty)}</b> ${esc(s.uom || "")}${c ? ` · bay ${fmt(h)} of ${fmt(c)}` : ""}${dgOf[l.location] ? ` · class ${esc(dgOf[l.location])} only` : ""}</div>
        <div class="b-foot">${move(l, "btn btn-chip")}${correctButton(l, "btn btn-chip co-chip")}</div>
      </li>`; }).join("")}</ul>`;
  },
  after(d) {
    $$("[data-sview]").forEach(b => b.addEventListener("click", () => {
      ui.stockView = b.dataset.sview; store.set(STOCK_VIEW_KEY, ui.stockView);
      $$("[data-sview]").forEach(x => x.setAttribute("aria-selected", String(x === b)));
      $("#rows").innerHTML = this.rows(d);
    }));
  },
};
