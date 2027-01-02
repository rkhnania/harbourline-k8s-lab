"use strict";
/* Plimsoll Portal - ledger tools
   Period filter, paging and CSV export.
*/

// ------------------------------------------------- ledger range and export
const LEDGER_PAGE = 200;
const LEDGER_RANGE_LABEL = { "1": "Today", "7": "Last 7 days", "30": "Last 30 days", all: "All time" };
// A bare date is a warehouse day to Core (Australia/Sydney), and the Portal
// is used in the warehouse, so the browser's own calendar day is the right one.
const isoDay = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
function ledgerSince() {
  if (ui.ledgerRange === "all") return "";
  const d = new Date(); d.setDate(d.getDate() - (Number(ui.ledgerRange) - 1));
  return `&since=${isoDay(d)}`;
}
async function ledgerMore(btn) {
  busy(btn, true);
  try {
    const next = await get(`/api/movements?limit=${LEDGER_PAGE}&offset=${viewData.moves.length}${ledgerSince()}`);
    viewData.moves.push(...next); viewData.more = next.length === LEDGER_PAGE;
    $("#view").innerHTML = `<div>${views.ledger.paint(viewData)}</div>`;    // repaint; reloading would drop the older pages
  } catch (e) { toast("error", "Couldn't load more", e.message); busy(btn, false); }
}
const csvCell = v => { const t = v == null ? "" : String(v); return /[",\n\r]/.test(t) || /^[=+\-@]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
// Everything in the period that matches the type and search on screen, paged
// from Core 500 at a time. Built in the browser: the ledger never leaves the
// building on anyone else's server.
async function ledgerExport(btn) {
  busy(btn, true);
  try {
    const reason = ui.ledgerReason === "ALL" ? "" : `&reason=${ui.ledgerReason}`;
    const all = [];
    for (let off = 0; off < 20000; off += 500) {
      const page = await get(`/api/movements?limit=500&offset=${off}${ledgerSince()}${reason}`);
      all.push(...page); if (page.length < 500) break;
    }
    const skus = await skuMap(), q = ui.ledgerQuery.trim().toLowerCase();
    const rows = all.filter(m => !q || [m.sku, m.from_location, m.to_location, parseActor(m.actor).who, m.actor].join(" ").toLowerCase().includes(q));
    const head = ["id", "occurred_at", "reason", "sku", "description", "qty", "signed_qty", "from_location", "to_location", "actor", "correction", "reported_by"];
    const lines = rows.map(m => { const d = parseDate(m.occurred_at);
      const signed = !m.from_location ? m.qty : !m.to_location ? -m.qty : 0;
      return [m.id, d ? d.toISOString() : m.occurred_at, m.reason, m.sku, (skus[m.sku] || {}).description, m.qty, signed,
              m.from_location, m.to_location, m.actor, m.correction, m.reported_by].map(csvCell).join(","); });
    const blob = new Blob(["﻿" + [head.join(","), ...lines].join("\r\n") + "\r\n"], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `plimsoll-ledger-${ui.ledgerRange === "all" ? "all" : `${ui.ledgerRange}d`}-${isoDay(new Date())}.csv`;
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    toast("success", `Exported ${plural(rows.length, "movement")}`, `${LEDGER_RANGE_LABEL[ui.ledgerRange]}${ui.ledgerReason === "ALL" ? "" : ` · ${REASONS[ui.ledgerReason].label}`}${q ? ` · “${ui.ledgerQuery.trim()}”` : ""}`);
  } catch (e) { toast("error", "Export failed", e.message); }
  finally { busy(btn, false); }
}
