"use strict";
/* Plimsoll Portal - view: overview
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// "0%" for 900 units in a 224,000-unit zone is a lie of rounding: say <1%.
const pctText = v => v <= 0 ? "0%" : v < 1 ? "<1%" : v < 10 ? `${(Math.round(v * 10) / 10).toString()}%` : `${Math.round(v)}%`;

/* ART, v3 (17 Dec 2026): drawn objects that LOOK solid, after Ramsin's
   reference shots. Gradients live once in ART_DEFS and every drawing reuses
   them by id - the geometry is the same for every bin, so one clip path and one
   set of fills serve the whole page. Colour is STATE (ok/low/over), never zone. */
const LIQ = { ok: ["#0e3a17", "#2f8a3a", "#56b65d", "#6fcd74"], low: ["#5e2702", "#dd6c0c", "#ff9a3c", "#ffb468"],
              over: ["#561105", "#c4351a", "#e8532f", "#f27657"], empty: ["#1c2023", "#3a4146", "#535b61", "#666f75"] };
const ART_DEFS = `<svg class="art-defs" width="0" height="0" aria-hidden="true" focusable="false"><defs>
  <linearGradient id="dr-body" x1="0" x2="1"><stop offset="0" stop-color="#08090a"/><stop offset=".22" stop-color="#2b3033"/><stop offset=".5" stop-color="#15181a"/><stop offset=".86" stop-color="#090a0b"/><stop offset="1" stop-color="#1d2124"/></linearGradient>
  <radialGradient id="dr-lid" cx=".45" cy=".35" r=".75"><stop offset="0" stop-color="#3a4044"/><stop offset="1" stop-color="#121416"/></radialGradient>
  <linearGradient id="dr-rim" x1="0" x2="1"><stop offset="0" stop-color="#7d8589"/><stop offset=".5" stop-color="#2a2f32"/><stop offset="1" stop-color="#6a7276"/></linearGradient>
  <linearGradient id="dr-gloss" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".16"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <filter id="dr-soft" x="-30%" y="-200%" width="160%" height="500%"><feGaussianBlur stdDeviation="3.5"/></filter>
  <clipPath id="dr-clip"><path d="M20 24V138A40 9 0 0 0 100 138V24A40 9 0 0 0 20 24Z"/></clipPath>
  ${Object.entries(LIQ).map(([k, c]) => `<linearGradient id="lq-${k}" x1="0" x2="1"><stop offset="0" stop-color="${c[0]}"/><stop offset=".26" stop-color="${c[2]}"/><stop offset=".55" stop-color="${c[1]}"/><stop offset="1" stop-color="${c[0]}"/></linearGradient>
  <radialGradient id="lt-${k}" cx=".42" cy=".4" r=".7"><stop offset="0" stop-color="${c[3]}"/><stop offset="1" stop-color="${c[1]}"/></radialGradient>
  <linearGradient id="mt-${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c[3]}"/><stop offset=".45" stop-color="${c[1]}"/><stop offset="1" stop-color="${c[0]}"/></linearGradient>`).join("")}
  <linearGradient id="ct-steel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a4044"/><stop offset="1" stop-color="#16191b"/></linearGradient>
</defs></svg>`;

// A drum, three-quarter view, filling from the floor up. Returns the drawing
// and where the surface sits (0-1 of its height), so the % chip can sit on it.
const DR_TOP = 24, DR_BOT = 138, DR_MAX = 34;
function drumSvg(f, st) {
  f = Math.max(0, Math.min(1, f));
  const yt = f > 0 ? Math.min(DR_BOT - 5, DR_BOT - f * (DR_BOT - DR_MAX)) : DR_BOT, n = v => v.toFixed(1);
  const liquid = f > 0 ? `<path d="M20 ${n(yt)}V138A40 9 0 0 0 100 138V${n(yt)}A40 9 0 0 1 20 ${n(yt)}Z" fill="url(#lq-${st})"/>
      <ellipse cx="60" cy="${n(yt)}" rx="40" ry="9" fill="url(#lt-${st})"/>
      <ellipse cx="60" cy="${n(yt)}" rx="40" ry="9" fill="none" stroke="rgba(255,255,255,.28)"/>` : "";
  const hoop = y => `<path d="M20 ${y}A40 9 0 0 0 100 ${y}" fill="none" stroke="rgba(0,0,0,.42)" stroke-width="3"/>
      <path d="M20 ${y - 2}A40 9 0 0 0 100 ${y - 2}" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="1"/>`;
  return {
    top: yt / 160,
    svg: `<svg viewBox="0 0 120 160" aria-hidden="true">
    <ellipse cx="60" cy="146" rx="46" ry="7" fill="rgba(0,0,0,.6)" filter="url(#dr-soft)"/>
    <path d="M20 24V138A40 9 0 0 0 100 138V24A40 9 0 0 0 20 24Z" fill="url(#dr-body)"/>
    <g clip-path="url(#dr-clip)">${liquid}${hoop(64)}${hoop(106)}
      <rect x="27" y="20" width="16" height="130" fill="url(#dr-gloss)"/><rect x="91" y="20" width="4" height="130" fill="rgba(255,255,255,.05)"/></g>
    <g fill="none" stroke="rgba(255,255,255,.42)" stroke-width="2.2" stroke-linecap="round"><circle cx="60" cy="88" r="8.5"/><path d="M46 88h28"/></g>
    <path d="M20 135A40 9 0 0 0 100 135" fill="none" stroke="rgba(255,255,255,.12)"/>
    <ellipse cx="60" cy="24" rx="40" ry="9" fill="url(#dr-lid)" stroke="url(#dr-rim)" stroke-width="2.4"/>
    <ellipse cx="60" cy="24.6" rx="34" ry="6.4" fill="#0b0d0e" opacity=".85"/>
    <ellipse cx="44" cy="22.4" rx="4.6" ry="1.8" fill="#9aa1a5"/><ellipse cx="77" cy="25.6" rx="3" ry="1.3" fill="#717a7e"/></svg>` };
}

// A 20 ft container, three-quarter view. Fill is bays in use, loaded from the
// back wall towards the doors.
function containerSvg(f, st) {
  f = Math.max(0, Math.min(1, f));
  const w = 136 * f, ribs = Array.from({ length: 19 }, (_, i) => `<path d="M${21 + i * 7} 44V98"/>`).join("");
  return `<svg viewBox="0 0 200 124" aria-hidden="true">
    <ellipse cx="100" cy="110" rx="92" ry="8" fill="rgba(0,0,0,.55)" filter="url(#dr-soft)"/>
    <path d="M14 40L50 22H188L152 40Z" fill="#30363a"/><path d="M14 40L50 22H188L152 40Z" fill="none" stroke="rgba(255,255,255,.14)"/>
    <rect x="14" y="40" width="138" height="62" fill="url(#ct-steel)"/>
    ${f > 0 ? `<rect x="15" y="41" width="${w.toFixed(1)}" height="60" fill="url(#mt-${st})"/>` : ""}
    <g stroke="rgba(0,0,0,.32)" stroke-width="2.2">${ribs}</g>
    <path d="M152 40L188 22V84L152 102Z" fill="${f >= 0.999 ? `url(#mt-${st})` : "#121517"}"/>
    <path d="M152 40L188 22V84L152 102Z" fill="rgba(0,0,0,.28)"/>
    <g stroke="rgba(255,255,255,.4)" stroke-width="1.6"><path d="M162 37V96"/><path d="M176 30V89"/></g>
    <g fill="#0b0d0e"><rect x="14" y="40" width="7" height="6"/><rect x="145" y="40" width="7" height="6"/><rect x="14" y="96" width="7" height="6"/><rect x="145" y="96" width="7" height="6"/></g>
    <rect x="14" y="40" width="138" height="62" fill="none" stroke="rgba(255,255,255,.16)"/></svg>`;
}

// --------------------------------------------------------------- overview
views.overview = {
  title: "Overview", sub: "Live position of the warehouse",
  async load() {
    const [stock, orders, receipts, moves, rec, locs] = await Promise.all([
      get("/api/stock"), get("/api/orders"), get("/api/receipts"),
      get("/api/movements?limit=10"), get("/reports/reconciliation"), locList()]);
    // Trends are an addition, not a dependency: if Insight's daily report is
    // unavailable the Overview still loads, just without its charts.
    const daily = await get("/reports/daily?days=30").then(r => r.days, () => null);
    return { stock, orders, receipts, moves, rec, locs, daily, skus: await skuMap() };
  },
  paint(d) {
    const open = d.orders.filter(o => o.status !== "DISPATCHED");
    const toPick = open.reduce((n, o) => n + Math.max(0, o.ordered - o.picked), 0);
    const ready = open.filter(o => o.status === "PICKED").length;
    const due = d.receipts.filter(r => r.expected > r.received);
    const dueUnits = due.reduce((n, r) => n + (r.expected - r.received), 0);
    const lines = d.stock.lines.filter(l => l.qty > 0);
    const skuCount = new Set(lines.map(l => l.sku)).size;

    const ZONE_COLOUR = { RECV: "--z-recv", BULK: "--z-bulk", PICK: "--z-pick", DISP: "--z-desp" };
    const capBy = {}, qtyBy = {}, locsBy = {};
    d.locs.forEach(l => { capBy[l.zone] = (capBy[l.zone] || 0) + l.capacity; locsBy[l.zone] = (locsBy[l.zone] || 0) + 1; });
    d.stock.lines.forEach(l => { qtyBy[l.zone] = (qtyBy[l.zone] || 0) + l.qty; });
    const capOf = Object.fromEntries(d.locs.map(l => [l.code, l.capacity]));

    // The work queue: what needs a human next, in the order it matters.
    const queue = [];
    if (!d.rec.balanced) queue.push({ href: "#audit", icon: "audit-bad", tone: "bad",
      title: `${plural(d.rec.discrepancy_count, "stock discrepancy", "stock discrepancies")}`,
      meta: "Stock changed without a ledger movement — count these locations" });
    // Over capacity: only possible for stock that predates migration 003 (the
    // database now refuses any write that adds to it), so the fix is a move OUT.
    d.locs.forEach(l => { const q = d.stock.lines.filter(x => x.location === l.code).reduce((n, x) => n + x.qty, 0);
      if (q > l.capacity) queue.push({ href: "#stock", find: l.code, icon: "alert", tone: "bad",
        title: `Over capacity: ${l.code}`, meta: `${fmt(q)} held of ${fmt(l.capacity)} · move ${fmt(q - l.capacity)} out` }); });
    d.locs.filter(l => l.zone === "PICK").forEach(l => {
      const skusHere = d.stock.lines.filter(x => x.location === l.code && x.qty > 0).sort((a, b) => b.qty - a.qty);
      if (skusHere.length > 1) queue.push({ href: "#stock", find: l.code, icon: "alert", tone: "bad", title: `Mixed SKUs: ${l.code}`,
        meta: `${skusHere.map(x => x.sku).join(" + ")} · a pick face holds one SKU - move ${skusHere.slice(1).map(x => x.sku).join(", ")} out` }); });
    d.orders.filter(o => o.status === "PICKED").forEach(o => queue.push({ href: "#outbound", icon: "send", tone: "warn",
      title: `Dispatch ${o.id}`, meta: `${o.customer} · fully picked, ready to ship` }));
    open.filter(o => o.status !== "PICKED").forEach(o => queue.push({ href: "#outbound", icon: "pick", tone: "teal",
      title: `Pick ${o.id}`, meta: `${o.customer} · ${plural(o.ordered - o.picked, "unit")} to pick` }));
    due.forEach(r => queue.push({ href: "#inbound", icon: "inbound", tone: "info",
      title: `Receive ${r.id}`, meta: `${r.carrier} · ${plural(r.expected - r.received, "unit")} outstanding` }));
    d.stock.lines.filter(l => l.zone === "PICK" && l.qty <= 0.1 * (capOf[l.location] || 0)).forEach(l =>
      queue.push({ href: "#stock", icon: "layers", tone: "violet",
        title: `Replenish ${l.location}`, meta: `${l.sku} · ${l.qty ? `only ${fmt(l.qty)} left` : "empty"} on the pick face` }));

    // Pick faces, lowest first. Replenishment comes from the bulk location
    // holding the most of that SKU - the move a supervisor would ask for.
    // ONE SKU PER PICK FACE. A picker walks to a face expecting one product;
    // two on the same face is how the wrong item ships. A face belongs to the
    // SKU it holds most of; anything else there is a stray to move out.
    const bulkFor = sku => d.stock.lines.filter(x => x.sku === sku && x.zone === "BULK" && x.qty > 0).sort((a, b) => b.qty - a.qty)[0] || null;
    const faces = d.locs.filter(l => l.zone === "PICK").map(l => {
      const here = d.stock.lines.filter(x => x.location === l.code);
      const held = here.filter(x => x.qty > 0).sort((a, b) => b.qty - a.qty);
      const qty = held.reduce((n, x) => n + x.qty, 0);
      const sku = held.length ? held[0].sku : here.length ? here[0].sku : null;
      const strays = held.slice(1);
      return { code: l.code, cap: l.capacity, qty, sku, strays, mixed: strays.length > 0, src: sku ? bulkFor(sku) : null,
               p: pct(qty, l.capacity), raw: l.capacity ? (qty / l.capacity) * 100 : 0 };
    // A face is a pick location that holds (or held) a SKU. Since the layout
    // import (migration 005) most pick bays are empty and unassigned: free
    // space, not a face running low - listing them would bury the real ones.
    }).filter(f => f.sku).sort((a, b) => (b.raw > 100) - (a.raw > 100) || b.mixed - a.mixed || a.p - b.p);   // overfilled, mixed, then emptiest
    const lowCount = faces.filter(f => f.p <= 10).length;

    // Pick faces as DRUMS THAT FILL (v3, 17 Dec 2026, after Ramsin's reference
    // shots). The card's colour is the face's state - the question a supervisor
    // asks of a pick face is "does it need me?": green no, orange low, grey
    // empty, red over or mixed. Tabs filter them in place.
    const faceState = f => f.qty === 0 ? { label: "Empty", tone: "bad", st: "empty", tag: "Empty" }
      : f.raw > 100 ? { label: `${Math.round(f.raw)}% · over capacity`, tone: "bad", st: "over", tag: "Over" }
      : f.mixed ? { label: "Mixed SKUs", tone: "bad", st: "over", tag: "Mixed" }
      : f.p <= 10 ? { label: "Low", tone: "warn", st: "low" } : { label: "Stocked", tone: "ok", st: "ok" };
    const fCount = { all: faces.length, low: 0, empty: 0, over: 0, ok: 0 };
    faces.forEach(f => fCount[faceState(f).st]++);
    const lowRows = faces.slice(0, 24).map(f => {
      const state = faceState(f);
      const s = f.sku ? d.skus[f.sku] || {} : {};
      const stray = f.strays[0], strayBulk = stray ? bulkFor(stray.sku) : null;
      const act = f.mixed && f.raw <= 100
        ? `<button type="button" class="btn btn-chip" data-action="move" data-sku="${esc(stray.sku)}" data-loc="${esc(f.code)}" data-qty="${stray.qty}" data-default="${stray.qty}"${strayBulk ? ` data-to="${esc(strayBulk.location)}"` : ""}>${ic("move")}Move out ${esc(stray.sku)}</button>`
        : f.raw > 100 && f.sku
        ? `<button type="button" class="btn btn-chip" data-action="move" data-sku="${esc(f.sku)}" data-loc="${esc(f.code)}" data-qty="${f.qty}" data-default="${f.qty - f.cap}"${f.src ? ` data-to="${esc(f.src.location)}"` : ""}>${ic("move")}Move out</button>`
        : f.src
        ? `<button type="button" class="btn btn-chip" data-action="move" data-sku="${esc(f.sku)}" data-loc="${esc(f.src.location)}" data-qty="${f.src.qty}" data-to="${esc(f.code)}">${ic("move")}Replenish</button>`
        : `<span class="l-act">${f.sku ? "No bulk stock" : "No SKU assigned"}</span>`;
      const art = drumSvg(Math.min(f.raw, 100) / 100, state.st);
      const chipAt = Math.max(16, Math.min(80, art.top * 100));
      return `<li class="face st-${state.st}" data-st="${state.st}">
          <div class="l-top"><span class="mono">${esc(f.code).replace(/-/g, "-<wbr>")}</span><a class="more" href="#stock" data-find="${esc(f.code)}" aria-label="Show ${esc(f.code)} in Stock" title="Show in Stock"><i></i><i></i><i></i></a></div>
          <div class="art drum">${art.svg}${f.qty ? `<span class="pct" style="top:${chipAt.toFixed(0)}%">${pctText(f.raw)}</span>` : ""}${state.tag ? `<span class="tag">${state.tag}</span>` : ""}</div>
          <div class="l-sub">${esc(s.description || f.sku || "Empty location")}</div>
          <div class="l-meta"><span class="mono">${esc(f.sku || "")}</span> · <span class="l-cap">${fmt(f.qty)} of ${fmt(f.cap)}</span>${state.st !== "ok" ? ` · <span class="l-state">${esc(state.label)}</span>` : ""}</div>
          ${f.mixed ? `<div class="l-sub l-stray">${ic("alert")}also ${f.strays.map(x => `<span class="mono">${esc(x.sku)}</span> ×${fmt(x.qty)}`).join(", ")}</div>` : ""}
          <div class="l-foot">${act}</div>
        </li>`;
    }).join("");
    const F_TABS = [["all", "All"], ["low", "Low"], ["empty", "Empty"], ["over", "Needs a move"], ["ok", "Stocked"]];

    // On hand, last 7 days, from the ledger.
    const wk = d.daily ? d.daily.slice(-7) : null;
    const inWk = wk ? wk.reduce((n, x) => n + x.received, 0) : 0, outWk = wk ? wk.reduce((n, x) => n + x.dispatched, 0) : 0;
    const who = (auth.user() || {}).name || operator;

    const sentence = queue.length
      ? `${plural(queue.length, "task needs", "tasks need")} attention across receiving, picking and despatch.`
      : "Everything is up to date. No loads waiting, no orders to pick.";

    // Zones as shipping containers THAT FILL (redesign, 17 Dec 2026). The fill
    // is BAYS IN USE - "where is there room?" is the question a zone answers.
    // Units against capacity is the second line, never rounded down to a
    // misleading 0%: the layout import made Bulk 224,000 units of capacity, so
    // a busy warehouse reads 0.4%, and says so.
    const usedBy = {};
    const heldAt = {}; d.stock.lines.forEach(l => { if (l.qty > 0) heldAt[l.location] = (heldAt[l.location] || 0) + l.qty; });
    d.locs.forEach(l => { if (heldAt[l.code]) usedBy[l.zone] = (usedBy[l.zone] || 0) + 1; });
    const zoneRows = Object.keys(ZONES).map(z => {
      const q = qtyBy[z] || 0, c = capBy[z] || 0, raw = c ? (q / c) * 100 : 0, Z = ZONES[z];
      const bays = locsBy[z] || 0, used = usedBy[z] || 0, fill = bays ? used / bays : 0;
      const st = raw > 100 ? { label: "Over", st: "over" } : fill >= 0.9 ? { label: "Full", st: "over" }
        : fill >= 0.7 ? { label: "Busy", st: "low" } : { label: used ? "Room" : "Empty", st: used ? "ok" : "empty" };
      return `<div class="box-tile zbox st-${st.st} z-${z.toLowerCase()}" style="--zc:var(${ZONE_COLOUR[z] || "--slate"})">
        <div class="z-head"><span class="bt-name"><i class="z-dot"></i>${esc(Z.name)}</span><span class="tag">${st.label}</span></div>
        <div class="art box">${containerSvg(fill, st.st)}<span class="pct">${pctText(fill * 100)}</span></div>
        <div class="bt-bays"><b>${fmt(used)}</b> of ${plural(bays, "bay")} in use</div>
        <div class="bt-val">${fmt(q)} of ${fmt(c)} units<span${raw > 100 ? ' class="over"' : ""}>${pctText(raw)}${raw > 100 ? " · over" : ""}</span></div>
      </div>`;
    }).join("");

    // What to do next, one at a time - the queue's actionable items as
    // sentences with the button that does them.
    const sugg = [];
    faces.filter(f => f.src && !f.mixed && f.raw <= 100 && f.p <= 25).forEach(f => {
      const room = f.cap - f.qty, n = Math.min(room, f.src.qty);
      sugg.push({ text: `<b class="mono">${esc(f.code)}</b> is ${f.qty ? `at ${pctText(f.raw)}` : "empty"}. Refill ${fmt(n)} × <span class="mono">${esc(f.sku)}</span> from <b class="mono">${esc(f.src.location)}</b>.`,
        btn: `<button type="button" class="sg-go" data-action="move" data-sku="${esc(f.sku)}" data-loc="${esc(f.src.location)}" data-qty="${f.src.qty}" data-default="${n}" data-to="${esc(f.code)}"><span class="ring">${ic("arrow")}</span>Replenish ${esc(f.code)}</button>` });
    });
    d.orders.filter(o => o.status === "PICKED").forEach(o => sugg.push({
      text: `<b class="mono">${esc(o.id)}</b> for ${esc(o.customer)} is fully picked and waiting in despatch.`,
      btn: `<a class="sg-go" href="#outbound"><span class="ring">${ic("arrow")}</span>Dispatch ${esc(o.id)}</a>` }));
    open.filter(o => o.status !== "PICKED").slice(0, 2).forEach(o => sugg.push({
      text: `<b class="mono">${esc(o.id)}</b> for ${esc(o.customer)} has ${plural(o.ordered - o.picked, "unit")} to pick.`,
      btn: `<a class="sg-go" href="#outbound"><span class="ring">${ic("arrow")}</span>Pick ${esc(o.id)}</a>` }));
    due.slice(0, 2).forEach(r => sugg.push({
      text: `<b class="mono">${esc(r.id)}</b> from ${esc(r.carrier)} is due: ${plural(r.expected - r.received, "unit")} to receive.`,
      btn: `<a class="sg-go" href="#inbound"><span class="ring">${ic("arrow")}</span>Receive ${esc(r.id)}</a>` }));

    // The work queue, grouped for the tabs.
    const group = q => q.tone === "bad" ? "urgent" : q.tone === "info" ? "in" : q.tone === "violet" ? "stock" : "out";
    const counts = { all: queue.length, urgent: 0, in: 0, out: 0, stock: 0 };
    queue.forEach(q => counts[group(q)]++);
    const TABS = [["all", "All"], ["urgent", "Urgent"], ["in", "Inbound"], ["out", "Outbound"], ["stock", "Stock"]];

    const feed = d.moves.slice(0, 6).map(m => {
      const R = REASONS[m.reason] || { label: m.reason, tone: "slate", icon: "adjust" };
      const a = parseActor(m.actor);
      const s = `<b>${fmt(m.qty)}</b> × <a class="mono" href="#stock" data-find="${esc(m.sku)}" title="Show ${esc(m.sku)} in Stock">${esc(m.sku)}</a>`;
      const text = {
        RECEIPT:  `Received ${s} into <span class="mono">${esc(m.to_location)}</span>`,
        PUTAWAY:  `Moved ${s} <span class="mono">${esc(m.from_location)}</span> → <span class="mono">${esc(m.to_location)}</span>`,
        PICK:     `Picked ${s} from <span class="mono">${esc(m.from_location)}</span>`,
        DISPATCH: `Dispatched ${s}`,
        ADJUST:   `${a.sys ? "Opening count" : "Adjusted"} ${s} at <span class="mono">${esc(m.to_location || m.from_location)}</span>`,
      }[m.reason] || `${esc(m.reason)} ${s}`;
      return `<li><div class="f-ico t-${R.tone}">${ic(R.icon)}</div>
        <div><div class="f-text">${text}</div><div class="f-meta">${esc(a.who)}${a.via ? ` · ${esc(a.via)}` : ""}</div></div>
        <div class="f-time">${timeTag(m.occurred_at)}</div></li>`;
    }).join("");

    const dateTxt = new Intl.DateTimeFormat("en-AU", { weekday: "short", day: "numeric", month: "short" }).format(new Date());
    const timeTxt = new Intl.DateTimeFormat("en-AU", { hour: "numeric", minute: "2-digit" }).format(new Date());
    const tag = q => q.tone === "bad" ? `<span class="tag t-crit">Critical</span>` : q.tone === "warn" ? `<span class="tag t-ready">Ready</span>`
      : `<span class="tag t-todo">To-do</span>`;

    return `<div class="ov">${ART_DEFS}
     <div class="ov-main">
      <section class="hero" aria-label="Summary">
        <div class="hero-top">
          <div class="hero-pills"><span class="chip-pill">${ic("clock")}<b>${esc(dateTxt)}</b><span>${esc(timeTxt)}</span></span>
            <span class="chip-pill">${ic("map")}Harbourline Sydney DC</span></div>
          <h2>${esc(greeting())}${who ? `, ${esc(who)}` : ""}.</h2>
          <p>${esc(sentence)}</p>
        </div>
        <div class="kpis">
          <a class="kpi" href="#stock">
            <div class="k-top">${ic("stock")}On hand</div>
            <div class="k-val">${fmt(d.stock.on_hand)}<small>units</small></div>
            ${wk ? `<div class="k-spark"><div class="k-foot"><span class="delta">${inWk || outWk ? `${inWk ? `+${fmt(inWk)}` : "0"} in · ${outWk ? `−${fmt(outWk)}` : "0"} out` : "No receipts or dispatches"}</span> · last 7 days</div>
              <div class="spark" data-spark aria-hidden="true"></div></div>`
                 : `<div class="k-foot">${plural(skuCount, "SKU")} across ${plural(lines.length, "location")}</div>`}
          </a>
          <a class="kpi" href="#outbound">
            <div class="k-top">${ic("outbound")}Open orders</div>
            <div class="k-val">${fmt(open.length)}</div>
            <div class="k-foot">${open.length ? `${plural(toPick, "unit")} to pick${ready ? ` · ${fmt(ready)} ready to ship` : ""}` : "No orders waiting"}</div>
          </a>
          <a class="kpi" href="#inbound">
            <div class="k-top">${ic("inbound")}Inbound due</div>
            <div class="k-val">${fmt(dueUnits)}<small>units</small></div>
            <div class="k-foot">${due.length ? `${plural(due.length, "load")} awaiting receipt` : "No loads due"}</div>
          </a>
          <a class="kpi ${d.rec.balanced ? "ok" : "bad"}" href="#audit">
            <div class="k-top">${ic(d.rec.balanced ? "audit" : "audit-bad")}Ledger</div>
            <div class="k-val">${d.rec.balanced ? "In balance" : fmt(d.rec.discrepancy_count)}</div>
            <div class="k-foot">${d.rec.balanced ? "Stock matches the movement ledger" : "discrepancies between ledger and stock"}</div>
          </a>
        </div>
      </section>

      <section class="card panel ov-faces">
        <div class="card-head"><div><h2>${ic("layers")}Pick faces</h2><div class="sub">${[fCount.over ? `${plural(fCount.over, "face")} to move stock out of` : "",
            lowCount ? `${plural(lowCount, "face")} at 10% or less` : ""].filter(Boolean).join(" · ") || "Lowest first, none below 10%"}</div></div>
          <div class="head-acts"><a class="act-link" href="#stock"><span class="ring">${ic("arrow")}</span>Stock</a>
            <a class="ring-btn" href="#map" aria-label="Open the map" title="Open the map">${ic("map")}</a></div></div>
        ${faces.length ? `<div class="q-tabs" role="tablist" aria-label="Filter pick faces">${F_TABS.filter(([k]) => k === "all" || fCount[k]).map(([k, label]) =>
            `<button type="button" role="tab" data-ff="${k}" aria-selected="${k === "all"}">${label}<span>${fCount[k]}</span></button>`).join("")}</div>
          <ul class="low faces">${lowRows}</ul>` : emptyState("layers", "slate", "No pick faces", "Locations in the PICK zone appear here.")}
      </section>

      <section class="card panel ov-zones">
        <div class="card-head"><div><h2>${ic("map")}Zones</h2><div class="sub">Fill shows bays in use; units are counted against each bay's load line</div></div>
          <div class="head-acts"><a class="act-link" href="#map"><span class="ring">${ic("arrow")}</span>Map</a></div></div>
        <div class="boxes zones">${zoneRows}</div>
      </section>

      <section class="card panel ov-trend">
        <div class="card-head"><div><h2>${ic("stock")}Stock on hand</h2><div class="sub">Units in the building at the end of each day, rebuilt from the ledger</div></div>
          ${d.daily ? `<div class="seg sm" role="tablist" aria-label="Period">${[7, 14, 30].map(n =>
            `<button type="button" role="tab" data-trend="${n}" aria-selected="${ui.trendDays === n}">${n}d</button>`).join("")}</div>` : ""}</div>
        ${d.daily ? `<div class="trend-body" id="trend-body">${this.trendSummary(d.daily)}</div>`
                  : emptyState("clock", "slate", "Trend unavailable", "Insight's daily report did not answer. The rest of the Overview is live.")}
      </section>
     </div>

     <aside class="ov-rail" aria-label="What to do next">
      <section class="card panel suggest" aria-roledescription="carousel" aria-label="Suggestions">
        <div class="card-head"><div><h2>${ic("sparkle")}Suggestions</h2></div>
          ${sugg.length > 1 ? `<span class="sg-pos" aria-live="polite">1 of ${sugg.length}</span>` : ""}</div>
        ${sugg.length ? sugg.map((g, i) => `<div class="sg"${i ? " hidden" : ""}><p>${g.text}</p>
            <div class="sg-foot">${sugg.length > 1 ? `<span class="sg-nav"><button type="button" class="ring-btn" data-sg="-1" aria-label="Previous suggestion">${ic("arrow")}</button><button type="button" class="ring-btn" data-sg="1" aria-label="Next suggestion">${ic("arrow")}</button></span>` : "<span></span>"}${g.btn}</div></div>`).join("")
          : `<div class="sg"><p>Nothing to suggest. Every face has stock, and nothing is waiting.</p></div>`}
      </section>

      <section class="card panel tasks">
        <div class="card-head"><div><h2><span class="sq">${ic("check")}</span>Tasks</h2></div>
          ${queue.length > 8 ? `<button type="button" class="act-link" data-qall><span class="ring">${ic("arrow")}</span>See all</button>` : ""}</div>
        ${queue.length ? `<div class="q-tabs dark" role="tablist" aria-label="Filter the work queue">${TABS.filter(([k]) => k === "all" || counts[k]).map(([k, label]) =>
            `<button type="button" role="tab" data-qf="${k}" aria-selected="${k === "all"}">${label}<span>${counts[k]}</span></button>`).join("")}</div>
          <ul class="queue">${queue.map((q, i) => `<li data-g="${group(q)}"${i >= 8 ? " hidden data-more" : ""}><a class="q-item" href="${q.href}"${q.find ? ` data-find="${esc(q.find)}"` : ""}>
               <span class="q-ico t-${q.tone}">${ic(q.icon)}</span>
               <span class="q-body"><span class="q-row"><span class="q-title">${esc(q.title)}</span>${tag(q)}</span><span class="q-meta">${esc(q.meta)}</span></span>
               <span class="q-go">${ic("chevron")}</span></a></li>`).join("")}</ul>`
          : emptyState("check", "ok", "All caught up", "No loads to receive, no orders to pick, and the ledger balances.")}
      </section>

      <section class="card panel ov-feed">
        <div class="card-head"><div><h2>${ic("ledger")}Recent activity</h2></div>
          <a class="act-link" href="#ledger"><span class="ring">${ic("arrow")}</span>Ledger</a></div>
        ${feed ? `<ul class="feed">${feed}</ul>` : emptyState("ledger", "slate", "No movements yet", "Receive, move, pick or dispatch stock and it will appear here.")}
      </section>
     </aside>
    </div>`;
  },
  trendSummary(all) {
    const days = all.slice(-ui.trendDays);
    const sum = k => days.reduce((n, x) => n + x[k], 0);
    // From the ledger's first day if it starts inside the period (as the chart does).
    const b0 = days.findIndex(x => x.movements > 0 || x.on_hand !== 0), s0 = b0 > 0 && days.slice(0, b0).every(x => x.on_hand === 0) ? b0 : 0;
    const first = days[s0].on_hand, last = days[days.length - 1].on_hand, ch = last - first, span = days.length - s0;
    const fmtDay = iso => new Intl.DateTimeFormat("en-AU", { weekday: "short", day: "numeric", month: "short" }).format(new Date(iso + "T00:00"));
    return `<div class="trend" id="trend" tabindex="0" role="img"
        aria-label="Units on hand over the last ${days.length} days: ${fmt(first)} to ${fmt(last)}. Use left and right arrows to read each day."></div>
      <div class="trend-sum">
        <span><b>${ch >= 0 ? "+" : "−"}${fmt(Math.abs(ch))}</b> over ${plural(span, "day")}${s0 ? " (since the ledger began)" : ""}</span>
        <span>Received <b>${fmt(sum("received"))}</b></span>
        <span>Dispatched <b>${fmt(sum("dispatched"))}</b></span>
        <span><b>${fmt(sum("movements"))}</b> movements</span>
      </div>
      <details class="trend-table"><summary>Show as table</summary>
        <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Day</th><th class="num">Received</th><th class="num">Dispatched</th><th class="num">On hand</th></tr></thead>
        <tbody>${days.slice().reverse().map(x => `<tr><td>${esc(fmtDay(x.date))}</td><td class="num">${fmt(x.received)}</td><td class="num">${fmt(x.dispatched)}</td><td class="num">${fmt(x.on_hand)}</td></tr>`).join("")}</tbody></table></div>
      </details>`;
  },
  after(d) {
    // Suggestions: one at a time, arrows step through them.
    const sg = $$(".suggest .sg"), pos = $(".sg-pos"); let at = 0;
    $$("[data-sg]").forEach(b => b.addEventListener("click", () => {
      sg[at].hidden = true; at = (at + Number(b.dataset.sg) + sg.length) % sg.length; sg[at].hidden = false;
      if (pos) pos.textContent = `${at + 1} of ${sg.length}`;
    }));
    // Work queue tabs: filter in place; nothing is fetched. "All" shows the
    // first eight until See all is pressed; a filtered tab shows every match.
    let qAll = false;
    const qShow = k => $$(".queue li").forEach(li => {
      li.hidden = k === "all" ? (!qAll && li.hasAttribute("data-more")) : li.dataset.g !== k; });
    $$("[data-qf]").forEach(b => b.addEventListener("click", () => {
      $$("[data-qf]").forEach(x => x.setAttribute("aria-selected", String(x === b))); qShow(b.dataset.qf);
    }));
    const more = $("[data-qall]");
    if (more) more.addEventListener("click", () => { qAll = true; more.hidden = true;
      $$("[data-qf]").forEach(x => x.setAttribute("aria-selected", String(x.dataset.qf === "all"))); qShow("all"); });
    // Pick-face tabs, the same way.
    $$("[data-ff]").forEach(b => b.addEventListener("click", () => {
      $$("[data-ff]").forEach(x => x.setAttribute("aria-selected", String(x === b)));
      $$(".faces .face").forEach(li => { li.hidden = b.dataset.ff !== "all" && li.dataset.st !== b.dataset.ff; });
    }));
    if (!d.daily) return;
    const sp = $("[data-spark]"); if (sp) sp.innerHTML = sparkSvg(d.daily.slice(-14).map(x => x.on_hand));
    const t = $("#trend"); if (t) drawTrend(t, d.daily.slice(-ui.trendDays));
  },
};
