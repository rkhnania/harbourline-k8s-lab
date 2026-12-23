/* Plimsoll Floor demo - a stand-in for Core on Cloudflare Workers.

   Serves the real Floor app (static assets, built by build.sh from web/) and
   answers the API calls it makes with the lab warehouse in memory:
     GET  /api/health /api/skus /api/locations /api/stock /api/orders /api/movements
     POST /api/putaway   with Core's rules and Core's refusal bodies:
          insufficient stock (409), location_capacity (409, migration 003),
          pick_face_one_sku (409, migration 004), dangerous_goods (409,
          migration 006), Idempotency-Key replay.
   Same locations as Core after migration 006: the nine kept codes plus every
   bay in web/data/layout.json, except the hold areas that wait for stock status.

   State lives in this isolate's memory. It is a demo: it resets when Cloudflare
   recycles the isolate, or at GET /demo/reset. Nothing here is real stock. */
import layout from "../../../web/data/layout.json";

const SKUS = [
  { sku: "HL-PAL-0001", description: "Pallet wrap, 500mm clear", uom: "ROLL", hazard_class: null, dg_class: null },
  { sku: "HL-CRT-0002", description: "Carton, double wall 600x400x400", uom: "EA", hazard_class: null, dg_class: null },
  { sku: "HL-BAT-0003", description: "Lithium-ion cell pack 18650", uom: "EA", hazard_class: "UN3480", dg_class: "9" },
  { sku: "HL-FLU-0004", description: "Hydraulic fluid ISO 46, 20L", uom: "DRUM", hazard_class: "UN1268", dg_class: "3" },
  { sku: "HL-STR-0005", description: "Strapping, polyester 16mm", uom: "ROLL", hazard_class: null, dg_class: null },
];
const KEPT = [["RECV-01", "RECV", 2000], ["RECV-02", "RECV", 2000], ["A-01-01", "BULK", 800], ["A-01-02", "BULK", 800],
  ["A-02-01", "BULK", 800], ["B-01-01", "PICK", 200], ["B-01-02", "PICK", 200], ["B-02-01", "PICK", 200], ["DISP-01", "DISP", 5000]];

// Migrations 005 and 006, from the same layout file.
function locations() {
  const cap = Object.fromEntries(layout.types.map(t => [t.code, +t.capacity_units]));
  const zone = { PALLET_RACK: "BULK", FLOOR_BULK: "BULK", PICK_SHELF: "PICK", DOCK_LANE: "RECV", DESPATCH_LANE: "DISP", DG_BAY: "BULK" };
  const kept = new Set(layout.existing.map(e => e.slot_it_occupies));
  const out = KEPT.map(([code, z, c]) => ({ code, zone: z, capacity: c, dg_class: null }));
  const pad = n => String(n).padStart(2, "0");
  for (const r of layout.racks)
    for (let b = 1; b <= +r.bays; b++)
      for (let l = 1; l <= +r.levels; l++) {
        const code = `WH01-${r.aisle}-${r.rack}-B${pad(b)}-L${pad(l)}`;
        if (!kept.has(code)) out.push({ code, zone: zone[r.location_type], capacity: cap[r.location_type], dg_class: null });
      }
  for (const f of layout.floor)
    if (!kept.has(f.code) && zone[f.location_type]) out.push({ code: f.code, zone: zone[f.location_type], capacity: cap[f.location_type], dg_class: f.dg_class || null });
  return out.sort((a, b) => a.code.localeCompare(b.code));
}
const LOCS = locations();
const LOC = Object.fromEntries(LOCS.map(l => [l.code, l]));

let S;
function reset() {
  const t = mins => new Date(Date.now() - mins * 60000).toUTCString();
  S = { stock: new Map(), moves: [], idem: new Map(), at: Date.now() };
  const opening = [["HL-PAL-0001", "A-01-01", 240], ["HL-PAL-0001", "B-01-01", 36], ["HL-CRT-0002", "A-01-02", 600],
    ["HL-CRT-0002", "B-01-02", 120], ["HL-BAT-0003", "WH01-DG-01", 90], ["HL-STR-0005", "B-02-01", 48]];
  for (const [sku, loc, q] of opening) { add(sku, loc, q); mv(sku, null, loc, q, "ADJUST", "seed/opening-balance", t(20 * 1440)); }
  // This morning's delivery, received and waiting in the dock lane: work for Put away.
  for (const [sku, q] of [["HL-CRT-0002", 120], ["HL-STR-0005", 60]]) { add(sku, "RECV-01", q); mv(sku, null, "RECV-01", q, "RECEIPT", "user/receiving", t(35)); }
  S.orders = [{ id: "ORD-7001", customer: "Austral Distribution", status: "NEW", created_at: t(95), ordered: 128, picked: 0 }];
}
const key = (sku, loc) => `${sku}|${loc}`;
function add(sku, loc, q) { S.stock.set(key(sku, loc), (S.stock.get(key(sku, loc)) || 0) + q); }
function mv(sku, from, to, qty, reason, actor, at = new Date().toUTCString()) {
  S.moves.push({ id: S.moves.length + 1, occurred_at: at, sku, from_location: from, to_location: to, qty, reason, actor });
}
function lines() {
  return [...S.stock].filter(([, q]) => q > 0).map(([k, qty]) => { const [sku, location] = k.split("|"); return { sku, location, zone: LOC[location].zone, qty }; })
    .sort((a, b) => a.sku.localeCompare(b.sku) || a.location.localeCompare(b.location));
}
const held = loc => [...S.stock].reduce((n, [k, q]) => n + (k.endsWith(`|${loc}`) ? q : 0), 0);

const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });

function putaway(b) {
  const { sku, from, to, qty } = b || {};
  const actor = typeof b.actor === "string" && /^floor\/[\p{L}\p{N} .'-]{1,32}$/u.test(b.actor) ? b.actor : "floor/anon";
  if (![sku, from, to].every(v => typeof v === "string" && v.length <= 40) || !Number.isInteger(qty) || qty <= 0 || qty > 100000)
    return json({ error: "sku, from, to and positive int qty required" }, 400);
  if (from === to) return json({ error: "from and to are the same location" }, 400);
  if (!LOC[from] || !LOC[to] || !SKUS.some(s => s.sku === sku)) return json({ error: "unknown sku or location", constraint: "stock_location_fkey" }, 400);
  if ((S.stock.get(key(sku, from)) || 0) < qty) return json({ error: "insufficient stock at source", sku, location: from, requested: qty }, 409);
  const S1 = SKUS.find(s => s.sku === sku), T = LOC[to];
  if (T.zone !== "RECV" && T.zone !== "DISP" && (S1.hazard_class ? S1.dg_class !== T.dg_class : T.dg_class))
    return json({ error: S1.hazard_class ? `${sku} is class ${S1.dg_class} dangerous goods; ${to} ${T.dg_class ? `takes class ${T.dg_class} only` : "is an ordinary bay"}`
        : `${to} takes class ${T.dg_class} dangerous goods only`, constraint: "dangerous_goods", location: to, sku, un: S1.hazard_class,
      sku_class: S1.dg_class, bay_class: T.dg_class, accepts: LOCS.filter(l => S1.dg_class && l.dg_class === S1.dg_class).map(l => l.code) }, 409);
  if (LOC[to].zone === "PICK") {
    const other = lines().find(l => l.location === to && l.sku !== sku);
    if (other) return json({ error: "a pick face holds one SKU", constraint: "pick_face_one_sku", location: to, holds: other.sku, requested: sku }, 409);
  }
  const h = held(to), cap = LOC[to].capacity;
  if (h + qty > cap) return json({ error: "location full", constraint: "location_capacity", location: to, capacity: cap, held: h, free: Math.max(cap - h, 0), requested: qty }, 409);
  add(sku, from, -qty); add(sku, to, qty); mv(sku, from, to, qty, "PUTAWAY", actor);
  return json({ moved: qty, sku, from, to, actor }, 201);
}

async function api(req, url) {
  const p = url.pathname, q = url.searchParams;
  if (req.method === "GET") {
    if (p === "/api/health") return json({ status: "ok", host: "cloudflare-worker", env: "demo" });
    if (p === "/api/skus") return json(SKUS);
    if (p === "/api/locations") return json(LOCS);
    if (p === "/api/stock") {
      const out = lines().filter(l => (!q.get("sku") || l.sku === q.get("sku")) && (!q.get("location") || l.location === q.get("location")));
      return json({ lines: out, on_hand: out.reduce((n, l) => n + l.qty, 0) });
    }
    if (p === "/api/orders") return json(S.orders);
    if (p === "/api/movements") {
      const limit = Math.min(500, Math.max(1, +q.get("limit") || 50));
      return json(S.moves.slice().reverse().filter(m => !q.get("sku") || m.sku === q.get("sku")).slice(0, limit));
    }
    return json({ error: "not in the demo" }, 404);
  }
  if (req.method === "POST" && p === "/api/putaway") {
    // Core's Idempotency-Key: the same key and body replay the first answer,
    // so a retry on bad Wi-Fi cannot move stock twice.
    const raw = await req.text(); if (raw.length > 2000) return json({ error: "body too large" }, 413);
    let body; try { body = JSON.parse(raw); } catch { return json({ error: "body must be JSON" }, 400); }
    const k = req.headers.get("Idempotency-Key");
    if (k && S.idem.has(k)) { const [st, b] = S.idem.get(k); return json(b, st); }
    const res = putaway(body);
    if (k) { if (S.idem.size > 500) S.idem.clear(); S.idem.set(k, [res.status, await res.clone().json()]); }
    return res;
  }
  return json({ error: "method not allowed" }, 405);
}

// The cluster's security headers (web/nginx.conf), on everything.
const SECURITY = {
  "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self' data:; font-src 'self'; manifest-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "same-origin",
  "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=()",
};
function secure(res, extra = {}) {
  const r = new Response(res.body, res);
  for (const [k, v] of Object.entries({ ...SECURITY, ...extra })) r.headers.set(k, v);
  return r;
}

export default {
  async fetch(req, env) {
    if (!S || Date.now() - S.at > 6 * 3600 * 1000) reset();     // a fresh warehouse every six hours
    const url = new URL(req.url);
    if (url.pathname === "/" || url.pathname === "/floor") return secure(Response.redirect(new URL("/floor/", url), 302));
    if (url.pathname === "/demo/reset") { reset(); return secure(Response.redirect(new URL("/floor/", url), 302)); }
    if (url.pathname.startsWith("/api/")) return secure(await api(req, url), { "Cache-Control": "no-store" });
    // Static files: revalidate every time, like the cluster's nginx.
    return secure(await env.ASSETS.fetch(req), { "Cache-Control": "no-cache" });
  },
};
