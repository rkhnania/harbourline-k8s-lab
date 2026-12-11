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
  // shown again after a sign-out or an ended session: restart the drawing
  resume() { if (this.scene) this.scene.attach($("#hero-stage")); else this.start(); },
};

document.addEventListener("click", e => {
  const s = e.target.closest("[data-scroll]");
  if (s) { const t = document.getElementById(s.dataset.scroll); if (t) t.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }
});
