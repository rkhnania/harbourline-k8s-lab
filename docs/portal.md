# The Portal and the Floor app

Moved out of the README on 26 Dec 2026.


![Plimsoll Portal — Overview](images/portal-overview.png)

The operator's console for the whole warehouse loop — **receive → putaway →
pick → dispatch** — with a button for every verb. Plain HTML, one stylesheet and
a script per concern (`web/js/`: sign-in, API, charts, search, one file per
view), served by nginx with **no framework, no build step, no external
requests**: no CDN, icons drawn inline, and its typeface (Barlow, SIL OFL)
shipped in the image. Nothing for Trivy to scan and nothing to break when a
third party moves. With no inline code, nginx sends
a strict **Content-Security-Policy** (`script-src 'self'`), and the UI tests run
under that same policy.

- **Design (v3, 17 Dec 2026).** Dark-first (light mode on a toggle), smoked
  glass on a blue-grey ground, round controls, and **objects whose fill is the
  data**: every pick face is a drum filled to its level, each card glowing its
  state — green stocked, orange low, graphite empty, red over capacity or mixed
  — and the four zones are shipping containers filled by bays in use. The page
  uses the whole window, from a 2560 px monitor to a phone with a floating
  bottom bar. Rules and rationale: [design system](design-system.md).
- **Overview** leads with the **pick faces** (tabs with counts: low, empty,
  needs a move), each with its one action — replenish from bulk, or move the
  excess out. Beside them, **Suggestions** (the next thing to do, as a sentence
  with its button) and **Tasks**: discrepancies first, then orders ready to
  dispatch, picks, receipts due and faces running low. Below, **stock on hand
  day by day** (7/14/30 days, hover or arrow keys to read a day, a table view)
  rebuilt from the movement ledger by Insight's `/reports/daily`.
- **Search anywhere** (`Ctrl K` or `/`): SKUs, locations, orders and receipts,
  straight to the document. A question goes to Plim.
- **[Plim, the Assistant](assistant.md)** answers questions in plain words from
  Plimsoll's own records, from the star in the side menu, the box on the Overview
  or search. It can read, never change. VM cluster only.
- **New order, New delivery** (30 Dec 2026), on Outbound and Inbound, for
  supervisors and above. Plimsoll gives the number. The order form says how much
  of each product is free and warns when it is not enough, but never refuses;
  the delivery form says which bay dangerous goods will go to. "Send by" and
  "Expected on" are optional: with a date, the work is sorted by it and shown as
  late once it has passed. Sending the same form twice makes one order.
- **Products** (30 Dec 2026), the second tab on Stock: what the warehouse can
  order in, store and send. Supervisors and above add one or change its name,
  its unit and whether it is dangerous goods. The code never changes, and the
  dangerous goods marking is fixed while there is any in the warehouse.
- **Cancelling.** An order nobody has picked from, or a delivery nobody has
  received from, can be cancelled, with a reason. It stays on record under
  Cancelled with a name and a time, and it is final.
- **Stock corrections** (2 Jan 2027). When a shelf and Plimsoll disagree, press
  **Correct** on that bay and type what you counted. Anyone can report it; the
  figure changes when a supervisor approves it, on the Corrections tab. A
  supervisor may approve their own small one at once. From a product's limit (50,
  set in Edit product) somebody else has to, and what was corrected for that
  product the same day counts towards it. The ledger keeps what happened, who
  reported it and who approved it.
- **A panel per SKU**: every location it is in, its own 30-day history and its
  latest movements, one click from any stock line.
- **Pick lists**: each open order line says which locations to pick from, by
  Core's own rule (pick face first, then the smallest bulk holding), allocated
  oldest order first so two orders never claim the same units — and a
  shortfall is shown before anyone walks to an empty bay.
- **The ledger by period** (today / 7 / 30 days / all), paged from Core, and
  **exported to CSV** in the browser with the same filters.
- **Sign-in required.** Keycloak single sign-on (OIDC, PKCE): signed out, the
  Portal shows a sign-in screen and calls nothing. Every movement is written to
  the ledger as `user/<username>` — taken from the verified token, in the same
  transaction as the stock change. See [identity](identity.md).
- **Refusals are shown verbatim.** The database enforces the invariants; when it
  declines (409), the Portal shows the constraint and the numbers rather than a
  generic error.
- **The integrity pill** in the top bar is the reconciliation verdict, live — an
  inconsistent warehouse is visible before any dashboard alerts.
- Works from 375px phones to wide desktops, light and dark, keyboard included
  (`/` search, `R` refresh). Each view has its own URL.

| Stock — every bay as a drum (or a table), zone tabs, dangerous-goods badges | Audit — when the ledger and the balance disagree |
|---|---|
| ![Stock](images/portal-stock.png) | ![Audit out of balance](images/portal-audit-out-of-balance.png) |

![Light mode on a laptop, and an iPad](images/portal-dark-and-tablet.png)
![Phone: the Overview, the pick faces, and Stock](images/portal-phone.png)

| New order, on Outbound | Products, on Stock |
|---|---|
| ![New order](images/portal-new-order.png) | ![Products](images/portal-products.png) |

![Corrections: one waiting that any supervisor can approve, one that needs somebody else](images/portal-corrections.png)

## Plimsoll Floor — the operator app for phones

![Plimsoll Floor on an iPhone: home, picking an order, the load line](images/floor-strip.png)

Scan-first Pick, Replenish, Put away and Move, installable from Safari or Chrome. The
**load line is a drum**: what is in the bay, what you are adding (striped), and
anything past the line spilling over the lid in red — "will it fit?" answered
before anything is lifted, and refused in the warehouse's own words when it
won't. [How it works](floor-app.md) ·
**[try it on an iPhone](floor-iphone-guide.md)** ·
[public demo](https://plimsoll-floor.harbourline-lab.workers.dev)

**Tested in a browser on every push**: every check runs in headless Chromium against a
stand-in for Core and Insight that mirrors their refusal bodies and date format
— navigation, every warehouse verb, validation, the audit turning
OUT-OF-BALANCE, dark mode, and no horizontal scrolling on any view at tablet or
phone width, sign-in with PKCE against a stand-in Keycloak, the Floor app's
flows on an iPhone, and real layout codes on screens from 390 to 2560 px wide.
`make test-web` runs the same suite locally; `make docs-images` regenerates
every screenshot in this README from the same stand-in.

**Every screen in Figma**, captured from the running Portal as editable layers
at desktop, tablet and phone width:
[Plimsoll WMS — Portal screens](https://www.figma.com/design/daP7CNjdXlz5OhCTpCVsce).
`make figma-capture` regenerates the import files when the Portal changes.

## Running it locally, and the API

```bash
docker network create harbour-net
docker volume create hl-pgdata
docker run -d --name hl-db --network harbour-net \
  -e POSTGRES_PASSWORD=changeme \
  -v hl-pgdata:/var/lib/postgresql/data postgres:16-alpine
docker build -t harbourline/api:latest ./api
docker run -d --name hl-api --network harbour-net -p 8080:8080 \
  --env-file api/db.env harbourline/api:latest
```

`api/db.env` holds credentials and is intentionally not committed — see
`api/db.env.example`.

**Core** (`/api/v1/` behind the Portal, described by [`/api/v1/openapi.json`](http://harbourline.localtest.me/api/v1/openapi.json); the unversioned `/api/` paths still work for the Portal and Deck) — reads: `/stock` · `/skus` · `/locations` ·
`/movements` · `/receipts` · `/orders` · `/shipments`; the four transactional
verbs: `POST /receipts/<id>/receive` · `POST /putaway` ·
`POST /orders/<id>/pick` (with `from`, only that bay) · `POST /orders/<id>/dispatch`; records, for
supervisors: `POST /orders` · `POST /receipts` · `POST /orders/<id>/cancel` ·
`POST /receipts/<id>/cancel` · `POST /skus` · `POST /skus/<sku>`; corrections:
`GET` and `POST /corrections` · `POST /corrections/<id>/approve` ·
`POST /corrections/<id>/refuse`; plus `/health`,
`/config` (non-sensitive effective configuration) and `/dbcheck`.

**Insight** (`/reports/`): `reconciliation` · `stock` · `throughput` · `daily` · `suggestions` ·
`open-orders` · `summary` · `carriers`.

**Tests:** `make test-api` · `make test-reports` · `make test-deck` ·
`make test-web` · `make test-migrations` — each in a throwaway container on CI's Python, never WSL's.
