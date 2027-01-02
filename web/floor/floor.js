"use strict";
/* Plimsoll Floor - the operator's app (slice 1, 12 Dec 2026): Replenish,
   Put away and Move, all one verb in Core (POST /api/putaway), scan first.
   Pick is in pick.js, which adds itself to F and starts the app.

   Shares the Portal's core.js (helpers, zones), auth.js (Keycloak sign-in) and
   api.js (requests, refusals). Everything here lives in F, so no name collides
   with those files' globals.

   The flow is the RF gun's: a scan SELECTS, a button ACTS.
     1 the bay you take from   (scan: proves you are standing at it)
     2 the item                 (scan: proves what is in your hand)
     3 how many, and where to   (scan the destination, or take a suggestion)
     4 the load line, then Move (Core decides; a refusal comes back in words)
   Nothing moves until step 4's button, and the button says exactly what. */

const F = {
  data: null, demo: false, s: null,

  // ------------------------------------------------------------------ data
  async load() {
    const [skus, locs, stock, layout, orders, health, corrections] = await Promise.all([
      skuMap(), locList(), get("/api/stock"),
      fetch("../data/layout.json").then(r => r.ok ? r.json() : null).catch(() => null),
      get("/api/orders").catch(() => []), get("/api/health").catch(() => ({})), get("/api/corrections").catch(() => []),
    ]);
    const loc = Object.fromEntries(locs.map(l => [l.code, l]));
    const lines = stock.lines || [];
    // The codes Core kept from before the layout import, and the bay each one
    // occupies (WH01-...): a scan of either label finds the same location.
    const alias = {}, full = {};
    for (const e of (layout && layout.existing) || []) { alias[e.slot_it_occupies] = e.code_kept; full[e.code_kept] = e.slot_it_occupies; }
    this.demo = health.env === "demo";
    // Bays someone has reported as holding less than Plimsoll says, and nobody
    // has approved yet: do not send the next picker there for stock that is gone.
    const gone = {};
    corrections.forEach(c => { if (c.status === "WAITING" && c.diff < 0) gone[`${c.sku}|${c.location}`] = -c.diff; });
    this.data = { skus, loc, lines, alias, full, orders, gone };
  },
  async refresh() { delete cache.locations; delete cache.skus; await this.load(); },

  held(code) { return this.data.lines.filter(l => l.location === code).reduce((n, l) => n + l.qty, 0); },
  at(code) { return this.data.lines.filter(l => l.location === code && l.qty > 0); },
  qtyAt(sku, code) { const l = this.data.lines.find(x => x.sku === sku && x.location === code); return l ? l.qty : 0; },
  room(code) { const L = this.data.loc[code]; return L ? Math.max(0, L.capacity - this.held(code)) : 0; },
  fullCode(code) { return code.startsWith("WH01-") ? code : (this.data.full[code] || code); },

  // What a scan names: a location, an item, or neither.
  resolve(raw) {
    const v = String(raw || "").trim().toUpperCase();
    if (!v) return null;
    const code = this.data.loc[v] ? v : this.data.alias[v];
    if (code && this.data.loc[code]) return { kind: "loc", code };
    if (this.data.skus[v]) return { kind: "sku", sku: v };
    return { kind: "unknown", raw: v };
  },

  // ------------------------------------------------------------------ work
  // Pick faces running low, each with the bulk bay that can refill it.
  replenishTasks() {
    const out = [];
    for (const L of Object.values(this.data.loc)) {
      if (L.zone !== "PICK") continue;
      const here = this.at(L.code);
      if (here.length !== 1) continue;                    // empty or mixed: not a refill
      const sku = here[0].sku, held = here[0].qty;
      if (held / L.capacity > 0.25) continue;
      const src = this.data.lines.filter(l => l.sku === sku && l.qty > 0 && this.data.loc[l.location] && this.data.loc[l.location].zone === "BULK")
        .sort((a, b) => b.qty - a.qty)[0];
      if (!src) continue;
      out.push({ mode: "replenish", sku, from: src.location, to: L.code,
        qty: Math.min(this.room(L.code), src.qty), why: `${L.code} at ${Math.round(held / L.capacity * 100)}%` });
    }
    return out.sort((a, b) => this.held(a.to) / this.data.loc[a.to].capacity - this.held(b.to) / this.data.loc[b.to].capacity);
  },
  // Stock sitting in Receiving, waiting for a bay.
  putawayTasks() {
    return this.data.lines.filter(l => l.qty > 0 && this.data.loc[l.location] && this.data.loc[l.location].zone === "RECV")
      .map(l => ({ mode: "putaway", sku: l.sku, from: l.location, qty: l.qty, why: `${fmt(l.qty)} in ${l.location}` }));
  },
  openOrders() { return (this.data.orders || []).filter(o => o.status === "NEW" || o.status === "PICKING"); },

  // Where should this go? Up to three bays, best first.
  //   1 the pick face that already holds this SKU, if it has room
  //   2 a bulk bay that already holds it
  //   3 the SMALLEST empty bulk bay it fits in (best fit: the big floor bays
  //     stay free for big loads)
  // Dangerous goods skip all that: only a bay for their class, roomiest first.
  suggest(sku, qty, from, mode) {
    const out = [], seen = new Set([from]);
    const add = (code, why) => { if (!seen.has(code) && this.room(code) > 0) { seen.add(code); out.push({ code, why, room: this.room(code) }); } };
    const s = this.data.skus[sku], all = Object.values(this.data.loc);
    if (s && s.hazard_class) {
      all.filter(L => L.dg_class && !dgProblem(s, L)).sort((a, b) => this.room(b.code) - this.room(a.code)).forEach(L => add(L.code, `class ${L.dg_class} bay`));
      return out.slice(0, 3);
    }
    const holding = this.data.lines.filter(l => l.sku === sku && l.qty > 0).map(l => this.data.loc[l.location]).filter(L => L && !L.dg_class);
    holding.filter(L => L.zone === "PICK" && this.at(L.code).every(x => x.sku === sku)).forEach(L => add(L.code, "pick face"));
    if (mode === "replenish") {
      Object.values(this.data.loc).filter(L => L.zone === "PICK" && this.held(L.code) === 0).slice(0, 1).forEach(L => add(L.code, "empty pick face"));
      return out.slice(0, 3);
    }
    holding.filter(L => L.zone === "BULK").sort((a, b) => this.room(b.code) - this.room(a.code)).forEach(L => add(L.code, "with this SKU"));
    const empty = all.filter(L => L.zone === "BULK" && !L.dg_class && this.held(L.code) === 0 && L.capacity >= qty)
      .sort((a, b) => a.capacity - b.capacity || a.code.localeCompare(b.code));
    if (empty[0]) add(empty[0].code, "empty bay");
    return out.slice(0, 3);
  },

  // Core's rules, checked before walking - Core checks them again and wins.
  check(sku, from, to, qty) {
    const L = this.data.loc[to];
    if (!L) return { kind: "unknown" };
    if (to === from) return { kind: "same" };
    if (this.qtyAt(sku, from) < qty) return { kind: "short", have: this.qtyAt(sku, from) };
    const s = this.data.skus[sku];
    if (dgProblem(s, L)) return { kind: "dg", accepts: s.dg_class ? Object.values(this.data.loc).filter(x => x.dg_class === s.dg_class).map(x => x.code) : [] };
    if (L.zone === "PICK") {
      const other = this.at(to).find(x => x.sku !== sku);
      if (other) return { kind: "face", holds: other.sku };
    }
    const held = this.held(to);
    if (held + qty > L.capacity) return { kind: "full", held, cap: L.capacity, free: Math.max(0, L.capacity - held) };
    return null;
  },

  // ------------------------------------------------------------------ view
  who() {
    const u = OIDC && auth.user && auth.user();
    return u ? { name: u.name, role: cap(u.role) } : { name: operator, role: "Operator" };
  },
  plate(code, small = false) {
    const L = this.data.loc[code] || { zone: "BULK" }, short = code.replace(/^WH01-/, "");
    const full = this.fullCode(code);
    return `<div class="f-plate z-${esc(L.zone)}${small ? " small" : ""}${short.length > 8 ? " long" : ""}" data-plate="${esc(code)}">
      <div class="z"></div><div class="in"><div class="code">${esc(short)}</div>
      <div class="full"><span>${esc(full)}</span><span>${L.dg_class ? `DG class ${esc(L.dg_class)}` : esc((ZONES[L.zone] || {}).name || L.zone)}</span></div>
      ${small ? "" : `<div class="bc">${CODE128.svg(full)}</div>`}</div></div>`;
  },
  item(sku, qty, sub) {
    const s = this.data.skus[sku] || {}, h = s.hazard_class;
    return `<div class="f-item"><div><div class="sku">${esc(sku)}</div><div class="d">${esc(s.description || "")}</div>
      ${h ? `<span class="f-haz"><svg><use href="#f-hazard"/></svg>Dangerous goods ${esc(h)}${s.dg_class ? `, class ${esc(s.dg_class)}` : ""}</span>` : ""}</div>
      ${qty != null ? `<div class="q">${fmt(qty)}${sub ? `<small>${esc(sub)}</small>` : ""}</div>` : ""}</div>`;
  },
  scanBox(label, hint) {
    return `<form class="f-scan" data-form="scan" autocomplete="off">
      <div class="ic-box"><svg class="ic"><use href="#f-scan"/></svg></div>
      <div class="txt"><label for="scan-in">${esc(label)}</label>
        <input id="scan-in" name="code" enterkeyhint="go" autocapitalize="characters" autocorrect="off" spellcheck="false" placeholder="${esc(hint || "Scan, or type the code")}"></div>
      <button class="f-cam-btn" type="button" data-act="camera" aria-label="Scan with the camera"><svg><use href="#f-camera"/></svg></button>
      <button class="f-go" type="submit">Enter</button>
    </form>`;
  },
  steps(n) { return `<div class="f-steps" aria-label="Step ${n} of 4">${[1, 2, 3, 4].map(i => `<i class="${i < n ? "done" : i === n ? "now" : ""}"></i>`).join("")}</div>`; },
  top(title, right, back = true, avatar = "") {
    return `<header class="f-top">${back ? `<button class="f-back" type="button" data-act="back" aria-label="Back"><svg><use href="#f-back"/></svg></button>`
      : `<span class="f-mark"><svg><use href="#f-anchor"/></svg></span>`}<h1>${esc(title)}</h1><div class="who">${right}</div>${avatar ? `<span class="f-av" aria-hidden="true">${esc(avatar)}</span>` : ""}</header>`;
  },
  gauge(to, qty) {
    const L = this.data.loc[to], held = this.held(to), after = held + qty, over = after > L.capacity;
    // v3 (17 Dec 2026): the load line is a drum - what is there, what you add
    // (striped), and anything past the line spilling over the lid in red.
    const dr = loadDrumSvg(held, qty, L.capacity), chip = Math.max(14, Math.min(80, dr.top * 100));
    return `<div class="f-ll st-${over ? "over" : dr.st} z-${esc(L.zone)}${over ? " over" : ""}"><div class="row"><span>Load line</span><b>${fmt(after)} of ${fmt(L.capacity)}</b></div>
      <div class="f-ll-in"><div class="f-drum" role="img" aria-label="${fmt(held)} there now, ${fmt(qty)} added, ${over ? `${fmt(after - L.capacity)} over` : `${fmt(L.capacity - after)} room left`}">
        ${dr.svg}<span class="pct" style="top:${chip.toFixed(0)}%">${pctText(dr.pct)}</span>${over ? `<span class="tag">Over</span>` : ""}</div>
      <div class="f-ll-key"><span><i class="k-now"></i><b>${fmt(held)}</b> there now</span><span><i class="k-add"></i><b>+${fmt(qty)}</b> from you</span>
        ${over ? `<span><i class="k-over"></i><b>${fmt(after - L.capacity)}</b> past the line</span>` : `<span><i class="k-room"></i><b>${fmt(L.capacity - after)}</b> room left</span>`}</div></div>
      ${over ? "" : `<div class="note"><b>${fmt(held)}</b> there now, <b>+${fmt(qty)}</b> from you. Room left after: ${fmt(L.capacity - after)}.</div>`}</div>`;
  },

  title() { return { replenish: "Replenish", putaway: "Put away", move: "Move" }[this.s.mode]; },

  // A scan that cannot be used is said where the eyes already are - at the top
  // of the screen, until the next scan - with a double buzz where the phone can.
  say(title, msg) {
    this.msg = { title, msg };
    if (navigator.vibrate) navigator.vibrate([70, 50, 70]);
    this.render();
  },

  render() {
    const v = document.getElementById("view");
    v.innerHTML = ART_DEFS + (this.s ? this.flow() : this.home());
    if (this.msg) {
      const body = v.querySelector(".f-body");
      if (body) body.insertAdjacentHTML("afterbegin", `<div class="f-say" role="alert"><b>${esc(this.msg.title)}</b>${esc(this.msg.msg)}</div>`);
      this.msg = null;
    }
    v.setAttribute("aria-busy", "false");
    const input = document.getElementById("scan-in");
    // A handheld's trigger types into the focused box. On a phone, focusing
    // would throw the keyboard over the screen - so only with a fine pointer
    // or when the device says it has a scanner (localStorage plimsoll.floor.wedge=1).
    if (input && (matchMedia("(pointer: fine)").matches || store.get("plimsoll.floor.wedge") === "1")) input.focus();
    const q = document.getElementById("qty-in"); if (q && !input) q.blur();
    window.scrollTo(0, 0);
  },

  home() {
    if (!this.who().name) return this.nameScreen();
    const w = this.who(), rep = this.replenishTasks(), pa = this.putawayTasks(), ord = this.openOrders();
    const pu = pa.reduce((n, t) => n + t.qty, 0);
    // v3 (17 Dec 2026): cards in the reference style. The first refill shows
    // its face as a drum - how empty it is, before reading a word.
    const tile = (act, icon, title, sub, count, cls = "", art = "") => `<button class="f-tile ${cls}" type="button" data-act="${act}">
      <span class="ti"><svg><use href="#f-${icon}"/></svg></span><span class="tx"><b>${esc(title)}</b><span>${esc(sub)}</span></span>${art}<span class="ct">${count}</span></button>`;
    const r0 = rep[0], face = r0 ? `<span class="t-art" aria-hidden="true">${drumSvg(this.held(r0.to) / this.data.loc[r0.to].capacity, "low").svg}</span>` : "";
    const hour = new Date().getHours(), hello = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
    const jobs = rep.length + pa.length + ord.length;
    return `${this.top("Floor", `<b>${esc(w.name)}</b><br>${esc(w.role)}`, false, (w.name || "?").slice(0, 1).toUpperCase())}
      ${this.demo ? `<p class="f-demo">Demo warehouse: lab data, reset now and then. Test labels to scan: <a href="labels.html">open the label sheet</a>.</p>` : ""}
      <div class="f-body">
        <div class="f-hello"><span class="f-pill"><b>${esc(new Intl.DateTimeFormat("en-AU", { weekday: "short", day: "numeric", month: "short" }).format(new Date()))}</b>${esc(new Intl.DateTimeFormat("en-AU", { timeStyle: "short" }).format(new Date()))}</span>
          <h2>${hello}, ${esc(w.name)}.</h2><p>${jobs ? `${plural(jobs, "job")} waiting on the floor.` : "Nothing waiting. Scan anything to move it."}</p></div>
        ${this.scanBox("Scan anything", "A bay, a pallet or an item")}
        <p class="f-lbl">Your work</p>
        <div class="f-tiles">
          ${this.pickTile(tile)}
          ${tile("mode-replenish", "replenish", "Replenish", rep.length ? `${rep[0].why}, refill from ${rep[0].from}` : "Every pick face is above a quarter", rep.length, rep.length ? "hot wide" : "wide plain", face)}
          ${tile("mode-putaway", "putaway", "Put away", pa.length ? `${plural(pu, "unit")} in Receiving` : "Receiving is clear", pa.length, pa.length ? "go" : "clear")}
          ${tile("mode-move", "move", "Move", "Stock between any two bays", "", "plain")}
        </div>
      </div>
      <div class="f-foot end">${OIDC ? `<button class="f-btn ghost" type="button" data-act="signout">Sign out at end of shift</button>`
        : `<button class="f-btn ghost" type="button" data-act="rename">Not ${esc(w.name)}? Change name</button>`}</div>`;
  },

  nameScreen() {
    return `${this.top("Floor", "", false)}<div class="f-body">
      <form class="f-name" data-form="name"><label class="f-lbl" for="name-in">Who is scanning? Every move is recorded against this name.</label>
      <input id="name-in" name="name" autocomplete="given-name" autocapitalize="words" maxlength="32" required placeholder="Your first name">
      <button class="f-btn" type="submit">Start shift</button></form></div>`;
  },

  // A list of tasks for Replenish and Put away; Move goes straight to step 1.
  taskList() {
    const s = this.s, tasks = s.mode === "replenish" ? this.replenishTasks() : this.putawayTasks();
    const body = tasks.length ? `<div class="f-tasks">${tasks.map((t, i) => `<button class="f-task${s.mode === "replenish" ? " has-art" : ""}" type="button" data-act="task" data-i="${i}">
        ${s.mode === "replenish" ? `<span class="t-art" aria-hidden="true">${drumSvg(this.held(t.to) / this.data.loc[t.to].capacity, "low").svg}</span>` : ""}
        <span class="r1"><b>${esc(t.sku)}</b><span class="q">${fmt(t.qty)}</span></span>
        <span>${s.mode === "replenish" ? `${esc(t.from)} to ${esc(t.to)} · ${esc(t.why)}` : `from ${esc(t.from)} · ${esc((this.data.skus[t.sku] || {}).description || "")}`}</span></button>`).join("")}</div>`
      : `<div class="f-empty"><b>${s.mode === "replenish" ? "No pick face needs refilling" : "Nothing waiting in Receiving"}</b>${s.mode === "replenish"
        ? "Faces are listed here when they drop to a quarter full and bulk holds the same SKU." : "Stock appears here when a delivery is received."}</div>`;
    return `${this.top(this.title(), `${tasks.length} waiting`)}<div class="f-body">${body}</div>
      <div class="f-foot"><button class="f-btn ghost" type="button" data-act="home">Back to home</button></div>`;
  },

  flow() {
    const s = this.s;
    if (s.mode === "pick") return this.pickFlow();
    if (s.step === 0) return this.taskList();
    if (s.step === "done") return this.done();
    const right = `Step ${s.step} of 4`;
    let body = "", foot = "";
    if (s.step === 1) {
      body = s.task
        ? `<div><p class="f-lbl">Go to this bay and scan its label</p>${this.plate(s.from)}</div>${this.scanBox(`Scan ${s.from.replace(/^WH01-/, "")}`)}`
        : `${this.scanBox("Scan the bay you are taking from")}<p class="f-hint">Every bay label carries its code. A pallet label works too.</p>`;
    } else if (s.step === 2) {
      const here = this.at(s.from);
      body = `<div><p class="f-lbl">Taking from</p>${this.plate(s.from, true)}</div>`;
      if (s.task) body += `${this.item(s.sku, this.qtyAt(s.sku, s.from), "here now")}${this.scanBox(`Scan the ${s.sku} label`, "Carton or pallet label")}`;
      else if (!here.length) body += `<div class="f-empty"><b>${esc(s.from)} is empty</b>There is nothing here to move. Scan another bay.</div>${this.scanBox("Scan another bay")}`;
      else body += `${this.scanBox("Scan the item", "Or choose what you are taking below")}<div class="f-pickone">${here.map(l => `<button type="button" data-act="item" data-sku="${esc(l.sku)}">
          <span><b>${esc(l.sku)}</b><span>${esc((this.data.skus[l.sku] || {}).description || "")}</span></span><span class="q">${fmt(l.qty)}</span></button>`).join("")}</div>`;
    } else if (s.step === 3) {
      const max = this.qtyAt(s.sku, s.from), sug = this.suggest(s.sku, s.qty, s.from, s.mode);
      body = `<div><p class="f-lbl">Taking from</p>${this.plate(s.from, true)}</div>
        ${this.item(s.sku, max, `here now`)}
        <div class="f-qty"><button type="button" data-act="minus" aria-label="One less">−</button>
          <input id="qty-in" type="number" inputmode="numeric" min="1" max="${max}" value="${s.qty}" aria-label="Quantity to move">
          <button type="button" data-act="plus" aria-label="One more">+</button></div>
        ${this.scanBox("Scan the destination")}
        ${sug.length ? `<p class="f-hint">Suggested, best first. Scan it, or tap it:</p><div class="f-sugg">${sug.map((x, i) => `<button class="f-chip${i ? "" : " best"}" type="button" data-act="to" data-code="${esc(x.code)}">${esc(x.code.replace(/^WH01-/, ""))}<small>${esc(x.why)} · room ${fmt(x.room)}</small></button>`).join("")}</div>`
          : `<p class="f-hint">No ${(this.data.skus[s.sku] || {}).hazard_class ? "dangerous goods bay for this class" : "bay"} with room was found for ${esc(s.sku)}. Scan one you can see.</p>`}`;
    } else if (s.step === 4) {
      const why = s.refused || this.check(s.sku, s.from, s.to, s.qty);
      body = `<div><p class="f-lbl">Putting into</p>${this.plate(s.to, !!why)}</div>${this.gauge(s.to, s.qty)}`;
      if (!why) {
        body += this.item(s.sku, s.qty, `from ${s.from}${this.qtyAt(s.sku, s.to) ? " · same SKU already here" : ""}`);
        foot = `<button class="f-btn" type="button" data-act="commit">Move ${fmt(s.qty)} to ${esc(s.to.replace(/^WH01-/, ""))}</button>
                <button class="f-btn ghost" type="button" data-act="back">Change quantity or bay</button>`;
      } else {
        body += this.refusal(why);
        const fit = why.kind === "full" && why.free > 0 ? Math.min(why.free, this.qtyAt(s.sku, s.from)) : 0;
        foot = `${fit ? `<button class="f-btn" type="button" data-act="fit" data-qty="${fit}">Move ${fmt(fit)} instead</button>` : ""}
                <button class="f-btn ghost" type="button" data-act="rebay">Choose another bay</button>`;
      }
    }
    if (!foot) foot = `<button class="f-btn ghost" type="button" data-act="cancel">Cancel this ${esc(this.title().toLowerCase())}</button>`;
    return `${this.top(this.title(), right)}${this.steps(s.step)}<div class="f-body">${body}</div><div class="f-foot">${foot}</div>`;
  },

  refusal(w) {
    const s = this.s, t = s.to;
    const say = {
      full: () => [`Over the load line by ${fmt(w.held + s.qty - w.cap)}`,
        `${esc(t)} holds ${fmt(w.cap)}. It has ${fmt(w.held)}, so there is room for <b>${fmt(w.free)}</b>, not ${fmt(s.qty)}. Nothing has moved.`],
      face: () => [`${esc(t)} is another SKU's pick face`,
        `It is the pick face for <b>${esc(w.holds)}</b>. One SKU per face, so pickers never take the wrong item. Nothing has moved.`],
      dg: () => { const k = this.data.skus[s.sku] || {}, bay = (this.data.loc[t] || {}).dg_class, go = (w.accepts || []).map(esc).join(" or ");
        return k.hazard_class ? ["Wrong bay for dangerous goods",
          `${esc(s.sku)} is ${esc(k.hazard_class)}${k.dg_class ? `, class ${esc(k.dg_class)}` : " with no class on file"}. ${bay ? `${esc(t)} takes class ${esc(bay)} only.` : `${esc(t)} is an ordinary bay.`} ${go ? `Take it to <b>${go}</b>.` : "Ask a supervisor where it goes."} Nothing has moved.`]
          : [`${esc(t)} is for dangerous goods`, `It takes class ${esc(bay || "")} dangerous goods only, and ${esc(s.sku)} is ordinary stock. Nothing has moved.`]; },
      short: () => [`Only ${fmt(w.have)} here`,
        `${esc(s.from)} has ${fmt(w.have)} of ${esc(s.sku)}, not ${fmt(s.qty)}. Someone may have taken some. Nothing has moved.`],
      same: () => ["That is the bay you are taking from", "Scan a different bay to put it in."],
      unknown: () => ["Not a Plimsoll bay", "Scan a bay label."],
      core: () => ["Core refused this move", `${esc(w.message)} Nothing has moved.`],
    }[w.kind]();
    return `<div class="f-refuse" role="alert"><b>${say[0]}</b><p>${say[1]}</p></div>`;
  },

  done() {
    const r = this.s.result;
    return `${this.top(this.title(), "Done")}${this.steps(5)}<div class="f-body"><div class="f-done">
      <div class="f-tick"><svg><use href="#f-tick"/></svg></div>
      <h2>Moved ${fmt(r.moved)} to ${esc(r.to.replace(/^WH01-/, ""))}</h2>
      <p>${esc(r.sku)} from ${esc(r.from)}. ${esc(r.to)} now holds ${fmt(this.held(r.to))} of ${fmt(this.data.loc[r.to].capacity)}.</p>
      <div class="f-ledger">On the ledger as <b>${esc(r.actor || "")}</b> · reason <b>PUTAWAY</b> · ${esc(new Intl.DateTimeFormat("en-AU", { timeStyle: "short" }).format(new Date()))}</div>
    </div></div><div class="f-foot"><button class="f-btn" type="button" data-act="again">${this.s.mode === "move" ? "Move something else" : `Next ${esc(this.title().toLowerCase())}`}</button>
      <button class="f-btn ghost" type="button" data-act="home">Home</button></div>`;
  },

  // ------------------------------------------------------------------ actions
  start(mode) { this.s = { mode, step: mode === "move" ? 1 : 0, qty: 1 }; this.render(); },
  takeTask(t) { this.s = { mode: t.mode, task: true, step: 1, sku: t.sku, from: t.from, to: null, qty: t.qty, suggestTo: t.to }; this.render(); },
  defaultQty() {
    const s = this.s, have = this.qtyAt(s.sku, s.from);
    if (s.mode === "replenish" && s.suggestTo) return Math.max(1, Math.min(have, this.room(s.suggestTo)));
    return Math.max(1, have);
  },

  scanned(raw) {
    const s = this.s, r = this.resolve(raw);
    if (!r) return;
    if (r.kind === "unknown") return this.say(`${r.raw} is not a Plimsoll code`, "Scan a bay label or an item label.");
    if (!s) {                                            // home: start from whatever was scanned
      if (r.kind === "loc") { this.s = { mode: "move", step: 2, from: r.code, qty: 1 }; return this.enterBay(); }
      const where = this.data.lines.filter(l => l.sku === r.sku && l.qty > 0);
      if (!where.length) return this.say(`No ${r.sku} in stock`, "There is nothing to move.");
      this.s = { mode: "move", step: where.length === 1 ? 3 : 1, sku: where.length === 1 ? r.sku : null, from: where.length === 1 ? where[0].location : null, qty: 1 };
      if (where.length === 1) this.s.qty = this.defaultQty();
      else toast("info", `${r.sku} is in ${where.length} bays`, where.map(l => `${l.location} (${fmt(l.qty)})`).join(", ") + ". Scan the one you are at.");
      return this.render();
    }
    if (s.step === 1) {
      if (r.kind !== "loc") return this.say("That is an item", "Scan the label of the bay you are taking from.");
      if (s.task && r.code !== s.from) return this.say(`That is ${r.code}`, `This task takes from ${s.from}. Go to ${s.from} and scan its label.`);
      s.from = r.code;
      // Task, or the item was scanned first at home and is in this bay:
      // the item step would only ask again what is already known.
      if (s.sku && this.qtyAt(s.sku, s.from)) { s.step = s.task ? 2 : 3; if (!s.task) s.qty = this.defaultQty(); return this.render(); }
      s.step = 2; return this.enterBay();
    }
    if (s.step === 2) {
      if (r.kind !== "sku") return this.say("That is a bay", "Scan the item's label, or choose it from the list.");
      return this.pickItem(r.sku);
    }
    if (s.step === 3) {
      if (r.kind !== "loc") return this.say("That is an item", "Scan the label of the bay it is going to.");
      return this.chooseTo(r.code);
    }
  },
  // At a bay with one item there is nothing to choose: straight to how many.
  // (A task still asks for the item's scan - that is its check.)
  enterBay() {
    const s = this.s, here = this.at(s.from);
    if (!s.task && here.length === 1) { s.sku = here[0].sku; s.step = 3; s.qty = this.defaultQty(); }
    this.render();
  },
  pickItem(sku) {
    const s = this.s;
    if (s.task && sku !== s.sku) return this.say(`That is ${sku}`, `This task moves ${s.sku}. Check the carton.`);
    if (!this.qtyAt(sku, s.from)) return this.say(`No ${sku} in ${s.from}`, "Scan an item that is in this bay.");
    s.sku = sku; s.step = 3; s.qty = this.defaultQty(); this.render();
  },
  chooseTo(code) {
    const s = this.s;
    if (code === s.from) return this.say("Same bay", "That is the bay you are taking from. Scan a different one.");
    s.qty = this.readQty(); s.to = code; s.refused = null; s.step = 4; this.render();
  },
  readQty() {
    const s = this.s, el = document.getElementById("qty-in"), max = this.qtyAt(s.sku, s.from);
    const n = el ? parseInt(el.value, 10) : s.qty;
    return Math.max(1, Math.min(max, Number.isFinite(n) ? n : s.qty));
  },

  async commit(btn) {
    const s = this.s;
    btn.disabled = true; btn.textContent = "Moving…";
    try {
      const w = this.who();
      const r = await request("/api/putaway", { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) },
        body: JSON.stringify({ sku: s.sku, from: s.from, to: s.to, qty: s.qty, actor: `floor/${w.name || "anon"}` }) });
      await this.refresh();
      s.result = r; s.step = "done"; this.render();
    } catch (e) {
      await this.refresh().catch(() => {});
      if (e.status === 409 || e.status === 400) {
        const b = e.body || {};
        s.refused = b.constraint === "location_capacity" ? { kind: "full", held: b.held ?? this.held(s.to), cap: b.capacity, free: b.free }
          : b.constraint === "pick_face_one_sku" ? { kind: "face", holds: b.holds }
          : b.constraint === "dangerous_goods" ? { kind: "dg", accepts: b.accepts }
          : /insufficient stock/.test(b.error || "") ? { kind: "short", have: this.qtyAt(s.sku, s.from) }
          : { kind: "core", message: e.message };
        this.render();
      } else { btn.disabled = false; btn.textContent = `Move ${fmt(s.qty)}`; toast("error", "Not moved", e.message); }
    }
  },

  back() {
    const s = this.s;
    if (!s) return;
    if (s.step === "done" || s.step === 0 || (s.step === 1 && s.mode === "move")) return this.home$();
    if (s.step === 1) { s.step = 0; return this.render(); }
    if (s.step === 4) { s.step = 3; s.refused = null; return this.render(); }
    if (s.step === 3 && s.task) { s.step = 2; return this.render(); }
    s.step -= 1; this.render();
  },
  home$() { this.s = null; this.render(); },

  // ------------------------------------------------------------------ wiring
  wire() {
    document.addEventListener("click", e => {
      const a = e.target.closest("[data-act]"); if (!a) return;
      const act = a.dataset.act, s = this.s;
      if (act === "signin") return auth.login();
      if (act === "signout") return auth.logout();
      if (act === "cam-close") return camera.close();
      if (act === "camera") return camera.open(code => this.scanned(code));
      if (act === "reload") return location.reload();
      if (act === "home") return this.home$();
      if (act === "back") return this.back();
      if (act === "cancel") return this.home$();
      if (act === "rename") { store.set("plimsoll.operator", ""); operator = ""; return this.render(); }
      if (act.startsWith("mode-")) return this.start(act.slice(5));
      if (act === "task") {
        const list = s.mode === "replenish" ? this.replenishTasks() : this.putawayTasks();
        const t = list[+a.dataset.i]; return t && this.takeTask(t);
      }
      if (act === "item") return this.pickItem(a.dataset.sku);
      if (act === "to") return this.chooseTo(a.dataset.code);
      if (act === "minus" || act === "plus") {
        const el = document.getElementById("qty-in"), max = this.qtyAt(s.sku, s.from);
        el.value = Math.max(1, Math.min(max, (parseInt(el.value, 10) || 0) + (act === "plus" ? 1 : -1))); s.qty = +el.value; return;
      }
      if (act === "commit") return this.commit(a);
      if (act === "fit") { s.qty = +a.dataset.qty; s.refused = null; return this.render(); }
      if (act === "rebay") { s.step = 3; s.to = null; s.refused = null; return this.render(); }
      if (act === "again") {
        if (s.mode === "move") { this.s = { mode: "move", step: 1, qty: 1 }; return this.render(); }
        return this.start(s.mode);
      }
    });
    document.addEventListener("submit", e => {
      e.preventDefault();
      const f = e.target;
      if (f.dataset.form === "scan") { const v = f.elements.code.value; f.elements.code.value = ""; return this.scanned(v); }
      if (f.dataset.form === "name") {
        const n = f.elements.name.value.trim().replace(/[^\p{L}\p{N} .'-]/gu, "").slice(0, 32);
        if (!n) return; store.set("plimsoll.operator", n); operator = n; return this.render();
      }
    });
    document.addEventListener("input", e => { if (e.target.id === "qty-in" && this.s) this.s.qty = this.readQty(); });
    document.getElementById("modal").addEventListener("close", () => camera.close());
  },

  async boot() {
    this.wire();
    if (OIDC) {
      await auth.completeLogin();
      if (!auth.tokens) return gate.show();
    }
    const v = document.getElementById("view");
    v.innerHTML = `<p class="f-loading">Loading the warehouse…</p>`;
    try { await this.load(); }
    catch (e) { v.innerHTML = `<div class="f-body" style="padding-top:40px"><div class="f-refuse" role="alert"><b>Plimsoll is not answering</b><p>${esc(e.message)}</p></div>
      <button class="f-btn" type="button" data-act="reload">Try again</button></div>`; return; }
    this.render();
  },
};

// The Portal's toast, in the Floor's own markup: auth.js and the camera call it.
function toast(kind, title, msg) {
  const box = document.getElementById("toasts"), t = document.createElement("div");
  t.className = `f-toast ${kind}`; t.innerHTML = `<b>${esc(title)}</b>${msg ? esc(msg) : ""}`;
  box.appendChild(t); setTimeout(() => t.remove(), kind === "error" ? 6000 : 3500);
}
