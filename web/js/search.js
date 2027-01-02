"use strict";
/* Plimsoll Portal - search
   Ctrl+K / '/' across orders, receipts, SKUs and locations.
*/

// ---------------------------------------------------------- global search
// Ctrl+K (or /) from anywhere. Everything it searches is already served by
// Core: SKUs, locations, orders, receipts. Fetched when opened, so it is
// never staler than the moment someone asks.
const finder = {
  items: [], shown: [], active: 0,
  async open() {
    if (gate.on) return;
    const dlg = $("#palette"), q = $("#pal-q");
    q.value = ""; this.items = []; this.render(); dlg.showModal(); q.focus();
    try {
      const [skus, locs, orders, receipts] = await Promise.all([skuMap(), locList(), get("/api/orders"), get("/api/receipts")]);
      this.items = [
        ...orders.map(o => ({ kind: "Orders", icon: "outbound", tone: "warn", id: o.id, label: o.customer,
          meta: (ORDER_STATUS[o.status] || { label: o.status }).label, go: () => openDoc("outbound", o.id, o.status === "DISPATCHED" ? "shipped" : o.status === "CANCELLED" ? "cancelled" : "open") })),
        ...receipts.map(r => ({ kind: "Receipts", icon: "inbound", tone: "info", id: r.id, label: r.carrier,
          meta: (RECEIPT_STATUS[r.status] || { label: r.status }).label, go: () => openDoc("inbound", r.id) })),
        ...Object.values(skus).map(s => ({ kind: "SKUs", icon: "stock", tone: "teal", id: s.sku, label: s.description,
          meta: s.hazard_class || s.uom || "", go: () => { findStock(s.sku); openSku(s.sku); } })),
        ...locs.map(l => ({ kind: "Locations", icon: "layers", tone: (ZONES[l.zone] || {}).tone || "slate", id: l.code,
          label: (ZONES[l.zone] || { name: l.zone }).name, meta: `capacity ${fmt(l.capacity)}`, go: () => findStock(l.code) })),
      ];
    } catch (e) {
      $("#pal-list").innerHTML = `<li class="pal-empty">Search is unavailable: ${esc(e.message)}</li>`; return;
    }
    this.render();
  },
  render() {
    const q = $("#pal-q").value.trim().toLowerCase(), list = $("#pal-list");
    const words = q.split(/\s+/).filter(Boolean);
    const hit = it => words.every(w => `${it.id} ${it.label} ${it.meta}`.toLowerCase().includes(w));
    const rank = it => (q && it.id.toLowerCase().startsWith(q) ? 0 : 1);
    this.shown = this.items.filter(hit).sort((a, b) => rank(a) - rank(b)).slice(0, q ? 12 : 10);
    const order = ["Orders", "Receipts", "SKUs", "Locations"];
    this.shown.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind) || rank(a) - rank(b));
    this.active = Math.min(this.active, Math.max(0, this.shown.length - 1));
    // A question rather than a name goes to the Assistant: offered first when it
    // reads like one, and when no name matches. Not on every one-word search.
    const none = !this.shown.length;
    if (assistant.ready && q && (words.length > 2 || q.endsWith("?") || (none && this.items.length))) {
      const typed = $("#pal-q").value.trim();
      this.shown.unshift({ kind: "Plim Assistant", mark: true, tone: "slate", id: typed, label: "Ask Plim", meta: "", go: () => assistant.ask(typed) });
      this.active = Math.min(this.active, this.shown.length - 1);
    }
    if (!this.items.length && !this.shown.length) { list.innerHTML = `<li class="pal-empty">Loading…</li>`; return; }
    const empty = none && this.items.length ? `<li class="pal-empty">Nothing matches “${esc(q)}”.</li>` : "";
    if (!this.shown.length) { list.innerHTML = empty; return; }
    let last = "";
    list.innerHTML = empty + this.shown.map((it, i) => {
      const head = it.kind !== last ? `<li class="pal-group" role="presentation">${esc(it.kind)}</li>` : ""; last = it.kind;
      return `${head}<li class="pal-item" role="option" id="pal-${i}" data-i="${i}" aria-selected="${i === this.active}">
        <span class="p-ico t-${it.tone}">${it.mark ? assistant.mark("s") : ic(it.icon)}</span>
        <span class="p-main"><span class="p-id">${esc(it.id)}</span><span class="p-label" style="display:block">${esc(it.label)}</span></span>
        <span class="p-meta">${esc(it.meta)}</span></li>`;
    }).join("");
    $("#pal-q").setAttribute("aria-activedescendant", `pal-${this.active}`);
  },
  move(by) { if (!this.shown.length) return; this.active = (this.active + by + this.shown.length) % this.shown.length; this.render();
    const a = $(`#pal-${this.active}`); if (a) a.scrollIntoView({ block: "nearest" }); },
  choose(i = this.active) { const it = this.shown[i]; if (!it) return; $("#palette").close(); it.go(); },
};
function findStock(term) {
  ui.stockQuery = term; ui.stockZone = "ALL"; ui.hideEmpty = false; ui.stockTab = "hand";
  if (current === "stock") renderView({ quiet: true }); else location.hash = "#stock";
}
function openDoc(route, id, tab) {
  if (tab) ui.outTab = tab;
  ui.focus = id;
  if (current === route) renderView({ quiet: true }); else location.hash = `#${route}`;
}
$("#pal-q").addEventListener("input", () => { finder.active = 0; finder.render(); });
$("#pal-q").addEventListener("keydown", e => {
  if (e.key === "ArrowDown") { e.preventDefault(); finder.move(1); }
  if (e.key === "ArrowUp") { e.preventDefault(); finder.move(-1); }
  if (e.key === "Enter") { e.preventDefault(); finder.choose(); }
});
$("#pal-list").addEventListener("click", e => { const li = e.target.closest(".pal-item"); if (li) finder.choose(Number(li.dataset.i)); });
$("#palette").addEventListener("click", e => { if (e.target.id === "palette") $("#palette").close(); });
