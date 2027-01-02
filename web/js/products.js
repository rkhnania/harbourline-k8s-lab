"use strict";
/* Plimsoll Portal - products
   The product list on Stock, New product and Edit product, and taking back an
   order or a delivery nobody has started.
*/

// Set here, not in core.js: the Floor app shares that file and has no use for it.
ORDER_STATUS.CANCELLED = RECEIPT_STATUS.CANCELLED = { label: "Cancelled", tone: "slate" };

const UNITS = { EA: "Each", BOX: "Box", CTN: "Carton", ROLL: "Roll", BAG: "Bag", DRUM: "Drum", PLT: "Pallet" };
const unitName = u => UNITS[u] || u || "";
const productButton = () => mayCreate() ? `<button type="button" class="btn btn-primary cr-new" data-product="">${ic("adjust")}New product</button>` : "";

// Stock has two halves: what is on the shelves, and what Plimsoll knows about.
const stockTabs = d => {
  const tab = (k, label, n) => `<button type="button" role="tab" data-stocktab="${k}" aria-selected="${(ui.stockTab || "hand") === k}">${label}<span class="n">${fmt(n)}</span></button>`;
  return `<div class="doc-tabs"><div class="seg" role="tablist" aria-label="Stock or products">${tab("hand", "On hand", d.stock.lines.filter(l => l.qty > 0).length)}${tab("products", "Products", Object.keys(d.skus).length)}${d.corrections ? tab("corrections", "Corrections", d.corrections.filter(c => c.status === "WAITING").length) : ""}</div>${(ui.stockTab || "hand") === "corrections" ? "" : productButton()}</div>`;
};

function productList(d) {
  const held = {}; d.stock.lines.forEach(l => { if (l.qty > 0) (held[l.sku] ||= []).push(l); });
  const q = (ui.productQuery || "").trim().toLowerCase();
  const all = Object.values(d.skus), rows = all.filter(s => !q || `${s.sku} ${s.description} ${s.hazard_class || ""}`.toLowerCase().includes(q));
  if (!rows.length) return emptyState("search", "slate", "No product matches", "Try part of the code or of the name.");
  return `<div class="tbl-wrap"><table class="tbl rec pr-list">
    <thead><tr><th>Product</th><th>Counted in</th><th>Goes to</th><th class="num">On hand</th><th class="act"><span class="sr-only">Actions</span></th></tr></thead>
    <tbody>${rows.map(s => { const at = held[s.sku] || [], n = at.reduce((t, l) => t + l.qty, 0);
      return `<tr data-doc="${esc(s.sku)}">
        <td class="full" data-label="Product"><div class="sku"><button type="button" class="sku-open" data-skupanel="${esc(s.sku)}" title="History and locations for ${esc(s.sku)}">${esc(s.sku)}</button>${haz(s.hazard_class, s.dg_class)}</div><div class="desc">${esc(s.description || "")}</div></td>
        <td data-label="Counted in">${esc(unitName(s.uom))}</td>
        <td data-label="Goes to">${s.dg_class ? `Class ${esc(s.dg_class)} bays only` : "Any ordinary bay"}</td>
        <td class="num" data-label="On hand"><span class="qty">${fmt(n)}</span><span class="uom">${at.length ? `in ${plural(at.length, "bay")}` : ""}</span></td>
        <td class="act">${mayCreate() ? `<button type="button" class="btn btn-secondary btn-sm" data-product="${esc(s.sku)}">${ic("edit")}Edit</button>` : ""}</td></tr>`; }).join("")}</tbody></table></div>
    <div class="tbl-foot"><span>Showing <b>${fmt(rows.length)}</b> of ${plural(all.length, "product")}</span></div>`;
}

const productsCard = d => `<section class="card panel stock-v3"><div class="card-head"><div><h2>${ic("layers")}Products</h2>
    <div class="sub">What the warehouse can order in, store and send</div></div></div>
  <div class="toolbar"><div class="search">${ic("search")}<input class="input" id="product-q" type="search" placeholder="Search code or name" value="${esc(ui.productQuery || "")}" aria-label="Search products" autocomplete="off"></div></div>
  <div id="rows">${productList(d)}</div></section>`;

async function productForm(sku) {
  if (!(await ensureOperator())) return;
  let skus, stock, uns; delete cache.skus;   // the list as it is now, not as this page first read it
  try { [skus, stock, uns] = await Promise.all([skuMap(), get("/api/stock"), get("/api/un-numbers")]); }
  catch (e) { return toast("error", "Couldn't open the form", e.message); }
  const s = skus[sku], held = s ? stock.lines.filter(l => l.sku === sku).reduce((n, l) => n + l.qty, 0) : 0;
  const units = s && s.uom && !UNITS[s.uom] ? { ...UNITS, [s.uom]: s.uom } : UNITS;
  const done = modal({
    title: s ? "Edit product" : "New product", icon: s ? "edit" : "layers", tone: "teal", cls: "create product", confirm: s ? "Save changes" : "Add product",
    sub: s ? "The new name shows everywhere, past movements included." : "You can order it in straight away. Its stock starts at zero.",
    body: `<div class="cr-top">
        <label class="field"><span>Code</span><input class="input pr-code" name="sku" required maxlength="30" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="HL-TAP-0006" value="${esc(sku || "")}" ${s ? "readonly" : ""} aria-describedby="pr-code-hint"></label>
        <label class="field"><span>Counted in</span><select class="input" name="uom">${Object.entries(units).map(([k, v]) => `<option value="${esc(k)}" ${k === (s ? s.uom : "EA") ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
        <p class="cr-hint" id="pr-code-hint" aria-live="polite"></p></div>
      <label class="field"><span>Name</span><input class="input" name="description" required maxlength="80" autocomplete="off" placeholder="What people call it" value="${esc(s ? s.description || "" : "")}"></label>
      <div class="cr-line pr-dg"><label class="field"><span>Dangerous goods</span><select class="input" name="hazard_class" ${held ? "disabled" : ""} aria-describedby="pr-dg-hint">
          <option value="">No, ordinary goods</option>${uns.map(u => `<option value="${esc(u.un)}" ${s && s.hazard_class === u.un ? "selected" : ""}>${esc(u.un)} · ${esc(u.name)}</option>`).join("")}</select></label>
        <p class="cr-hint" id="pr-dg-hint" aria-live="polite"></p></div>
      <div class="cr-line pr-dg pr-lim"><label class="field"><span>Second supervisor from</span><input class="input" name="second_from" type="number" inputmode="numeric" min="1" max="100000" step="1" required value="${s ? s.second_from || 50 : 50}"></label>
        <p class="cr-hint">A stock correction this big or bigger needs a second supervisor. Lower it for valuable goods.</p></div>`,
    onSubmit: fd => { const what = { description: fd.description.trim(), uom: fd.uom, hazard_class: held ? s.hazard_class : fd.hazard_class || null, second_from: Number(fd.second_from), actor: `portal/${operator || "anon"}` };
      return s ? creating.send(`/api/skus/${encodeURIComponent(sku)}`, what) : creating.send("/api/skus", { sku: fd.sku.trim().toUpperCase(), ...what }); },
  });
  creating.sent = null;
  const code = $("#modal [name=sku]"), un = $("#modal [name=hazard_class]");
  const tell = () => {
    const v = code.value.trim().toUpperCase(), taken = !s && skus[v], bad = !s && v && !/^[A-Z0-9][A-Z0-9-]{1,28}[A-Z0-9]$/.test(v), out = $("#pr-code-hint");
    const text = s ? "The code stays: labels, orders and the ledger use it." : taken ? `${v} is already ${taken.description}.` : bad ? "Letters, numbers and dashes only, 3 to 30." : "";
    out.textContent = text; out.classList.toggle("warn", !!(taken || bad)); code.setCustomValidity(taken || bad ? text : "");
    const u = uns.find(x => x.un === un.value);
    $("#pr-dg-hint").textContent = held ? `Can't be changed while ${fmt(held)} are in the warehouse: they may be standing in the wrong bay for it.`
      : u ? `Class ${u.dg_class}. It can only be put away in ${u.bays.join(" or ")}.` : "It can go in any bay that isn't kept for dangerous goods.";
  };
  code.addEventListener("input", tell); un.addEventListener("change", tell); tell();
  if (s) $("#modal [name=description]").focus();
  const r = await done;
  delete cache.skus;   // saved or not: someone else may have changed the list
  if (r) { toast("success", s ? `${r.sku} saved` : `${r.sku} added`, r.description); ui.stockTab = "products"; await afterChange(); }
}

// Take back an order or a delivery nobody has started. It stays on record.
async function cancelDoc(kind, id) {
  if (!(await ensureOperator())) return;
  const order = kind === "order", o = viewData.details.find(x => x.id === id);
  const units = o.lines.reduce((n, l) => n + (order ? l.qty : l.qty_expected), 0);
  const r = await modal({
    title: `Cancel ${id}?`, icon: "x", tone: "bad", cls: "create product", confirm: `Cancel ${kind}`, confirmClass: "btn-danger", dismiss: `Keep ${kind}`,
    sub: order ? "Nothing has been picked, so no stock moves." : "Nothing has been received, so no stock moves.",
    body: `<div class="cr-line pr-dg"><div class="pr-what"><b>${esc(order ? o.customer : o.carrier)}</b><span>${o.lines.map(l => `${fmt(order ? l.qty : l.qty_expected)} × ${esc(l.sku)}`).join(", ")}</span></div></div>
      <label class="field"><span>Why <i>optional</i></span><input class="input" name="why" maxlength="120" autocomplete="off" list="why-known" placeholder="Typed by mistake">
        <datalist id="why-known"><option value="Typed by mistake"><option value="Entered twice"><option value="${order ? "Customer changed their mind" : "Carrier isn't coming"}"></datalist></label>
      <p class="cr-hint">It stays on record under Cancelled, with your name. It can't be brought back; make a new one instead.</p>`,
    onSubmit: fd => post(`/api/${order ? "orders" : "receipts"}/${encodeURIComponent(id)}/cancel`, { why: fd.why.trim() || null }),
  });
  if (r) { toast("success", `${id} cancelled`, `${plural(units, "unit")} taken off the list.`); await afterChange(); }
}
// A cancelled order or delivery: one quiet card, who and why.
const cancelledCard = (o, who, qty) => `<article class="card shipped doc-v3 doc-off" data-doc="${esc(o.id)}"><div class="doc-head"><div class="doc-id"><div class="doc-ico t-slate">${ic("x")}</div>
    <div><div class="doc-title"><span class="id">${esc(o.id)}</span>${pill(ORDER_STATUS.CANCELLED)}</div>
    <div class="doc-meta">${esc(who)} · cancelled ${timeTag(o.cancelled_at)} by ${esc(parseActor(o.cancelled_by).who)}${o.cancel_why ? ` · ${esc(o.cancel_why)}` : ""}</div></div></div></div>
  <div class="lines-chips">${o.lines.map(l => `<span class="lchip"><b>${fmt(l[qty])}</b>× ${esc(l.sku)}</span>`).join("")}</div></article>`;
const cancelButton = (kind, id) => mayCreate() ? `<button type="button" class="btn btn-secondary doc-cancel" data-cancel-doc="${kind}" data-id="${esc(id)}">${ic("x")}Cancel ${kind}</button>` : "";

document.addEventListener("click", e => {
  const p = e.target.closest("[data-product]"); if (p) return void productForm(p.dataset.product);
  const c = e.target.closest("[data-cancel-doc]"); if (c) return void cancelDoc(c.dataset.cancelDoc, c.dataset.id);
  const t = e.target.closest("[data-stocktab]");
  if (t && current === "stock") { ui.stockTab = t.dataset.stocktab; $("#view").innerHTML = `<div>${views.stock.paint(viewData)}</div>`; views.stock.after(viewData); $(`[data-stocktab="${ui.stockTab}"]`).focus(); }
});
document.addEventListener("input", e => { if (e.target.id === "product-q") { ui.productQuery = e.target.value; $("#rows").innerHTML = productList(viewData); } });
