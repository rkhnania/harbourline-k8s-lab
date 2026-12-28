# Plimsoll design system — v3 (17 Dec 2026)

## Plim (28 Dec 2026)

The Assistant has its own mark, name and colours: [assistant-brand.md](assistant-brand.md).
The star is only ever the Assistant. The plain sparkle stays for everything else.

## v3.1 (17 Dec 2026, later): real screens, real codes, and Floor

- **The page uses the whole window.** v2 capped `.view` at 1380 px, so on a
  2560 px monitor half the screen was empty and maximising did nothing. Pick
  faces now fill the row (`auto-fill`, 210 px minimum): 7 a row at 2560, 3 at
  1440, 2 on a phone.
- **Real location codes.** Live pick faces are `WH01-B04-R02-B07-L03`, not
  `B-01-01`; the code sizes to its card (container query) and breaks at hyphens.
  `layout_suite` in the UI tests loads real codes at 2560, 1440, 834 and 390 px
  and fails if any text leaves its card.
- **Floor in the same design** (`web/floor/`): greeting and date pill, work as
  state-glowing cards, refills shown as drums, and the **load line as a drum** -
  green what is there, striped teal what you add, red spilling over the lid for
  anything past the line. The rack-label plates are unchanged: they match the
  labels on the steel.
- **One set of drawings**, `web/js/art.js` (drum, load drum, container,
  `pctText`), used by the Portal and Floor and copied into the Workers demo.
- **Screenshots are generated**, not taken by hand: `make docs-images`
  (`web/tests/capture_docs.py`) rebuilds every Portal and Floor picture in
  `docs/images` from the mock backend, so they can't go stale after a redesign.

## v3: closer to the references

Ramsin's follow-up to v2: make it look "as close as the pics". v2 borrowed the
references' ideas; v3 takes their look as well:

| Reference | v3 in Plimsoll |
|---|---|
| Solid 3D drums whose fill is the data, white % chip on the surface, black status tag (EMPTY, CLOSED) | Pick faces are shaded drums (`drumSvg`, overview.js): liquid in the state colour, chip sits on the surface, tag says Empty / Over / Mixed. The mark on the drum is a Plimsoll line, not a recycling symbol |
| Cards glow their state from below: red, green, orange, graphite | `.face` / `.zbox` with `--st-card` per state |
| Large code top-left, round `…` button top-right | Location code + a round `…` that opens Stock at that location |
| Tabs with counts, white pill selected | Pick faces: All · Low · Empty · Needs a move · Stocked (filter in place) |
| Suggestions: sparkle title, `1 of N`, round arrows, `↗ action` | Same, the action is the real one (Replenish, Pick, Dispatch, Receive) |
| Tasks: black cards, coloured tag (Critical, System), To-Do outline, See all | The work queue: Critical / Ready / To-do tags; See all past eight |
| Icon rail with a white disc for the current page, teal count badges | The shell from 720 px up; labels kept for screen readers and as tooltips |
| Round pills in the top bar (weather, date, score) | Date and site pills on the Overview; round controls in the top bar |
| "How can I help you?" bar floating at the foot | Plimsoll's search (same palette as Ctrl K), desktop only |
| Phone: two cards a row, floating nav with a lighter pill for the current page | Same |
| Blurred blue-grey photo ground | A soft blue-grey gradient ground (no image to download) |

Not taken: the weather, the football score and the avatar photo. The AI chat was
left out too, until Plimsoll had a real one: [Plim](assistant.md), 26 Dec 2026.

Light mode still works; the drum cards stay dark graphite in it, because the
drums are drawn for a dark card.

---

# v2 (17 Dec 2026) — kept for the record

The redesign brief: a premium, consistent product across desktop, iPad,
Android and iPhone; each page shaped to its own job; every existing behaviour
kept. References were three shots of a waste-container platform (dark glass
panels, containers whose fill is the data, a suggestions + tasks rail, a
floating pill nav on phones). What was taken, and why:

| In the references | Why it works | In Plimsoll |
|---|---|---|
| Each container drawn as an object whose **fill is the data** | State is read before any number | Zones are **shipping containers that fill** with bays in use; pick faces are **bins that fill** |
| Cards **tinted by state** + a status chip | Colour carries meaning | Pick faces: green stocked, orange low, grey empty, red over/mixed |
| A **rail** of Suggestions and Tasks with tabs and counts | The next action is always in view | *Suggested next* (one actionable sentence + its button) and the *Work queue* with All · Urgent · Inbound · Outbound · Stock |
| A **floating pill nav**, icons only, on phones | Thumb reach; no cut-off labels | The phone bottom bar became a floating pill; labels stay for screen readers |
| Glass panels, large radii, a lit backdrop | Depth without clutter | `css/system.css` tokens, inherited by every page |
| Football scores, weather | Decoration | Not taken |

The palette did not change: "dark harbour" (8 Dec) already sits where the
references sit. Light mode is kept and checked.

## Files

| File | Owns |
|---|---|
| `web/css/portal.css` | base tokens (colour, type, radii), every existing component |
| `web/css/system.css` | **v2 layer**: backdrop and glass, radius scale, state fills, tabs with counts, the phone's floating nav |
| `web/css/overview.css` | the Overview's own layout, per breakpoint |

New page styles go in their own file (`css/<page>.css`), using system tokens.

## Tokens (v2)

| Token | Use |
|---|---|
| `--r-xl` 24px | panels (`.card.panel`) — 20px on phones |
| `--r-lg` 16px | cards inside panels |
| `--glass`, `--glass-line` | panel fill and edge over the backdrop |
| `--st-ok / -low / -over / -empty` (+ `-ink`) | the four states a stocked object can be in |
| `--z-recv / -bulk / -pick / -desp` | zone identity (also the Map and the Floor app's plates) |

**State vs identity:** zones are coloured by what they *are* (identity, as on
the Map); bays, bins and faces by what they *need* (state). Never both on one
object.

## Components

- **`.card.panel`** — the page's panels: glass, 24px radius, head without a rule.
- **`.q-tabs`** — filter tabs with counts (`button[aria-selected]` + `<span>` count). Filters in place; nothing refetches.
- **`.art` + `.pct`** — a drawn object with its percentage chip. Percentages via `pctText()`: never rounds a real amount down to "0%" (says `<1%`).
- **`.st-*` / `.tinted`** — state tint from below, as in the references.
- **Suggestion** — one sentence that names the object and the amount, and the button that does it.

## Breakpoints

| Width | Layout |
|---|---|
| ≥ 1240 | sidebar · content · rail (380px) |
| 720–1239 | icon rail; one flow ordered by what is done next; rail cards pair up |
| < 720 | floating pill nav; one column; objects two-up; full-width actions |

## Rules

- Keep every test hook and every behaviour; change presentation. The Portal
  suite (157 checks) must pass unchanged in what it asserts.
- Order by what the user does next, not by data type.
- Every target ≥ 44px; nothing scrolls sideways at 390px; reduced motion respected.
- Copy says the object and the amount ("Refill 164 × HL-PAL-0001 from A-01-01"), never "Click here".

## Roll-out

| Page | Status |
|---|---|
| Overview | **v3 — 17 Dec** (drums, state cards, Suggestions, Tasks) |
| Shell | **v3 — 17 Dec** (icon rail, round top-bar controls, floating search on desktop, floating pill nav on phones) |
| Stock | **v3 — 19 Dec** (bay cards with drums, or the table; zone tabs with counts; default cards under 1100 px, choice remembered) |
| Inbound / Outbound | **v3 — 19 Dec** (each receipt and order a glowing card with its load drawn as a container filling as it is received or picked; pill tabs, inputs and buttons) |
| Ledger, Audit | **v3 — 19 Dec** (Ledger: period totals before the rows, pill tabs, four-line movements on a phone; Audit: the verdict as a glowing hero, pill bars) |
| Map | chrome only (the 3D scene stays) |
| Floor app | **v3 — 17 Dec** |
| Landing | align to v3 tokens |
