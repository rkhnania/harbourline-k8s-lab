"use strict";
/* Plimsoll Portal - actions
   The warehouse verbs: receive, move, pick, dispatch.
*/

// ------------------------------------------------------------------ actions
function readQty(btn) {
  const input = btn.closest(".qty-ctl").querySelector("input");
  const max = Number(btn.dataset.max), qty = Number.parseInt(input.value, 10);
  if (!(qty >= 1 && qty <= max)) {
    input.focus(); input.select();
    toast("error", "Check the quantity", `Enter a whole number between 1 and ${fmt(max)}.`);
    return null;
  }
  return qty;
}

async function doReceive(btn) {
  const qty = readQty(btn); if (qty === null || !(await ensureOperator())) return;
  busy(btn, true);
  try {
    const r = await post(`/api/receipts/${encodeURIComponent(btn.dataset.id)}/receive`, { line_no: Number(btn.dataset.line), qty });
    toast("success", `Received ${fmt(r.received)} × ${r.sku}`, `Into ${r.into}. Put it away from the Stock view.`);
    await afterChange();
  } catch (e) { toast("error", "Receipt refused", e.message); busy(btn, false); }
}

async function doPick(btn) {
  const qty = readQty(btn); if (qty === null || !(await ensureOperator())) return;
  busy(btn, true);
  try {
    const r = await post(`/api/orders/${encodeURIComponent(btn.dataset.id)}/pick`, { line_no: Number(btn.dataset.line), qty });
    const from = (r.allocation || []).map(a => `${a.location} (${fmt(a.qty)})`).join(" + ");
    toast("success", `Picked ${fmt(r.picked)} × ${r.sku}`,
      `From ${from}. Order is ${(ORDER_STATUS[r.order_status] || { label: r.order_status }).label.toLowerCase()}.`);
    await afterChange();
  } catch (e) { toast("error", "Pick refused", e.message); busy(btn, false); }
}

// Plain text: escaped where it is put into HTML, set as textContent elsewhere.
const moveHint = (from, avail, to, free) => free >= avail
  ? `Up to ${fmt(avail)} from ${from}; ${to} has room for ${fmt(free)}.`
  : `${to} has room for ${fmt(free)} - that is the most that can go in.`;
async function doMove(btn) {
  if (!(await ensureOperator())) return;
  const { sku, loc } = btn.dataset, avail = Number(btn.dataset.qty);
  let locs, skus, all;
  try { [locs, skus, all] = await Promise.all([locList(), skuMap(), get("/api/stock")]); }
  catch (e) { return toast("error", "Couldn't load locations", e.message); }
  // Capacity is per LOCATION, across every SKU in it - the rule Core's
  // database enforces (migration 003). Fresh stock, not the view's copy.
  const held = {}, total = {}, skusAt = {};
  all.lines.forEach(l => { total[l.location] = (total[l.location] || 0) + l.qty; if (l.sku === sku) held[l.location] = l.qty;
    if (l.qty > 0) (skusAt[l.location] ||= new Set()).add(l.sku); });
  // One SKU per pick face: a face holding another product is not a destination.
  const faceFor = code => { const L = locs.find(x => x.code === code);
    return L && L.zone === "PICK" ? [...(skusAt[code] || [])].find(x => x !== sku) || null : null; };
  const free = code => { const L = locs.find(x => x.code === code); return L ? Math.max(0, L.capacity - (total[code] || 0)) : avail; };
  // Dangerous goods: only bays for their class are offered, and the roomiest is
  // chosen already. For ordinary stock those bays are shown, but not choosable.
  const s = skus[sku] || {}, isDg = !!s.hazard_class;
  const dgBay = isDg ? locs.filter(l => l.dg_class && l.code !== loc && !dgProblem(s, l) && free(l.code) > 0).sort((a, b) => free(b.code) - free(a.code))[0] : null;
  // Replenish (Overview) names the pick face; fill it, without overfilling.
  const to = btn.dataset.to || (dgBay ? dgBay.code : "");
  // Move out (an overfilled face) proposes the excess; Replenish fills the face.
  const want = btn.dataset.default ? Number(btn.dataset.default) : avail;
  const qty0 = Math.max(1, Math.min(want, avail, to ? free(to) || avail : avail));
  const groups = Object.keys(ZONES).map(z => {
    // Since the layout import there are hundreds per zone: where this SKU
    // already is comes first, then the rest in code order.
    const opts = locs.filter(l => l.zone === z && l.code !== loc && !(isDg && dgProblem(s, l))).sort((a, b) => (held[b.code] ? 1 : 0) - (held[a.code] ? 1 : 0) || a.code.localeCompare(b.code)).map(l => { const f = free(l.code), other = faceFor(l.code), dg = dgProblem(s, l);
      return `<option value="${esc(l.code)}" data-free="${f}"${l.code === to ? " selected" : ""}${f && !other && !dg ? "" : " disabled"}>${esc(l.code)} — ${dg ? esc(dg) : other ? `pick face for ${esc(other)}` : f ? `room for ${fmt(f)}` : "full"}${held[l.code] ? ` · holds ${fmt(held[l.code])} of this` : ""}</option>`; }).join("");
    return opts ? `<optgroup label="${esc(ZONES[z].name)}">${opts}</optgroup>` : "";
  }).join("");
  const r = await modal({
    title: "Move stock", icon: "move", tone: "violet",
    sub: "A putaway changes where stock is. The total on hand does not change.",
    body: `<div class="facts">
        <div class="fact"><div class="l">Item</div><div class="v mono">${esc(sku)}</div><div class="s">${esc(s.description || "")}</div></div>
        <div class="fact"><div class="l">From ${esc(loc)}</div><div class="v">${fmt(avail)} <span class="uom">${esc(s.uom || "")}</span></div><div class="s">available to move</div></div>
      </div>
      ${s.hazard_class ? `<div class="callout bad">${ic("hazard")}<span><b>Dangerous goods ${esc(s.hazard_class)}${s.dg_class ? `, class ${esc(s.dg_class)}` : ""}.</b> ${dgBay ? "Only bays for this class and the lanes are listed." : s.dg_class ? "No bay for this class has room. Only the lanes are listed." : "Its class is not on file, so only the lanes are listed."}</span></div>` : ""}
      <label class="field"><span>Destination</span>
        <select class="input" name="to" required><option value="" disabled${to ? "" : " selected"}>Choose a location…</option>${groups}</select></label>
      <label class="field"><span>Quantity</span>
        <input class="input" name="qty" type="number" inputmode="numeric" min="1" max="${to ? Math.min(avail, free(to)) : avail}" value="${qty0}" required data-avail="${avail}">
        <small id="move-hint" data-from="${esc(loc)}">${esc(to ? moveHint(loc, avail, to, free(to)) : `Up to ${fmt(avail)} at ${loc}.`)}</small></label>`,
    confirm: "Move stock",
    onSubmit: fd => post("/api/putaway", { sku, from: loc, to: fd.to, qty: Number.parseInt(fd.qty, 10) }),
  });
  if (r) { toast("success", `Moved ${fmt(r.moved)} × ${r.sku}`, `${r.from} → ${r.to}`); await afterChange(); }
}

async function doDispatch(btn) {
  if (!(await ensureOperator())) return;
  const o = ((viewData && viewData.details) || []).find(x => x.id === btn.dataset.id);
  if (!o) return;
  const units = o.lines.reduce((n, l) => n + l.qty_picked, 0);
  const r = await modal({
    title: `Dispatch ${o.id}`, icon: "send", tone: "warn",
    sub: `${o.customer} · ${plural(o.lines.length, "line")} · ${plural(units, "unit")}`,
    body: `<div class="callout warn">${ic("alert")}<span><b>This can't be undone.</b> Dispatch removes ${plural(units, "unit")} from the building and creates a shipment.</span></div>
      <div class="facts">${o.lines.map(l => `<div class="fact"><div class="l">Line ${l.line_no}</div><div class="v mono">${esc(l.sku)}</div><div class="s">${fmt(l.qty_picked)} picked</div></div>`).join("")}</div>
      <label class="field"><span>Carrier</span><input class="input" name="carrier" required maxlength="60" value="Harbourline Freight"></label>`,
    confirm: "Dispatch order", confirmClass: "btn-warn",
    onSubmit: fd => post(`/api/orders/${encodeURIComponent(o.id)}/dispatch`, { carrier: String(fd.carrier || "").trim() || "Harbourline Freight" }),
  });
  if (r) {
    toast("success", `Dispatched ${r.dispatched}`, `Shipment ${r.shipment} with ${r.carrier}.`);
    ui.outTab = "shipped";
    await afterChange();
  }
}
