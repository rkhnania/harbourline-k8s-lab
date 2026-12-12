"use strict";
/* Plimsoll Floor - Code 128 (set B) as SVG, for rack-label plates and the test
   label sheet. Code 128 is what pallet-rack and carton labels actually carry;
   set B covers every character in Plimsoll's codes (A-Z, 0-9, '-').

   Each symbol is 11 modules: three bars and three spaces, widths given below.
   A label is: start B (104), the data, a checksum (start + sum of
   value x position, mod 103), stop (106, 13 modules), with 10-module quiet
   zones either side so a scanner can find the edges. */
const CODE128 = (() => {
  const W = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 " +
    "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 " +
    "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 " +
    "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 " +
    "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 " +
    "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 " +
    "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 " +
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 " +
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 " +
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 " +
    "114131 311141 411131 211412 211214 211232 2331112").split(" ");

  function values(text) {
    const v = [104];
    for (const ch of String(text)) {
      const c = ch.charCodeAt(0);
      if (c < 32 || c > 127) throw new Error(`Code 128 B cannot encode ${JSON.stringify(ch)}`);
      v.push(c - 32);
    }
    v.push(v.reduce((s, x, i) => s + x * (i || 1), 0) % 103, 106);
    return v;
  }

  // An SVG of the bars only (no human-readable line: the plate prints the code
  // large right above it). height in viewBox units; it scales with CSS.
  function svg(text, height = 40) {
    const quiet = 10; let x = quiet, rects = "";
    for (const v of values(text)) {
      const w = W[v];
      for (let i = 0; i < w.length; i++) {
        const n = +w[i];
        if (i % 2 === 0) rects += `<rect x="${x}" y="0" width="${n}" height="${height}"/>`;
        x += n;
      }
    }
    const width = x + quiet;
    return `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="Barcode ${String(text).replace(/[<>&"]/g, "")}"><g fill="currentColor">${rects}</g></svg>`;
  }
  return { values, svg };
})();
