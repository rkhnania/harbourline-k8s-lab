"use strict";
/* Plimsoll - drawings shared by the Portal and Floor (v3, 17 Dec 2026).
   Objects that LOOK solid, after Ramsin's reference shots: a drum whose fill is
   the data, a 20 ft container for a zone. Colour is STATE (ok/low/over/empty),
   never zone. ART_DEFS is put on the page once; every drawing reuses its
   gradients by id. No framework, no build step, CSP-safe (no inline script). */

// "0%" for 900 units in a 224,000-unit zone is a lie of rounding: say <1%.
const pctText = v => v <= 0 ? "0%" : v < 1 ? "<1%" : v < 10 ? `${(Math.round(v * 10) / 10).toString()}%` : `${Math.round(v)}%`;

/* ART, v3 (17 Dec 2026): drawn objects that LOOK solid, after Ramsin's
   reference shots. Gradients live once in ART_DEFS and every drawing reuses
   them by id - the geometry is the same for every bin, so one clip path and one
   set of fills serve the whole page. Colour is STATE (ok/low/over), never zone. */
const LIQ = { ok: ["#0e3a17", "#2f8a3a", "#56b65d", "#6fcd74"], low: ["#5e2702", "#dd6c0c", "#ff9a3c", "#ffb468"],
              over: ["#561105", "#c4351a", "#e8532f", "#f27657"], empty: ["#1c2023", "#3a4146", "#535b61", "#666f75"] };
const ART_DEFS = `<svg class="art-defs" width="0" height="0" aria-hidden="true" focusable="false"><defs>
  <linearGradient id="dr-body" x1="0" x2="1"><stop offset="0" stop-color="#08090a"/><stop offset=".22" stop-color="#2b3033"/><stop offset=".5" stop-color="#15181a"/><stop offset=".86" stop-color="#090a0b"/><stop offset="1" stop-color="#1d2124"/></linearGradient>
  <radialGradient id="dr-lid" cx=".45" cy=".35" r=".75"><stop offset="0" stop-color="#3a4044"/><stop offset="1" stop-color="#121416"/></radialGradient>
  <linearGradient id="dr-rim" x1="0" x2="1"><stop offset="0" stop-color="#7d8589"/><stop offset=".5" stop-color="#2a2f32"/><stop offset="1" stop-color="#6a7276"/></linearGradient>
  <linearGradient id="dr-gloss" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".16"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <filter id="dr-soft" x="-30%" y="-200%" width="160%" height="500%"><feGaussianBlur stdDeviation="3.5"/></filter>
  <clipPath id="dr-clip"><path d="M20 24V138A40 9 0 0 0 100 138V24A40 9 0 0 0 20 24Z"/></clipPath>
  ${Object.entries(LIQ).map(([k, c]) => `<linearGradient id="lq-${k}" x1="0" x2="1"><stop offset="0" stop-color="${c[0]}"/><stop offset=".26" stop-color="${c[2]}"/><stop offset=".55" stop-color="${c[1]}"/><stop offset="1" stop-color="${c[0]}"/></linearGradient>
  <radialGradient id="lt-${k}" cx=".42" cy=".4" r=".7"><stop offset="0" stop-color="${c[3]}"/><stop offset="1" stop-color="${c[1]}"/></radialGradient>
  <linearGradient id="mt-${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c[3]}"/><stop offset=".45" stop-color="${c[1]}"/><stop offset="1" stop-color="${c[0]}"/></linearGradient>`).join("")}
  <linearGradient id="lq-add" x1="0" x2="1"><stop offset="0" stop-color="#0a4a44"/><stop offset=".26" stop-color="#5eead4"/><stop offset=".55" stop-color="#2dd4bf"/><stop offset="1" stop-color="#0a4a44"/></linearGradient>
  <radialGradient id="lt-add" cx=".42" cy=".4" r=".7"><stop offset="0" stop-color="#99f6e4"/><stop offset="1" stop-color="#2dd4bf"/></radialGradient>
  <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="3" height="8" fill="rgba(255,255,255,.22)"/></pattern>
  <linearGradient id="ct-steel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a4044"/><stop offset="1" stop-color="#16191b"/></linearGradient>
</defs></svg>`;

// A drum, three-quarter view, filling from the floor up. Returns the drawing
// and where the surface sits (0-1 of its height), so the % chip can sit on it.
const DR_TOP = 24, DR_BOT = 138, DR_MAX = 34;
function drumSvg(f, st) {
  f = Math.max(0, Math.min(1, f));
  const yt = f > 0 ? Math.min(DR_BOT - 5, DR_BOT - f * (DR_BOT - DR_MAX)) : DR_BOT, n = v => v.toFixed(1);
  const liquid = f > 0 ? `<path d="M20 ${n(yt)}V138A40 9 0 0 0 100 138V${n(yt)}A40 9 0 0 1 20 ${n(yt)}Z" fill="url(#lq-${st})"/>
      <ellipse cx="60" cy="${n(yt)}" rx="40" ry="9" fill="url(#lt-${st})"/>
      <ellipse cx="60" cy="${n(yt)}" rx="40" ry="9" fill="none" stroke="rgba(255,255,255,.28)"/>` : "";
  const hoop = y => `<path d="M20 ${y}A40 9 0 0 0 100 ${y}" fill="none" stroke="rgba(0,0,0,.42)" stroke-width="3"/>
      <path d="M20 ${y - 2}A40 9 0 0 0 100 ${y - 2}" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="1"/>`;
  return {
    top: yt / 160,
    svg: `<svg viewBox="0 0 120 160" aria-hidden="true">
    <ellipse cx="60" cy="146" rx="46" ry="7" fill="rgba(0,0,0,.6)" filter="url(#dr-soft)"/>
    <path d="M20 24V138A40 9 0 0 0 100 138V24A40 9 0 0 0 20 24Z" fill="url(#dr-body)"/>
    <g clip-path="url(#dr-clip)">${liquid}${hoop(64)}${hoop(106)}
      <rect x="27" y="20" width="16" height="130" fill="url(#dr-gloss)"/><rect x="91" y="20" width="4" height="130" fill="rgba(255,255,255,.05)"/></g>
    <g fill="none" stroke="rgba(255,255,255,.42)" stroke-width="2.2" stroke-linecap="round"><circle cx="60" cy="88" r="8.5"/><path d="M46 88h28"/></g>
    <path d="M20 135A40 9 0 0 0 100 135" fill="none" stroke="rgba(255,255,255,.12)"/>
    <ellipse cx="60" cy="24" rx="40" ry="9" fill="url(#dr-lid)" stroke="url(#dr-rim)" stroke-width="2.4"/>
    <ellipse cx="60" cy="24.6" rx="34" ry="6.4" fill="#0b0d0e" opacity=".85"/>
    <ellipse cx="44" cy="22.4" rx="4.6" ry="1.8" fill="#9aa1a5"/><ellipse cx="77" cy="25.6" rx="3" ry="1.3" fill="#717a7e"/></svg>` };
}

// A 20 ft container, three-quarter view. Fill is bays in use, loaded from the
// back wall towards the doors.
function containerSvg(f, st) {
  f = Math.max(0, Math.min(1, f));
  const w = 136 * f, ribs = Array.from({ length: 19 }, (_, i) => `<path d="M${21 + i * 7} 44V98"/>`).join("");
  return `<svg viewBox="0 0 200 124" aria-hidden="true">
    <ellipse cx="100" cy="110" rx="92" ry="8" fill="rgba(0,0,0,.55)" filter="url(#dr-soft)"/>
    <path d="M14 40L50 22H188L152 40Z" fill="#30363a"/><path d="M14 40L50 22H188L152 40Z" fill="none" stroke="rgba(255,255,255,.14)"/>
    <rect x="14" y="40" width="138" height="62" fill="url(#ct-steel)"/>
    ${f > 0 ? `<rect x="15" y="41" width="${w.toFixed(1)}" height="60" fill="url(#mt-${st})"/>` : ""}
    <g stroke="rgba(0,0,0,.32)" stroke-width="2.2">${ribs}</g>
    <path d="M152 40L188 22V84L152 102Z" fill="${f >= 0.999 ? `url(#mt-${st})` : "#121517"}"/>
    <path d="M152 40L188 22V84L152 102Z" fill="rgba(0,0,0,.28)"/>
    <g stroke="rgba(255,255,255,.4)" stroke-width="1.6"><path d="M162 37V96"/><path d="M176 30V89"/></g>
    <g fill="#0b0d0e"><rect x="14" y="40" width="7" height="6"/><rect x="145" y="40" width="7" height="6"/><rect x="14" y="96" width="7" height="6"/><rect x="145" y="96" width="7" height="6"/></g>
    <rect x="14" y="40" width="138" height="62" fill="none" stroke="rgba(255,255,255,.16)"/></svg>`;
}


// A drum for "will it fit?" (Floor, 17 Dec 2026): what is there now in the
// state colour, what you are adding striped on top, and - when it would go past
// the load line - the excess in red ABOVE the lid, so "over" is a picture
// before it is a sentence. Returns { svg, top, pct }.
function loadDrumSvg(held, add, cap) {
  const n = v => v.toFixed(1), span = DR_BOT - DR_MAX;
  const yOf = u => DR_BOT - Math.min(1, Math.max(0, u / cap)) * span;
  const after = held + add, over = after > cap;
  const yh = held > 0 ? Math.min(DR_BOT - 4, yOf(held)) : DR_BOT, ya = after > 0 ? Math.min(DR_BOT - 4, yOf(after)) : DR_BOT;
  const st = over ? "over" : after / cap <= 0.1 ? "low" : "ok";
  const seg = (y0, y1, fill) => `<path d="M20 ${n(y1)}V${n(y0)}A40 9 0 0 0 100 ${n(y0)}V${n(y1)}A40 9 0 0 1 20 ${n(y1)}Z" fill="${fill}"/>`;
  const base = held > 0 ? `<path d="M20 ${n(yh)}V138A40 9 0 0 0 100 138V${n(yh)}A40 9 0 0 1 20 ${n(yh)}Z" fill="url(#lq-ok)"/>` : "";
  const added = add > 0 ? seg(yh, ya, "url(#lq-add)") + seg(yh, ya, "url(#hatch)") : "";
  const surf = after > 0 ? `<ellipse cx="60" cy="${n(ya)}" rx="40" ry="9" fill="url(#lt-add)"/><ellipse cx="60" cy="${n(ya)}" rx="40" ry="9" fill="none" stroke="rgba(255,255,255,.3)"/>` : "";
  const spill = over ? `<path d="M26 ${n(DR_TOP - 4)}q4 -14 10 -6q5 -16 12 -4q6 -15 12 -2q7 -14 12 1q6 -12 10 5q5 -9 8 6Z" fill="url(#lq-over)" opacity=".95"/>` : "";
  const hoop = y => `<path d="M20 ${y}A40 9 0 0 0 100 ${y}" fill="none" stroke="rgba(0,0,0,.42)" stroke-width="3"/>`;
  return { top: ya / 160, pct: after / cap * 100, st, svg: `<svg viewBox="0 0 120 160" aria-hidden="true">
    <ellipse cx="60" cy="146" rx="46" ry="7" fill="rgba(0,0,0,.6)" filter="url(#dr-soft)"/>
    <path d="M20 24V138A40 9 0 0 0 100 138V24A40 9 0 0 0 20 24Z" fill="url(#dr-body)"/>
    <g clip-path="url(#dr-clip)">${base}${added}${surf}${hoop(64)}${hoop(106)}
      <rect x="27" y="20" width="16" height="130" fill="url(#dr-gloss)"/></g>
    <path d="M20 ${DR_MAX}A40 9 0 0 0 100 ${DR_MAX}" fill="none" stroke="#f3f6f4" stroke-width="2" stroke-dasharray="5 4" opacity=".85"/>
    <ellipse cx="60" cy="24" rx="40" ry="9" fill="url(#dr-lid)" stroke="url(#dr-rim)" stroke-width="2.4"/>
    <ellipse cx="60" cy="24.6" rx="34" ry="6.4" fill="#0b0d0e" opacity=".85"/>${spill}</svg>` };
}
