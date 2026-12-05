"use strict";
/* Plimsoll Portal - charts
   Hand-drawn SVG line and sparkline.
*/

// ----------------------------------------------------------------- charts
// Hand-drawn SVG: no chart library, no CDN, nothing for Trivy to scan. Drawn
// after the view is in the DOM because a chart needs its real width - an SVG
// stretched by viewBox would scale its own labels unreadably small on a phone.
function niceTicks(lo, hi, n = 4) {
  if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(f => f * mag).find(s => s >= raw);
  const t0 = Math.floor(lo / step) * step, out = [];
  for (let v = t0; v <= hi + step * 0.5; v += step) out.push(Math.round(v * 1e6) / 1e6);
  return out;
}
function sparkSvg(vals) {
  const W = 96, H = 32, lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const pts = vals.map((v, i) => [vals.length > 1 ? (i / (vals.length - 1)) * W : W, H - 3 - ((v - lo) / span) * (H - 6)]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("");
  const e = pts[pts.length - 1];
  return `<svg viewBox="0 0 ${W} ${H}"><path d="${d}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${e[0]}" cy="${e[1]}" r="3" fill="currentColor" stroke="var(--surface)" stroke-width="2"/></svg>`;
}
function drawTrend(el, days) {
  const W = el.clientWidth || 600, H = el.clientHeight || 210, P = { l: 48, r: 18, t: 22, b: 26 };
  const vals = days.map(x => x.on_hand);
  // Days before the ledger's first movement are not "zero stock", they are no
  // record at all: start the line where the ledger does, and say so.
  const first = days.findIndex(x => x.movements > 0 || x.on_hand !== 0);
  const s0 = first > 0 && days.slice(0, first).every(x => x.on_hand === 0) ? first : 0;
  const seen = vals.slice(s0), lo0 = Math.min(...seen), hi0 = Math.max(...seen), pad = (hi0 - lo0 || hi0 || 10) * 0.2;
  const ticks = niceTicks(Math.max(0, lo0 - pad), hi0 + pad), lo = ticks[0], hi = ticks[ticks.length - 1];
  const X = i => P.l + (days.length > 1 ? (i / (days.length - 1)) * (W - P.l - P.r) : (W - P.l - P.r) / 2);
  const Y = v => P.t + (1 - (v - lo) / (hi - lo || 1)) * (H - P.t - P.b);
  const short = new Intl.DateTimeFormat("en-AU", { day: "numeric", month: "short" });
  const long = new Intl.DateTimeFormat("en-AU", { weekday: "short", day: "numeric", month: "short" });
  const dayOf = iso => new Date(iso + "T00:00");
  const every = Math.max(1, Math.ceil(days.length / Math.max(2, Math.floor((W - P.l - P.r) / 70))));
  const xl = days.map((x, i) => (i % every === 0 || i === days.length - 1) && !(i !== days.length - 1 && days.length - 1 - i < every)
    ? `<text x="${X(i)}" y="${H - 6}" text-anchor="middle">${esc(short.format(dayOf(x.date)))}</text>` : "").join("");
  const path = seen.map((v, k) => `${k ? "L" : "M"}${X(k + s0).toFixed(1)} ${Y(v).toFixed(1)}`).join("");
  const begins = s0 ? `<g class="begin"><line x1="${X(s0)}" x2="${X(s0)}" y1="${P.t}" y2="${H - P.b}"/>
      <text x="${X(s0) + 6}" y="${P.t + 10}">Ledger begins ${esc(short.format(dayOf(days[s0].date)))}</text></g>` : "";
  const li = vals.length - 1;
  el.innerHTML = `<svg width="${W}" height="${H}" aria-hidden="true">
      <g class="grid">${ticks.map(t => `<line x1="${P.l}" x2="${W - P.r}" y1="${Y(t)}" y2="${Y(t)}"/>`).join("")}</g>
      <g class="axis">${ticks.map(t => `<text x="${P.l - 8}" y="${Y(t) + 4}" text-anchor="end">${fmt(t)}</text>`).join("")}${xl}</g>
      ${begins}<path d="${path}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="${X(li)}" cy="${Y(vals[li])}" r="4.5" fill="currentColor" stroke="var(--surface)" stroke-width="2"/>
      <text class="end-label" x="${X(li) - 8}" y="${Y(vals[li]) - 10}" text-anchor="end">${fmt(vals[li])}</text>
      <g class="hover" visibility="hidden"><line class="x-hair" y1="${P.t}" y2="${H - P.b}"/>
        <circle r="5" fill="currentColor" stroke="var(--surface)" stroke-width="2"/></g>
    </svg><div class="tt" hidden></div>`;
  const g = el.querySelector(".hover"), hair = g.querySelector("line"), dot = g.querySelector("circle"), tt = el.querySelector(".tt");
  const show = i => {
    if (i == null) { g.setAttribute("visibility", "hidden"); tt.hidden = true; el._i = null; return; }
    i = Math.max(s0, Math.min(li, i)); el._i = i;
    const x = X(i), y = Y(vals[i]), d = days[i];
    hair.setAttribute("x1", x); hair.setAttribute("x2", x); dot.setAttribute("cx", x); dot.setAttribute("cy", y);
    g.setAttribute("visibility", "visible");
    tt.innerHTML = `<div class="tt-date">${esc(long.format(dayOf(d.date)))}</div>On hand <b>${fmt(d.on_hand)}</b><br>
      Received <b>${fmt(d.received)}</b> · Dispatched <b>${fmt(d.dispatched)}</b>`;
    tt.hidden = false;
    const w = tt.offsetWidth; tt.style.left = `${Math.min(W - w, Math.max(0, x + (x > W / 2 ? -w - 12 : 12)))}px`;
    tt.style.top = `${Math.max(0, y - tt.offsetHeight - 10)}px`;
  };
  const nearest = e => { const r = el.getBoundingClientRect(), fx = (e.clientX - r.left - P.l) / (W - P.l - P.r);
    return Math.round(fx * li); };
  el.onpointermove = e => show(nearest(e));
  el.onpointerdown = e => show(nearest(e));
  el.onpointerleave = () => show(null);
  el.onblur = () => show(null);
  el.onkeydown = e => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); show((el._i ?? li + (e.key === "ArrowLeft" ? 1 : 0)) + (e.key === "ArrowLeft" ? -1 : 1)); }
    if (e.key === "Escape") show(null);
  };
}
let resizeTimer;
window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => {
  if (!gate.on && viewData && views[current].after) views[current].after(viewData); }, 150); });
