"use strict";
/* Plimsoll Portal - view: overview
   load() fetches, paint() returns HTML; optional after() runs once it is in the page.
*/

// A 20 ft ISO container, side-on: body, corrugations, door end with locking
// bars, corner castings. currentColor is the zone's colour.
const BOX_ART = `<rect x="2" y="4" width="116" height="44" rx="2" fill="currentColor"/>
  <g stroke="rgba(0,0,0,.22)" stroke-width="2">${Array.from({ length: 13 }, (_, i) => `<line x1="${10 + i * 6.5}" y1="9" x2="${10 + i * 6.5}" y2="43"/>`).join("")}</g>
  <rect x="96" y="7" width="19" height="38" fill="rgba(0,0,0,.14)"/>
  <g stroke="rgba(255,255,255,.55)" stroke-width="1.6"><line x1="101" y1="8" x2="101" y2="44"/><line x1="110" y1="8" x2="110" y2="44"/></g>
  <g fill="rgba(0,0,0,.35)"><rect x="2" y="4" width="6" height="5"/><rect x="112" y="4" width="6" height="5"/><rect x="2" y="43" width="6" height="5"/><rect x="112" y="43" width="6" height="5"/></g>
  <rect x="2" y="4" width="116" height="44" rx="2" fill="none" stroke="rgba(255,255,255,.18)"/>`;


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
    const lowRows = faces.slice(0, 4).map(f => {
      const state = f.qty === 0 ? { label: "Empty", tone: "bad" } : f.raw > 100 ? { label: `${Math.round(f.raw)}% · over capacity`, tone: "bad" }
        : f.mixed ? { label: "Mixed SKUs", tone: "bad" }
        : f.p <= 10 ? { label: "Low", tone: "warn" } : { label: `${Math.round(f.p)}%`, tone: "slate" };
      const s = f.sku ? d.skus[f.sku] || {} : {};
      const stray = f.strays[0], strayBulk = stray ? bulkFor(stray.sku) : null;
      const act = f.mixed && f.raw <= 100
        ? `<button type="button" class="btn btn-secondary btn-sm" data-action="move" data-sku="${esc(stray.sku)}" data-loc="${esc(f.code)}" data-qty="${stray.qty}" data-default="${stray.qty}"${strayBulk ? ` data-to="${esc(strayBulk.location)}"` : ""}>${ic("move")}Move out ${esc(stray.sku)}</button>`
        : f.raw > 100 && f.sku
        ? `<button type="button" class="btn btn-secondary btn-sm" data-action="move" data-sku="${esc(f.sku)}" data-loc="${esc(f.code)}" data-qty="${f.qty}" data-default="${f.qty - f.cap}"${f.src ? ` data-to="${esc(f.src.location)}"` : ""}>${ic("move")}Move out</button>`
        : f.src
        ? `<button type="button" class="btn btn-secondary btn-sm" data-action="move" data-sku="${esc(f.sku)}" data-loc="${esc(f.src.location)}" data-qty="${f.src.qty}" data-to="${esc(f.code)}">${ic("move")}Replenish</button>`
        : `<span class="l-act">${f.sku ? "No bulk stock" : "No SKU assigned"}</span>`;
      return `<li><div style="min-width:0"><div class="l-top"><span class="mono">${esc(f.code)}</span>${pill(state)}</div>
          <div class="l-sub">${f.sku ? `<span class="mono">${esc(f.sku)}</span> · ${esc(s.description || "")}` : "Empty location"}</div>
          ${f.mixed ? `<div class="l-sub l-stray">${ic("alert")}also ${f.strays.map(x => `<span class="mono">${esc(x.sku)}</span> ×${fmt(x.qty)}`).join(", ")}</div>` : ""}</div>
        ${act}
        <div class="progress load bar-${f.raw > 100 ? "bad" : f.p <= 10 ? "warn" : "teal"}" role="progressbar" aria-label="${esc(f.code)} fill" aria-valuenow="${Math.round(f.p)}" aria-valuemin="0" aria-valuemax="100"><span style="width:${f.p}%"></span></div>
      </li>`;
    }).join("");

    // On hand, last 7 days, from the ledger.
    const wk = d.daily ? d.daily.slice(-7) : null;
    const inWk = wk ? wk.reduce((n, x) => n + x.received, 0) : 0, outWk = wk ? wk.reduce((n, x) => n + x.dispatched, 0) : 0;
    const who = (auth.user() || {}).name || operator;

    const sentence = queue.length
      ? `${plural(queue.length, "task needs", "tasks need")} attention across receiving, picking and despatch.`
      : "Everything is up to date. No loads waiting, no orders to pick.";
    const first = queue[0];

    // Zones as shipping containers (visual refresh, 8 Dec 2026). Each box is
    // painted in its zone's colour and carries the load-line gauge under it,
    // so "how full is Bulk storage" reads the way a yard planner reads a stack.
    const ZONE_COLOUR = { RECV: "--z-recv", BULK: "--z-bulk", PICK: "--z-pick", DISP: "--z-desp" };
    const zoneRows = Object.keys(ZONES).map(z => {
      const q = qtyBy[z] || 0, c = capBy[z] || 0, p = pct(q, c), raw = c ? (q / c) * 100 : 0, Z = ZONES[z];
      return `<div class="box-tile">
        <svg class="box" viewBox="0 0 120 52" style="color:var(${ZONE_COLOUR[z] || "--slate"})" aria-hidden="true">${BOX_ART}</svg>
        <div class="bt-name">${esc(Z.name)}</div>
        <div class="bt-sub">${plural(locsBy[z] || 0, "location")}</div>
        <div class="bt-val"><b>${fmt(q)}</b> / ${fmt(c)}<span${raw > 100 ? ' class="over"' : ""}>${Math.round(raw)}%${raw > 100 ? " · over" : ""}</span></div>
        <div class="progress load bar-${raw > 100 ? "bad" : "zone"}" style="--zone:var(${ZONE_COLOUR[z] || "--slate"})" role="progressbar" aria-label="${esc(Z.name)} utilisation" aria-valuenow="${Math.round(p)}" aria-valuemin="0" aria-valuemax="100"><span style="width:${p}%"></span></div>
      </div>`;
    }).join("");

    const feed = d.moves.map(m => {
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

    return `
      <section class="hero" aria-label="Summary">
        ${HERO_MARK}
        <div class="eyebrow">${esc(new Intl.DateTimeFormat("en-AU", { weekday: "long", day: "numeric", month: "long" }).format(new Date()))}</div>
        <h2>${esc(greeting())}${who ? `, ${esc(who)}` : ""}.</h2>
        <p>${esc(sentence)}</p>
        <div class="hero-actions">
          ${first ? `<a class="btn btn-light" href="${first.href}">${ic(first.icon)}${esc(first.title)}</a>` : ""}
          <a class="btn btn-glass" href="#stock">${ic("stock")}View stock</a>
        </div>
      </section>

      <div class="kpis">
        <a class="card kpi" href="#stock">
          <div class="k-top">On hand<span class="k-ico t-teal">${ic("stock")}</span></div>
          <div class="k-val">${fmt(d.stock.on_hand)}<small>units</small></div>
          ${wk ? `<div class="k-spark"><div class="k-foot"><span class="delta">${inWk || outWk ? `${inWk ? `+${fmt(inWk)}` : "0"} in · ${outWk ? `−${fmt(outWk)}` : "0"} out` : "No receipts or dispatches"}</span><br>last 7 days</div>
            <div class="spark" data-spark aria-hidden="true"></div></div>`
               : `<div class="k-foot">${plural(skuCount, "SKU")} across ${plural(lines.length, "location")}</div>`}
        </a>
        <a class="card kpi" href="#outbound">
          <div class="k-top">Open orders<span class="k-ico t-warn">${ic("outbound")}</span></div>
          <div class="k-val">${fmt(open.length)}</div>
          <div class="k-foot">${open.length ? `${plural(toPick, "unit")} to pick${ready ? ` · ${fmt(ready)} ready to ship` : ""}` : "No orders waiting"}</div>
        </a>
        <a class="card kpi" href="#inbound">
          <div class="k-top">Inbound due<span class="k-ico t-info">${ic("inbound")}</span></div>
          <div class="k-val">${fmt(dueUnits)}<small>units</small></div>
          <div class="k-foot">${due.length ? `${plural(due.length, "load")} awaiting receipt` : "No loads due"}</div>
        </a>
        <a class="card kpi ${d.rec.balanced ? "ok" : "bad"}" href="#audit">
          <div class="k-top">Ledger integrity<span class="k-ico ${d.rec.balanced ? "t-ok" : "t-bad"}">${ic(d.rec.balanced ? "audit" : "audit-bad")}</span></div>
          <div class="k-val">${d.rec.balanced ? "In balance" : fmt(d.rec.discrepancy_count)}</div>
          <div class="k-foot">${d.rec.balanced ? "Stock matches the movement ledger" : "discrepancies between ledger and stock"}</div>
        </a>
      </div>

      <div class="two-col">
        <section class="card">
          <div class="card-head"><div><h2>Stock on hand</h2><div class="sub">Units in the building at the end of each day, rebuilt from the ledger</div></div>
            ${d.daily ? `<div class="seg sm" role="tablist" aria-label="Period">${[7, 14, 30].map(n =>
              `<button type="button" role="tab" data-trend="${n}" aria-selected="${ui.trendDays === n}">${n}d</button>`).join("")}</div>` : ""}</div>
          ${d.daily ? `<div class="trend-body" id="trend-body">${this.trendSummary(d.daily)}</div>`
                    : emptyState("clock", "slate", "Trend unavailable", "Insight's daily report did not answer. The rest of the Overview is live.")}
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Pick faces</h2><div class="sub">${[faces.filter(f => f.raw > 100).length ? `${plural(faces.filter(f => f.raw > 100).length, "face")} over capacity` : "",
              lowCount ? `${plural(lowCount, "face")} at 10% or less` : ""].filter(Boolean).join(" · ") || "Lowest first, none below 10%"}</div></div>
            <a class="link" href="#stock">Stock ${ic("chevron")}</a></div>
          ${faces.length ? `<ul class="low">${lowRows}</ul>` : emptyState("layers", "slate", "No pick faces", "Locations in the PICK zone appear here.")}
        </section>
      </div>

      <div class="two-col">
        <section class="card">
          <div class="card-head"><div><h2>Zone utilisation</h2><div class="sub">Units held against location capacity</div></div>
            <a class="link" href="#stock">Stock ${ic("chevron")}</a></div>
          <div class="boxes">${zoneRows}</div>
        </section>
        <section class="card">
          <div class="card-head"><div><h2>Work queue</h2><div class="sub">What needs a person next</div></div></div>
          ${queue.length
            ? `<ul class="queue">${queue.slice(0, 6).map(q => `<li><a class="q-item" href="${q.href}"${q.find ? ` data-find="${esc(q.find)}"` : ""}>
                 <span class="q-ico t-${q.tone}">${ic(q.icon)}</span>
                 <span><span class="q-title" style="display:block">${esc(q.title)}</span><span class="q-meta">${esc(q.meta)}</span></span>
                 <span class="q-go">${ic("chevron")}</span></a></li>`).join("")}</ul>`
            : emptyState("check", "ok", "All caught up", "No loads to receive, no orders to pick, and the ledger balances.")}
        </section>
      </div>

      <section class="card">
        <div class="card-head"><div><h2>Recent activity</h2><div class="sub">The latest movements written to the ledger</div></div>
          <a class="link" href="#ledger">Full ledger ${ic("chevron")}</a></div>
        ${feed ? `<ul class="feed">${feed}</ul>` : emptyState("ledger", "slate", "No movements yet", "Receive, move, pick or dispatch stock and it will appear here.")}
      </section>`;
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
    if (!d.daily) return;
    const sp = $("[data-spark]"); if (sp) sp.innerHTML = sparkSvg(d.daily.slice(-14).map(x => x.on_hand));
    const t = $("#trend"); if (t) drawTrend(t, d.daily.slice(-ui.trendDays));
  },
};
