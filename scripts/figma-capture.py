"""Freeze the real Plimsoll Portal into self-contained HTML for Figma's html_to_figma.

For each breakpoint: render every view in headless Chromium against the mock
Core/Insight (same data shapes as production), then serialise the DOM with
- only the @media rules that matched at that viewport, unwrapped (so the
  layout no longer depends on the importer's own window size),
- vh/vw replaced by per-frame custom properties,
- SVG <use> sprite references inlined,
- open dialogs pinned to their measured position over a scrim.
One HTML document per breakpoint, one .figma-frame per screen.

    make figma-capture        -> web/tests/shots/figma/plimsoll-<size>.html

Then POST each file to a submit URL from the Figma MCP tool html_to_figma
(cssSelector=.figma-frame); each frame lands on the canvas as its own frame.
The Figma file built this way on 3 Dec 2026 is linked from the README.

Why freeze rather than screenshot: the result in Figma is editable layers -
text, auto-sized boxes, vector icons - so the UI uplift can be designed on top
of the real screens rather than redrawn from pictures of them. Why the mock
backend: deterministic data, no cluster, no credentials, and the same response
shapes the Portal's own UI tests already pin.
"""
import asyncio, base64, json, re, subprocess, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 8097
BASE = f"http://127.0.0.1:{PORT}/"
OUT = ROOT / "web" / "tests" / "shots" / "figma"
BPS = {"desktop": (1440, 900), "tablet": (834, 1112), "phone": (390, 844)}
SCREENS = [  # (frame name, route, setup action, signed in?)
    ("Sign in", "overview", None, False),
    ("Overview", "overview", None, True),
    ("Stock", "stock", None, True),
    ("Inbound", "inbound", None, True),
    ("Outbound", "outbound", None, True),
    ("Ledger", "ledger", None, True),
    ("Audit", "audit", None, True),
    ("Move stock dialog", "stock", '[data-action="move"]', True),
    ("Account dialog", "overview", "#operator", True),
    ("Search", "overview", "#find", True),
    ("SKU panel", "stock", "[data-skupanel]", True),
    ("Overview - over capacity", "overview", None, True, ["GET __overfill"]),
    ("Inbound - putaway", "inbound", None, True, ['POST api/receipts/RCV-5001/receive {"line_no": 1, "qty": 300}']),
]

def b64(o): return base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")
JWT = f'{b64({"alg":"none"})}.{b64({"preferred_username":"ramsin","azp":"plimsoll-portal","realm_access":{"roles":["admin","manager","supervisor","operator"]}})}.sig'
OIDC = 'window.PLIMSOLL_OIDC = {issuer: "http://kc.test/realms/plimsoll", clientId: "plimsoll-portal"};'
TOKENS = ("sessionStorage.setItem('plimsoll.tokens', JSON.stringify({access_token: %s, refresh_token: 'r', "
          "id_token: 'i', expires_at: Date.now() + 864e5}));" % json.dumps(JWT))

FLATTEN_CSS = """() => {
  const out = [];
  const walk = rules => { for (const r of rules) {
    if (r instanceof CSSMediaRule) { if (matchMedia(r.conditionText || r.media.mediaText).matches) walk(r.cssRules); }
    else out.push(r.cssText);
  } };
  for (const sh of document.styleSheets) walk(sh.cssRules);
  return out.join("\\n");
}"""

SERIALISE = """() => {
  for (const use of [...document.querySelectorAll('svg use')]) {
    const id = (use.getAttribute('href') || use.getAttribute('xlink:href') || '').slice(1);
    const sym = document.getElementById(id); if (!sym) continue;
    const svg = use.closest('svg');
    if (sym.getAttribute('viewBox')) svg.setAttribute('viewBox', sym.getAttribute('viewBox'));
    svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    use.outerHTML = sym.innerHTML;
  }
  const dlg = document.querySelector('dialog[open]');
  let scrim = '';
  if (dlg) {
    const r = dlg.getBoundingClientRect();
    dlg.setAttribute('style', `inset:auto;position:absolute;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;margin:0;max-width:none;max-height:none;z-index:60`);
    scrim = '<div style="position:absolute;inset:0;background:rgba(6,17,29,.55);z-index:59"></div>';
  }
  document.querySelectorAll('script, #toasts > *').forEach(e => e.remove());
  const sprite = [...document.body.children].find(e => e.tagName === 'svg' && e.querySelector('symbol'));
  if (sprite) sprite.remove();
  document.querySelectorAll('[aria-busy]').forEach(e => e.setAttribute('aria-busy', 'false'));
  return { html: document.body.innerHTML + scrim, bodyClass: document.body.className,
           height: Math.max(innerHeight, document.documentElement.scrollHeight), dialog: !!dlg };
}"""

async def main():
    proc = subprocess.Popen([sys.executable, str(ROOT / "web/tests/mock_backend.py"), str(ROOT / "web"), str(PORT)])
    time.sleep(1); OUT.mkdir(parents=True, exist_ok=True)
    try:
        async with async_playwright() as pw:
            b = await pw.chromium.launch()
            for bp, (w, h) in BPS.items():
                css, frames = None, []
                for name, route, action, signed, *pre in SCREENS:
                    ctx = await b.new_context(viewport={"width": w, "height": h}, bypass_csp=True)
                    await ctx.add_init_script(OIDC + (TOKENS if signed else ""))
                    page = await ctx.new_page()
                    await page.goto(BASE + "__reset")
                    # Optional state to set up first (mock backend only): a legacy
                    # overfilled face, or a receipt waiting to be put away.
                    for step in (pre[0] if pre else []):
                        verb, path, *body = step.split(" ", 2)
                        if verb == "GET": await page.request.get(BASE + path)
                        else: await page.request.post(BASE + path, data=json.loads(body[0]))
                    await page.goto(BASE + f"#{route}")
                    await page.wait_for_timeout(900)
                    if action:
                        await page.locator(action + ':visible').first.click(timeout=8000)
                        await page.wait_for_selector("dialog[open]", timeout=8000); await page.wait_for_timeout(400)
                        await page.evaluate("document.activeElement && document.activeElement.blur()")
                    if css is None:
                        css = await page.evaluate(FLATTEN_CSS)
                    snap = await page.evaluate(SERIALISE)
                    fh = h if snap["dialog"] else snap["height"]
                    label = f"{bp.capitalize()} · {name}"
                    frames.append(f'<section class="figma-frame {snap["bodyClass"].replace("gated", "f-gated")}" '
                                  f'data-name="{label}" aria-label="{label}" '
                                  f'style="--vh:{fh}px;--vw:{w}px;width:{w}px;height:{fh}px">{snap["html"]}</section>')
                    await ctx.close()
                css = re.sub(r"\b100d?vh\b", "var(--vh,900px)", css)
                css = re.sub(r"\b100vw\b", "var(--vw,1440px)", css)
                css = css.replace("body.gated", ".f-gated")
                css = re.sub(r"(^|[\s,}])body(?=[\s{.:,\[])", r"\1.figma-frame", css)   # body rules -> each frame
                doc = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Plimsoll · {bp}</title>'
                       f'<style>{css}\n'
                       f'html,body{{margin:0;background:#dfe5ec}}'
                       f'.figma-frame{{position:relative;overflow:hidden;transform:translateZ(0);margin:0 0 80px;display:block}}'
                       f'</style></head><body>{"".join(frames)}</body></html>')
                (OUT / f"plimsoll-{bp}.html").write_text(doc)
                print(bp, len(frames), "frames", f"{len(doc)//1024} KB")
            await b.close()
    finally:
        proc.kill()

asyncio.run(main())
