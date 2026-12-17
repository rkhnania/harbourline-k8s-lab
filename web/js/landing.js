"use strict";
/* Plimsoll Portal - the front page (11 Dec 2026)

   What anyone sees before signing in (the #gate). Its picture is the real
   building: the approved layout drawn by the Map's own scene (buildMap in
   views/map.js), slowly orbiting, no stock and no API calls - signed out,
   Core would refuse them anyway. Without WebGL, or with the layout file
   missing, a still image of the same scene is shown instead (CSS).

   The scene draws only while the front page is up; signing in stops it.
*/
const landing = {
  started: false,
  async start() {
    if (this.started) return;
    this.started = true;
    this.drums();
    const host = $("#hero-stage");
    if (!host) return;
    try {
      await loadScript("vendor/three/three.min.js"); await loadScript("vendor/three/OrbitControls.js");
      await document.fonts.load('700 100px "Barlow Semi Condensed"').catch(() => {});
      const probe = document.createElement("canvas");
      if (!(probe.getContext("webgl") || probe.getContext("experimental-webgl"))) throw new Error("no WebGL");
      const scene = buildMap(await mapLayout(), { auto: true, view: "hero", active: () => gate.on });
      scene.attach(host);
      scene.paint({});
      host.classList.add("live");
      this.scene = scene;
    } catch {
      host.classList.add("still");          // the picture as an image
      this.started = false;                 // try again next time the page is shown
    }
  },
  // The three states a bay can be in, drawn as the Portal and Floor draw them
  // (js/art.js). An illustration with fixed numbers - no API call signed out.
  drums() {
    const el = $("#ld-drums");
    if (!el || el.childElementCount) return;
    const card = (st, code, what, svg, chip, tag, line) => `<figure class="ld-drum st-${st}">
      <div class="art drum">${svg}<span class="pct" style="top:${chip}%">${what}</span>${tag ? `<span class="tag">${tag}</span>` : ""}</div>
      <figcaption><b>${code}</b><span>${line}</span></figcaption></figure>`;
    const ok = drumSvg(0.62, "ok"), low = drumSvg(0.12, "low"), over = loadDrumSvg(120, 100, 200);
    el.innerHTML = ART_DEFS
      + card("ok", "Stocked", "62%", ok.svg, Math.round(ok.top * 100), "", "Green: nothing to do.")
      + card("low", "Running low", "12%", low.svg, Math.round(low.top * 100), "", "Orange: refill it from bulk.")
      + card("over", "Over the line", "110%", over.svg, 14, "Over", "Red: refused before anything is lifted.");
  },
  // shown again after a sign-out or an ended session: restart the drawing
  resume() { if (this.scene) this.scene.attach($("#hero-stage")); else this.start(); },
};

document.addEventListener("click", e => {
  const s = e.target.closest("[data-scroll]");
  if (s) { const t = document.getElementById(s.dataset.scroll); if (t) t.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }
});
