"use strict";
/* Plimsoll Portal - theme (visual refresh, 8 Dec 2026)

   Dark harbour is the default; light is a choice, remembered per browser.
   Loaded in <head> WITHOUT defer, unlike every other script, so the saved
   theme is applied before the first paint - a deferred script would flash
   the dark page before switching. It can't be an inline script: the CSP is
   script-src 'self'. */
const THEME_KEY = "plimsoll.theme";
function savedTheme() {
  try { return localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark"; } catch { return "dark"; }
}
function applyTheme(t) {
  if (t === "light") document.documentElement.dataset.theme = "light";
  else delete document.documentElement.dataset.theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = t === "light" ? "#12324a" : "#0c1d23";
  const btn = document.querySelector('[data-action="theme"]');
  if (btn) {
    const next = t === "light" ? "dark" : "light";
    btn.setAttribute("aria-label", `Switch to ${next} mode`);
    btn.title = `Switch to ${next} mode`;
    btn.querySelector("use")?.setAttribute("href", t === "light" ? "#i-moon" : "#i-sun");
  }
}
function toggleTheme() {
  const t = savedTheme() === "light" ? "dark" : "light";
  try { localStorage.setItem(THEME_KEY, t); } catch { /* private window: this page only */ document.documentElement.dataset.theme = t; }
  applyTheme(t);
}
applyTheme(savedTheme());
document.addEventListener("DOMContentLoaded", () => applyTheme(savedTheme()));
