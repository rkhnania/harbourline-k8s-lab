"""Regenerate the screenshots in docs/images from the real web/ files.

    make docs-images          (or: python3 web/tests/capture_docs.py)

Runs the Portal and Floor in headless Chromium against mock_backend.py - the
same stand-in for Core and Insight the UI tests use - so every picture in the
README and the guides is the app as it is in this commit, with the same lab
data, and can be rebuilt after any design change instead of going stale.

Added 17 Dec 2026, when the v3 redesign made every existing screenshot wrong.
"""
import asyncio, os, subprocess, sys, time
from datetime import date, timedelta
from pathlib import Path
from playwright.async_api import async_playwright
from PIL import Image
from made_from import STAMP, made_from

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
OUT = WEB.parent / "docs" / "images"
PORT = int(os.environ.get("PORT", "8098"))
BASE = f"http://127.0.0.1:{PORT}/"
BG = (16, 22, 27)


LABELS = {"RECV-01", "RECV-02", "A-01-01", "A-01-02", "A-02-01", "B-01-01", "B-01-02", "B-02-01", "DISP-01", "A01-R01-B01-L03", "DG-01", "DG-02",
          "HL-PAL-0001", "HL-CRT-0002", "HL-BAT-0003", "HL-FLU-0004", "HL-STR-0005"}   # shown in docs/floor-iphone-guide.md

def shrink(path):
    """Smaller files for the repo when libimagequant is installed (pip install
    imagequant) - the quantiser pngquant uses, which keeps the drums' shading
    smooth. Without it the screenshots are kept as they are."""
    try:
        import imagequant
    except ImportError:
        return
    im = Image.open(path).convert("RGBA")
    imagequant.quantize_pil_image(im, dithering_level=1.0, max_colors=256, min_quality=70, max_quality=95).save(path, optimize=True)


def strip(images, gap=24, pad=24, height=None):
    """Lay screenshots side by side on the app's own dark ground."""
    if height:
        images = [im.resize((round(im.width * height / im.height), height), Image.LANCZOS) for im in images]
    h = max(im.height for im in images)
    w = sum(im.width for im in images) + gap * (len(images) - 1) + 2 * pad
    board = Image.new("RGB", (w, h + 2 * pad), BG)
    x = pad
    for im in images:
        board.paste(im, (x, pad)); x += im.width + gap
    return board


async def portal(b):
    async def page_at(w, h, light=False, dpr=1):
        ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr, bypass_csp=True)
        init = "localStorage.setItem('plimsoll.operator','Ramsin');"
        if light: init += "localStorage.setItem('plimsoll.theme','light');"
        await ctx.add_init_script(init)
        return ctx, await ctx.new_page()

    async def open_(pg, route, *setup):
        await pg.goto(BASE + "__reset")
        for s in setup: await pg.goto(BASE + s)
        await pg.goto(BASE + "#" + route)
        await pg.wait_for_function("document.querySelector('#view').getAttribute('aria-busy')==='false'")
        await pg.wait_for_timeout(700)

    # Overview: real layout codes, an overfilled face and an empty one.
    ctx, pg = await page_at(1440, 1500)
    await open_(pg, "overview", "__realistic", "__overfill")
    await pg.screenshot(path=OUT / "portal-overview.png"); await ctx.close()

    ctx, pg = await page_at(1440, 900)
    await ctx.add_init_script("localStorage.setItem('plimsoll.stockView','cards')")
    await open_(pg, "stock", "__realistic", "__overfill")
    await pg.screenshot(path=OUT / "portal-stock.png")
    await open_(pg, "audit", "__corrupt")
    await pg.set_viewport_size({"width": 1440, "height": 944}); await pg.wait_for_timeout(300)
    await pg.screenshot(path=OUT / "portal-audit-out-of-balance.png"); await ctx.close()

    # New order, one line short of stock.
    ctx, pg = await page_at(1440, 900)
    await open_(pg, "outbound", "__realistic"); await pg.click("[data-create=order]"); await pg.wait_for_selector("#modal.create[open]")
    await pg.fill("[name=who]", "Blue Gum Hardware"); await pg.fill("[name=when]", "2027-01-15")
    for i, (sku, qty) in enumerate((("HL-PAL-0001", 20), ("HL-STR-0005", 120))):
        if i: await pg.click("[data-cr=add]")
        await pg.locator(".cr-line select").nth(i).select_option(sku); await pg.locator(".cr-line input").nth(i).fill(str(qty))
    await pg.evaluate("document.activeElement.blur()"); await pg.wait_for_timeout(300)
    await pg.screenshot(path=OUT / "portal-new-order.png"); await ctx.close()

    ctx, pg = await page_at(1440, 900)
    await open_(pg, "stock", "__realistic"); await pg.click("[data-stocktab=products]"); await pg.evaluate("document.activeElement.blur()"); await pg.wait_for_timeout(400)
    await pg.screenshot(path=OUT / "portal-products.png"); await ctx.close()

    ctx, pg = await page_at(1440, 900)
    await open_(pg, "stock", "__realistic", "__corrections"); await pg.click("[data-stocktab=corrections]"); await pg.evaluate("document.activeElement.blur()"); await pg.wait_for_timeout(400)
    await pg.screenshot(path=OUT / "portal-corrections.png"); await ctx.close()

    # Light mode on a laptop, and an iPad in portrait.
    ctx, pg = await page_at(1440, 900, light=True)
    await open_(pg, "overview", "__realistic")
    await pg.screenshot(path="/tmp/_light.png"); await ctx.close()
    ctx, pg = await page_at(834, 1194, dpr=2)
    await open_(pg, "overview", "__realistic")
    await pg.screenshot(path="/tmp/_ipad.png"); await ctx.close()
    strip([Image.open("/tmp/_light.png").convert("RGB"), Image.open("/tmp/_ipad.png").convert("RGB")], height=900) \
        .resize((1704, 697), Image.LANCZOS).save(OUT / "portal-dark-and-tablet.png")

    # Phone: the top of the Overview, the pick faces, and Stock.
    shots = []
    ctx, pg = await page_at(390, 844, dpr=2)
    await open_(pg, "overview", "__realistic", "__overfill")
    await pg.screenshot(path="/tmp/_p1.png")
    y = await pg.evaluate("document.querySelector('.ov-faces').getBoundingClientRect().top + scrollY - 72")
    await pg.evaluate(f"scrollTo(0,{y})"); await pg.wait_for_timeout(300)
    await pg.screenshot(path="/tmp/_p2.png")
    await open_(pg, "stock", "__realistic")
    await pg.screenshot(path="/tmp/_p3.png"); await ctx.close()
    shots = [Image.open(f"/tmp/_p{i}.png").convert("RGB") for i in (1, 2, 3)]
    strip(shots, height=844).save(OUT / "portal-phone.png")


async def floor(b, p):
    G = OUT / "floor-guide"
    ctx = await b.new_context(**p.devices["iPhone 13"])
    pg = await ctx.new_page()
    async def shot(name):              # iPhone 13 is 3x; 2x is sharp in the guide and half the size
        await pg.wait_for_timeout(700); await pg.screenshot(path=G / f"{name}.png")
        im = Image.open(G / f"{name}.png"); im.resize((780, round(im.height * 780 / im.width)), Image.LANCZOS).save(G / f"{name}.png")
    async def scan(code): await pg.fill("#scan-in", code); await pg.press("#scan-in", "Enter"); await pg.wait_for_timeout(250)

    async def morning():                # what the public demo starts with (cloudflare/floor-demo/src/worker.js)
        await pg.goto(BASE + "__reset")
        for line, qty in ((1, 120), (2, 60)):
            await pg.request.post(BASE + "api/receipts/RCV-5001/receive", data={"line_no": line, "qty": qty, "actor": "seed"})
        for who, due, *lines in (("Blue Gum Hardware", 0, ("HL-CRT-0002", 30)), ("Coastal Supplies", 3, ("HL-STR-0005", 60), ("HL-BAT-0003", 10))):
            await pg.request.post(BASE + "api/orders", data={"customer": who, "due_on": (date.today() + timedelta(days=due)).isoformat(), "lines": [{"sku": s, "qty": q} for s, q in lines]})
    await morning()
    await pg.goto(BASE + "floor/"); await pg.wait_for_selector("#name-in")
    await shot("1-name")
    await pg.fill("#name-in", "Ramsin"); await pg.click('[data-form="name"] button')
    await pg.wait_for_selector('[data-act="mode-putaway"]'); await shot("2-home")
    await pg.click('[data-act="mode-putaway"]'); await shot("3-tasks")
    await pg.locator(".f-task", has_text="HL-STR-0005").click(); await shot("4-scan-bay")
    await pg.fill("#scan-in", "RECV-01"); await shot("5-enter-button")
    await pg.click(".f-go"); await shot("6-scan-item")
    await scan("HL-STR-0005"); await shot("7-where-to")
    await scan("B-02-01"); await shot("8-load-line")
    await pg.click('[data-act="commit"]'); await pg.wait_for_selector(".f-done"); await shot("9-done")
    await pg.click('[data-act="home"]'); await scan("A-01-02")
    await pg.fill("#qty-in", "100"); await pg.click(".f-chip >> text=B-01-02"); await shot("10-refused")
    # Picking an order, from a fresh morning, as the guide says.
    await morning(); await pg.goto(BASE + "floor/"); await pg.click('[data-act="mode-pick"]'); await pg.wait_for_selector(".fp-order"); await shot("12-pick-list")
    await pg.locator(".fp-order", has_text="ORD-7001").click(); await shot("13-pick-bay"); await scan("A-01-01"); await scan("HL-PAL-0001"); await shot("14-pick-take")
    await pg.click("#fp-take"); await pg.wait_for_selector(".fp-ok"); await scan("B-01-01"); await scan("HL-PAL-0001")
    for _ in range(6): await pg.click('[data-act="pick-minus"]')
    await pg.click(".fp-check"); await shot("15-pick-fewer"); await pg.click("#fp-take"); await pg.wait_for_selector(".fp-ok")
    while not await pg.locator(".f-done").count():
        t = await pg.evaluate("F.s.stops[F.s.i]"); await scan(t["code"]); await scan(t["sku"]); await pg.click("#fp-take"); await pg.wait_for_timeout(600)
    await shot("16-pick-done")
    await pg.goto(BASE + "floor/"); await pg.click('[data-act="mode-move"]')
    await scan("WH01-DG-01"); await scan("A-02-01"); await shot("11-dangerous-goods")
    await ctx.close()

    # The test labels, off the app's own label sheet: one picture each.
    L = OUT / "floor-labels"; L.mkdir(exist_ok=True)
    ctx = await b.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
    pg = await ctx.new_page(); await pg.goto(BASE + "floor/labels.html"); await pg.wait_for_selector(".lb"); await pg.evaluate("document.fonts.ready")
    for fig in await pg.locator(".lb").all():
        name = await fig.locator("b").inner_text()
        if name in LABELS: await fig.screenshot(path=L / f"{name}.png", omit_background=True); LABELS.discard(name)
    if LABELS: sys.exit(f"the label sheet has no {sorted(LABELS)}: docs/floor-iphone-guide.md shows them")
    await ctx.close()


async def main():
    (OUT / "floor-guide").mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([sys.executable, str(HERE / "mock_backend.py"), str(WEB), str(PORT)])
    try:
        time.sleep(1.2)
        async with async_playwright() as p:
            b = await p.chromium.launch(env={**os.environ, "LANGUAGE": "en_AU", "LANG": "en_AU.UTF-8"})
            await portal(b)
            await floor(b, p)
            await b.close()
    finally:
        proc.terminate()
    # The Floor strip in docs/portal.md: home, picking, the load line.
    G = OUT / "floor-guide"
    strip([Image.open(G / f"{n}.png").convert("RGB") for n in ("2-home", "14-pick-take", "8-load-line")], height=1100) \
        .save(OUT / "floor-strip.png")
    for f in [OUT / "floor-strip.png"] + list(OUT.glob("portal-*.png")) + list((OUT / "floor-guide").glob("[0-9]*.png")) + list((OUT / "floor-labels").glob("*.png")):
        shrink(f)
    STAMP.write_text(made_from())
    print(f"docs/images updated from {WEB}")

asyncio.run(main())
