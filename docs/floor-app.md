# Plimsoll Floor — the operator app

A phone or handheld app for the people moving stock. Installable from the
browser (Add to Home Screen), no app store, one codebase for iPhone and Android.
It is the Portal's code under a second entry: `web/floor/`, served at `/floor/`.

| | |
|---|---|
| On the VM cluster | `https://harbourline.hl.internal/floor/` (sign in with Keycloak) |
| On kind | `http://harbourline.localtest.me/floor/` |
| Public demo | Cloudflare Workers, lab data in memory — see [Demo on Workers](#demo-on-cloudflare-workers) |
| Test labels | `/floor/labels.html` — real Code 128 labels to scan from a screen |
| **Step-by-step** | [Deploy and test on an iPhone](floor-iphone-guide.md) — setup, the demo link and QR code, six tests, the labels, troubleshooting |

## Slice 1 (12 Dec 2026): Replenish, Put away, Move

All three are one verb in Core — `POST /api/putaway` — so slice 1 needed no
backend change.

The flow is the RF gun's: **a scan selects, a button acts.**

1. **The bay you take from.** A task shows the bay's label; a wrong bay is
   refused in words ("That is A-02-01. This task takes from A-01-01").
2. **The item.** A task asks for the item's scan, which is its check. An ad hoc
   Move at a bay holding one item skips this step: there is nothing to choose.
3. **How many, and where to.** Scan the destination, or tap a suggestion:
   the pick face that holds the SKU, then bulk that holds it, then the
   **smallest empty bay it fits** (best fit — big floor bays stay free for big
   loads). Dangerous goods are only ever suggested a bay for their class.
4. **The load line.** Before anything moves, the bay is drawn as a drum (v3,
   17 Dec 2026): green for what is there, striped teal for what you add, the
   dashed ring at the top for the load line, and anything past it spilling over
   the lid in red, with a key in numbers beside it. The button says exactly
   what will happen ("Move 164 to B-01-01").

**Refusals come back in the warehouse's terms**, checked on the phone first and
by Core again (Core wins a race):

| Core's refusal | Floor says |
|---|---|
| `location_capacity` (migration 003) | "Over the load line by 20 … room for **80**, not 100. Nothing has moved." + **Move 80 instead** |
| `pick_face_one_sku` (migration 004) | "B-02-01 is another SKU's pick face … for **HL-STR-0005**" |
| `dangerous_goods` (migration 006) | "Wrong bay for dangerous goods. HL-BAT-0003 is UN3480, class 9. A-01-01 is an ordinary bay. Take it to **WH01-DG-01**." |
| insufficient stock | "Only 40 here … Someone may have taken some." |

Every move carries an **Idempotency-Key**, so a retry after a dropped reply on
warehouse Wi-Fi cannot move the same stock twice (`api.js` now passes the
caller's headers through).

**Mistakes are said where the eyes are** — inline at the top of the screen with
a double buzz (Android), not a toast over the bay label.

## Slice 2 (2 Jan 2027): Pick

A customer's order, bay by bay (`web/floor/pick.js`). The most urgent order is on
top: late, then dated, then the oldest. What cannot be picked for want of stock
is said in the list, before anyone walks.

1. **Go to the bay** and scan it. Another bay of the same order is accepted and
   done first; any other is refused.
2. **The product**, scanned. A wrong one is refused.
3. **Take 36.** The number is filled in. Core takes it from **the bay that was
   scanned** (`from` in `POST /orders/<id>/pick`), so the ledger says where
   somebody really stood, and the next stop comes up.

- **The stops** follow Core's own rule, pick face first and then the smallest
  bulk holding, in the order of the bay codes. After each one the rest are worked
  out again from what the warehouse holds now.
- **Each Take is saved by itself.** Stop halfway and anyone can go on.
- **Fewer than planned?** It asks whether that is all there is. If so, a stock
  correction goes to a supervisor ([Portal](portal.md)), and until it is decided
  Floor sends nobody to that bay for the missing stock.
- **A lost connection:** it says "Not saved yet" and holds the number still.
  Pressed again it is the same request, so it counts once.
- **Two pickers, or an order cancelled meanwhile:** Core refuses, and the screen
  shows what is left.

Sending the order is still done in the Portal.

## Scanning

| Input | Where |
|---|---|
| Hardware scanner (handheld trigger, Bluetooth ring) | Types into the scan box + Enter. Nothing special needed. |
| Camera, `BarcodeDetector` | Chrome on Android |
| Camera, zxing (`web/vendor/zxing`, Apache-2.0, 332 KB, loaded on demand) | iOS Safari, which has no `BarcodeDetector` |
| Typing | Always |

Labels are **Code 128** — what rack and carton labels carry. Bays carry their
full layout code (`WH01-A01-R01-B01-L01`); Floor maps it to the code Core kept
(`A-01-01`), so either label works. `web/floor/code128.js` draws them;
the UI tests decode every label on the test sheet with zxing, which proves the
encoder and the iPhone's decoder together.

The camera needs:
- **a secure, trusted origin** — HTTPS the phone trusts. The self-signed
  `*.hl.internal` wildcard is not enough on a phone (the Workers demo and a
  Cloudflare Tunnel are);
- **`Permissions-Policy: camera=(self)`** — was `camera=()` site-wide until this
  slice. Only Plimsoll's own pages may ask; the person is still asked.

## Installable

`manifest.webmanifest` (scope `/floor/`, standalone, portrait, maskable icon),
`apple-touch-icon`, `apple-mobile-web-app-*` metas, safe-area padding for the
iPhone's notch and home bar. The CSP gained **`manifest-src 'self'`** — without
it `default-src 'none'` blocks the manifest silently: the page works and simply
never offers to install. No service worker yet (offline shell is slice 4).

## Sign-in

Same Keycloak client as the Portal (`plimsoll-portal`). `auth.js` now returns
to the page that started the sign-in (`/floor/` or `/`), both covered by the
realm's `harbourline.<domain>/*` redirect rule. Where no Keycloak sits beside
the host (the demo, tests), Floor asks for a name and records moves as
`floor/<name>`; with a token, Core records the token's user.

## Demo on Cloudflare Workers

`cloudflare/floor-demo/` — the real Floor files plus a Worker standing in for
Core: three orders to pick, the same 464 locations (built from the same `layout.json` as migrations
005 and 006), Core's refusal bodies, Idempotency-Key replay, this morning's delivery
waiting in Receiving. In-memory, resets every six hours or at `/demo/reset`.
Same security headers as the cluster's nginx. Free tier.

```
make floor-demo                      # builds cloudflare/floor-demo/dist from web/
cd cloudflare/floor-demo && npx wrangler login    # once, in the browser
npx wrangler deploy                  # prints https://plimsoll-floor.<account>.workers.dev
```

On the iPhone: open the URL in **Safari** → Share → **Add to Home Screen**.
Open `labels.html` on the PC and scan the labels off the screen.

## Tests

`web/tests/test_portal.py` → `floor_suite`: checks under the production CSP
on an iPhone 13 profile — the replenish task end to end into Core's ledger,
wrong bay and wrong item refused, the load line, Move N instead, a race where
another scanner fills the bay first (Core's 409 with today's numbers), the
pick-face rule, target sizes, the manifest, and every label decoding,
drawn wide enough for an ordinary monitor.

## Next

1. **Real data on the phone:** Tailscale, chosen on 19 Dec 2026 (only his own
   devices, nothing public).
2. Receiving, several orders in one walk, reporting a correction from any bay.
3. Offline shell (service worker) and a "scanner attached" setting so a
   handheld's trigger is focused without a tap.
