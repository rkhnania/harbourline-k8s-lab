"use strict";
/* Plimsoll Floor - Pick (2 Jan 2027): a customer's order, bay by bay.

   Same rule as the rest of the app: a scan SELECTS, a button ACTS.
     1 go to the bay         (scan: proves you are standing at it)
     2 the product            (scan: proves what is in your hand)
     3 how many, then Take    (Core decides; the order and the ledger change)
   and on to the next stop, in walking order. Each Take is saved by itself, so
   a phone that dies halfway loses nothing and anyone can finish the order.

   Loaded after floor.js and added to F. */

const dayOf = v => v ? new Intl.DateTimeFormat("en-AU", { weekday: "short", day: "numeric", month: "short" }).format(new Date(`${v}T12:00:00`)) : "";
const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const shortCode = c => c.replace(/^WH01-/, "");

Object.assign(F, {
  // The one to send first leads; no date, oldest first (Core lists newest first).
  pickOrders() { return this.openOrders().slice().reverse().sort((a, b) => (a.due_on || "9999").localeCompare(b.due_on || "9999")); },
  due(o) { return !o.due_on ? "" : o.due_on < todayIso() ? `Late, send by ${dayOf(o.due_on)}` : o.due_on === todayIso() ? "Send today" : `Send by ${dayOf(o.due_on)}`; },

  // Where each line comes from, by Core's own rule: the pick face first, then
  // the smallest bulk holding. Then sorted into the order you walk past them.
  // After a stop you carry on from where you are; what lies behind you comes last.
  stopsFor(o, after = "") {
    const left = {}, stops = [], short = [];
    this.data.lines.forEach(l => { const L = this.data.loc[l.location]; if (L && l.qty > 0 && (L.zone === "PICK" || L.zone === "BULK")) (left[l.sku] ||= []).push({ code: l.location, zone: L.zone, qty: Math.max(0, l.qty - (this.data.gone[`${l.sku}|${l.location}`] || 0)) }); });
    Object.values(left).forEach(a => a.sort((x, y) => (y.zone === "PICK") - (x.zone === "PICK") || x.qty - y.qty));
    for (const l of o.lines) {
      let need = l.qty - l.qty_picked;
      for (const src of left[l.sku] || []) {
        if (need <= 0) break;
        const qty = Math.min(need, src.qty); if (!qty) continue;
        stops.push({ line_no: l.line_no, sku: l.sku, code: src.code, qty }); src.qty -= qty; need -= qty;
      }
      if (need > 0) short.push({ sku: l.sku, qty: need });
    }
    const behind = s => after && this.fullCode(s.code) <= this.fullCode(after) ? 1 : 0;
    return { stops: stops.sort((a, b) => behind(a) - behind(b) || this.fullCode(a.code).localeCompare(this.fullCode(b.code))), short };
  },

  pickTile(tile) {
    const list = this.pickOrders(), o = list[0];
    if (!o) return tile("mode-pick", "pick", "Pick", "No open orders", 0, "clear wide");
    return tile("mode-pick", "pick", "Pick", `${o.id} first${this.due(o) ? ` · ${this.due(o)}` : ""}`, list.length, `go wide${o.due_on && o.due_on < todayIso() ? " hot" : ""}`,
      `<span class="t-art" aria-hidden="true">${containerSvg(o.ordered ? o.picked / o.ordered : 0, "ok")}</span>`);
  },

  pickList() {
    const list = this.s.orders;
    const body = !list ? `<p class="f-loading">Loading the orders…</p>` : !list.length
      ? `<div class="f-empty"><b>No orders to pick</b>An order appears here when a supervisor creates it.</div>`
      : `<div class="f-tasks">${list.map((o, i) => { const p = this.stopsFor(o), todo = o.lines.reduce((n, l) => n + l.qty - l.qty_picked, 0), all = o.lines.reduce((n, l) => n + l.qty, 0), late = o.due_on && o.due_on < todayIso();
        return `<button class="f-task has-art fp-order" type="button" data-act="pick-order" data-i="${i}" ${p.stops.length ? "" : "disabled"}>
          <span class="t-art" aria-hidden="true">${containerSvg((all - todo) / all, "ok")}</span>
          <span class="r1"><b>${esc(o.id)}</b><span class="q">${fmt(todo)}</span></span>
          <span>${esc(o.customer)} · ${p.stops.length ? plural(p.stops.length, "stop") : "nothing here to pick"}</span>
          ${o.due_on || p.short.length ? `<span class="fp-tags">${o.due_on ? `<em class="${late ? "late" : ""}">${esc(this.due(o))}</em>` : ""}${p.short.length ? `<em class="late">${fmt(p.short.reduce((n, x) => n + x.qty, 0))} short</em>` : ""}</span>` : ""}</button>`; }).join("")}</div>`;
    return `${this.top("Pick", list ? plural(list.length, "order") : "")}<div class="f-body">${body}</div>
      <div class="f-foot"><button class="f-btn ghost" type="button" data-act="home">Back to home</button></div>`;
  },

  pickFlow() {
    const s = this.s;
    if (s.step === 0) return this.pickList();
    if (s.step === "done") return this.pickDone();
    const t = s.stops[s.i], here = this.qtyAt(t.sku, t.code), k = this.data.skus[t.sku] || {};
    const bar = `<div class="f-steps" aria-label="Stop ${s.i + 1} of ${s.stops.length}">${s.stops.map((_, i) => `<i class="${i < s.i ? "done" : i === s.i ? "now" : ""}"></i>`).join("")}</div>`;
    let body = "", foot = "";
    if (s.step === 1) body = `${s.took ? `<p class="fp-ok" role="status"><svg><use href="#f-tick"/></svg>${esc(s.took)}</p>` : ""}<div><p class="f-lbl">Go to this bay and scan its label</p>${this.plate(t.code)}</div>${this.scanBox(`Scan ${shortCode(t.code)}`)}${this.item(t.sku, t.qty, "to take here")}`;
    else if (s.step === 2) body = `<div><p class="f-lbl">You are at</p>${this.plate(t.code, true)}</div>${this.item(t.sku, t.qty, "to take here")}${this.scanBox(`Scan the ${t.sku} label`, "Carton or pallet label")}`;
    else {
      const fewer = s.qty < t.qty, hold = s.pending ? " disabled" : "";
      body = `<div><p class="f-lbl">Taking from</p>${this.plate(t.code, true)}</div>${this.item(t.sku, t.qty, `to take · ${fmt(here)} here`)}
        <div class="f-qty"><button type="button" data-act="pick-minus" aria-label="One less"${hold}>−</button>
          <input id="pick-qty" type="number" inputmode="numeric" min="0" max="${t.qty}" value="${s.qty}" aria-label="How many you took"${hold}>
          <button type="button" data-act="pick-plus" aria-label="One more"${hold}>+</button></div>
        <div id="fp-fewer">${fewer ? this.fewer() : ""}</div>`;
      foot = `<button class="f-btn" type="button" data-act="pick-take" id="fp-take">${this.takeText()}</button>`;
    }
    foot += `<button class="f-btn ghost" type="button" data-act="pick-stop">Stop here, finish later</button>`;
    return `${this.top(s.order.id, `<b>${esc(s.order.customer)}</b><br>Stop ${s.i + 1} of ${s.stops.length}`)}${bar}<div class="f-body">${body}</div><div class="f-foot">${foot}</div>`;
  },
  takeText() { const s = this.s; return s.qty ? `Take ${fmt(s.qty)}` : s.empty ? "None here, go on" : "Skip this bay"; },
  // Fewer than asked for: is the rest still on the shelf, or is there no more?
  // If there is no more, Plimsoll's figure is wrong, and the person who can see
  // that is standing here.
  fewer() {
    const s = this.s, t = s.stops[s.i], here = this.qtyAt(t.sku, t.code);
    return `<button class="fp-check" type="button" data-act="pick-empty" aria-pressed="${!!s.empty}"${s.pending ? " disabled" : ""}><i><svg><use href="#f-tick"/></svg></i>
      <span><b>That's all there is here</b>Plimsoll says ${fmt(here)}. A supervisor will be asked to correct it.</span></button>`;
  },

  pickDone() {
    const s = this.s, short = s.short.reduce((n, x) => n + x.qty, 0), full = s.status === "PICKED";
    return `${this.top(s.order.id, `<b>${esc(s.order.customer)}</b><br>${full ? "Picked" : "Not finished"}`)}<div class="f-steps">${s.stops.map(() => `<i class="done"></i>`).join("")}</div><div class="f-body"><div class="f-done">
      ${full ? `<div class="f-tick"><svg><use href="#f-tick"/></svg></div>` : `<div class="f-tick fp-part">${fmt(short)}</div>`}
      <h2>${full ? `${esc(s.order.id)} is picked` : `${fmt(short)} still to pick`}</h2>
      <p>${full ? `Take all ${fmt(s.all)} to the despatch lane. The order is ready to be sent.` : `${s.short.map(x => `${fmt(x.qty)} × ${esc(x.sku)}`).join(", ")}: there is nothing more to pick from. The order waits for stock.`}</p></div>
      ${full ? this.plate(s.lane || "DISP-01", true) : ""}
      ${s.asked ? `<div class="f-ledger"><b>${plural(s.asked, "bay")}</b> had less than Plimsoll said. A supervisor has been asked to correct ${s.asked === 1 ? "it" : "them"}.</div>` : ""}
    </div><div class="f-foot"><button class="f-btn" type="button" data-act="mode-pick">Next order</button><button class="f-btn ghost" type="button" data-act="home">Home</button></div>`;
  },

  // ------------------------------------------------------------------ actions
  async loadOrders() {
    try {
      await this.refresh();
      const orders = await Promise.all(this.pickOrders().map(o => get(`/api/orders/${encodeURIComponent(o.id)}`)));
      if (this.s && this.s.mode === "pick" && this.s.step === 0) { this.s.orders = orders; this.render(); }
    } catch (e) { toast("error", "Couldn't load the orders", e.message); this.home$(); }
  },
  takeOrder(o) {
    const p = this.stopsFor(o); if (!p.stops.length) return;
    this.s = { mode: "pick", order: o, stops: p.stops, short: p.short, i: 0, step: 1, qty: p.stops[0].qty, asked: 0, all: o.lines.reduce((n, l) => n + l.qty, 0) };
    this.render();
  },
  // The stops still to come, worked out again from what the warehouse holds now.
  // Everything is fetched before anything changes: if the connection drops in
  // the middle, the screen is still the stop you were on.
  async replan(after, leave) {
    const s = this.s; await this.refresh();
    const order = await get(`/api/orders/${encodeURIComponent(s.order.id)}`), p = this.stopsFor(order, after);
    const past = s.stops.slice(0, s.i); if (leave) past.push(s.stops[s.i]);
    Object.assign(s, { order, status: order.status, i: past.length, stops: [...past, ...p.stops], short: p.short, empty: false, sent: null, pending: false });
    if (s.i >= s.stops.length || s.status === "PICKED") s.step = "done"; else { s.step = 1; s.qty = s.stops[s.i].qty; }
  },
  scannedPick(raw) {
    const s = this.s, r = this.resolve(raw); if (!r) return;
    if (r.kind === "unknown") return this.say(`${r.raw} is not a Plimsoll code`, "Scan a bay label or an item label.");
    if (s.step === 0) return this.say("Choose an order first", "Then scan the bay it sends you to.");
    if (s.step !== 1 && s.step !== 2) return;
    const t = s.stops[s.i];
    if (s.step === 1) {
      if (r.kind !== "loc") return this.say("That is an item", `Scan the label of the bay first: ${t.code}.`);
      if (r.code !== t.code) {
        // Standing at another bay this order needs anyway: do that one now.
        const j = s.stops.findIndex((x, k) => k > s.i && x.code === r.code);
        if (j < 0) return this.say(`That is ${r.code}`, `This stop is ${t.code}. Go to ${t.code} and scan its label.`);
        const [x] = s.stops.splice(j, 1); s.stops.splice(s.i, 0, x);
      }
      s.step = 2; s.qty = s.stops[s.i].qty; return this.render();
    }
    if (r.kind !== "sku") return this.say("That is a bay", `Scan the label on the ${t.sku}.`);
    if (r.sku !== t.sku) return this.say(`That is ${r.sku}`, `This order needs ${t.sku}. Check the carton.`);
    s.step = 3; this.render();
  },
  setPickQty(n) {
    const s = this.s, t = s.stops[s.i]; s.sent = null; s.qty = Math.max(0, Math.min(t.qty, Number.isFinite(n) ? n : 0));
    if (s.qty === t.qty) s.empty = false;
    document.getElementById("fp-fewer").innerHTML = s.qty < t.qty ? this.fewer() : "";
    document.getElementById("fp-take").textContent = this.takeText();
  },

  async take(btn) {
    const s = this.s, t = s.stops[s.i], w = this.who(), actor = `floor/${w.name || "anon"}`, took = s.qty;
    // What was true on the first press stays true on the second: pressed again
    // after a lost connection, it is the same request, so it counts once.
    const sent = s.sent ||= { here: this.qtyAt(t.sku, t.code), key: () => crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}` };
    const send = (what, url, body) => request(url, { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": sent[what] ||= sent.key() } });
    btn.disabled = true; btn.textContent = "Saving…";
    try {
      if (took) { const r = await send("pick", `/api/orders/${encodeURIComponent(s.order.id)}/pick`, { line_no: t.line_no, qty: took, from: t.code, actor }); s.lane = r.to; }
      if (s.empty && sent.here > took && !sent.asked) {
        // What is left on the books after this pick, and none of it on the shelf.
        try { await send("gone", "/api/corrections", { sku: t.sku, location: t.code, said: sent.here - took, counted: 0, reason: "MISSING", note: `Found while picking ${s.order.id}`, actor }); sent.asked = true; }
        catch (e) { if (e.status !== 409) throw e; sent.asked = /already waiting/.test((e.body || {}).error || ""); }
      }
      const asked = sent.asked ? 1 : 0;
      await this.replan(t.code, took > 0 || s.empty);
      s.asked += asked; s.took = took ? `${fmt(took)} taken from ${shortCode(t.code)}` : ""; this.render();
    } catch (e) {
      if (e.status === 409) {                                         // somebody was here first, or it was cancelled
        const why = e.body || {};
        try { await this.replan(); } catch { s.sent = null; }
        if (s.order.status === "CANCELLED") { const id = s.order.id; this.s = { mode: "pick", step: 0 }; this.say(`${id} was cancelled`, "Nothing was taken. Put back anything in your hand."); return void this.loadOrders(); }
        return this.say("Things have changed here", why.outstanding !== undefined ? `Someone else is picking ${s.order.id} too. This is what is left.` : why.available !== undefined ? `${t.code} now has ${fmt(why.available)} to pick. The stops have been worked out again.` : e.message);
      }
      // No answer: it may have gone through. Until that is known the number
      // stays as it was, or a changed one could be counted on top of it.
      s.pending = true; this.render();
      this.say("Not saved yet", `${e.message} Press it again when you have a connection. It will not be counted twice.`);
    }
  },
});

// Pick takes its own turn in what floor.js already does for every job.
{
  const { start, back, scanned } = F;
  F.start = function (mode) {
    if (mode !== "pick") return start.call(this, mode);
    this.s = { mode: "pick", step: 0 }; this.render(); this.loadOrders();
  };
  F.back = function () {
    const s = this.s;
    if (!s || s.mode !== "pick") return back.call(this);
    if (s.step === 0 || s.step === "done") return this.home$();
    if (s.step === 1) return this.start("pick");
    if (s.pending) return this.say("Not saved yet", "Press the button below again first: it may already have been counted.");
    s.step -= 1; s.empty = false; s.sent = null; s.qty = s.stops[s.i].qty; this.render();
  };
  F.scanned = function (raw) { return this.s && this.s.mode === "pick" ? this.scannedPick(raw) : scanned.call(this, raw); };
}
document.addEventListener("click", e => {
  const a = e.target.closest("[data-act^=pick-]"); if (!a) return;
  const act = a.dataset.act, s = F.s;
  if (act === "pick-order") return void F.takeOrder(s.orders[+a.dataset.i]);
  if (act === "pick-stop") return void F.home$();
  if (act === "pick-take") return void F.take(a);
  if (act === "pick-empty") { s.empty = !s.empty; return F.setPickQty(s.qty); }
  const el = document.getElementById("pick-qty"); F.setPickQty((parseInt(el.value, 10) || 0) + (act === "pick-plus" ? 1 : -1)); el.value = s.qty;
});
document.addEventListener("input", e => { if (e.target.id === "pick-qty") F.setPickQty(parseInt(e.target.value, 10)); });

F.boot();
