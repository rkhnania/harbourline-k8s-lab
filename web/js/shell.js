"use strict";
/* Plimsoll Portal - shell
   Routing, rendering a view, background refresh of counts and integrity.
*/

let current = "overview", viewData = null, loadSeq = 0, lastSync = 0;

const skeleton = () => `<div class="kpis">${`<div class="card kpi" aria-hidden="true">
    <div class="sk" style="height:13px;width:45%"></div><div class="sk" style="height:30px;width:58%;margin-top:14px"></div>
    <div class="sk" style="height:12px;width:72%;margin-top:12px"></div></div>`.repeat(4)}</div>
  <div class="card" style="padding:20px" aria-hidden="true"><div class="sk" style="height:16px;width:28%"></div>
  ${`<div class="sk" style="height:46px;margin-top:14px"></div>`.repeat(4)}</div>
  <span class="sr-only">Loading</span>`;

async function renderView({ quiet = false } = {}) {
  const name = current, v = views[name], seq = ++loadSeq, view = $("#view");
  view.setAttribute("aria-busy", "true");
  if (!quiet) view.innerHTML = skeleton();
  try {
    const data = await v.load();
    if (seq !== loadSeq) return;                   // the user navigated away meanwhile
    viewData = data;
    const y = window.scrollY;
    view.innerHTML = `<div class="${quiet ? "" : "enter"}">${v.paint(data)}</div>`;
    if (quiet) window.scrollTo(0, y);
    if (v.after) v.after(data);
    if (ui.focus) {                                // arrived from search: show the document
      const el = view.querySelector(`[data-doc="${CSS.escape(ui.focus)}"]`); ui.focus = null;
      if (el) { el.scrollIntoView({ block: "center" }); el.classList.add("flash"); }
    }
  } catch (e) {
    if (seq !== loadSeq) return;
    view.innerHTML = `<section class="card">${emptyState("alert", "bad", `Couldn't load ${v.title.toLowerCase()}`, e.message,
      `<button type="button" class="btn btn-primary" data-action="refresh">${ic("refresh")}Try again</button>`)}</section>`;
  } finally {
    if (seq === loadSeq) view.setAttribute("aria-busy", "false");
  }
}

function route() {
  if (gate.on) return Promise.resolve();
  const name = location.hash.replace(/^#\/?/, "");
  current = views[name] ? name : "overview";
  $$(".nav-btn").forEach(a => a.dataset.route === current ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  $("#page-title").textContent = views[current].title;
  $("#page-sub").textContent = views[current].sub;
  document.title = `${views[current].title} · Plimsoll · Harbourline Logistics`;
  return renderView();
}

// Counts, integrity and host only. Never repaints the view, so a background
// refresh cannot wipe a quantity someone is halfway through typing.
async function refreshMeta() {
  if (gate.on) return;
  const [orders, receipts, rec, health, corrections] = await Promise.allSettled([
    get("/api/orders"), get("/api/receipts"), get("/reports/reconciliation"), get("/api/health"), get("/api/corrections")]);
  const setCount = (r, n) => { const el = $(`.nav-btn[data-route="${r}"] .count`); el.textContent = n; el.hidden = !n;
    el.setAttribute("aria-label", `${n} pending`); };
  if (orders.status === "fulfilled") setCount("outbound", orders.value.filter(o => o.status !== "DISPATCHED" && o.status !== "CANCELLED").length);
  if (receipts.status === "fulfilled") setCount("inbound", receipts.value.filter(r => r.status !== "CANCELLED" && r.expected > r.received).length);

  // Only for those who can approve: to anyone else it would be a number they can do nothing about.
  setCount("stock", corrections.status === "fulfilled" && mayCreate() ? corrections.value.filter(c => c.status === "WAITING").length : 0);

  const pillEl = $("#integrity"), dot = $('.nav-btn[data-route="audit"] .dot');
  if (rec.status === "fulfilled") {
    const ok = rec.value.balanced;
    pillEl.className = `pill-status ${ok ? "ok" : "bad"}`;
    pillEl.innerHTML = `${ic(ok ? "audit" : "audit-bad")}<span class="txt">${ok ? "Ledger in balance" : plural(rec.value.discrepancy_count, "discrepancy", "discrepancies")}</span>`;
    pillEl.setAttribute("aria-label", ok ? "Ledger in balance" : `${rec.value.discrepancy_count} ledger discrepancies`);
    dot.hidden = false; dot.classList.toggle("bad", !ok);
  } else {
    pillEl.className = "pill-status wait";
    pillEl.innerHTML = `${ic("audit-bad")}<span class="txt">Insight unavailable</span>`;
  }
  const up = health.status === "fulfilled";
  if (up) { $("#core-host").textContent = health.value.host || "—"; $("#core-env").textContent = health.value.env || "—"; }
  $("#live").textContent = up ? "Live" : "Core unreachable";
  $("#live").classList.toggle("off", !up);
  if (up) { lastSync = Date.now(); }
  stamp();
}
function stamp() {
  const el = $("#updated");
  if (!lastSync) { el.textContent = "Connecting…"; return; }
  const s = Math.round((Date.now() - lastSync) / 1000);
  el.textContent = s < 10 ? "Updated just now" : s < 60 ? `Updated ${s}s ago` : `Updated ${Math.round(s / 60)} min ago`;
}

async function refreshAll() {
  const b = $('.topbar [data-action="refresh"]'); b.classList.add("spin");
  delete cache.skus; delete cache.locations;
  await Promise.allSettled([renderView({ quiet: true }), refreshMeta()]);
  setTimeout(() => b.classList.remove("spin"), 300);
}
const afterChange = () => Promise.allSettled([renderView({ quiet: true }), refreshMeta()]);
