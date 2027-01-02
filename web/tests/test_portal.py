"""Plimsoll Portal UI checks.

Runs the real web/index.html in headless Chromium against mock_backend.py, a
stand-in for Core and Insight that mirrors their response shapes, their 409
refusal bodies and Flask's RFC 1123 date format. No cluster, no database.

    python web/tests/test_portal.py          # from the repo root
    SHOTS=/tmp/shots python web/tests/...    # also save screenshots

Covers navigation states and deep links, receive / move / pick / dispatch,
client-side validation, the audit turning OUT-OF-BALANCE, dark mode, and no
horizontal overflow on any view at tablet and phone widths.
"""
import asyncio, os, socket, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
PORT = int(os.environ.get("PORT", "8099"))
BASE = f"http://127.0.0.1:{PORT}/"
SHOTS = os.environ.get("SHOTS")

async def snap(page, name, full_page=False):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        await page.screenshot(path=f"{SHOTS}/{name}.png", full_page=full_page)
ROUTES=["overview","map","stock","inbound","outbound","ledger","audit"]
problems=[]; log=[]
def ok(c,msg):
    (log if c else problems).append(("PASS " if c else "FAIL ")+msg)

async def watch(page,tag,allow=()):
    # allow: console text a test provokes on purpose (the 401 the gate test
    # returns is logged by Chromium as a failed resource) - nothing else.
    page.on("console", lambda m: m.type=="error" and not any(a in m.text for a in allow)
            and problems.append(f"FAIL [{tag}] console: {m.text}"))
    page.on("pageerror", lambda e: problems.append(f"FAIL [{tag}] pageerror: {e}"))

async def overflow(page): return await page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


# ------------------------------------------------- the Assistant (24 Dec): optional, read-only, same figures
async def assistant_suite(b, p):
    from urllib.parse import quote
    import json as js
    say = lambda **k: "__assist?" + "&".join(f"{n}={quote(js.dumps(v))}" for n, v in k.items())
    async def fresh(tag, allow=(), url="#overview", ready=True, **opts):
        ctx = await b.new_context(**{"viewport": {"width": 1440, "height": 900}, **opts})   # NOT bypass_csp: the real policy
        page = await ctx.new_page(); await watch(page, tag, allow)
        await page.goto(BASE + url); await page.wait_for_selector(".as-entry" if ready else ".suggest .sg"); return ctx, page
    text = lambda page, sel: page.locator(sel).last.inner_text()
    async def reset(page): await page.goto(BASE + "__reset"); await page.goto(BASE + "__realistic")

    ctx, page = await fresh("assistant"); await reset(page); await page.goto(BASE + "#overview"); await page.wait_for_selector(".as-entry")
    ok(await page.locator(".suggest .sg").count() > 1 and " ".join((await page.inner_text(".suggest h2")).split()) == "Plim Assistant", "assistant: the question box joins the suggestions, it does not replace them")
    await page.fill(".as-entry input", "half a ques"); await page.evaluate("renderView({ quiet: true })"); await page.wait_for_timeout(400)
    ok(await page.input_value(".as-entry input") == "half a ques", "assistant: a refresh keeps what someone is typing")
    await page.click(".as-entry [data-as-q='What is running low?']"); await page.wait_for_selector("#assistant .as-src")
    rows = [" ".join(x.split()) for x in await page.locator("#assistant .as-t tbody tr").all_inner_texts()]
    ok("3 of 5 pick faces" in await text(page, ".as-a p") and rows[0].endswith("0 of 200 600") and rows[1] == "B-01-01 HL-PAL-0001 36 of 200 240", f"assistant: figures are the warehouse's own ({rows[1]})")
    ok((await text(page, ".as-src")).startswith("From stock and locations, read at "), "assistant: says where the figures came from, and when")
    ok(await page.evaluate("document.activeElement.closest('.as-foot') !== null"), "assistant: the cursor waits in the follow-up box")
    ok(await page.locator(".find-bar").is_hidden() and await overflow(page) <= 0, "assistant: the panel covers no half of the search bar")
    await page.keyboard.type("Which orders are late?"); await page.keyboard.press("Enter"); await page.locator("#assistant .as-src").nth(1).wait_for()
    asked = (await (await ctx.request.get(BASE + "__assist")).json())["asked"]
    ok(asked[1]["conversation"] == "c1" and asked[0]["id"] != asked[1]["id"], "assistant: a follow-up belongs to the same conversation")
    ok("no send-by date: 1" in await text(page, ".as-a p") and "Send by" in await text(page, "#assistant .as-t thead"), "assistant: an order without a date is said to have none, not called late or on time")

    # Plim (28 Dec): the star in the rail opens and closes the panel, and says which it is.
    star = page.locator(".as-nav"); ok(await star.get_attribute("aria-expanded") == "true" and (await star.inner_text()).strip() == "Plim Assistant", "plim: the star in the rail has a name, and says the panel is open")
    await star.click(); await page.wait_for_selector(".as-nav[aria-expanded=false]"); ok(await page.locator("#assistant").is_hidden() and await star.get_attribute("aria-expanded") == "false" and await page.evaluate("document.activeElement.classList.contains('as-nav')"), "plim: it closes the panel and keeps the focus")
    await star.click(); ok(await page.locator("#assistant").is_visible() and await page.locator(".as-q").count() == 2, "plim: and opens it again, conversation and all")
    # Looking it up: the fill never passes the load line (49% down the mark), at any moment.
    held = []; await page.route("**/assist/ask", lambda r: held.append(r)); await page.fill(".as-foot input", "Where is there room?"); await page.keyboard.press("Enter"); await page.wait_for_selector(".plim-think")
    tops = await page.evaluate("""() => { const f = document.querySelectorAll(".plim-think .plim-mark")[1], a = f.getAnimations()[0]; a.pause();
      return [...Array(25).keys()].map(i => { a.currentTime = i * 100; return parseFloat(getComputedStyle(f).clipPath.slice(6)); }); }""")
    ok(min(tops) == 49 and max(tops) == 97, f"plim: while it looks it fills, and stops at the line ({min(tops)}..{max(tops)}% from the top)")
    await page.emulate_media(reduced_motion="reduce"); ok(await page.evaluate("document.querySelectorAll('.plim-think .plim-mark')[1].getAnimations().length") == 0, "plim: still, for people who ask for less motion")
    await page.emulate_media(reduced_motion="no-preference"); await held[0].fulfill(json={"conversation": "c1", "text": "ok"}); await page.locator(".plim-think").wait_for(state="detached"); await page.unroute("**/assist/ask")

    # What an answer contains is text, whatever it looks like.
    await page.goto(BASE + say(say="<img src=x onerror=alert(1)> **HL-CRT-0002** <a href=//evil>go</a>")); await page.goto(BASE + "#overview"); await page.wait_for_selector(".as-entry")
    await page.fill(".as-entry input", "What is running low?"); await page.keyboard.press("Enter"); await page.wait_for_selector("#assistant .as-src")
    ok(await page.locator("#assistant .as-a img, #assistant .as-a a").count() == 0 and "<img" in await text(page, ".as-a p"), "assistant: markup in an answer is shown as text, never run")

    # Several lookups: the first table shows, the others wait behind a button, named.
    await page.evaluate("""() => { const t = (about, code) => ({ about, columns: ["Location", "Zone", "Units"], rows: [[code, "PICK", 28]], total: 1 });
      assistant.turns = [{ id: "x", question: "q", answer: { text: "a", tables: [t("", "B-01-01"), t("HL-PAL-0001", "WH01-DS-02"), t("HL-STR-0005", "B-02-01")],
        sources: ["stock and locations", "stock and open orders"], read_at: new Date().toISOString() } }]; assistant.paint(); }""")
    ok(await page.locator("#assistant .as-t").count() == 1 and "Show 2 more tables" in await page.inner_text("#assistant .as-a"), "assistant: one table under an answer, the others behind a button")
    ok((await text(page, ".as-src")).startswith("From stock, locations and open orders, read at"), "assistant: sources named once each")
    await page.click("#assistant [data-as-more]"); ok(await page.locator("#assistant .as-t").count() == 3 and await page.locator(".as-about").all_inner_texts() == ["HL-PAL-0001", "HL-STR-0005"], "assistant: and each says what it is about")
    await snap(page, "assistant-tables")

    # A movement, with the longest codes there are: columns apart, on the panel and on a phone.
    for w in (1440, 390):
        await page.set_viewport_size({"width": w, "height": 900})
        await page.evaluate("""() => { assistant.turns = [{ id: "x", question: "q", answer: { text: "a", sources: ["the ledger"], read_at: new Date().toISOString(), tables: [{ about: "",
          columns: ["Type", "When", "Item", "Units", "From", "To"], total: 1, rows: [["PUTAWAY", "8 days ago", "HL-PAL-0001", 200, "WH01-A01-R01-B01-L03", "WH01-B04-R02-B07-L03"]] }] } }]; assistant.paint(); }""")
        gaps, wide, lines = await page.evaluate("""() => { const text = c => { const r = document.createRange(); r.selectNodeContents(c); return r.getBoundingClientRect(); };
          const c = [...document.querySelectorAll("#assistant .as-t tbody td")].map(text), log = document.querySelector("#assistant .as-log");
          const word = document.createRange(); word.selectNodeContents(document.querySelector("#assistant .as-t tbody td").firstChild);
          return [c.slice(1).map((r, i) => Math.round(r.left - c[i].right)), log.scrollWidth - log.clientWidth, word.getClientRects().length]; }""")
        ok(min(gaps) >= 8 and wide <= 0 and lines == 1 and "8 days ago" in await page.inner_text("#assistant .as-t td"), f"assistant: a movement's columns stay apart at {w}px, and say when ({gaps}, {wide})")
        await snap(page, f"assistant-movement-{w}")
    await page.set_viewport_size({"width": 1440, "height": 900})

    # Earlier conversations: reopened, and deleted only on the second click.
    await page.click("[data-as-do=past]"); await page.wait_for_selector(".as-conv li"); n = await page.locator(".as-conv li").count()
    await page.locator("[data-as-forget]").first.click(); ok(await page.locator(".as-conv li").count() == n == 2, "assistant: deleting a conversation asks first")
    await page.click(".as-sure"); await page.locator(".as-conv li").nth(1).wait_for(state="detached")
    await page.click(".as-conv .open"); await page.wait_for_selector(".as-q"); ok(await page.locator(".as-q").count() == 2, "assistant: an earlier conversation opens whole")
    await page.keyboard.press("Escape"); ok(await page.locator("#assistant").is_hidden(), "assistant: Escape closes the panel")

    # The search bar: questions go to the Assistant, names still find things.
    await page.keyboard.press("Control+k"); await page.locator(".pal-item").first.wait_for(); await page.fill("#pal-q", "HL-CRT"); ok("HL-CRT-0002" in await page.locator(".pal-item").first.inner_text(), "assistant: a code in the search bar still finds the item first")
    await page.fill("#pal-q", "Where is there room?"); ok("Ask Plim" in await page.locator(".pal-item").first.inner_text(), "assistant: a question in the search bar offers the assistant first")
    await page.goto(BASE + say(say=None)); await page.goto(BASE + "#overview"); await page.wait_for_selector(".as-entry"); await page.keyboard.press("Control+k"); await page.fill("#pal-q", "Where is there room?"); await page.keyboard.press("Enter")
    await page.wait_for_selector("#assistant .as-src"); ok("Bulk storage" in await page.inner_text("#assistant .as-t"), "assistant: and Enter asks it")
    await ctx.close()

    # It fails: one sentence, the rest of the page untouched, and a retry.
    ctx, page = await fresh("assistant-fail", allow=("status of 503", "status of 502", "ERR_FAILED"))
    await page.goto(BASE + say(fail=[{"error": "The assistant is not available right now. The rest of Plimsoll works as usual."}, 503])); await page.goto(BASE + "#overview"); await page.wait_for_selector(".as-entry")
    await page.click(".as-entry [data-as-q]"); await page.wait_for_selector("[data-as-again]"); ok("not available right now" in await text(page, ".as-a p") and await page.locator(".kpi").count() == 4, "assistant: a failure is one sentence, and the page still works")
    await ctx.request.get(BASE + say(fail=None, asked=[]))
    await page.route("**/assist/ask", lambda r: r.abort()); await page.click("[data-as-again]"); await page.wait_for_selector("[data-as-again]")
    first = await page.evaluate("assistant.turns[0].id"); await page.unroute("**/assist/ask"); await page.click("[data-as-again]"); await page.wait_for_selector("#assistant .as-src")
    asked = (await (await ctx.request.get(BASE + "__assist")).json())["asked"]; ok([a["id"] for a in asked] == [first], "assistant: a retry after a lost connection is the same question, so it is paid for once")
    await page.goto(BASE + say(off=True)); await ctx.close()
    ctx, page = await fresh("assistant-off", allow=("status of 502",), ready=False); await page.wait_for_timeout(300)
    ok("Suggestions" in await page.inner_text(".suggest h2") and await page.locator(".as-entry").count() == 0 and "Find a SKU, location" in await page.inner_text(".find-bar"), "assistant: without the service, every page is as it was before it")
    ok(await page.locator(".as-nav").is_hidden() and await page.locator(".plim-mark:visible").count() == 0 and "#i-sparkle" in await page.inner_html(".find-bar"), "plim: no star anywhere when there is no assistant")
    await page.keyboard.press("Control+k"); await page.locator(".pal-item").first.wait_for(); await page.fill("#pal-q", "where is the carton"); ok(await page.locator(".pal-item").count() == 0, "assistant: and the search bar offers no assistant")
    await page.goto(BASE + "__reset"); await ctx.close()

    # iPhone and iPad.
    for tag, device in (("phone", p.devices["iPhone 13"]), ("ipad", p.devices["iPad Pro 11"])):
        ctx, page = await fresh(f"assistant-{tag}", **device); await reset(page); await page.goto(BASE + "#overview"); await page.wait_for_selector(".as-entry")
        await page.locator(".as-entry [data-as-q='What is running low?']").tap(); await page.wait_for_selector("#assistant .as-src"); await page.wait_for_timeout(200)
        box = await page.locator("#assistant").bounding_box(); vw = page.viewport_size["width"]
        ok(await overflow(page) <= 0 and (box["width"] == vw if tag == "phone" else box["width"] < vw), f"assistant {tag}: fits ({box['width']:.0f} of {vw}px)")
        small = await page.evaluate("[...document.querySelectorAll('#assistant button')].filter(e=>e.getBoundingClientRect().height<36&&!e.matches('.as-more')).length"); ok(small == 0, f"assistant {tag}: buttons are big enough to tap")
        ok(await page.evaluate("document.activeElement.tagName") != "INPUT", f"assistant {tag}: the keyboard does not cover the answer")
        head = await page.evaluate("""() => { const r = s => document.querySelector("#assistant " + s).getBoundingClientRect(), n = r(".plim-lock"), w = r(".plim-word"), a = r(".plim-name > span:last-child"), k = r(".as-head button");
          return { gap: Math.round(k.left - n.right), word: Math.round(w.width), apart: Math.round(a.left - w.right) }; }""")
        ok(head["gap"] >= 8 and head["word"] > 40 and head["apart"] > 2, f"plim {tag}: the whole name fits beside the buttons ({head})")
        ok(await page.locator(".as-nav").is_visible() == (tag == "ipad"), f"plim {tag}: the star is in the rail on a tablet, not in the phone's bar")
        await snap(page, f"assistant-{tag}"); await page.locator("[data-as-do=close]").tap(); ok(await page.locator("#assistant").is_hidden(), f"assistant {tag}: closes")
        await ctx.close()


# ------------------------------------------------- UI uplift (5 Dec): trends, pick faces, search
async def uplift_suite(b):
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900})
    await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "uplift", allow=("status of 500",))
    await page.goto(BASE + "__reset"); await page.goto(BASE + "#overview")
    await page.wait_for_selector("#trend svg path")

    # Trend: the ledger's shape, not a flat line.
    pts = await page.evaluate("document.querySelector('#trend svg > path').getAttribute('d').split('L').length")
    ok(pts == 14, f"trend: 14 daily points by default ({pts})")
    ok(await page.locator(".spark svg path").count() == 1, "trend: on-hand sparkline in the KPI card")
    foot = await page.inner_text(".kpi .k-spark")
    # Mock history: receipts 12, 9 and 7 days ago; dispatches 5, 3 and 2 days
    # ago (200 + 60 + 150). "Last 7 days" is today and the six before it.
    ok("0 in · −410 out" in foot and "+0" not in foot, f"trend: KPI shows the last 7 days in/out ({foot.splitlines()[0]})")
    await page.click('[data-trend="30"]')
    pts = await page.evaluate("document.querySelector('#trend svg > path').getAttribute('d').split('L').length")
    # The mock ledger begins 20 days ago, so the 30-day line has 21 points - the
    # days before are no record at all, not zero stock (marked "Ledger begins").
    ok(pts == 21 and "Ledger begins" in await page.inner_text("#trend"), f"trend: 30d toggle redraws from the ledger's first day ({pts})")
    await page.click(".trend-table summary")
    ok(await page.locator(".trend-table tbody tr").count() == 30, "trend: table view carries every day")
    box = await page.locator("#trend").bounding_box()
    await page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] / 2)
    ok(await page.is_visible("#trend .tt") and "On hand" in await page.inner_text("#trend .tt"), "trend: hover shows the day's numbers")
    await page.mouse.move(5, 5)
    await page.focus("#trend"); await page.keyboard.press("ArrowLeft")
    ok(await page.is_visible("#trend .tt"), "trend: arrow keys read the chart without a mouse")
    await snap(page, "uplift-overview", full_page=True)

    # Pick faces: lowest first, replenish proposes the right move.
    codes = [await x.inner_text() for x in await page.locator(".low .l-top .mono").all()]
    ok(codes == ["B-01-01", "B-02-01", "B-01-02"], f"pick faces: lowest fill first ({codes})")
    ok("No bulk stock" in await page.inner_text(".low li:nth-child(2)"), "pick faces: no replenish button without a bulk source")
    await page.click('.low [data-action="move"]'); await page.wait_for_selector("dialog#modal[open]")
    ok(await page.input_value('dialog#modal select[name="to"]') == "B-01-01", "replenish: destination is the pick face")
    ok(await page.input_value('dialog#modal input[name="qty"]') == "164", "replenish: quantity fills the face without overfilling (200 - 36)")
    ok("A-01-01" in await page.inner_text("dialog#modal .facts"), "replenish: source is the bulk location holding the most")
    await page.click("#modal-ok"); await page.wait_for_function("!document.querySelector('#modal').open")
    await page.wait_for_timeout(500)
    ok("100%" in await page.inner_text(".low"), "replenish: the face is full afterwards")
    full = page.locator(".low li", has_text="100%")
    ok(await full.count() == 1 and "Full" in await full.inner_text() and await full.locator('[data-action="move"]').count() == 0, "replenish: and a full face offers no refill")

    # Activity feed: a SKU is a way into Stock.
    await page.locator('.feed a[data-find]').first.click(); await page.wait_for_selector("#stock-q")
    q = await page.input_value("#stock-q")
    ok(q.startswith("HL-") and q in await page.inner_text("#rows"), f"feed: SKU link opens Stock filtered to it ({q})")

    # Global search.
    await page.keyboard.press("Control+k"); await page.wait_for_selector("#palette[open] .pal-item")
    ok(await page.evaluate("document.activeElement.id") == "pal-q", "search: Ctrl+K opens it with focus in the box")
    await page.keyboard.type("ord-7001"); await page.wait_for_timeout(100)
    ok("ORD-7001" in await page.inner_text('.pal-item[aria-selected="true"]'), "search: an order id ranks first")
    await page.keyboard.press("Enter"); await page.wait_for_selector('article[data-doc="ORD-7001"].flash')
    ok(page.url.endswith("#outbound"), "search: Enter opens the order in Outbound, highlighted")
    await page.goto(BASE + "#overview"); await page.wait_for_selector("#trend svg")
    await page.keyboard.press("/"); await page.wait_for_selector("#palette[open]")
    await page.keyboard.type("bulk"); await page.wait_for_timeout(100)
    groups = await page.locator(".pal-group").all_inner_texts()
    ok([g.upper() for g in groups] == ["LOCATIONS"], f"search: '/' opens it; 'bulk' finds locations only ({groups})")
    await page.keyboard.type(" zzz"); await page.wait_for_timeout(100)
    ok("Nothing matches" in await page.inner_text("#pal-list"), "search: says so when nothing matches")
    await page.keyboard.press("Escape"); await page.wait_for_function("!document.querySelector('#palette').open")
    ok(True, "search: Escape closes it")
    await ctx.close()

    # Insight's daily report down: the Overview still loads.
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900})
    page = await ctx.new_page(); await watch(page, "uplift-degraded", allow=("status of 500",))
    await page.route("**/reports/daily*", lambda r: r.fulfill(status=500, json={"error": "boom"}))
    await page.goto(BASE + "#overview"); await page.wait_for_selector(".kpis")
    await page.wait_for_timeout(500)
    ok("Trend unavailable" in await page.inner_text("#view") and await page.locator(".low li").count() == 3,
       "trend: Overview still loads when the daily report fails")
    # ... and its suggestions down: said in the box, not "nothing to suggest".
    await page.route("**/reports/suggestions", lambda r: r.fulfill(status=500, json={"error": "boom"}))
    await page.reload(); await page.wait_for_selector(".suggest .sg")
    ok("not available" in await page.locator(".suggest").inner_text() and await page.locator(".low li").count() == 3,
       "suggestions: the box says they are unavailable, and the rest of the Overview is there")
    await ctx.close()

    # Phone: search is an icon, the chart fits, nothing scrolls sideways.
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 390, "height": 844}, device_scale_factor=2)
    page = await ctx.new_page(); await watch(page, "uplift-phone")
    await page.goto(BASE + "#overview"); await page.wait_for_selector("#trend svg")
    ok(await overflow(page) <= 0, "uplift: no horizontal overflow at 390px")
    w = await page.evaluate("document.querySelector('#trend svg').getAttribute('width')")
    ok(int(w) <= 360, f"uplift: chart drawn at the phone's width ({w}px)")
    fb = await page.locator("#find").bounding_box()
    ok(fb and fb["width"] <= 44, "uplift: search collapses to an icon on a phone")
    await snap(page, "uplift-overview-phone", full_page=True)
    await page.click("#find"); await page.wait_for_selector("#palette[open] .pal-item")
    ok(await overflow(page) <= 0, "search: fits a phone")
    await ctx.close()


# ------------------------------------------- slice 2 (5 Dec): SKU panel, pick plans, ledger
# ------------------------------------------- New order, New delivery (30 Dec): work gets in through the Portal
async def create_suite(b):
    """Orders and deliveries made on the screen, not by a seed file. The mock
    answers with Core's own checks (api/plimsoll/documents.py)."""
    from datetime import date, timedelta
    day = lambda n: (date.today() + timedelta(days=n)).isoformat()
    async def fresh(tag, url, allow=(), theme="dark", **opts):
        ctx = await b.new_context(**{"viewport": {"width": 1440, "height": 900}, **opts})   # NOT bypass_csp: the real policy
        await ctx.add_init_script("try { localStorage.setItem('plimsoll.operator', 'Ramsin'); localStorage.setItem('plimsoll.theme', '%s') } catch (e) {}" % theme)
        page = await ctx.new_page(); await watch(page, tag, allow)
        await page.goto(BASE + "__reset"); await page.goto(BASE + "__realistic"); await page.goto(BASE + url); await page.wait_for_selector("[data-create]"); return ctx, page
    async def line(page, n, sku, qty):
        at = page.locator(".cr-line").nth(n); await at.locator("select").select_option(sku); await at.locator("input").fill(str(qty)); return at.locator(".cr-hint")
    orders = lambda page: page.evaluate("fetch('/api/orders').then(r => r.json()).then(l => l.map(o => o.id))")

    # A delivery: who, when, what.
    ctx, page = await fresh("create", "#inbound"); sent = []
    page.on("request", lambda r: r.method == "POST" and sent.append((r.url, r.headers.get("idempotency-key"), r.post_data_json)))
    await page.click("[data-create=delivery]"); await page.wait_for_selector("#modal.create[open]")
    ok(await page.evaluate("document.activeElement.name") == "who" and await page.locator(".cr-x").is_hidden(), "create: the cursor waits at the carrier, and the only line cannot be removed")
    await page.click("#modal-ok"); ok(await page.locator("#modal").is_visible() and not sent, "create: an empty form is not sent")
    await page.fill("[name=who]", "Toll"); await page.fill("[name=when]", day(0)); hint = await line(page, 0, "HL-BAT-0003", 40)
    ok("class 9 bay" in await hint.inner_text(), "create: dangerous goods say which bay they go to")
    await page.click("[data-cr=add]"); ok(await page.evaluate("document.activeElement.name") == "sku", "create: a new line takes the cursor")
    dup = await line(page, 1, "HL-BAT-0003", 5); await page.click("#modal-ok")
    ok("already on the list" in await dup.inner_text() and not sent, "create: the same product twice is stopped in the form")
    await line(page, 1, "HL-CRT-0002", 60); ok(await page.inner_text("#cr-total") == "2 products, 100 units", "create: the form keeps the total")
    await page.click("[data-cr=add]"); await line(page, 2, "HL-STR-0005", 7); await page.locator(".cr-x").nth(2).click()
    ok(await page.locator(".cr-line").count() == 2 and await page.evaluate("!!document.activeElement.closest('.cr-line')") and await page.inner_text("#cr-total") == "2 products, 100 units", "create: a removed line is gone from the total, and the cursor stays in the list")
    await page.click("#modal-ok"); await page.wait_for_selector(".toast")
    ok(sent[0][2]["expected_on"] == day(0) and [(x["sku"], x["qty"]) for x in sent[0][2]["lines"]] == [("HL-BAT-0003", 40), ("HL-CRT-0002", 60)] and sent[0][1], "create: what was typed is what is sent, with a key")
    ok("RCV-5003 created" in await page.inner_text(".toast"), "create: Plimsoll gives the delivery its number")
    await page.wait_for_selector("[data-doc='RCV-5003']"); view = await page.inner_text("#view")
    ok(view.index("RCV-5003") < view.index("RCV-5001") and "expected " in view, "create: the delivery is on Inbound at once, the one due first on top")

    # An order: a shortage is said, not refused.
    await page.goto(BASE + "#outbound"); await page.click("[data-create=order]"); await page.wait_for_selector("#modal.create[open]")
    free = await line(page, 0, "HL-CRT-0002", 1); n = int((await free.inner_text()).split()[0].replace(",", "")); await page.locator(".cr-qty input").fill(str(n + 25))
    ok("25 will wait for stock" in await free.inner_text() and await free.evaluate("e => e.classList.contains('warn')"), "create: more than is free is a warning with the difference")
    await page.fill("[name=who]", "Blue Gum Hardware"); await page.fill("[name=when]", day(-2))
    await page.press("[name=who]", "Enter"); await page.wait_for_selector(".toast >> text=ORD-7002 created")
    ok("ORD-7002" in await orders(page), "create: Enter sends the form, and the order is made anyway")
    await page.wait_for_selector(".due-late"); ok((await page.inner_text(".due-late")).startswith("Late, send by "), "create: past its send-by date it says so, in words and in red")
    await page.goto(BASE + "#overview"); await page.wait_for_selector(".suggest .sg"); await page.locator("#view >> text=ORD-7002").first.wait_for(state="attached")
    ok("late, send by" in (await page.inner_text("#view")).lower(), "create: Overview puts the late order in the work to do")

    # One form is one order, whatever the network or the finger does.
    await page.goto(BASE + "#outbound"); await page.click("[data-create=order]"); await page.wait_for_selector("#modal.create[open]"); await page.fill("[name=who]", "Once Only"); await line(page, 0, "HL-STR-0005", 3)
    before = len(await orders(page)); sent.clear()
    await page.evaluate("() => { const b = document.querySelector('#modal-ok'); b.click(); b.click(); }"); await page.wait_for_selector("#modal:not([open])", state="attached"); await page.wait_for_timeout(300)
    ok(len(await orders(page)) == before + 1, f"create: a double press makes one order ({len(sent)} sent)")
    await ctx.close()
    ctx, page = await fresh("create-lost", "#outbound", allow=("ERR_", "Failed to load")); keys = []
    await page.click("[data-create=order]"); await page.wait_for_selector("#modal.create[open]"); await page.fill("[name=who]", "Lost Line"); await line(page, 0, "HL-STR-0005", 3)
    async def lose(route):   # Core made it; the answer never came back
        if route.request.method != "POST": return await route.fallback()
        keys.append(route.request.headers["idempotency-key"]); await route.fetch(); await route.abort()
    await page.route("**/api/orders", lose); before = len(await orders(page)); await page.click("#modal-ok"); await page.wait_for_selector(".modal-error:not([hidden])")
    ok(await page.input_value("[name=who]") == "Lost Line" and await page.is_enabled("#modal-ok"), "create: a lost connection is said in the form, and nothing typed is lost")
    await page.unroute("**/api/orders"); page.on("request", lambda r: r.method == "POST" and keys.append(r.headers["idempotency-key"])); await page.click("#modal-ok"); await page.wait_for_selector(".toast")
    ok(len(set(keys)) == 1 and len(keys) == 2 and len(await orders(page)) == before + 1, "create: sent again after that, it is still one order")
    await ctx.close()

    # Who may: supervisors and above. Core refuses the rest; the button is not offered.
    for role, may in (("operator", False), ("supervisor", True), ("admin", True)):
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}); page = await ctx.new_page(); await watch(page, f"create-{role}"); await page.goto(BASE + "#outbound"); await page.wait_for_selector("[data-create]")
        await page.evaluate("r => { auth.user = () => ({ name: 'sam', role: r }); renderView({ quiet: true }); }", role); await page.wait_for_timeout(500)
        ok((await page.locator("[data-create]").count() > 0) == may, f"create: {role} {'sees' if may else 'does not see'} New order"); await ctx.close()

    # Every screen he has, both themes, a full form.
    for w, h, scheme in ((2560, 1300, "light"), (1440, 900, "dark"), (834, 1112, "light"), (390, 740, "dark"), (390, 740, "light")):
        ctx, page = await fresh(f"create-{w}-{scheme}", "#outbound", viewport={"width": w, "height": h}, theme=scheme)
        await page.click("[data-create=order]"); await page.wait_for_selector("#modal.create[open]"); await line(page, 0, "HL-BAT-0003", 99999)
        for i in (1, 2): await page.click("[data-cr=add]"); await line(page, i, ("HL-PAL-0001", "HL-CRT-0002")[i - 1], 10)
        await page.locator("#modal-ok").scroll_into_view_if_needed(); box = await page.locator("#modal-ok").bounding_box(); wide = await page.evaluate("(() => { const m = document.querySelector('#modal'); return m.scrollWidth - m.clientWidth; })()")
        ok(await overflow(page) <= 0 and wide <= 0 and box["y"] + box["height"] <= h and box["x"] >= 0 and box["x"] + box["width"] <= w, f"create: the form fits {w}x{h} {scheme}, its button in reach"); await snap(page, f"create-{w}-{scheme}"); await ctx.close()


# ------------------------------------------- products, and taking work back (30 Dec)
async def products_suite(b):
    async def fresh(tag, url, wait, allow=(), theme="dark", **opts):
        ctx = await b.new_context(**{"viewport": {"width": 1440, "height": 900}, **opts})
        await ctx.add_init_script("try { localStorage.setItem('plimsoll.operator', 'Ramsin'); localStorage.setItem('plimsoll.theme', '%s') } catch (e) {}" % theme)
        page = await ctx.new_page(); await watch(page, tag, allow)
        await page.goto(BASE + "__reset"); await page.goto(BASE + "__realistic"); await page.goto(BASE + url); await page.wait_for_selector(wait); return ctx, page
    F = "#modal [name=%s]"
    row = lambda page, sku: page.locator(f"#rows tr[data-doc='{sku}']")

    ctx, page = await fresh("products", "#stock", "[data-stocktab]", allow=("status of 409",)); sent = []
    page.on("request", lambda r: r.method == "POST" and sent.append((r.url.split("/api/")[-1], r.headers.get("idempotency-key"), r.post_data_json)))
    ok(await page.locator(".view-seg").is_visible(), "products: Stock still opens on what is on hand")
    await page.click("[data-stocktab=products]"); ok(await page.locator("#rows tbody tr").count() == 5 and await page.evaluate("document.activeElement.dataset.stocktab") == "products", "products: the second tab lists every product, stock or not")
    ok("Class 9 bays only" in await row(page, "HL-BAT-0003").inner_text(), "products: the list says where dangerous goods go")
    await page.fill("#product-q", "tape"); ok("No product matches" in await page.inner_text("#rows"), "products: a search with no hits says so"); await page.fill("#product-q", "")

    await page.click(".cr-new"); await page.wait_for_selector("#modal.product[open]"); await page.click("#modal-ok")
    ok(await page.locator("#modal").is_visible() and not sent, "products: an empty form is not sent")
    await page.fill(F % "description", "Packing tape, clear 48mm")
    for code, says in (("hl-crt-0002", "already Carton"), ("a b", "Letters, numbers and dashes")):
        await page.fill(F % "sku", code); await page.click("#modal-ok"); ok(says in await page.inner_text("#pr-code-hint") and not sent, f"products: {code!r} is stopped in the form, with the reason")
    await page.fill(F % "sku", "hl-tap-0006"); await page.select_option(F % "uom", "ROLL")
    await page.select_option(F % "hazard_class", "UN3480"); ok("Class 9" in await page.inner_text("#pr-dg-hint") and "WH01-DG-01" in await page.inner_text("#pr-dg-hint"), "products: marking dangerous goods names the bay")
    await page.select_option(F % "hazard_class", ""); await page.press(F % "description", "Enter"); await page.wait_for_selector(".toast >> text=HL-TAP-0006 added")
    ok(sent[0][0] == "skus" and sent[0][1] and sent[0][2]["sku"] == "HL-TAP-0006" and sent[0][2]["uom"] == "ROLL" and sent[0][2]["hazard_class"] is None, "products: the code goes in capitals, with a key")
    await row(page, "HL-TAP-0006").wait_for(); ok("Roll" in await row(page, "HL-TAP-0006").inner_text(), "products: it is on the list at once")
    await page.goto(BASE + "#inbound"); await page.click("[data-create=delivery]"); await page.wait_for_selector("#modal.create[open]")
    ok(await page.locator(".cr-line option[value='HL-TAP-0006']").count() == 1, "products: and can be ordered in straight away"); await page.click("[data-cancel]")

    await page.goto(BASE + "#stock"); await page.click("[data-stocktab=products]"); await row(page, "HL-BAT-0003").locator("[data-product]").click(); await page.wait_for_selector("#modal.product[open]")
    ok(await page.locator(F % "hazard_class").is_disabled() and "90 are in the warehouse" in await page.inner_text("#pr-dg-hint") and await page.get_attribute(F % "sku", "readonly") is not None, "products: with stock, the dangerous goods marking is fixed and says why; the code always is")
    sent.clear(); await page.fill(F % "description", "Lithium cells"); await page.click("#modal-ok"); await page.wait_for_selector(".toast >> text=HL-BAT-0003 saved")
    ok(sent[0][0] == "skus/HL-BAT-0003" and sent[0][2]["hazard_class"] == "UN3480" and "Lithium cells" in await row(page, "HL-BAT-0003").inner_text(), "products: a new name is saved, and the marking kept")

    # Cancel an order nobody has started. It has to look like a button: as plain text it was not found (30 Dec).
    for theme in ("dark", "light"):
        await page.evaluate("t => { if (t === 'light') document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme; }", theme); await page.goto(BASE + "#outbound"); await page.wait_for_selector(".doc-cancel"); await page.wait_for_timeout(300)
        edge = await page.evaluate("(() => { const s = getComputedStyle(document.querySelector('.doc-cancel')); return [parseFloat(s.borderTopWidth), Number((s.borderTopColor.match(/[\\d.]+/g) || [])[3] ?? 1)]; })()")
        ok(edge[0] >= 1 and edge[1] >= .3, f"cancel: the button has an outline you can see, {theme} {edge}")
    await page.evaluate("() => { delete document.documentElement.dataset.theme; }")
    await page.goto(BASE + "#outbound"); await page.wait_for_selector("[data-cancel-doc=order]"); sent.clear()
    await page.click("[data-cancel-doc=order]"); await page.wait_for_selector("#modal[open]")
    ok([(await x.inner_text()).strip() for x in await page.locator("#modal footer .btn").all()] == ["Keep order", "Cancel order"], "cancel: the two buttons cannot be mistaken for each other")
    await page.click("#modal [data-cancel]"); ok(not sent, "cancel: Keep order changes nothing")
    await page.click("[data-cancel-doc=order]"); await page.fill(F % "why", "Entered twice"); await page.click("#modal-ok"); await page.wait_for_selector("[data-outtab=cancelled]")
    ok(sent[0][0] == "orders/ORD-7001/cancel" and sent[0][2]["why"] == "Entered twice" and "No open orders" in await page.inner_text("#view"), "cancel: the order leaves the work")
    await page.click("[data-outtab=cancelled]"); card = await page.inner_text(".doc-off")
    ok("ORD-7001" in card and "Entered twice" in card and "by Ramsin" in card, "cancel: it stays on record, with who and why")
    ok(await page.locator('.nav-btn[data-route="outbound"] .count').first.is_hidden(), "cancel: the menu no longer counts it")
    await page.goto(BASE + "#overview"); await page.wait_for_selector(".suggest .sg"); ok("ORD-7001" not in await page.inner_text("#view"), "cancel: nor do the Overview's tasks and suggestions")
    await page.keyboard.press("Control+k"); await page.keyboard.type("ORD-7001"); await page.wait_for_timeout(500); await page.keyboard.press("Enter"); await page.wait_for_selector(".doc-off"); ok(True, "cancel: search still finds it, under Cancelled")

    await page.goto(BASE + "__reset"); await page.goto(BASE + "#outbound"); await page.wait_for_selector("[data-cancel-doc=order]"); await page.locator("[data-action=pick]").first.click()
    await page.wait_for_selector(".doc-v3 .pill >> text=Picking"); ok(await page.locator("[data-cancel-doc=order]").count() == 0, "cancel: not offered once something has been picked")

    # A delivery: the same, until something has been received.
    await page.goto(BASE + "#inbound"); await page.wait_for_selector("[data-cancel-doc=delivery]"); n = await page.locator("[data-cancel-doc=delivery]").count()
    await page.locator("[data-doc='RCV-5001'] [data-action=receive]").first.click(); await page.wait_for_selector(".putaway")
    ok(await page.locator("[data-doc='RCV-5001'] [data-cancel-doc]").count() == 0 and await page.locator("[data-cancel-doc=delivery]").count() == n - 1, "cancel: not offered once something has been received")
    await page.click("[data-doc='RCV-5002'] [data-cancel-doc]"); await page.click("#modal-ok"); await page.wait_for_selector(".doc-off")
    ok((await page.locator("#view article").last.get_attribute("data-doc")) == "RCV-5002", "cancel: a cancelled delivery goes to the bottom")
    await ctx.close()

    # Someone else started it a second ago: Core refuses, and the question says so.
    ctx, page = await fresh("cancel-late", "#outbound", "[data-cancel-doc]", allow=("status of 409",)); await page.click("[data-cancel-doc=order]"); await page.wait_for_selector("#modal[open]")
    await page.evaluate("fetch('/api/orders/ORD-7001/pick', {method: 'POST', body: JSON.stringify({line_no: 1, qty: 1, actor: 'x'})})"); await page.click("#modal-ok"); await page.wait_for_selector(".modal-error:not([hidden])")
    ok("can't be cancelled" in await page.inner_text(".modal-error"), "cancel: picked by someone else meanwhile, it says why not"); await ctx.close()

    # Who may.
    for role, may in (("operator", False), ("supervisor", True)):
        ctx, page = await fresh(f"products-{role}", "#stock", "[data-stocktab]"); await page.evaluate("r => { auth.user = () => ({ name: 'sam', role: r }); ui.stockTab = 'products'; renderView({ quiet: true }); }", role); await page.wait_for_timeout(500)
        a = await page.locator("[data-product]").count() > 0; await page.evaluate("location.hash = '#outbound'"); await page.wait_for_selector(".doc-v3"); await page.evaluate("renderView({ quiet: true })"); await page.wait_for_timeout(400)
        ok(a == may and (await page.locator("[data-cancel-doc]").count() > 0) == may, f"products: {role} {'can' if may else 'cannot'} add, edit or cancel"); await ctx.close()

    # Every screen he has, both themes.
    for w, h, theme in ((2560, 1300, "dark"), (1440, 900, "light"), (834, 1112, "dark"), (390, 740, "light"), (390, 740, "dark")):
        ctx, page = await fresh(f"products-{w}-{theme}", "#stock", "[data-stocktab]", theme=theme, viewport={"width": w, "height": h}); bad = []
        async def fits(name):
            await page.wait_for_timeout(350)   # the sheet slides in; measure it at rest
            wide = await page.evaluate("(() => { const m = document.querySelector('#modal'); return m && m.open ? m.scrollWidth - m.clientWidth : 0; })()")
            if await overflow(page) > 0 or wide > 0: bad.append(name)
            if await page.locator("#modal[open]").count():
                box = await page.locator("#modal-ok").bounding_box()
                if box["y"] + box["height"] > h or box["x"] + box["width"] > w: bad.append(name + " button")
            await snap(page, f"products-{name}-{w}-{theme}")
        await page.click("[data-stocktab=products]"); await fits("list"); await page.locator("[data-product='HL-BAT-0003']").click(); await page.wait_for_selector("#modal[open]"); await fits("edit"); await page.click("[data-cancel]")
        await page.goto(BASE + "#outbound"); await page.click("[data-cancel-doc]"); await page.wait_for_selector("#modal[open]"); await fits("cancel"); await page.click("#modal-ok"); await page.click("[data-outtab=cancelled]"); await fits("cancelled")
        ok(not bad, f"products: list, form and cancel fit {w}x{h} {theme} {bad or ''}"); await ctx.close()


# ------------------------------------------- stock corrections (2 Jan 2027): reported, approved, then real
async def corrections_suite(b):
    async def fresh(tag, *setup, url="#stock", wait="[data-correct]", allow=(), theme="dark", who="Ramsin", role=None, **opts):
        ctx = await b.new_context(**{"viewport": {"width": 1440, "height": 900}, **opts})
        await ctx.add_init_script("try { localStorage.setItem('plimsoll.operator', '%s'); localStorage.setItem('plimsoll.theme', '%s'); localStorage.setItem('plimsoll.stockView', 'table') } catch (e) {}" % (who, theme))
        page = await ctx.new_page(); await watch(page, tag, allow)
        for s in setup: await page.goto(BASE + s)
        await page.goto(BASE + url); await page.wait_for_selector(wait)
        if role: await page.evaluate("([n, r]) => { auth.user = () => ({ name: n, role: r }); renderView({ quiet: true }); return refreshMeta(); }", [who, role]); await page.wait_for_timeout(500)
        return ctx, page
    NEW = ("__reset", "__realistic")
    async def open_(page, sku="HL-PAL-0001", loc="A-01-01"): await page.click(f"[data-correct='{sku}'][data-loc='{loc}']"); await page.wait_for_selector("#modal.create[open]")
    F = "#modal [name=%s]"
    async def count(page, n, why="DAMAGED"): await page.fill(F % "counted", str(n)); await page.select_option(F % "reason", why)
    hint = lambda page: page.inner_text("#co-hint")
    at = lambda page, sku, loc: page.evaluate("([s, l]) => fetch('/api/stock').then(r => r.json()).then(d => (d.lines.find(x => x.sku === s && x.location === l) || {}).qty)", [sku, loc])

    # A small one, by a supervisor: reported and approved in one go.
    ctx, page = await fresh("corrections", *NEW); sent = []
    page.on("request", lambda r: r.method == "POST" and sent.append((r.url.split("/api/")[-1], r.headers.get("idempotency-key"), r.post_data_json)))
    await open_(page); await page.click("#modal-ok"); ok(not sent and "240" in await page.inner_text(".co-said"), "corrections: the form says what Plimsoll has, and an empty one is not sent")
    await count(page, 240); await page.click("#modal-ok"); ok(not sent and "Nothing to correct" in await hint(page), "corrections: the same figure is nothing to correct")
    await count(page, 228, "OTHER"); await page.click("#modal-ok"); ok(not sent, "corrections: 'something else' needs a note")
    await page.select_option(F % "reason", "DAMAGED"); ok("12 fewer" in await hint(page) and await page.inner_text("#modal-ok") == "Correct it now", "corrections: a small one can be corrected at once, and the button says so")
    await page.fill(F % "note", "Forklift hit the stack"); await page.press(F % "note", "Enter"); await page.wait_for_selector(".toast >> text=A-01-01 corrected")
    ok(sent[0][0] == "corrections" and sent[0][1] and sent[0][2]["said"] == 240 and sent[0][2]["counted"] == 228 and sent[0][2]["approve"] is True and await at(page, "HL-PAL-0001", "A-01-01") == 228, "corrections: what was counted is what is sent, with a key, and the figure changes")
    await page.goto(BASE + "#ledger"); await page.wait_for_selector("#rows tbody tr"); first = " ".join((await page.locator("#rows tbody tr").first.inner_text()).split())
    ok("Damaged" in first and "Correction" in first and "\u221212" in first and "Customer" not in first, f"corrections: the ledger says what happened, and not that a customer got them ({first[:90]})")

    # A big one: sent for approval, and not by me.
    await page.goto(BASE + "#stock"); await page.wait_for_selector("[data-correct]"); sent.clear(); await open_(page, "HL-CRT-0002", "A-01-02"); await count(page, 540, "MISSING")
    ok("second supervisor" in await hint(page) and await page.inner_text("#modal-ok") == "Send for approval", "corrections: a big one changes the button and says why")
    await page.click("#modal-ok"); await page.wait_for_selector(".co-card"); card = page.locator(".co-card").first
    ok(await at(page, "HL-CRT-0002", "A-01-02") == 600 and "600 \u2192 540" in await card.inner_text() and sent[0][2]["approve"] is False, "corrections: it waits, and the stock has not changed")
    ok(await card.locator("[data-decide=approve]").is_disabled() and "another supervisor" in await card.inner_text(), "corrections: whoever reported a big one cannot press Approve, and is told why")
    ok(await page.locator('.nav-btn[data-route="stock"] .count').first.inner_text() == "1", "corrections: the menu counts what is waiting")
    await ctx.close()

    # Small ones add up over the day.
    ctx, page = await fresh("corrections-day", *NEW); await open_(page); await count(page, 210); await page.click("#modal-ok"); await page.wait_for_selector(".toast >> text=corrected"); await page.wait_for_timeout(500)
    await open_(page); await count(page, 185); ok("30 corrected today" in await hint(page) and await page.inner_text("#modal-ok") == "Send for approval", f"corrections: 30 and then 25 is 55 in a day ({await hint(page)})"); await ctx.close()

    # Another supervisor approves, or refuses with a reason. The Overview brings them here.
    ctx, page = await fresh("corrections-second", *NEW, "__corrections", url="#overview", wait=".queue", who="jo", role="supervisor")
    ok(await page.locator(".queue [data-go-tab=corrections]").count() == 2, "corrections: the Overview lists both for another supervisor"); await page.locator(".queue [data-go-tab=corrections]").first.click(); await page.wait_for_selector(".co-card")
    ok(await page.locator("[data-decide=approve]:not([disabled])").count() == 2, "corrections: and opens them, both open to approval")
    await page.click("[data-doc=COR-2] [data-decide=approve]"); await page.wait_for_selector(".toast >> text=A-01-02 corrected"); ok(await at(page, "HL-CRT-0002", "A-01-02") == 540, "corrections: approved by a second supervisor, the figure changes")
    await page.click("[data-doc=COR-3] [data-decide=refuse]"); await page.fill(F % "why", "Count it again"); await page.click("#modal-ok"); await page.wait_for_selector(".toast >> text=refused"); await page.wait_for_timeout(400)
    text = await page.inner_text("[data-doc=COR-3]"); ok(await at(page, "HL-PAL-0001", "A-01-01") == 240 and "Count it again" in text and "stays 240" in text, "corrections: refused, nothing changes, and the reason is kept")
    ok("Nothing waiting" in await page.inner_text("#view") and await page.locator('.nav-btn[data-route="stock"] .count').first.is_hidden(), "corrections: then nothing is waiting, here or in the menu")
    await page.goto(BASE + "#overview"); await page.wait_for_selector("[data-find]"); await page.locator("[data-find]").first.click(); await page.wait_for_selector("#stock-q"); ok(True, "corrections: 'show in Stock' opens what is on hand, whichever tab was last used"); await ctx.close()

    # An operator reports and does not decide.
    ctx, page = await fresh("corrections-operator", *NEW, "__corrections", who="sam", role="operator"); await page.click("[data-stocktab=corrections]"); await page.wait_for_selector(".co-card")
    ok(await page.locator("[data-decide]").count() == 0 and await page.locator('.nav-btn[data-route="stock"] .count').first.is_hidden(), "corrections: an operator sees them, without buttons or a count to clear")
    await page.click("[data-stocktab=hand]"); await open_(page, "HL-STR-0005", "B-02-01"); await count(page, 47); ok(await page.inner_text("#modal-ok") == "Send for approval", "corrections: an operator's report goes for approval, however small"); await ctx.close()

    # Somebody else was first; somebody moved the stock.
    ctx, page = await fresh("corrections-late", *NEW, "__corrections", allow=("status of 409",), who="jo", role="supervisor"); await page.click("[data-stocktab=corrections]"); await page.wait_for_selector(".co-card")
    await page.evaluate("fetch('/api/corrections/COR-3/refuse', {method: 'POST', body: JSON.stringify({actor: 'user/al'})})"); await page.wait_for_timeout(200); await page.click("[data-doc=COR-3] [data-decide=approve]"); await page.wait_for_selector(".toast >> text=already approved or refused")
    ok(await at(page, "HL-PAL-0001", "A-01-01") == 240, "corrections: decided by someone else a moment ago, it says so and changes nothing")
    await page.click("[data-stocktab=hand]"); await open_(page, "HL-STR-0005", "B-02-01"); await page.evaluate("fetch('/api/putaway', {method: 'POST', body: JSON.stringify({sku: 'HL-STR-0005', from: 'B-02-01', to: 'A-01-01', qty: 5, actor: 'x'})})"); await count(page, 40); await page.click("#modal-ok"); await page.wait_for_selector(".modal-error:not([hidden])")
    ok("count again" in await page.inner_text(".modal-error"), "corrections: stock moved while counting: count again"); await ctx.close()

    # Each product's own limit.
    ctx, page = await fresh("corrections-limit", *NEW); await page.click("[data-stocktab=products]"); await page.click("[data-product=HL-BAT-0003]"); await page.wait_for_selector("#modal[open]"); ok(await page.input_value(F % "second_from") == "50", "corrections: a product starts at 50")
    await page.fill(F % "second_from", "10"); await page.click("#modal-ok"); await page.wait_for_selector(".toast >> text=saved"); await page.click("[data-stocktab=hand]"); await open_(page, "HL-BAT-0003", "WH01-DG-01"); await count(page, 80); ok("10 or more" in await hint(page), "corrections: and keeps its own limit"); await ctx.close()

    # Every screen he has, both themes.
    for w, h, theme in ((2560, 1300, "dark"), (1440, 900, "light"), (834, 1112, "dark"), (390, 740, "light"), (390, 740, "dark")):
        ctx, page = await fresh(f"corrections-{w}-{theme}", *NEW, "__corrections", theme=theme, viewport={"width": w, "height": h}); bad = []
        async def fits(name):
            await page.wait_for_timeout(350)
            wide = await page.evaluate("(() => { const m = document.querySelector('#modal'); return m && m.open ? m.scrollWidth - m.clientWidth : 0; })()")
            if await overflow(page) > 0 or wide > 0: bad.append(name)
            if await page.locator("#modal[open]").count():
                box = await page.locator("#modal-ok").bounding_box()
                if box["y"] + box["height"] > h or box["x"] + box["width"] > w: bad.append(name + " button")
            await snap(page, f"corrections-{name}-{w}-{theme}")
        await fits("table"); await open_(page); await count(page, 180); await fits("form"); await page.click("[data-cancel]")
        await page.click("[data-view=cards], [data-sview=cards]"); await fits("cards"); await page.click("[data-stocktab=corrections]"); await fits("list"); await page.locator("[data-decide=refuse]").first.click(); await page.wait_for_selector("#modal[open]"); await fits("refuse")
        ok(not bad, f"corrections: table, cards, form, list and refuse fit {w}x{h} {theme} {bad or ''}"); await ctx.close()


async def slice2_suite(b):
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900}, accept_downloads=True)
    await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "slice2")
    await page.goto(BASE + "__reset"); await page.goto(BASE + "#stock"); await page.wait_for_selector("#stock-q")

    # SKU panel
    await page.locator('[data-skupanel="HL-PAL-0001"]').first.click()
    await page.wait_for_selector("#drawer[open] #sku-trend svg")
    txt = await page.inner_text("#drawer")
    ok("276" in txt and "2 locations" in txt, "sku panel: total and locations")
    ok(await page.locator("#drawer .dr-moves li").count() >= 3, "sku panel: recent movements for this SKU only")
    await snap(page, "slice2-sku-panel")
    await page.click("#drawer [data-ledger-sku]"); await page.wait_for_selector("#ledger-q")
    ok(await page.input_value("#ledger-q") == "HL-PAL-0001" and await page.get_attribute('[data-range="all"]', "aria-selected") == "true",
       "sku panel: full history opens the ledger, all time, filtered to the SKU")
    await page.goto(BASE + "#stock"); await page.wait_for_selector("#stock-q")
    await page.locator('[data-skupanel="HL-CRT-0002"]').first.click(); await page.wait_for_selector("#drawer[open] .dr-locs")
    await page.locator('#drawer [data-action="move"]').first.click(); await page.wait_for_selector("dialog#modal[open]")
    ok(not await page.evaluate("document.querySelector('#drawer').open"), "sku panel: Move hands over to the move dialog")
    await page.keyboard.press("Escape")

    # Pick plans: Core's rule - pick face first, then the smallest bulk holding.
    await page.goto(BASE + "#outbound"); await page.wait_for_selector('article[data-doc="ORD-7001"] .plan')
    plans = [" ".join(t.split()) for t in await page.locator('article[data-doc="ORD-7001"] .plan').all_inner_texts()]
    ok(plans[0] == "Pick from B-01-01 ×36 A-01-01 ×12", f"pick plan: face first, then bulk ({plans[0]!r})")
    ok(plans[1] == "Pick from B-01-02 ×80", f"pick plan: second line from its own face ({plans[1]!r})")
    short = await page.evaluate("""() => views.outbound.plan(
        [{id:'A',created_at:'Mon, 01 Dec 2026 00:00:00 GMT',lines:[{line_no:1,sku:'X',qty:10,qty_picked:0}]},
         {id:'B',created_at:'Tue, 02 Dec 2026 00:00:00 GMT',lines:[{line_no:1,sku:'X',qty:10,qty_picked:0}]}],
        {lines:[{sku:'X',location:'P',zone:'PICK',qty:6},{sku:'X',location:'K',zone:'BULK',qty:8}]})""")
    ok(short["A#1"]["short"] == 0 and short["B#1"]["short"] == 6 and short["B#1"]["from"] == [{"loc": "K", "qty": 4}],
       "pick plan: oldest order first; a later order shows its shortfall instead of double-counting")
    await snap(page, "slice2-outbound")

    # Ledger: period, export
    await page.goto(BASE + "#ledger"); await page.wait_for_selector("#rows tbody tr")
    # The SKU panel left the ledger searching HL-PAL-0001 over all time: start clean.
    await page.fill("#ledger-q", ""); await page.click('[data-range="30"]'); await page.wait_for_timeout(400)
    n30 = await page.locator("#rows tbody tr").count()
    await page.click('[data-range="7"]'); await page.wait_for_timeout(400)
    n7 = await page.locator("#rows tbody tr").count()
    await page.click('[data-range="1"]'); await page.wait_for_timeout(400)
    ok(n30 == 18 and n7 == 6 and "No movements match" in await page.inner_text("#rows"),
       f"ledger: 30d / 7d / today come from Core's since filter ({n30}/{n7}/0)")
    await page.click('[data-range="all"]'); await page.wait_for_timeout(400)
    await page.click('[data-reason="DISPATCH"]')
    async with page.expect_download() as dl:
        await page.click('[data-action="export"]')
    import csv
    f = await (await dl.value).path(); raw = list(csv.reader(open(f, encoding="utf-8-sig", newline="")))
    ok(raw[0][:4] == ["id", "occurred_at", "reason", "sku"] and len(raw) == 4 and all(r[2] == "DISPATCH" for r in raw[1:]),
       f"ledger: CSV export honours period and type ({len(raw) - 1} rows)")
    ok(all(int(r[6]) == -int(r[5]) for r in raw[1:]), "ledger: CSV signed quantity is negative for dispatch")
    ok(await page.evaluate("csvCell('=SUM(A1)')") == '"=SUM(A1)"', "ledger: CSV neutralises spreadsheet formulas")
    await ctx.close()

    # Phone: the panel is a bottom sheet that fits.
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 390, "height": 844}, device_scale_factor=2)
    page = await ctx.new_page(); await watch(page, "slice2-phone")
    await page.goto(BASE + "#stock"); await page.wait_for_selector("#stock-q")
    await page.locator('[data-skupanel]').first.click(); await page.wait_for_selector("#drawer[open] .dr-locs")
    w = await page.evaluate("document.querySelector('#drawer').getBoundingClientRect().width")
    ok(w <= 390 and await overflow(page) <= 0, f"sku panel: phone bottom sheet fits ({w}px)")
    await snap(page, "slice2-sku-panel-phone")
    await ctx.close()


# ----------------------------------------------- CSP (5 Dec): the production policy, enforced
async def csp_suite(b):
    """Every other suite bypasses CSP, because Playwright's wait_for_function
    evaluates strings in the page and script-src 'self' rightly forbids that.
    This one runs the real policy (mock_backend serves web/nginx.conf's) over
    every view and dialog, and fails on any violation."""
    LISTEN = "document.addEventListener('securitypolicyviolation', e => (window.__csp ||= []).push(e.violatedDirective + ' ' + (e.blockedURI || e.sample)))"
    ctx = await b.new_context(viewport={"width": 1440, "height": 900})
    await ctx.add_init_script(LISTEN + ";localStorage.setItem('plimsoll.operator','Ramsin')")
    page = await ctx.new_page(); await watch(page, "csp")
    head = (await page.request.get(BASE)).headers.get("content-security-policy", "")
    ok("script-src 'self'" in head and "unsafe-inline" not in head.split("style-src-attr")[0], "csp: the page is served with script-src 'self' and no inline script")
    await page.goto(BASE + "__reset")
    for r in ROUTES:
        await page.goto(BASE + f"#{r}"); await page.wait_for_selector('#view[aria-busy="false"] > div'); await page.wait_for_timeout(250)
    await page.goto(BASE + "#overview"); await page.wait_for_selector("#trend svg")
    await page.click("#find"); await page.wait_for_selector("#palette[open] .pal-item"); await page.keyboard.press("Escape")
    await page.goto(BASE + "#stock"); await page.wait_for_selector("[data-skupanel]")
    await page.locator("[data-skupanel]").first.click(); await page.wait_for_selector("#drawer[open] #sku-trend svg")
    await page.locator('#drawer [data-action="move"]').first.click(); await page.wait_for_selector("dialog#modal[open]")
    await page.keyboard.press("Escape")
    v = await page.evaluate("window.__csp || []")
    ok(v == [], f"csp: every view, the search, the SKU panel and the move dialog run with no violation {v[:3]}")
    await ctx.close()
    # The sign-in gate under the same policy, Keycloak configured.
    ctx = await b.new_context(viewport={"width": 390, "height": 844})
    await ctx.add_init_script(LISTEN + ';window.PLIMSOLL_OIDC = {issuer: "http://kc.test/realms/plimsoll", clientId: "plimsoll-portal"};')
    page = await ctx.new_page(); await watch(page, "csp-gate")
    await page.goto(BASE + "#overview"); await page.wait_for_selector("#gate:not([hidden])"); await page.wait_for_timeout(300)
    v = await page.evaluate("window.__csp || []")
    ok(v == [], f"csp: the sign-in gate runs with no violation {v[:3]}")
    await ctx.close()


# ------------------------------------------- capacity (5 Dec): Core refuses overfill; Portal tells the truth
async def capacity_suite(b):
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900})
    await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "capacity", allow=("status of 409",))
    await page.goto(BASE + "__reset"); await page.goto(BASE + "#stock"); await page.wait_for_selector("#stock-q")

    # Move dialog: free space per destination, full ones disabled, quantity capped.
    await page.locator('[data-action="move"][data-loc="A-01-01"]').click(); await page.wait_for_selector("dialog#modal[open]")
    opt = await page.inner_text('dialog#modal option[value="B-01-01"]')
    ok("room for 164" in opt, f"move: destinations show their free space ({opt.strip()})")
    await page.select_option('dialog#modal select[name="to"]', "B-01-01")
    ok(await page.input_value('dialog#modal input[name="qty"]') == "164" and "164" in await page.inner_text("#move-hint"),
       "move: choosing a smaller face caps the quantity at its free space")
    # The form already caps it; lift that so the request reaches Core, which must refuse it itself.
    await page.evaluate("document.querySelector('#modal input[name=qty]').removeAttribute('max')")
    await page.fill('dialog#modal input[name="qty"]', "200")
    await page.click("#modal-ok"); await page.wait_for_selector("dialog#modal .modal-error:not([hidden])")
    err = await page.inner_text("dialog#modal .modal-error")
    ok("Location full" in err and "room for 164 of 200" in err, f"move: Core's refusal is shown with the numbers ({err.strip()[:70]})")
    await page.keyboard.press("Escape")

    # Legacy overfill: shown as it is, and queued to be moved out.
    await page.goto(BASE + "__overfill"); await page.goto(BASE + "#overview"); await page.wait_for_selector(".low li")
    first = await page.inner_text(".low li:first-child")
    ok("B-01-01" in first and "130% · over capacity" in first, f"pick faces: over capacity shown honestly ({' '.join(first.split())[:50]})")
    await page.click('.low li:first-child [data-action="move"]'); await page.wait_for_selector("dialog#modal[open]")
    ok(await page.input_value('dialog#modal input[name="qty"]') == "60" and await page.input_value('dialog#modal select[name="to"]') == "A-01-01",
       "pick faces: an overfilled face offers Move out of the excess, back to its bulk location")
    await page.keyboard.press("Escape")
    q = await page.inner_text(".queue")
    ok("Over capacity: B-01-01" in q and "move 60 out" in q, "work queue: the overfilled face is a task")
    await page.click('.queue a[data-find="B-01-01"]'); await page.wait_for_selector("#stock-q")
    ok(await page.input_value("#stock-q") == "B-01-01", "work queue: the task opens Stock at that location")
    await page.fill("#stock-q", "")                  # the task left Stock filtered to B-01-01
    await page.locator('[data-action="move"][data-loc="A-01-01"]').click(); await page.wait_for_selector("dialog#modal[open]")
    ok(await page.get_attribute('dialog#modal option[value="B-01-01"]', "disabled") is not None, "move: a full location cannot be chosen")
    await page.keyboard.press("Escape")

    # The chart starts where the ledger does.
    await page.goto(BASE + "#overview"); await page.wait_for_selector("#trend svg"); await page.click('[data-trend="30"]')
    ok("Ledger begins" in await page.inner_text("#trend"), "trend: the line starts at the ledger's first day, and says so")
    await snap(page, "capacity-overview", full_page=True)
    await ctx.close()


# --------------------------------------- putaway suggestions (5 Dec): room, SKU, dangerous goods
async def putaway_suite(b):
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900})
    await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "putaway")
    await page.goto(BASE + "__reset"); await page.goto(BASE + "#inbound"); await page.wait_for_selector('[data-action="receive"]')
    ok(await page.locator("#putaway").count() == 0, "putaway: no panel while the receiving bays are empty")
    await page.locator('[data-action="receive"]').first.click(); await page.wait_for_selector("#putaway .pa-chip")
    chips = [" ".join(c.split()) for c in await page.locator("#putaway li:first-child .pa-chip").all_inner_texts()]
    # 300 cartons: pick face B-01-02 has room for 80, bulk A-01-02 (holds this SKU) 200,
    # then the roomiest bulk WITHOUT dangerous goods. Since the layout import
    # (migration 005) that is a floor bulk bay (3,200 units), never a dangerous
    # goods bay.
    ok(chips == ["B-01-02 ×80 pick face", "A-01-02 ×200 with this SKU", "WH01-BLK-01 ×20 bulk"], f"putaway: face, then bulk with the SKU, then roomiest safe bulk ({chips})")
    await page.click('#putaway [data-action="move"]'); await page.wait_for_selector("dialog#modal[open]")
    ok(await page.input_value('dialog#modal select[name="to"]') == "B-01-02" and await page.input_value('dialog#modal input[name="qty"]') == "80",
       "putaway: Put away opens the move with the first suggestion")
    await page.click("#modal-ok"); await page.wait_for_selector(".toast.success"); await page.wait_for_timeout(500)
    chips = [" ".join(c.split()) for c in await page.locator("#putaway li:first-child .pa-chip").all_inner_texts()]
    ok(chips[0].startswith("A-01-02 ×200"), f"putaway: the plan moves on to what is left ({chips[:1]})")
    await snap(page, "putaway-inbound", full_page=True)
    plan = await page.evaluate("""() => views.inbound.putawayPlan(
        {lines: [{sku: 'DG', location: 'R', zone: 'RECV', qty: 50}, {sku: 'X', location: 'B1', zone: 'BULK', qty: 10}]},
        [{code: 'R', zone: 'RECV', capacity: 100}, {code: 'B1', zone: 'BULK', capacity: 500}, {code: 'D3', zone: 'BULK', capacity: 400, dg_class: '3'},
         {code: 'D9', zone: 'BULK', capacity: 30, dg_class: '9'}],
        {DG: {hazard_class: 'UN3480', dg_class: '9'}, X: {}})""")
    ok(plan[0]["to"] == [{"loc": "D9", "qty": 30, "why": "class 9 bay"}] and plan[0]["short"] == 20,
       "putaway: dangerous goods go only to a bay for their class; a shortfall is said, not hidden")
    await ctx.close()


# --------------------------------------------- one SKU per pick face (8 Dec)
async def mixed_face_suite(b):
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900})
    await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "mixed")
    await page.goto(BASE + "__reset"); await page.goto(BASE + "__mix"); await page.goto(BASE + "#overview")
    await page.wait_for_selector(".low li")
    first = " ".join((await page.inner_text(".low li:first-child")).split())
    ok("B-01-02" in first and "Mixed SKUs" in first and "also HL-STR-0005 ×10" in first, f"mixed face: listed first, saying what is there ({first[:70]})")
    ok("Mixed SKUs: B-01-02" in await page.inner_text(".queue"), "mixed face: a work-queue task")
    await page.click('.low li:first-child [data-action="move"]'); await page.wait_for_selector("dialog#modal[open]")
    ok("HL-STR-0005" in await page.inner_text("dialog#modal .facts") and await page.input_value('dialog#modal input[name="qty"]') == "10",
       "mixed face: Move out takes the stray SKU, all of it")
    await page.keyboard.press("Escape")
    # Moving a different SKU: faces holding other products are not destinations.
    await page.goto(BASE + "#stock"); await page.wait_for_selector("#stock-q"); await page.fill("#stock-q", "")
    await page.locator('[data-action="move"][data-loc="A-01-02"]').click(); await page.wait_for_selector("dialog#modal[open]")
    opt = await page.inner_text('dialog#modal option[value="B-01-01"]')
    ok(await page.get_attribute('dialog#modal option[value="B-01-01"]', "disabled") is not None and "pick face for HL-PAL-0001" in opt,
       f"move: a pick face holding another SKU cannot be chosen ({opt.strip()})")
    await page.keyboard.press("Escape")
    plan = await page.evaluate("""() => views.inbound.putawayPlan(
        {lines: [{sku: 'A', location: 'R', zone: 'RECV', qty: 5}, {sku: 'A', location: 'P', zone: 'PICK', qty: 1}, {sku: 'B', location: 'P', zone: 'PICK', qty: 1}]},
        [{code: 'R', zone: 'RECV', capacity: 100}, {code: 'P', zone: 'PICK', capacity: 100}, {code: 'K', zone: 'BULK', capacity: 100}], {A: {}, B: {}})""")
    ok(plan[0]["to"] == [{"loc": "K", "qty": 5, "why": "bulk"}], "putaway: never suggests a mixed pick face")
    await ctx.close()

# --------------------------------------- dangerous goods bays (migration 006, 23 Dec)
async def dangerous_goods_suite(b, p):
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 2560, "height": 1300})
    await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "dg", allow=("409",))
    await page.goto(BASE + "__reset"); await page.goto(BASE + "#overview"); await page.wait_for_selector(".queue li")
    ok("dangerous goods" not in (await page.inner_text(".queue")).lower(), "dg: nothing to say while the cells are in their bay")

    # The live lab on 23 Dec: cells in ordinary bulk from before the rule.
    await page.goto(BASE + "__misplace"); await page.goto(BASE + "#overview"); await page.wait_for_selector(".queue li")
    q = " ".join((await page.locator(".queue li").first.inner_text()).split())
    ok("Wrong bay: A-02-01" in q and "Dangerous goods" in q and "class 9" in q and "move to WH01-DG-01" in q and "Critical" in q, f"dg: the wrong bay is the first task, and says where to go ({q[:110]})")
    sg = " ".join((await page.locator(".suggest .sg").first.inner_text()).split())
    ok("from A-02-01 to WH01-DG-01" in sg, f"dg: and the first suggestion ({sg[:90]})")
    await page.wait_for_timeout(900); await snap(page, "dg-overview")
    await page.locator(".suggest .sg button[data-action=move]").first.click(); await page.wait_for_selector("dialog#modal[open]")
    vals = await page.eval_on_selector_all('dialog#modal select[name=to] option', "o => o.map(x => x.value).filter(Boolean)")
    ok("WH01-DG-01" in vals and not any(v.startswith(("A-", "B-", "WH01-A", "WH01-B")) or v == "WH01-DG-02" for v in vals), f"dg move: only the class 9 bay and the lanes are offered ({len(vals)})")
    ok(await page.input_value('dialog#modal select[name=to]') == "WH01-DG-01" and await page.input_value('dialog#modal input[name=qty]') == "90", "dg move: the bay and all 90 are already chosen")
    ok("UN3480, class 9" in await page.inner_text("dialog#modal .callout"), "dg move: the dialog names the class")
    await page.wait_for_timeout(500); await snap(page, "dg-move")
    await page.click("#modal-ok"); await page.wait_for_selector(".toast.success"); await page.wait_for_timeout(500)
    ok("dangerous goods" not in (await page.inner_text(".queue")).lower(), "dg: the task goes once the cells are home")

    # The other way round: ordinary stock cannot choose a dangerous goods bay.
    await page.goto(BASE + "#stock"); await page.wait_for_selector("#stock-q")
    ok("class 9 only" in await page.inner_text("#rows"), "dg stock: the bay says what it takes")
    await page.locator('[data-action="move"][data-loc="A-01-02"]').click(); await page.wait_for_selector("dialog#modal[open]")
    opt = 'dialog#modal option[value="WH01-DG-02"]'
    ok(await page.get_attribute(opt, "disabled") is not None and "class 3 dangerous goods only" in await page.inner_text(opt), "dg move: cartons cannot choose the class 3 bay, and it says why")
    await page.keyboard.press("Escape")
    # A new Portal beside an old Core (23 Dec, mid-rollout): no class in the
    # answer. The dialog said "no room"; the truth is that the class is unknown.
    await page.evaluate("skuMap().then(m => { m['HL-BAT-0003'].dg_class = null; })")
    await page.locator('[data-action="move"][data-loc="WH01-DG-01"]').click(); await page.wait_for_selector("dialog#modal[open]")
    ok("class is not on file" in await page.inner_text("dialog#modal .callout"), "dg move: an unknown class is said as that, not as a full bay")
    await page.keyboard.press("Escape")
    r = await page.request.post(BASE + "api/putaway", data={"sku": "HL-BAT-0003", "from": "WH01-DG-01", "to": "WH01-DG-02", "qty": 1, "actor": "t"})
    ok(r.status == 409 and (await r.json())["accepts"] == ["WH01-DG-01"], "dg: Core's refusal names the bay that would take them")
    await ctx.close()

    # Floor, on the phone: suggested, refused in words, then moved.
    ctx = await b.new_context(**p.devices["iPhone 13"]); await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "dg floor", allow=("409",))
    await page.goto(BASE + "__reset"); await page.goto(BASE + "__misplace"); await page.goto(BASE + "floor/"); await page.wait_for_selector("#scan-in")
    async def scan(code): await page.fill("#scan-in", code); await page.press("#scan-in", "Enter"); await page.wait_for_timeout(150)
    await scan("A-02-01")
    chips = [" ".join(c.split()) for c in await page.locator(".f-chip").all_inner_texts()]
    ok(chips == ["DG-01 class 9 bay · room 400"], f"dg floor: one suggestion, the bay for the class ({chips})")
    ok("UN3480, class 9" in await page.inner_text(".f-haz"), "dg floor: the item shows its class")
    for code, want in [("A-01-01", "A-01-01 is an ordinary bay"), ("WH01-DG-02", "WH01-DG-02 takes class 3 only")]:
        await scan(code); ref = " ".join((await page.locator(".f-refuse").inner_text()).split())
        ok(want in ref and "Take it to WH01-DG-01" in ref and "Nothing has moved" in ref and await page.locator('[data-act="commit"]').count() == 0, f"dg floor: refused, and told where to go ({ref[:100]})")
        if code == "A-01-01": await snap(page, "dg-floor-refused")
        await page.click('[data-act="rebay"]')
    await scan("WH01-DG-01")
    ok("DG class 9" in await page.inner_text(".f-plate"), "dg floor: the bay's plate says class 9")
    ok(await overflow(page) <= 0, "dg floor: no horizontal overflow"); await snap(page, "dg-floor-confirm")
    await page.click('[data-act="commit"]'); await page.wait_for_selector(".f-done")
    ok("WH01-DG-01 now holds 90 of 400" in await page.locator(".f-done p").inner_text(), "dg floor: moved")
    # Ordinary goods: the bay is neither suggested nor accepted.
    await page.click('[data-act="home"]'); await scan("A-01-02")
    ok("DG-0" not in " ".join(await page.locator(".f-chip").all_inner_texts()), "dg floor: never suggested for ordinary stock")
    await scan("WH01-DG-02"); ref = " ".join((await page.locator(".f-refuse").inner_text()).split())
    ok("is for dangerous goods" in ref and "ordinary stock" in ref, f"dg floor: cartons are refused at a dangerous goods bay ({ref[:80]})")
    await page.request.get(BASE + "__reset"); await ctx.close()


# ---------------------------------------------------------------- sign-in (R0.4c)
def _b64url(b):
    import base64
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _fake_jwt(username, roles, exp_in=300):
    import json
    now = int(time.time())
    head = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    body = _b64url(json.dumps({"preferred_username": username, "realm_access": {"roles": roles},
                                "iat": now, "exp": now + exp_in, "aud": "plimsoll-api"}).encode())
    return f"{head}.{body}.not-verified-by-the-portal"


async def signin_suite(b):
    """A fake Keycloak behind page.route: it plays the authorization server and
    checks the PKCE proof the way Keycloak does - SHA-256(verifier) must equal
    the challenge sent at the start. The Portal's own SHA-256 is what produced
    that challenge, so this also proves the implementation byte for byte."""
    import hashlib, json
    from urllib.parse import urlparse, parse_qs
    KC = "http://kc.test/realms/plimsoll/protocol/openid-connect"
    seen = {}
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900})
    await ctx.add_init_script('window.PLIMSOLL_OIDC = {issuer: "http://kc.test/realms/plimsoll", clientId: "plimsoll-portal"};')
    page = await ctx.new_page(); await watch(page, "signin", allow=("status of 401",))

    async def keycloak(route):
        url = urlparse(route.request.url); q = parse_qs(url.query)
        if url.path.endswith("/auth"):
            seen["auth"] = {k: v[0] for k, v in q.items()}
            back = f"{BASE}?state={q['state'][0]}&code=the-code&session_state=x"
            return await route.fulfill(status=302, headers={"Location": back})
        if url.path.endswith("/token"):
            form = {k: v[0] for k, v in parse_qs(route.request.post_data or "").items()}
            seen["token"] = form
            expected = _b64url(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
            if form.get("grant_type") != "authorization_code" or expected != seen["auth"].get("code_challenge"):
                return await route.fulfill(status=400, json={"error": "invalid_grant"})
            return await route.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*"}, body=json.dumps({
                "access_token": _fake_jwt("ramsin", ["admin", "manager", "supervisor", "operator"]),
                "refresh_token": "r", "id_token": "i", "expires_in": 300, "token_type": "Bearer"}),
                content_type="application/json")
        if url.path.endswith("/logout"):
            seen["logout"] = {k: v[0] for k, v in q.items()}
            return await route.fulfill(status=302, headers={"Location": BASE + "#overview"})
        return await route.fulfill(status=404)
    await page.route("http://kc.test/**", keycloak)

    api_auth = []
    page.on("request", lambda r: "/api/" in r.url and api_auth.append(r.headers.get("authorization", "")))

    await page.goto(BASE + "__reset"); await page.goto(BASE + "#stock")
    await page.wait_for_selector("#gate:not([hidden])")
    ok(await page.evaluate("[...sha256(new TextEncoder().encode('abc'))].map(b => b.toString(16).padStart(2,'0')).join('')")
       == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
       "sign-in: SHA-256 matches the NIST 'abc' vector")
    ok(await page.evaluate("[...sha256(new Uint8Array(0))].map(b => b.toString(16).padStart(2,'0')).join('')")
       == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
       "sign-in: SHA-256 matches the empty-input vector")
    # R0.4d: signed out, with Keycloak configured, the gate is all there is.
    await page.wait_for_timeout(400)
    ok(await page.is_visible("#gate .gate-btn") and not await page.is_visible(".app"),
       "gate: signed out shows the sign-in screen, not the app")
    ok(api_auth == [], f"gate: no API calls while signed out ({len(api_auth)} made)")
    ok(await page.evaluate("document.activeElement.classList.contains('gate-btn')"), "gate: sign-in button has focus")
    await snap(page, "signin-gate")

    await page.click("#gate .gate-btn")
    await page.wait_for_selector("#operator.signed")   # survives the sign-in redirect; an evaluate mid-navigation sees null
    a = seen.get("auth", {})
    ok(a.get("code_challenge_method") == "S256" and len(a.get("code_challenge", "")) == 43,
       "sign-in: authorize request uses PKCE S256")
    ok(a.get("client_id") == "plimsoll-portal" and a.get("redirect_uri") == BASE and a.get("response_type") == "code",
       "sign-in: authorize request names the portal client and redirect")
    ok(seen.get("token", {}).get("code") == "the-code", "sign-in: code redeemed with its verifier (fake Keycloak checked the proof)")
    ok("?code=" not in page.url and page.url.endswith("#stock"), "sign-in: URL cleaned, back on the page we left")
    chip = await page.inner_text("#operator")
    ok("ramsin" in chip and "Admin" in chip, f"sign-in: chip shows user and top role ({chip.split()[0:3]})")
    ok(not await page.is_visible("#signin"), "sign-in: button hidden once signed in")
    ok(not await page.is_visible("#gate") and await page.is_visible("#stock-q"), "gate: gone once signed in, app shown")
    await page.click("[data-action=refresh]"); await page.wait_for_timeout(600)
    ok(api_auth and api_auth[-1].startswith("Bearer "), "sign-in: API calls carry the bearer token")
    await snap(page, "signin-signed-in")

    # A move needs no operator prompt once signed in.
    await page.locator('[data-action="move"]').first.click()
    await page.wait_for_selector("dialog#modal[open]")
    ok("Who's operating" not in await page.inner_text("dialog#modal"), "sign-in: no operator prompt when signed in")
    await page.keyboard.press("Escape")

    # A 401 mid-session (token revoked, Keycloak restarted) returns to the gate
    # and drops the tokens - retrying could never succeed.
    async def unauthorised(route):
        await route.fulfill(status=401, json={"error": "authentication required", "auth": "invalid"},
                            headers={"WWW-Authenticate": "Bearer"})
    await page.route("**/api/stock*", unauthorised)
    await page.click("[data-action=refresh]")
    await page.wait_for_selector("#gate:not([hidden])")
    ok("session has ended" in (await page.inner_text("#gate-msg")).lower(), "gate: a 401 ends the session with a message")
    ok(not await page.evaluate("sessionStorage.getItem('plimsoll.tokens')"), "gate: a 401 removes the tokens")
    await page.unroute("**/api/stock*", unauthorised)
    await page.click("#gate .gate-btn")
    await page.wait_for_selector("#operator.signed")   # survives the sign-in redirect; an evaluate mid-navigation sees null
    ok(await page.wait_for_selector("#stock-q", timeout=5000) is not None, "gate: signing in again returns to the same view")

    # A callback whose state does not match this tab is refused unread.
    seen.pop("token", None)
    await page.goto(BASE + "?state=forged&code=stolen"); await page.wait_for_timeout(500)
    ok("token" not in seen, "sign-in: forged callback state is refused before any token request")

    await page.click("#operator"); await page.wait_for_selector("dialog#modal[open]")
    await page.click("#modal-ok"); await page.wait_for_selector("#gate:not([hidden])")
    ok(seen.get("logout", {}).get("post_logout_redirect_uri") == BASE, "sign-out: Keycloak logout with redirect back")
    ok(not await page.evaluate("sessionStorage.getItem('plimsoll.tokens')"), "sign-out: tokens removed from the tab")
    await ctx.close()

    # The gate on a phone: no sideways scroll, button within thumb reach.
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 390, "height": 844}, device_scale_factor=2)
    await ctx.add_init_script('window.PLIMSOLL_OIDC = {issuer: "http://kc.test/realms/plimsoll", clientId: "plimsoll-portal"};')
    page = await ctx.new_page(); await watch(page, "gate-phone")
    await page.goto(BASE + "#overview"); await page.wait_for_selector("#gate:not([hidden])")
    ok(await overflow(page) <= 0, "gate: no horizontal overflow at 390px")
    box = await page.locator("#gate .gate-btn").bounding_box()
    ok(box and box["height"] >= 44 and box["y"] + box["height"] <= 844, "gate: 44px button visible without scrolling on a phone")
    await snap(page, "signin-gate-phone")
    await ctx.close()

    # No Keycloak beside this host (e.g. the mock on 127.0.0.1): no button, old flow intact.
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900}); page = await ctx.new_page()
    await page.goto(BASE + "#overview"); await page.wait_for_selector(".hero")
    ok(not await page.is_visible("#signin"), "sign-in: hidden where no Keycloak is configured")
    await ctx.close()


# --------------------------------------------- Plimsoll Floor, the operator app (12 Dec)
async def floor_suite(b, p):
    F = BASE + "floor/"
    async def scan(page, code):
        await page.fill("#scan-in", code); await page.press("#scan-in", "Enter"); await page.wait_for_timeout(150)
    async def step(page): return await page.evaluate("F.s && F.s.step")
    ctx = await b.new_context(**p.devices["iPhone 13"])
    # The race below provokes Core's 409 on purpose; Chromium logs it as a failed resource.
    page = await ctx.new_page(); await watch(page, "floor", allow=("409",))
    await page.goto(BASE + "__reset"); await page.goto(F)
    await page.wait_for_selector("#name-in")
    ok(True, "floor: asks who is scanning before any work (no Keycloak beside this host)")
    await page.fill("#name-in", "Ramsin"); await page.click('[data-form="name"] button')
    await page.wait_for_selector('[data-act="mode-replenish"]')
    tiles = [" ".join(t.split()) for t in await page.locator(".f-tile").all_inner_texts()]
    ok(tiles[0].startswith("Pick") and "ORD-7001 first" in tiles[0] and tiles[0].endswith("1"), f"floor: picking leads, and names the order to start with ({tiles[0]})")
    ok(tiles[1].startswith("Replenish") and "B-01-01 at 18%" in tiles[1] and tiles[1].endswith("1"), f"floor: one pick face to refill, the emptiest ({tiles[1]})")
    ok("Receiving is clear" in tiles[2], f"floor: nothing to put away until a delivery is received ({tiles[2]})")
    ok(await overflow(page) <= 0, "floor home: no horizontal overflow on an iPhone")
    await snap(page, "floor-1-home")

    # Replenish: the task takes from A-01-01; scanning its FULL layout label works.
    await page.click('[data-act="mode-replenish"]'); await page.click('[data-act="task"]')
    ok(await page.locator(".f-plate .code").first.inner_text() == "A-01-01", "floor replenish: step 1 shows the bay to go to")
    await scan(page, "A-02-01"); ok(await step(page) == 1 and "This task takes from A-01-01" in await page.locator(".f-say").inner_text(),
        "floor replenish: the wrong bay is refused, in words, where the eyes are")
    await snap(page, "floor-1b-wrong-bay")
    full = await page.evaluate("F.fullCode('A-01-01')"); await scan(page, full.lower())
    ok(await step(page) == 2, f"floor replenish: the bay's full label ({full}) is the same bay")
    await scan(page, "HL-CRT-0002"); ok(await step(page) == 2, "floor replenish: the wrong item is refused")
    await scan(page, "HL-PAL-0001"); ok(await step(page) == 3, "floor replenish: the right item moves on")
    ok(await page.input_value("#qty-in") == "164", f"floor replenish: quantity defaults to what fills the face ({await page.input_value('#qty-in')})")
    chips = [" ".join(c.split()) for c in await page.locator(".f-chip").all_inner_texts()]
    ok(chips and chips[0].startswith("B-01-01"), f"floor replenish: the face is the first suggestion ({chips})")
    await snap(page, "floor-2-scan")
    await scan(page, "B-01-01"); ok(await step(page) == 4, "floor replenish: scanning the face goes to confirm")
    ll = " ".join((await page.locator(".f-ll").inner_text()).split())
    ok("200 of 200" in ll and "Room left after: 0" in ll, f"floor: the load line shows the fill before anything moves ({ll})")
    btn = await page.locator('[data-act="commit"]').inner_text()
    ok(btn.strip() == "Move 164 to B-01-01", f"floor: the button says exactly what will happen ({btn.strip()})")
    await snap(page, "floor-3-confirm")
    await page.click('[data-act="commit"]'); await page.wait_for_selector(".f-done")
    led = " ".join((await page.locator(".f-ledger").inner_text()).split())
    ok("floor/Ramsin" in led and "PUTAWAY" in led, f"floor: done shows the ledger line ({led})")
    mv = await (await page.request.get(BASE + "api/movements?limit=1")).json()
    ok(mv[0]["from_location"] == "A-01-01" and mv[0]["to_location"] == "B-01-01" and mv[0]["qty"] == 164 and mv[0]["actor"] == "floor/Ramsin",
       f"floor: Core's ledger has the move, by the operator ({mv[0]})")
    await snap(page, "floor-5-done")

    # Typing a code shows a big Enter button in the camera's place, and it submits.
    await page.click('[data-act="home"]')
    ok(not await page.locator(".f-go").is_visible() and await page.locator(".f-cam-btn").is_visible(), "floor: an empty scan box offers the camera, no Enter")
    await page.fill("#scan-in", "A-01-02")
    ok(await page.locator(".f-go").is_visible() and not await page.locator(".f-cam-btn").is_visible(), "floor: typing swaps the camera for a big Enter button")
    await page.click(".f-go"); await page.wait_for_timeout(150)
    ok(await step(page) == 3, "floor: Enter submits the typed code (no keyboard key needed)")
    await page.click('[data-act="cancel"]')

    # Move: scan a bay at home, take cartons, overfill a face - the load line says no first.
    await scan(page, "A-01-02")
    ok(await step(page) == 3 and await page.evaluate("F.s.sku") == "HL-CRT-0002",
       "floor move: a bay holding one item skips straight to how many")
    await page.fill("#qty-in", "100"); await page.click('.f-chip >> text=B-01-02')
    ref = " ".join((await page.locator(".f-refuse").inner_text()).split())
    ok(ref.startswith("Over the load line by 20") and "room for 80, not 100" in ref and "Nothing has moved" in ref, f"floor: over the line, said in the warehouse's terms ({ref})")
    ok(await page.locator('[data-act="commit"]').count() == 0, "floor: no Move button while it would not fit")
    await snap(page, "floor-4-refused")
    await page.click('[data-act="fit"]')
    ok((await page.locator('[data-act="commit"]').inner_text()).strip() == "Move 80 to B-01-02", "floor: 'Move 80 instead' offers exactly what fits")

    # A race: someone fills the bay between the check and the button. Core refuses; Floor says why.
    r = await page.request.post(BASE + "api/putaway", data={"sku": "HL-CRT-0002", "from": "A-01-02", "to": "B-01-02", "qty": 10, "actor": "deck/gun-2/test"})
    ok(r.status == 201, "floor race: another scanner takes 10 of the room first")
    await page.click('[data-act="commit"]'); await page.wait_for_selector(".f-refuse")
    ref = " ".join((await page.locator(".f-refuse").inner_text()).split())
    ok("room for 70" in ref, f"floor race: Core's 409 comes back with today's numbers ({ref})")
    await page.click('[data-act="fit"]'); await page.click('[data-act="commit"]'); await page.wait_for_selector(".f-done")
    ok("200 of 200" in await page.locator(".f-done p").inner_text(), "floor race: moving what fits fills the face exactly")

    # Pick faces hold one SKU; Floor says so before Core has to.
    await page.click('[data-act="home"]'); await scan(page, "A-01-02")
    await page.evaluate("F.chooseTo('B-02-01')")
    ref = " ".join((await page.locator(".f-refuse").inner_text()).split())
    ok("pick face for HL-STR-0005" in ref, f"floor: another SKU's pick face is refused with its name ({ref})")
    await page.click('[data-act="back"]'); await page.click('[data-act="cancel"]')
    ok(await page.locator('[data-act="mode-move"]').count() == 1, "floor: cancel returns home")
    for sel, w in [(".f-btn", 54), (".f-tile", 44), (".f-cam-btn", 44)]:
        h = await page.evaluate(f"Math.min(...[...document.querySelectorAll('{sel}')].filter(e=>e.getClientRects().length).map(e=>e.getBoundingClientRect().height))")
        ok(h >= w, f"floor: {sel} targets at least {w}px ({h:.0f})")
    m = await (await page.request.get(F + "manifest.webmanifest")).json()
    ok(m["display"] == "standalone" and m["start_url"] == "/floor/" and any(i["purpose"] == "maskable" for i in m["icons"]),
       "floor: the manifest makes it an installable, full-screen app")
    ok(await page.evaluate("document.querySelector('link[rel=apple-touch-icon]').href.endsWith('apple-touch-icon.png')"), "floor: an iPhone home-screen icon")
    await ctx.close()

    # Short iPhones (28 Dec): Cancel sat on top of the suggested bays on Ramsin's phone, and every
    # check here used a taller screen. Nothing that matters may start behind the buttons, or off the screen.
    HID = """sel => { const f = document.querySelector('.f-foot').getBoundingClientRect(), hit = [...document.querySelectorAll(sel)].map(e => { const r = e.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.bottom - 3); return r.bottom <= innerHeight && e.contains(t); });
      return hit.length && hit.every(Boolean); }"""
    for w, h in ((375, 553), (390, 600), (390, 664)):
        ctx = await b.new_context(viewport={"width": w, "height": h}, has_touch=True, is_mobile=True)
        page = await ctx.new_page(); await watch(page, f"floor-{h}")
        await page.goto(BASE + "__reset"); await page.request.post(BASE + "api/receipts/RCV-5001/receive", data={"line_no": 2, "qty": 60, "actor": "seed"})
        await page.goto(F); await page.fill("#name-in", "Ramsin"); await page.click('[data-form="name"] button')
        await page.click('[data-act="mode-putaway"]'); await page.locator(".f-task", has_text="HL-STR-0005").click(); await scan(page, "RECV-01"); await scan(page, "HL-STR-0005"); await page.wait_for_timeout(300)
        ok(await page.locator(".f-chip").count() == 2 and await page.evaluate(HID, ".f-chip"), f"floor {w}x{h}: the suggested bays can be seen and tapped without scrolling")
        await page.locator(".f-chip", has_text="B-02-01").click(); await page.wait_for_timeout(300)
        ok(await page.evaluate(HID, ".f-ll") and await page.evaluate(HID, '[data-act="commit"]'), f"floor {w}x{h}: the load line and the Move button are both in view")
        await page.goto(F); await page.wait_for_selector('[data-act="mode-move"]'); await scan(page, "A-01-02"); await page.fill("#qty-in", "100"); await page.locator(".f-chip", has_text="B-01-02").click(); await page.wait_for_timeout(300)
        ok(await page.evaluate("(() => { const b = document.querySelector('.f-refuse>b').getBoundingClientRect(), f = document.querySelector('.f-foot').getBoundingClientRect(); return b.bottom <= f.top && b.bottom <= innerHeight; })()"), f"floor {w}x{h}: why it was refused is not behind the buttons")
        await snap(page, f"floor-short-{h}"); await ctx.close()

    # The label sheet: every barcode decodes, through the zxing path iOS uses.
    ctx = await b.new_context(viewport={"width": 1280, "height": 900})
    page = await ctx.new_page(); await watch(page, "labels")
    await page.goto(BASE + "__reset"); await page.goto(F + "labels.html"); await page.wait_for_selector(".lb")
    await page.add_script_tag(url=BASE + "vendor/zxing/zxing.min.js")
    res = await page.evaluate("""async () => {
      const Z = window.ZXing, out = [];
      for (const fig of document.querySelectorAll('.lb')) {
        const want = fig.querySelector('code').textContent, svg = fig.querySelector('.lb-bc svg');
        const img = new Image(), url = 'data:image/svg+xml,' + encodeURIComponent(svg.outerHTML.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="80"').replace('currentColor', '#000'));
        await new Promise(r => { img.onload = r; img.src = url; });
        const c = document.createElement('canvas'); c.width = 640; c.height = 100; const g = c.getContext('2d');
        g.fillStyle = '#fff'; g.fillRect(0, 0, 640, 100); g.drawImage(img, 20, 10);
        try { out.push([want, new Z.MultiFormatReader().decode(new Z.BinaryBitmap(new Z.HybridBinarizer(new Z.HTMLCanvasElementLuminanceSource(c)))).getText()]); }
        catch (e) { out.push([want, 'NO READ']); }
      }
      return out; }""")
    bad = [r for r in res if r[0] != r[1]]
    ok(len(res) >= 19 and not bad, f"floor labels: all {len(res)} barcodes decode to their code with zxing ({bad[:3]})")
    # The check above draws them large itself. On the page they were 1.1 px to a bar (28 Dec).
    bar = await page.evaluate("[...document.querySelectorAll('.lb-bc svg')].map(s => { const b = s.getBoundingClientRect(), c = s.closest('.lb').getBoundingClientRect(); return b.right <= c.right ? b.width / s.viewBox.baseVal.width : 0; })")
    ok(min(bar) == max(bar) == 2, f"floor labels: the narrowest bar is two whole pixels on an ordinary monitor ({min(bar):.2f}..{max(bar):.2f})")
    await snap(page, "floor-labels", full_page=True)
    await ctx.close()


# --------------------------------------------- real codes, real screens (17 Dec)
# v3 shipped tested on B-01-01 at 1440 px. On Ramsin's monitor the page stopped
# at 1380 px with half the screen empty, and real layout codes
# (WH01-B04-R02-B07-L03) ran into the next card. Both now checked.
# ------------------------------------------- picking on the phone (2 Jan 2027)
async def floor_pick_suite(b, p):
    from datetime import date, timedelta
    day = lambda n: (date.today() + timedelta(days=n)).isoformat()
    F = BASE + "floor/"
    async def fresh(tag, *orders, allow=(), device="iPhone 13", **opts):
        ctx = await b.new_context(**{**p.devices[device], **opts}); await ctx.add_init_script("try { localStorage.setItem('plimsoll.operator', 'Ramsin') } catch (e) {}")
        page = await ctx.new_page(); await watch(page, tag, allow); await page.goto(BASE + "__reset")
        for who, due, *lines in orders: await page.request.post(BASE + "api/orders", data={"customer": who, "due_on": due, "lines": [{"sku": s, "qty": q} for s, q in lines]})
        await page.goto(F); await page.wait_for_selector(".f-tile"); return ctx, page
    async def scan(page, code): await page.fill("#scan-in", code); await page.press("#scan-in", "Enter"); await page.wait_for_timeout(120)
    async def start(page, oid): await page.click("[data-act=mode-pick]"); await page.locator(".fp-order", has_text=oid).click()
    plate = lambda page: page.locator(".f-plate").first.get_attribute("data-plate")
    said = lambda page: page.inner_text(".f-say")
    get_ = lambda page, u: page.evaluate("u => fetch(u).then(r => r.json())", u)
    async def take(page):
        before = await page.evaluate("F.s.i + '|' + F.s.step"); await page.click("[data-act=pick-take]")
        await page.wait_for_function("b => !F.s || F.s.i + '|' + F.s.step !== b", arg=before)
    async def stop(page, bay, sku): await scan(page, bay); await scan(page, sku)

    # The list: the one to send first on top, what is short said before walking.
    ctx, page = await fresh("floor-pick", ("Later Ltd", day(5), ("HL-STR-0005", 60)), ("Blue Gum", day(-1), ("HL-CRT-0002", 30))); sent = []
    page.on("request", lambda r: r.method == "POST" and sent.append((r.url.split("/api/")[-1], r.post_data_json)))
    tile = " ".join((await page.inner_text("[data-act=mode-pick]")).split()); ok("ORD-7003 first" in tile and "Late" in tile and tile.endswith("3"), f"floor pick: home names the most urgent order ({tile})")
    await page.click("[data-act=mode-pick]"); await page.wait_for_selector(".fp-order"); cards = [" ".join(t.split()) for t in await page.locator(".fp-order").all_inner_texts()]
    ok([c.split()[0] for c in cards] == ["ORD-7003", "ORD-7002", "ORD-7001"] and "Late" in cards[0] and "12 short" in cards[1] and "3 stops" in cards[2], f"floor pick: late first, then dated, then the rest; a shortage shows ({cards})")
    await snap(page, "floor-pick-list")

    # A whole order, in walking order, every bay and product scanned.
    await page.locator(".fp-order", has_text="ORD-7001").click(); ok(await plate(page) == "A-01-01" and "Stop 1 of 3" in await page.inner_text(".f-top"), "floor pick: it starts at the first bay you walk past")
    await scan(page, "A-02-01"); ok("This stop is A-01-01" in await said(page), "floor pick: a wrong bay is refused, in words")
    await scan(page, await page.evaluate("F.fullCode('A-01-01')")); await scan(page, "HL-CRT-0002"); ok("This order needs HL-PAL-0001" in await said(page), "floor pick: a wrong product is refused")
    await scan(page, "HL-PAL-0001"); ok(await page.input_value("#pick-qty") == "12" and await page.inner_text("#fp-take") == "Take 12" and not sent, "floor pick: the number is filled in, the button says it, and nothing has moved yet")
    await snap(page, "floor-pick-take"); await take(page)
    ok(sent[0][0] == "orders/ORD-7001/pick" and sent[0][1]["from"] == "A-01-01" and sent[0][1]["qty"] == 12 and sent[0][1]["actor"] == "floor/Ramsin", f"floor pick: Core is told the bay that was scanned ({sent[0]})")
    m = (await get_(page, "/api/movements?limit=1"))[0]; ok((m["from_location"], m["to_location"], m["qty"], m["reason"]) == ("A-01-01", "DISP-01", 12, "PICK"), "floor pick: and the ledger says that bay")
    ok(await plate(page) == "B-01-01" and "Stop 2 of 3" in await page.inner_text(".f-top") and "12 taken from A-01-01" in await page.inner_text(".fp-ok"), "floor pick: straight on to the next bay, and it says what was taken")
    await scan(page, "B-01-02"); ok(await plate(page) == "B-01-02" and await page.evaluate("F.s.step") == 2, "floor pick: standing at another bay of this order, it does that one now")
    await scan(page, "HL-CRT-0002"); await take(page); await stop(page, "B-01-01", "HL-PAL-0001"); await take(page); await page.wait_for_selector(".f-done")
    ok("ORD-7001 is picked" in await page.inner_text(".f-done") and await plate(page) == "DISP-01" and (await get_(page, "/api/orders/ORD-7001"))["status"] == "PICKED", "floor pick: picked, and where to take it")
    ok((await get_(page, "/reports/reconciliation"))["balanced"], "floor pick: stock and ledger agree"); await snap(page, "floor-pick-done")
    await page.click("[data-act=mode-pick]"); await page.wait_for_selector(".fp-order"); ok(await page.locator(".fp-order").count() == 2, "floor pick: Next order no longer lists it")

    # Not enough in the building: picked as far as it goes, and it stays open.
    await page.locator(".fp-order", has_text="ORD-7002").click(); await stop(page, "B-02-01", "HL-STR-0005"); await take(page); await page.wait_for_selector(".f-done")
    ok("12 still to pick" in await page.inner_text(".f-done") and (await get_(page, "/api/orders/ORD-7002"))["status"] == "PICKING", "floor pick: short of stock, it says by how many and the order stays open"); await ctx.close()

    # Fewer on the shelf than Plimsoll says: take what there is, and a supervisor is asked.
    ctx, page = await fresh("floor-pick-fewer"); await start(page, "ORD-7001"); await stop(page, "A-01-01", "HL-PAL-0001"); await take(page); await stop(page, "B-01-01", "HL-PAL-0001")
    ok(await page.locator(".fp-check").count() == 0, "floor pick: the question is not there while the number is as planned")
    for _ in range(6): await page.click("[data-act=pick-minus]")
    ok(await page.inner_text("#fp-take") == "Take 30" and await page.locator(".fp-check").get_attribute("aria-pressed") == "false", "floor pick: fewer brings the question, unanswered"); await page.click(".fp-check"); await snap(page, "floor-pick-fewer"); await take(page)
    c = (await get_(page, "/api/corrections"))[0]; ok((c["location"], c["said"], c["counted"], c["reason"], c["status"]) == ("B-01-01", 6, 0, "MISSING", "WAITING") and "ORD-7001" in c["note"], f"floor pick: a correction waits for a supervisor ({c['location']} {c['said']} to {c['counted']})")
    ok((await get_(page, "/api/stock?location=B-01-01"))["on_hand"] == 6, "floor pick: and the figure has not changed by itself")
    await stop(page, "B-01-02", "HL-CRT-0002"); await take(page); ok(await plate(page) == "A-01-01", "floor pick: the missing 6 come from bulk, not from the bay that is empty")
    await stop(page, "A-01-01", "HL-PAL-0001"); ok(await page.inner_text("#fp-take") == "Take 6", "floor pick: six more"); await take(page); await page.wait_for_selector(".f-done"); ok("1 bay had less" in await page.inner_text(".f-ledger"), "floor pick: the end says a supervisor was asked"); await ctx.close()

    # More is there but not taken now: the rest comes back as the last stop, and nobody is asked.
    ctx, page = await fresh("floor-pick-skip"); await start(page, "ORD-7001"); await stop(page, "A-01-01", "HL-PAL-0001"); await page.fill("#pick-qty", "0"); ok(await page.inner_text("#fp-take") == "Skip this bay", "floor pick: none, and not empty, is a skip"); await page.click("[data-act=pick-take]"); await page.wait_for_timeout(500)
    ok(await plate(page) == "B-01-01" and await page.evaluate("F.s.stops.at(-1).code") == "A-01-01" and not (await get_(page, "/api/corrections")), "floor pick: a skipped bay waits at the end"); await ctx.close()

    # The connection drops after Core has done it. Pressed again: counted once.
    ctx, page = await fresh("floor-pick-lost", allow=("ERR_", "Failed to load")); await start(page, "ORD-7001"); await stop(page, "A-01-01", "HL-PAL-0001"); keys = []
    async def lose(route): keys.append(route.request.headers["idempotency-key"]); await route.fetch(); await route.abort()
    await page.route("**/pick", lose); await page.click("[data-act=pick-take]"); await page.wait_for_selector(".f-say")
    ok("Not saved yet" in await said(page) and await page.locator("#pick-qty").is_disabled(), "floor pick: no answer: it says so, and holds the number still")
    await page.click("[data-act=back]"); ok(await page.evaluate("F.s.step") == 3, "floor pick: and does not let you walk away from it by accident")
    await page.unroute("**/pick"); page.on("request", lambda r: r.url.endswith("/pick") and keys.append(r.headers["idempotency-key"])); await take(page)
    ok(len(keys) == 2 and keys[0] == keys[1] and (await get_(page, "/api/orders/ORD-7001"))["lines"][0]["qty_picked"] == 12, "floor pick: pressed again it is the same request: 12, not 24"); await ctx.close()
    # It was saved, and then the connection drops while reading what is next.
    ctx, page = await fresh("floor-pick-lost2", allow=("ERR_", "Failed to load")); await start(page, "ORD-7001"); await stop(page, "A-01-01", "HL-PAL-0001")
    await page.route("**/api/stock", lambda r: r.abort()); await page.click("[data-act=pick-take]"); await page.wait_for_selector(".f-say"); i = await page.evaluate("F.s.i"); await page.unroute("**/api/stock"); await take(page)
    ok(i == 0 and await plate(page) == "B-01-01" and (await get_(page, "/api/orders/ORD-7001"))["lines"][0]["qty_picked"] == 12, "floor pick: nor is a stop skipped or counted twice when the next one cannot be read"); await ctx.close()

    # Two people, one order; an order cancelled under your hands.
    ctx, page = await fresh("floor-pick-two", allow=("status of 409",)); await start(page, "ORD-7001"); await stop(page, "A-01-01", "HL-PAL-0001")
    await page.request.post(BASE + "api/orders/ORD-7001/pick", data={"line_no": 1, "qty": 48, "actor": "x"}); await page.click("[data-act=pick-take]"); await page.wait_for_selector(".f-say")
    ok("Someone else is picking" in await said(page) and await plate(page) == "B-01-02", "floor pick: someone else took it: it says so and shows what is left"); await ctx.close()
    ctx, page = await fresh("floor-pick-cancel", allow=("status of 409",)); await start(page, "ORD-7001"); await stop(page, "A-01-01", "HL-PAL-0001")
    await page.request.post(BASE + "api/orders/ORD-7001/cancel", data={"actor": "x"}); await page.click("[data-act=pick-take]"); await page.wait_for_selector(".f-empty")
    ok((await get_(page, "/api/stock?location=DISP-01"))["on_hand"] == 0, "floor pick: cancelled meanwhile: nothing is taken"); await ctx.close()

    # Stop halfway; anyone carries on. Nothing to pick at all.
    ctx, page = await fresh("floor-pick-stop"); await start(page, "ORD-7001"); await stop(page, "A-01-01", "HL-PAL-0001"); await take(page); await page.click("[data-act=pick-stop]"); await page.wait_for_selector(".f-tile"); await start(page, "ORD-7001")
    ok("Stop 1 of 2" in await page.inner_text(".f-top"), "floor pick: stopped halfway, the next person starts where it was left")
    await page.request.post(BASE + "__x", data={}); await page.goto(BASE + "__reset"); await page.request.post(BASE + "api/orders/ORD-7001/cancel", data={"actor": "x"}); await page.goto(F); await page.wait_for_selector(".f-tile"); ok("No open orders" in await page.inner_text("[data-act=mode-pick]"), "floor pick: no orders, and home says so")
    await page.click("[data-act=mode-pick]"); await page.wait_for_selector(".f-empty"); await ctx.close()

    # Every phone: the button that takes is on screen, and nothing hides behind it.
    for device, size in (("iPhone 13", None), ("iPhone SE", None), ("iPhone 13", {"width": 390, "height": 620}), ("iPad Mini", None)):
        ctx, page = await fresh(f"floor-pick-{device}", ("Blue Gum", day(-1), ("HL-CRT-0002", 30)), device=device, **({"viewport": size} if size else {})); bad = []
        async def look(name):
            if await overflow(page) > 0: bad.append(name + " wide")
            btn = page.locator("#fp-take")
            if await btn.count():
                box, h = await btn.bounding_box(), await page.evaluate("innerHeight")
                if box["y"] + box["height"] > h or box["height"] < 48: bad.append(name + " button")
                hidden = await page.evaluate("""() => { const f = document.querySelector('.f-foot').getBoundingClientRect().top + 16; return [...document.querySelectorAll('.f-body > *')].filter(e => e.getBoundingClientRect().height && e.getBoundingClientRect().bottom > f && e.id === 'fp-fewer').length; }""")
                if hidden: bad.append(name + " hidden")
            await snap(page, f"floor-pick-{name}-{device.replace(' ', '')}-{(size or {}).get('height', '')}")
        await look("home"); await page.click("[data-act=mode-pick]"); await page.wait_for_selector(".fp-order"); await look("list"); await page.locator(".fp-order", has_text="ORD-7001").click(); await look("bay"); await stop(page, "A-01-01", "HL-PAL-0001"); await page.click("[data-act=pick-minus]"); await look("fewer")
        ok(not bad, f"floor pick: every screen fits {device} {size or ''} {bad or ''}"); await ctx.close()


async def layout_suite(b):
    CHECK = """() => { const bad = [];
      document.querySelectorAll('.faces .face').forEach(f => { const r = f.getBoundingClientRect();
        f.querySelectorAll('.l-top .mono, .l-sub, .l-meta, .l-foot > *').forEach(e => { const x = e.getBoundingClientRect();
          if (x.right > r.right + 1 || x.left < r.left - 1 || e.scrollWidth > e.clientWidth + 1) bad.push(e.textContent.trim().slice(0, 24)); }); });
      return bad; }"""
    for w, h in [(2560, 1300), (1440, 900), (834, 1194), (390, 844)]:
        ctx = await b.new_context(bypass_csp=True, viewport={"width": w, "height": h})
        page = await ctx.new_page(); await watch(page, f"layout-{w}")
        await page.goto(BASE + "__reset"); await page.goto(BASE + "__realistic"); await page.goto(BASE + "#overview")
        await page.wait_for_selector(".faces .face"); await page.wait_for_timeout(300)
        codes = await page.locator(".faces .l-top .mono").all_inner_texts()
        ok(any(c.startswith("WH01-") for c in codes), f"layout {w}px: a real layout code is on a card")
        bad = await page.evaluate(CHECK)
        ok(bad == [], f"layout {w}px: nothing on a pick-face card spills out of it {bad}")
        ok(await overflow(page) <= 0, f"layout {w}px: no horizontal overflow")
        # Stock (v3, 19 Dec): cards under 1100 px, the table above; same check.
        await page.goto(BASE + "#stock"); await page.wait_for_function("document.querySelector('#view').getAttribute('aria-busy')==='false'")
        want = "cards" if w < 1100 else "table"
        got = "cards" if await page.locator(".bay-cards .bay").count() else "table" if await page.locator("#rows tbody tr").count() else "none"
        ok(got == want, f"stock {w}px: {want} by default ({got})")
        if got == "cards":
            bad = await page.evaluate(CHECK.replace(".faces .face", ".bay-cards .bay").replace(".l-top .mono, .l-sub, .l-meta, .l-foot > *", ".b-code, .b-desc, .b-meta, .b-foot > *"))
            ok(bad == [], f"stock {w}px: nothing on a bay card spills out of it {bad}")
        ok(await overflow(page) <= 0, f"stock {w}px: no horizontal overflow")
        if w == 2560:
            await page.goto(BASE + "#overview"); await page.wait_for_selector(".faces .face")
            vw = await page.evaluate("document.querySelector('#view').getBoundingClientRect().width")
            ok(vw > 2200, f"layout 2560px: the page uses the window ({vw:.0f}px wide)")
            await snap(page, "layout-2560")
        await ctx.close()

# --------------------------------------------- Stock: cards and table (19 Dec)
async def stock_views_suite(b):
    ctx = await b.new_context(bypass_csp=True, viewport={"width": 1440, "height": 900})
    await ctx.add_init_script("localStorage.setItem('plimsoll.operator', 'Ramsin')")
    page = await ctx.new_page(); await watch(page, "stock-views")
    await page.goto(BASE + "__reset"); await page.goto(BASE + "#stock"); await page.wait_for_selector("#rows tbody tr")
    await page.click('[data-sview="cards"]'); await page.wait_for_selector(".bay-cards .bay")
    n = len([l for l in (await (await page.request.get(BASE + "api/stock")).json())["lines"] if l["qty"] > 0])
    ok(await page.locator(".bay").count() == n, f"stock cards: one card per stock line on hand ({n})")
    await page.click('[data-zone="PICK"]')
    ok(await page.locator(".bay").count() == 3, "stock cards: the zone tabs filter the cards too")
    await page.fill("#stock-q", "B-01-01")
    ok(await page.locator(".bay").count() == 1 and "B-01-01" in await page.inner_text(".bay .b-code"), "stock cards: search filters the cards")
    ok("18%" in await page.inner_text(".bay .pct"), "stock cards: the drum's chip is the bay's fill (36 of 200)")
    await page.click('.bay [data-action="move"]'); await page.wait_for_selector("dialog#modal[open]")
    ok(await page.input_value('dialog#modal input[name="qty"]') != "", "stock cards: Move opens the same move dialog")
    await page.keyboard.press("Escape")
    await page.reload(); await page.wait_for_selector(".bay-cards .bay")
    ok(True, "stock cards: the choice is remembered after a reload")
    await page.click('[data-sview="table"]'); await page.wait_for_selector("#rows tbody tr")
    ok(await page.get_attribute('[data-sview="table"]', "aria-selected") == "true", "stock: back to the table")
    await snap(page, "stock-table")
    await ctx.close()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # ---------------- desktop, light: functional flow
        ctx = await b.new_context(bypass_csp=True, viewport={"width":1440,"height":900}, color_scheme="light")
        page = await ctx.new_page(); await watch(page,"desktop")
        await page.goto(BASE+"__reset"); await page.goto(BASE+"#overview")
        await page.wait_for_selector(".hero"); await page.wait_for_timeout(500)
        ok(await page.locator("#integrity.ok").count()==1, "integrity pill green on load")
        ok((await page.locator('.nav-btn[data-route="outbound"] .count').inner_text())=="1", "outbound badge = 1 open order")
        ok((await page.locator('.nav-btn[data-route="inbound"] .count').inner_text())=="2", "inbound badge = 2 loads due")
        ok("Harbourline" in await page.content(), "smoke-test string 'Harbourline' present")
        await snap(page, "01-overview-desktop", full_page=True)
        for r in ROUTES:
            await page.click(f'.nav-btn[data-route="{r}"]')
            await page.wait_for_function(f"document.querySelector('.nav-btn[data-route=\"{r}\"]').getAttribute('aria-current')==='page'")
            await page.wait_for_function("document.querySelector('#view').getAttribute('aria-busy')==='false'")
            cur = await page.get_attribute(f'.nav-btn[data-route="{r}"]',"aria-current")
            ok(cur=="page", f"nav {r}: aria-current=page"); ok(await page.locator(".nav-btn[aria-current]").count()==1, f"nav {r}: exactly one active")
            ok((await page.inner_text("#page-title")).lower()==r, f"nav {r}: title updates")
            ok(await page.locator("#view .empty .t-bad").count()==0, f"view {r}: no error state")
        # deep link + reload keeps the page
        await page.goto(BASE+"#ledger"); await page.reload(); await page.wait_for_selector("#ledger-q")
        ok(await page.get_attribute('.nav-btn[data-route="ledger"]',"aria-current")=="page", "reload keeps #ledger")
        # timestamps no longer sliced RFC1123
        txt = await page.inner_text("#rows")
        ok("GMT" not in txt and "Fri," not in txt, "ledger times are humanised, not raw RFC1123")
        # stock search + zone filter
        await page.goto(BASE+"#stock"); await page.wait_for_selector("#stock-q")
        await page.fill("#stock-q","lithium"); n=await page.locator("#rows tbody tr").count(); ok(n==1, f"stock search 'lithium' -> {n} row")
        ok(await page.locator("#rows .haz").count()==1, "hazard class UN3480 shown")
        tw = await page.evaluate("[document.querySelector('#rows table').getBoundingClientRect().width, document.querySelector('#rows thead tr').getBoundingClientRect().width, document.querySelector('#rows tbody tr').getBoundingClientRect().width]")
        ok(abs(tw[0]-tw[1])<2 and abs(tw[0]-tw[2])<2, f"table, header and rows share one width {tw}")
        await page.fill("#stock-q",""); await page.click('[data-zone="PICK"]'); n=await page.locator("#rows tbody tr").count(); ok(n==3, f"PICK zone filter -> {n} rows")
        ok(await page.get_attribute('[data-zone="PICK"]',"aria-pressed")=="true","zone chip pressed state")
        await page.click('[data-zone="ALL"]')
        # --- receive (first action triggers operator dialog)
        await page.goto(BASE+"#inbound"); await page.wait_for_selector('[data-action="receive"]')
        await page.locator('[data-action="receive"]').first.click()
        await page.wait_for_selector("dialog#modal[open] input[name=name]"); ok(True,"operator dialog appears before first movement")
        await snap(page, "05-operator-dialog")
        await page.fill("dialog input[name=name]","Ramsin"); await page.click("#modal-ok"); await page.wait_for_timeout(300)
        ok("Ramsin" in await page.inner_text("#operator"), "operator chip shows Ramsin")
        await page.locator('[data-action="receive"]').first.click(); await page.wait_for_selector(".toast.success"); await page.wait_for_timeout(400)
        ok("Received 300" in await page.inner_text("#toasts"), "receive toast: 300 received")
        # client-side quantity validation
        inp = page.locator(".qty-ctl input").first; await inp.fill("999"); await page.locator('[data-action="receive"]').first.click()
        await page.wait_for_selector(".toast.error"); ok("between 1 and" in await page.inner_text("#toasts"), "over-quantity caught client-side")
        await snap(page, "04-inbound-desktop", full_page=True)
        # --- move via modal (replaces window.prompt)
        await page.goto(BASE+"#stock"); await page.wait_for_selector("#stock-q")
        row = page.locator("#rows tbody tr", has_text="RECV-01").first
        await row.locator('[data-action="move"]').click(); await page.wait_for_selector("dialog#modal[open] select[name=to]")
        # A-02-01, not A-01-02: that one holds 600 of 800 and would now be refused (capacity, 5 Dec).
        await page.select_option("dialog select[name=to]","A-02-01"); await snap(page, "06-move-dialog")
        await page.click("#modal-ok"); await page.wait_for_selector(".toast.success >> text=Moved 300"); ok(True,"move modal: 300 moved RECV-01 -> A-02-01")
        await snap(page, "02-stock-desktop", full_page=True)
        # --- pick both lines, see allocation across pick face then bulk
        await page.goto(BASE+"#outbound"); await page.wait_for_selector('[data-action="pick"]')
        ok(await page.locator('[data-action="dispatch"]').first.is_disabled(), "dispatch disabled until fully picked")
        await page.locator('[data-action="pick"]').first.click(); await page.wait_for_selector(".toast.success >> text=Picked 48")
        t = await page.inner_text("#toasts"); ok("B-01-01 (36)" in t and "A-01-01 (12)" in t, "pick toast shows pick face 36 then bulk 12")
        await page.wait_for_timeout(300); await page.locator('[data-action="pick"]').first.click(); await page.wait_for_selector(".toast.success >> text=Picked 80")
        await page.wait_for_timeout(300)
        ok(not await page.locator('[data-action="dispatch"]').first.is_disabled(), "dispatch enabled when fully picked")
        tb = await page.evaluate("document.querySelector('.topbar').getBoundingClientRect().bottom")
        tt = await page.evaluate("document.querySelector('#toasts').getBoundingClientRect().top")
        ok(tt >= tb, f"toasts start below the top bar ({tt:.0f} >= {tb:.0f})")
        ok(await page.locator("#toasts .toast").count() <= 3, "at most 3 toasts on screen")
        await snap(page, "03-outbound-desktop", full_page=True)
        await page.locator('[data-action="dispatch"]').first.click(); await page.wait_for_selector("dialog#modal[open] input[name=carrier]")
        await snap(page, "07-dispatch-dialog")
        await page.click("#modal-ok"); await page.wait_for_selector(".toast.success >> text=Dispatched ORD-7001"); await page.wait_for_timeout(400)
        ok(await page.get_attribute('[data-outtab="shipped"]',"aria-selected")=="true", "after dispatch, Shipped tab shown")
        ok(await page.locator("article.shipped", has_text="ORD-7001").count()==1, "ORD-7001 visible under Shipped (no longer vanishes)")
        ok(await page.locator('.nav-btn[data-route="outbound"] .count').is_hidden(), "outbound badge clears at 0 open")
        # --- ledger shows the operator, audit stays in balance
        await page.goto(BASE+"#ledger"); await page.wait_for_selector("#rows tbody tr")
        ok((await page.locator("#rows tbody tr", has_text="Ramsin").count())>=5, "ledger rows attributed to Ramsin")
        await page.click('[data-reason="PICK"]'); ok(await page.locator("#rows tbody tr").count()==6, "ledger PICK filter -> 6 rows (3 seeded history + 3 from this flow)")
        await page.goto(BASE+"#audit"); await page.wait_for_selector(".verdict.ok"); ok(True,"audit IN-BALANCE after full loop")
        await snap(page, "08-audit-desktop", full_page=True)
        ok(await page.locator(".two-col .card", has_text="Throughput by operator").locator(".bar-row").count()>=1, "a manager sees how much each person moved")
        await page.goto(BASE+"__not_manager"); await page.goto(BASE+"#audit"); await page.wait_for_selector(".verdict.ok")
        people = page.locator(".two-col .card", has_text="Throughput by operator")
        ok(await people.locator(".bar-row").count()==0 and "For managers" in await people.inner_text(), "below manager the panel says who it is for, not that nobody worked")
        ok(await page.locator(".two-col .card", has_text="Throughput by movement").locator(".bar-row").count()>=3, "the totals stay visible to everyone")
        await snap(page, "08b-audit-not-manager", full_page=True)
        # --- server-side refusal surfaced verbatim (dispatch an already-dispatched order through the API path)
        # --- corrupt the ledger: badge must go red
        await page.goto(BASE+"__corrupt"); await page.goto(BASE+"#audit"); await page.wait_for_selector(".verdict.bad")
        ok(await page.locator("#integrity.bad").count()==1, "integrity pill turns red on discrepancy")
        ok("HL-BAT-0003" in await page.inner_text("#view"), "discrepancy names the SKU to count")
        await snap(page, "09-audit-bad", full_page=True)
        await page.goto(BASE+"#overview"); await page.wait_for_selector(".hero")
        ok(await page.locator(".q-item", has_text="discrepancy").count()==1, "work queue leads with the discrepancy")
        await ctx.close()

        # ---------------- dark mode, desktop
        await (await b.new_context(bypass_csp=True)).close()
        ctx = await b.new_context(bypass_csp=True, viewport={"width":1440,"height":900}, color_scheme="dark")
        page = await ctx.new_page(); await watch(page,"dark")
        await page.goto(BASE+"__reset"); await page.goto(BASE+"#overview"); await page.wait_for_selector(".hero"); await page.wait_for_timeout(500)
        bg = await page.evaluate("getComputedStyle(document.body).backgroundColor"); ok(bg!="rgb(242, 245, 249)", f"dark mode body bg {bg}")
        await snap(page, "10-overview-dark", full_page=True)
        await page.goto(BASE+"#stock"); await page.wait_for_selector("#stock-q"); await snap(page, "11-stock-dark")
        await ctx.close()

        # ---------------- tablet + phone: overflow on every route
        for name, opts in [("tablet", {"viewport":{"width":900,"height":1100}}), ("phone", p.devices["iPhone 13"])]:
            ctx = await b.new_context(bypass_csp=True, **opts); page = await ctx.new_page(); await watch(page,name)
            await page.goto(BASE+"__reset")
            for r in ROUTES:
                await page.goto(BASE+"#"+r); await page.wait_for_function("document.querySelector('#view').getAttribute('aria-busy')==='false'"); await page.wait_for_timeout(350)
                ov = await overflow(page); ok(ov<=0, f"{name} {r}: no horizontal overflow ({ov}px)")
                if r in ("overview","stock","outbound","inbound"): await snap(page, f"{name}-{r}", full_page=(name=="tablet"))
            if name=="phone":
                nav = await page.evaluate("getComputedStyle(document.querySelector('.sidebar')).position"); ok(nav=="fixed","phone: nav is a fixed bottom bar")
                h = await page.evaluate("Math.min(...[...document.querySelectorAll('.nav-btn')].filter(e=>e.offsetParent).map(e=>e.getBoundingClientRect().height))"); ok(h>=44, f"phone: nav targets >= 44px ({h:.0f})")
                await page.goto(BASE+"#stock"); await page.wait_for_selector('[data-action="move"]')
                await page.evaluate("localStorage.setItem('plimsoll.operator','Ramsin')"); await page.reload(); await page.wait_for_selector('[data-action="move"]')
                await page.locator('[data-action="move"]').first.click(); await page.wait_for_selector("dialog#modal[open]"); await page.wait_for_timeout(300)
                await snap(page, "phone-move-sheet")
            await ctx.close()
        await csp_suite(b)
        await uplift_suite(b)
        await create_suite(b)
        await products_suite(b)
        await corrections_suite(b)
        await slice2_suite(b)
        await capacity_suite(b)
        await putaway_suite(b)
        await mixed_face_suite(b)
        await dangerous_goods_suite(b, p)
        await signin_suite(b)
        await floor_suite(b, p)
        await floor_pick_suite(b, p)
        await layout_suite(b)
        await stock_views_suite(b)
        await assistant_suite(b, p)
        await b.close()
    # The guides show this version of the app, not an earlier one.
    from made_from import STAMP, made_from
    ok(STAMP.exists() and STAMP.read_text().split() == made_from().split(), "docs: the pictures in docs/images are of this version (if not: make docs-images, and read the guides that use them)")
    print("\n".join(log)); print("\n".join(problems) if problems else "\nNO PROBLEMS")
    print(f"\n{len(log)} passed, {len(problems)} failed")

def start_backend():
    proc = subprocess.Popen([sys.executable, str(HERE / "mock_backend.py"), str(WEB), str(PORT)])
    for _ in range(50):
        try:
            urllib.request.urlopen(BASE + "api/health", timeout=1); return proc
        except OSError:
            time.sleep(0.2)
    proc.kill(); sys.exit("mock backend did not start")

if __name__ == "__main__":
    backend = start_backend()
    try:
        asyncio.run(main())
    finally:
        backend.kill()
    sys.exit(1 if problems else 0)
