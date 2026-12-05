"use strict";
/* Plimsoll Portal - views, shared
   View state and helpers. Each view file adds itself to `views`.
*/

// -------------------------------------------------------------------- views
const ui = { stockZone: "ALL", stockQuery: "", hideEmpty: true, ledgerReason: "ALL", ledgerQuery: "", outTab: "open", trendDays: 14, focus: null, ledgerRange: "30" };

const emptyState = (icon, tone, title, text, action = "") =>
  `<div class="empty"><div class="e-ico t-${tone}">${ic(icon)}</div><h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;

// The hero's watermark: the Harbourline anchor-and-wave - the same drawing as
// the logo (js/boot.js), so the brand, not the WMS's load-line symbol, is the
// first thing on the page. Decorative, so hidden from screen readers.
const HERO_MARK = `<svg class="wm" viewBox="0 0 64 64" fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <g stroke-width="3.6"><circle cx="32" cy="13.6" r="4.6"/><path d="M32 18.2V45"/><path d="M23 24.6h18"/>
  <path d="M17.6 31.6c0 8 6.4 13.4 14.4 13.4s14.4-5.4 14.4-13.4"/></g>
  <path d="M9 54.2c4.6 0 4.6-3.6 9.2-3.6s4.6 3.6 9.2 3.6 4.6-3.6 9.2-3.6 4.6 3.6 9.2 3.6 4.6-3.6 9.2-3.6" stroke-width="3"/></svg>`;

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

const views = {};
