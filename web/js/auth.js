"use strict";
/* Plimsoll Portal - identity
   Keycloak sign-in (OIDC authorization code + PKCE), tokens, the sign-in gate.
*/

// ----------------------------------------------------------------- identity
// Sign-in with Keycloak (roadmap R0.4c): OpenID Connect authorization code flow
// with PKCE, written out here rather than pulled in as a library - the Portal
// makes no external requests, and the flow is ~100 lines.
//
// Why PKCE: a browser app cannot keep a client secret, so instead it proves on
// the way back that it is the same app that started the login: it sends
// SHA-256(verifier) to Keycloak first, and the verifier itself when it
// exchanges the code. A stolen code is useless without the verifier.
//
// Why our own SHA-256: http://harbourline.localtest.me is not a "secure
// context" (it is neither https nor literally localhost), so browsers withhold
// crypto.subtle there. crypto.getRandomValues still works. The implementation
// below is FIPS 180-4, checked against the NIST test vectors by web/tests.
//
// Tokens live in sessionStorage: they survive the redirect to Keycloak and
// back, and die with the tab. Core verifies every token itself (signature,
// issuer, audience, expiry); the Portal only reads the name and role to show
// them, so a forged token here would fool the label and nothing else.
const OIDC = (() => {
  if (window.PLIMSOLL_OIDC) return window.PLIMSOLL_OIDC;            // tests, other hosts
  const h = location.hostname;
  if (!h.startsWith("harbourline.")) return null;                     // no Keycloak beside this host
  return { issuer: `${location.protocol}//keycloak.${h.slice(12)}/realms/plimsoll`, clientId: "plimsoll-portal" };
})();

const SHA256_K = new Uint32Array([
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
function sha256(bytes) {
  const len = bytes.length, total = ((len + 9 + 63) >> 6) << 6;
  const m = new Uint8Array(total); m.set(bytes); m[len] = 0x80;
  const dv = new DataView(m.buffer);
  dv.setUint32(total - 8, Math.floor(len / 0x20000000)); dv.setUint32(total - 4, (len << 3) >>> 0);
  const H = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
  const W = new Uint32Array(64), rotr = (x, n) => (x >>> n) | (x << (32 - n));
  for (let o = 0; o < total; o += 64) {
    for (let i = 0; i < 16; i++) W[i] = dv.getUint32(o + i * 4);
    for (let i = 16; i < 64; i++) {
      const a = W[i - 15], b = W[i - 2];
      W[i] = (W[i - 16] + (rotr(a, 7) ^ rotr(a, 18) ^ (a >>> 3)) + W[i - 7] + (rotr(b, 17) ^ rotr(b, 19) ^ (b >>> 10))) >>> 0;
    }
    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 64; i++) {
      const t1 = (h + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + SHA256_K[i] + W[i]) >>> 0;
      const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
      h = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
  }
  const out = new Uint8Array(32), ov = new DataView(out.buffer);
  H.forEach((v, i) => ov.setUint32(i * 4, v)); return out;
}
const b64url = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const randomToken = n => b64url(crypto.getRandomValues(new Uint8Array(n)));
const sess = {
  get(k) { try { return sessionStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { sessionStorage.setItem(k, v); } catch { /* not fatal */ } },
  del(k) { try { sessionStorage.removeItem(k); } catch { /* not fatal */ } },
};
const ROLE_ORDER = ["admin", "manager", "supervisor", "operator", "integration"];

const auth = {
  tokens: (() => { try { return JSON.parse(sess.get("plimsoll.tokens") || "null"); } catch { return null; } })(),
  claims() {
    try { return JSON.parse(atob(this.tokens.access_token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))); }
    catch { return null; }
  },
  user() {
    const c = this.tokens && this.claims(); if (!c) return null;
    const roles = (c.realm_access && c.realm_access.roles) || [];
    return { name: c.preferred_username || "user", role: ROLE_ORDER.find(r => roles.includes(r)) || "no role" };
  },
  save(t) {
    this.tokens = { ...t, expires_at: Date.now() + (t.expires_in || 300) * 1000 };
    sess.set("plimsoll.tokens", JSON.stringify(this.tokens));
  },
  clear() { this.tokens = null; sess.del("plimsoll.tokens"); },
  endpoint(name) { return `${OIDC.issuer}/protocol/openid-connect/${name}`; },
  // Back to the page that started the sign-in: "/" for the Portal, "/floor/"
  // for the Floor app. Both are under the realm's harbourline.<domain>/* rule.
  redirectUri() { return `${location.origin}${location.pathname}`; },

  async login() {
    const verifier = randomToken(48), state = randomToken(16);
    sess.set("plimsoll.pkce", JSON.stringify({ verifier, state, back: location.hash || "#overview" }));
    const challenge = b64url(sha256(new TextEncoder().encode(verifier)));
    location.assign(`${this.endpoint("auth")}?` + new URLSearchParams({
      client_id: OIDC.clientId, response_type: "code", scope: "openid",
      redirect_uri: this.redirectUri(), state, code_challenge: challenge, code_challenge_method: "S256" }));
  },

  // Runs once at boot. Returns after the URL is clean, whatever happened.
  async completeLogin() {
    const q = new URLSearchParams(location.search);
    if (!q.has("code") && !q.has("error")) return;
    const pending = (() => { try { return JSON.parse(sess.get("plimsoll.pkce") || "null"); } catch { return null; } })();
    sess.del("plimsoll.pkce");
    history.replaceState(null, "", location.pathname + ((pending && pending.back) || "#overview"));
    if (q.has("error")) return void toast("error", "Sign-in cancelled", q.get("error_description") || q.get("error"));
    // The state must match what THIS tab sent: otherwise the code was not ours
    // to redeem (a forged or replayed callback), and it is dropped unread.
    if (!pending || q.get("state") !== pending.state)
      return void toast("error", "Sign-in failed", "The sign-in response did not match this browser tab.");
    try {
      const r = await fetch(this.endpoint("token"), { method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ grant_type: "authorization_code", client_id: OIDC.clientId,
          code: q.get("code"), redirect_uri: this.redirectUri(), code_verifier: pending.verifier }) });
      if (!r.ok) throw new Error(`Keycloak answered HTTP ${r.status}`);
      this.save(await r.json());
      const u = this.user();
      toast("success", `Signed in as ${u.name}`, `${cap(u.role)} · movements are recorded as user/${u.name}.`);
    } catch (e) { toast("error", "Sign-in failed", e.message); }
  },

  // A valid access token, refreshed when under 30 s from expiry; null if none.
  async accessToken() {
    if (!this.tokens || !OIDC) return null;
    if (Date.now() < this.tokens.expires_at - 30000) return this.tokens.access_token;
    if (!this.tokens.refresh_token) { this.clear(); gate.show(SESSION_ENDED); return null; }
    try {
      const r = await fetch(this.endpoint("token"), { method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ grant_type: "refresh_token", client_id: OIDC.clientId,
          refresh_token: this.tokens.refresh_token }) });
      if (!r.ok) throw new Error();
      this.save(await r.json()); return this.tokens.access_token;
    } catch {
      this.clear(); gate.show(SESSION_ENDED);
      return null;
    }
  },

  logout() {
    const idt = this.tokens && this.tokens.id_token;
    this.clear();
    location.assign(`${this.endpoint("logout")}?` + new URLSearchParams({
      client_id: OIDC.clientId, post_logout_redirect_uri: this.redirectUri(),
      ...(idt ? { id_token_hint: idt } : {}) }));
  },
};
const cap = s => String(s).charAt(0).toUpperCase() + String(s).slice(1);

// The sign-in gate (R0.4d). Core and Insight refuse anonymous calls, so a
// signed-out Portal could only show errors; it shows this instead, and makes
// no API calls while it is up. Not a security boundary - Core is - but the
// honest front door to one.
const gate = {
  on: false,
  show(msg) {
    this.on = true;
    if (msg) $("#gate-msg").textContent = msg;
    document.body.classList.add("gated");
    $("#gate").hidden = false;
    $("#view").innerHTML = "";                 // nothing from the last session stays on screen
    if ($("#modal").open) $("#modal").close();
    $("#gate .gate-btn").focus();
    if (typeof landing !== "undefined") landing.resume();   // the front page's 3D picture (js/landing.js)
  },
};
const SESSION_ENDED = "Your session has ended. Sign in again to carry on - nothing you saved is lost.";
