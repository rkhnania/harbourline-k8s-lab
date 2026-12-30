"use strict";
/* Plimsoll Portal - create
   New order and New delivery: the two ways work gets into the warehouse.
   One form, because they are the same shape: who, when, and what of each item.
*/

// Dates without a time ("2027-01-06"): read as that day here, not as midnight in London.
const dayFmt = new Intl.DateTimeFormat("en-AU", { weekday: "short", day: "numeric", month: "short" });
const dayText = v => { const d = v ? new Date(`${v}T12:00:00`) : null; return d && !isNaN(d) ? dayFmt.format(d) : ""; };
const isPast = v => !!v && v < isoDay(new Date());
// " · send by Wed 6 Jan", red with "late" once the day has passed and it is not done.
const dueTag = (v, word, late, done) => !v ? "" : !done && isPast(v) ? ` · <b class="due-late">${late}, ${word} ${esc(dayText(v))}</b>` : ` · ${word} ${esc(dayText(v))}`;

const CREATE = {
  order: {
    title: "New order", icon: "outbound", tone: "warn", button: "Create order", url: "/api/orders",
    sub: "It appears in Outbound, ready to pick. Plimsoll gives it a number.",
    who: "Customer", whoName: "customer", hint: "Who it is going to", when: "Send by", whenName: "due_on",
    from: () => (viewData && viewData.list || []).map(o => o.customer),
  },
  delivery: {
    title: "New delivery", icon: "inbound", tone: "info", button: "Create delivery", url: "/api/receipts",
    sub: "It appears in Inbound, ready to receive. Plimsoll gives it a number.",
    who: "Carrier", whoName: "carrier", hint: "Who is bringing it", when: "Expected on", whenName: "expected_on",
    from: () => (viewData && viewData.list || []).map(r => r.carrier),
  },
};

const creating = {
  kind: "order", skus: {}, free: {}, n: 0, sent: null,
  line() {
    const i = ++this.n;
    return `<li class="cr-line" data-line="${i}">
      <label class="field cr-sku"><span>Product</span><select class="input" name="sku" required aria-describedby="cr-hint-${i}">
        <option value="" disabled selected>Choose a product…</option>${Object.values(this.skus).map(s => `<option value="${esc(s.sku)}">${esc(s.sku)} · ${esc(s.description)}</option>`).join("")}</select></label>
      <label class="field cr-qty"><span>Quantity</span><input class="input" name="qty" type="number" inputmode="numeric" min="1" max="100000" step="1" required></label>
      <button type="button" class="cr-x" data-cr="remove" aria-label="Remove this product" title="Remove">${ic("x")}</button>
      <p class="cr-hint" id="cr-hint-${i}" aria-live="polite"></p></li>`;
  },
  rows: () => $$("#modal .cr-line").map(el => ({ el, sku: $("select", el).value, qty: Number($("input", el).value) || 0 })),
  // What each line means for the warehouse, and the total. Advice, not a rule.
  tell() {
    const rows = this.rows(), used = {};
    rows.forEach(({ el, sku, qty }) => {
      const s = this.skus[sku], out = $(".cr-hint", el); let text = "", warn = false;
      if (s && used[sku]) { text = "This product is already on the list. Change its quantity there."; warn = true; }
      else if (s && this.kind === "order") {
        const free = this.free[sku] || 0; warn = qty > free;
        text = warn ? `Only ${fmt(free)} free. You can still create the order; ${fmt(qty - free)} will wait for stock.` : `${fmt(free)} free to pick`;
      } else if (s && s.hazard_class) text = `Dangerous goods ${s.hazard_class}${s.dg_class ? `, class ${s.dg_class}: goes to a class ${s.dg_class} bay` : ""}`;
      if (s) used[sku] = true;
      $("select", el).setCustomValidity(warn && text.startsWith("This") ? text : "");
      out.textContent = text; out.classList.toggle("warn", warn);
      $(".cr-x", el).hidden = rows.length === 1;
    });
    const on = rows.filter(r => r.sku);
    $("#cr-total").textContent = on.length ? `${plural(on.length, "product")}, ${plural(on.reduce((n, r) => n + r.qty, 0), "unit")}` : "";
    $("#modal [data-cr=add]").disabled = rows.length >= Object.keys(this.skus).length;
  },
  // The same form sent again (a double press, a lost connection) is the same
  // request, so it makes one order. Change anything and it is a new one.
  send(url, what) {
    const body = JSON.stringify(what);
    if (!this.sent || this.sent.body !== body) this.sent = { body, key: crypto.randomUUID ? crypto.randomUUID() : asUuid() };
    return request(url, { method: "POST", body, headers: { "Idempotency-Key": this.sent.key } });
  },
  async open(kind) {
    if (!(await ensureOperator())) return;
    const c = CREATE[kind]; let skus, stock, orders; delete cache.skus;
    try { [skus, stock, orders] = await Promise.all([skuMap(), get("/api/stock"), kind === "order" ? get("/api/orders").then(l => Promise.all(l.filter(o => o.status !== "DISPATCHED" && o.status !== "CANCELLED").map(o => get(`/api/orders/${encodeURIComponent(o.id)}`)))) : []]); }
    catch (e) { return toast("error", "Couldn't open the form", e.message); }
    // Free = on a pick face or in bulk, less what open orders still need.
    const free = {};
    stock.lines.filter(l => l.zone === "PICK" || l.zone === "BULK").forEach(l => { free[l.sku] = (free[l.sku] || 0) + l.qty; });
    orders.forEach(o => o.lines.forEach(l => { free[l.sku] = (free[l.sku] || 0) - (l.qty - l.qty_picked); }));
    Object.keys(free).forEach(k => { free[k] = Math.max(0, free[k]); });
    Object.assign(this, { kind, skus, free, n: 0, sent: null });
    const done = modal({
      title: c.title, sub: c.sub, icon: c.icon, tone: c.tone, confirm: c.button, cls: "create",
      body: `<div class="cr-top">
          <label class="field"><span>${c.who}</span><input class="input" name="who" required maxlength="60" autocomplete="off" list="cr-known" placeholder="${c.hint}">
            <datalist id="cr-known">${[...new Set(c.from())].map(v => `<option value="${esc(v)}">`).join("")}</datalist></label>
          <label class="field"><span>${c.when} <i>optional</i></span><input class="input" name="when" type="date"></label></div>
        <ul class="cr-lines">${this.line()}</ul>
        <div class="cr-add"><button type="button" class="btn btn-secondary" data-cr="add">${ic("adjust")}Add another product</button><b id="cr-total"></b></div>`,
      onSubmit: fd => this.send(c.url, { [c.whoName]: fd.who.trim(), [c.whenName]: fd.when || null, lines: this.rows().map(({ sku, qty }) => ({ sku, qty })), actor: `portal/${operator || "anon"}` }),
    });
    this.tell();
    const r = await done;
    if (r) { toast("success", `${kind === "order" ? "Order" : "Delivery"} ${r.id} created`, `${plural(r.lines.length, "product")}, ${plural(r.lines.reduce((n, l) => n + l.qty, 0), "unit")}.`); if (kind === "order") ui.outTab = "open"; ui.focus = r.id; await afterChange(); }
  },
};
// Supervisors and above. Core refuses anyone else; this only hides the button.
const mayCreate = () => { const u = auth.user(); return !u || ["supervisor", "manager", "admin"].includes(u.role); };
const createButton = kind => mayCreate() ? `<button type="button" class="btn btn-primary cr-new" data-create="${kind}">${ic("adjust")}${CREATE[kind].title}</button>` : "";

document.addEventListener("click", e => {
  const n = e.target.closest("[data-create]"); if (n) return void creating.open(n.dataset.create);
  const b = e.target.closest("[data-cr]"); if (!b) return;
  if (b.dataset.cr === "add") { $("#modal .cr-lines").insertAdjacentHTML("beforeend", creating.line()); $("#modal .cr-line:last-child select").focus(); }
  else { const li = b.closest(".cr-line"), next = li.nextElementSibling || li.previousElementSibling; li.remove(); $("select", next).focus(); }
  creating.tell();
});
document.addEventListener("input", e => { if (e.target.closest("#modal .cr-lines")) creating.tell(); });
