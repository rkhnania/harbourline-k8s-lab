"use strict";
/*
  Plimsoll Portal behaviour.

  Everything is same-origin: nginx proxies Core at /api/ and Insight at
  /reports/, so there is no CORS policy and no second Ingress to authenticate.

  Three rules run through this file:
   1. Core's refusal is shown verbatim. A 409 carries the reason - "insufficient
      stock at source" - and that sentence is more useful than anything this
      page could invent.
   2. Nothing moves without a named operator. The actor is written into the
      ledger in the same transaction as the stock change, so an unnamed portal
      session would quietly misattribute work. The name is remembered per browser.
   3. Polling never repaints a view. It updates counts and the integrity badge
      only, so a refresh can never wipe a quantity someone is typing.
*/


// ------------------------------------------------------------------ helpers
const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ic = (n, c = "") => `<svg class="ic ${c}" aria-hidden="true"><use href="#i-${n}"></use></svg>`;
const nf = new Intl.NumberFormat("en-AU");
const fmt = n => nf.format(Number(n) || 0);
const plural = (n, one, many = one + "s") => `${fmt(n)} ${Number(n) === 1 ? one : many}`;
const pct = (a, b) => (b > 0 ? Math.max(0, Math.min(100, (a / b) * 100)) : 0);

const ZONES = {
  RECV: { name: "Receiving",    tone: "info"   },
  BULK: { name: "Bulk storage", tone: "violet" },
  PICK: { name: "Pick face",    tone: "teal"   },
  DISP: { name: "Despatch",     tone: "warn"   },
};
const REASONS = {
  RECEIPT:  { label: "Receipt",  tone: "info",   icon: "inbound" },
  PUTAWAY:  { label: "Putaway",  tone: "violet", icon: "move"    },
  PICK:     { label: "Pick",     tone: "teal",   icon: "pick"    },
  DISPATCH: { label: "Dispatch", tone: "warn",   icon: "send"    },
  ADJUST:   { label: "Adjust",   tone: "slate",  icon: "adjust"  },
};
const ORDER_STATUS = {
  NEW:        { label: "New",               tone: "slate" },
  PICKING:    { label: "Picking",           tone: "info"  },
  PICKED:     { label: "Ready to dispatch", tone: "teal"  },
  DISPATCHED: { label: "Dispatched",        tone: "ok"    },
};
const RECEIPT_STATUS = {
  EXPECTED: { label: "Expected", tone: "info" },
  ARRIVED:  { label: "Arrived",  tone: "teal" },
  CLOSED:   { label: "Closed",   tone: "ok"   },
};
const pill = (def, fallback) => `<span class="pill t-${def ? def.tone : "slate"}">${esc(def ? def.label : fallback)}</span>`;
const zoneTag = z => `<span class="zone t-${(ZONES[z] || {}).tone || "slate"}">${esc((ZONES[z] || {}).name || z)}</span>`;
const haz = (h, cls) => h ? `<span class="haz" title="Dangerous goods ${esc(h)}${cls ? `, class ${esc(cls)}` : ""}">${ic("hazard")}${esc(h)}</span>` : "";

// Flask serialises datetimes as RFC 1123 ("Fri, 28 Nov 2026 04:22:03 GMT"),
// not ISO 8601. The previous portal sliced that string as if it were ISO and
// rendered "Fri, 28 Nov 2026 04". Date() parses both forms correctly.
const parseDate = v => { if (!v) return null; const d = new Date(v); return isNaN(d) ? null : d; };
const dtf = new Intl.DateTimeFormat("en-AU", { dateStyle: "medium", timeStyle: "short" });
const absTime = v => { const d = parseDate(v); return d ? dtf.format(d) : "—"; };
function relTime(v) {
  const d = parseDate(v); if (!d) return "—";
  const s = Math.round((Date.now() - d) / 1000);
  if (s < 45) return "just now";
  const m = Math.round(s / 60); if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60); if (h < 24) return `${h} h ago`;
  const dd = Math.round(h / 24); if (dd < 7) return `${dd} d ago`;
  return absTime(v);
}
const timeTag = v => { const d = parseDate(v);
  return d ? `<time datetime="${esc(d.toISOString())}" title="${esc(absTime(v))}">${esc(relTime(v))}</time>` : "—"; };

function parseActor(a) {
  a = String(a || "");
  if (a.startsWith("seed/")) return { who: "Warehouse setup", via: "System", sys: true };
  const p = a.split("/");
  if (p[0] === "portal") return { who: p[1] || "anon", via: "Portal" };
  if (p[0] === "deck")   return { who: p[2] || "anon", via: `Deck · ${p[1] || "?"}` };
  if (p[0] === "api")    return { who: "Core API", via: p[1] || "", sys: true };
  // Verified identities (R0.4): user/<name>, and a machine client acting for
  // an operator - client/plimsoll-deck:deck/<pod>/<operator>.
  if (p[0] === "user")   return { who: p[1] || "user", via: "Portal · signed in" };
  if (p[0] === "client") { const [, inner] = a.split(":"); const d = (inner || "").split("/");
    return d[0] === "deck" ? { who: d[2] || "anon", via: `Deck · ${d[1] || "?"} · verified` } : { who: p[1], via: "Integration", sys: true }; }
  return { who: a || "unknown", via: "" };
}
const initials = n => {
  const w = String(n || "?").trim().split(/[\s._-]+/).filter(Boolean);
  return ((w[0] || "?")[0] + ((w[1] || "")[0] || "")).toUpperCase();
};
const whoCell = actor => { const p = parseActor(actor);
  return `<span class="who"><span class="avatar ${p.sys ? "sys" : ""}">${p.sys ? ic("layers") : esc(initials(p.who))}</span>
    <span><span>${esc(p.who)}</span><span class="via" style="display:block">${esc(p.via)}</span></span></span>`; };

// Browser storage is a per-viewer convenience only. It can be unavailable in a
// private window, so every access is wrapped and the page works without it.
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* not fatal */ } },
};
let operator = store.get("plimsoll.operator") || "";
