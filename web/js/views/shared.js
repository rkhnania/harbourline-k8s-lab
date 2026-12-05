"use strict";
/* Plimsoll Portal - views, shared
   View state and helpers. Each view file adds itself to `views`.
*/

// -------------------------------------------------------------------- views
const ui = { stockZone: "ALL", stockQuery: "", hideEmpty: true, ledgerReason: "ALL", ledgerQuery: "", outTab: "open", trendDays: 14, focus: null, ledgerRange: "30" };

const emptyState = (icon, tone, title, text, action = "") =>
  `<div class="empty"><div class="e-ico t-${tone}">${ic(icon)}</div><h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;

const PLIMSOLL_MARK = `<svg class="wm" viewBox="0 0 200 200" fill="none" stroke="#fff" aria-hidden="true">
  <circle cx="100" cy="100" r="70" stroke-width="10"/><path d="M14 100h172" stroke-width="10" stroke-linecap="round"/></svg>`;

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

const views = {};
