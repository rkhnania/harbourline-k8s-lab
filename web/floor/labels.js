"use strict";
/* The test label sheet: every location Core kept from before the layout
   import, a few empty bays of each kind, the dangerous goods bays, and every SKU. Read from the same
   API the app uses, so a label exists only for a code Core knows. */
(async () => {
  const box = document.getElementById("labels");
  try {
    // The API through api.js, so a signed-in session's token goes with it.
    const [locs, skus, stock, layout] = await Promise.all([get("/api/locations"), get("/api/skus"), get("/api/stock"),
      fetch("../data/layout.json").then(r => r.ok ? r.json() : null)]);
    const full = Object.fromEntries(((layout && layout.existing) || []).map(e => [e.code_kept, e.slot_it_occupies]));
    const held = {}; for (const l of stock.lines || []) held[l.location] = (held[l.location] || 0) + l.qty;
    const kept = locs.filter(l => !l.code.startsWith("WH01-"));
    const empty = z => locs.filter(l => l.zone === z && l.code.startsWith("WH01-") && !l.dg_class && !held[l.code]).slice(0, z === "BULK" ? 3 : 2);
    const label = (code, title, sub, cls) => `<figure class="lb ${cls}"><figcaption><b>${esc(title)}</b><span>${esc(sub)}</span></figcaption>
      <div class="lb-bc">${CODE128.svg(code, 60)}</div><code>${esc(code)}</code></figure>`;
    const bay = l => label(full[l.code] || l.code, l.code.replace(/^WH01-/, ""), `${l.dg_class ? `Dangerous goods, class ${l.dg_class}` : (ZONES[l.zone] || {}).name || l.zone} · holds ${fmt(l.capacity)}`, `z-${l.zone}`);
    box.innerHTML = `<h2>Bays in use</h2>${kept.map(bay).join("")}
      <h2>Empty bays</h2>${[...empty("BULK"), ...empty("PICK")].map(bay).join("")}
      <h2>Dangerous goods bays</h2>${locs.filter(l => l.dg_class).map(bay).join("")}
      <h2>Items</h2>${skus.map(s => label(s.sku, s.sku, s.description + (s.hazard_class ? ` · ${s.hazard_class}` : ""), "sku")).join("")}`;
    for (const s of box.querySelectorAll(".lb-bc svg")) s.style.width = `${s.viewBox.baseVal.width * 2}px`;
  } catch (e) {
    box.innerHTML = `<p>Could not load the codes: ${esc(e.message)}. Sign in to the Portal or Floor in this browser first.</p>`;
  }
})();
