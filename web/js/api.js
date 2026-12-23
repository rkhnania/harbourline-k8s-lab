"use strict";
/* Plimsoll Portal - api
   request() and the Core/Insight readers; adds the bearer token, maps refusals to sentences.
*/

// --------------------------------------------------------------------- api
class ApiError extends Error {
  constructor(msg, body, status) { super(msg); this.body = body; this.status = status; }
}
function explain(body, status, path) {
  let m = (body && body.error) || `${path} answered HTTP ${status}`;
  m = m.charAt(0).toUpperCase() + m.slice(1);
  const bits = [];
  if (body) {
    if (body.available !== undefined)   bits.push(`${fmt(body.available)} available`);
    if (body.outstanding !== undefined) bits.push(`${fmt(body.outstanding)} outstanding`);
    if (body.constraint === "location_capacity" && body.free !== undefined)
      bits.push(`${body.location} has room for ${fmt(body.free)} of ${fmt(body.capacity)}`);
    if (body.constraint === "pick_face_one_sku" && body.holds)
      bits.push(`${body.location} is the pick face for ${body.holds}`);
    if (body.requested !== undefined)   bits.push(`${fmt(body.requested)} requested`);
    if (status === 409 && typeof body.status === "string" && ORDER_STATUS[body.status])
      bits.push(`order is ${ORDER_STATUS[body.status].label.toLowerCase()}`);
    if (body.constraint) bits.push(`constraint ${body.constraint}`);
  }
  return bits.length ? `${m} — ${bits.join(" · ")}` : m;
}
async function request(path, opts = {}) {
  let r;
  try {
    const bearer = await auth.accessToken();
    // The caller's headers are kept (the Floor app sends an Idempotency-Key,
    // so a retry on flaky warehouse Wi-Fi cannot move the same stock twice).
    r = await fetch(path, { ...opts, headers: {
      Accept: "application/json", ...(opts.body ? { "Content-Type": "application/json" } : {}),
      ...(opts.headers || {}), ...(bearer ? { Authorization: `Bearer ${bearer}` } : {}) } });
  } catch {
    throw new ApiError("Plimsoll Core is unreachable — check the connection and try again.", null, 0);
  }
  const body = await r.json().catch(() => null);
  // 401: the token is gone, expired past refresh, or was revoked in Keycloak.
  // Retrying cannot help; signing in again can.
  if (r.status === 401 && OIDC) { auth.clear(); gate.show(SESSION_ENDED); }
  if (!r.ok) throw new ApiError(explain(body, r.status, path), body, r.status);
  return body;
}
const get = p => request(p);
const post = (p, payload) => request(p, { method: "POST",
  body: JSON.stringify({ ...payload, actor: `portal/${operator || "anon"}` }) });

// Reference data changes rarely, so it is fetched once and dropped on refresh.
const cache = {};
const cached = (k, p) => (cache[k] ||= get(p).catch(e => { delete cache[k]; throw e; }));
const skuMap = async () => Object.fromEntries((await cached("skus", "/api/skus")).map(s => [s.sku, s]));
const locList = () => cached("locations", "/api/locations");

// Dangerous goods, the rule Core's database enforces (migration 006): goods go
// only in a bay for their class, and that bay takes nothing else. Receiving and
// despatch lanes are exempt. Returns why a bay is wrong for a SKU, or null.
// s = the SKU (hazard_class is its UN number, dg_class its class), L = the bay.
const dgProblem = (s, L) => {
  const un = s && s.hazard_class, cls = s && s.dg_class, bay = L && L.dg_class;
  if (!L || L.zone === "RECV" || L.zone === "DISP") return null;
  if (!un) return bay ? `class ${bay} dangerous goods only` : null;
  if (!cls) return "no dangerous goods class on file";
  return cls === bay ? null : bay ? `class ${bay} only` : "ordinary bay";
};
