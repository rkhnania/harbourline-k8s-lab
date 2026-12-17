# Plimsoll design system — v2 (17 Dec 2026)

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
| Overview | **v2 — 17 Dec** |
| Phone navigation | **v2 — 17 Dec** (floating pill) |
| Stock | next: bays as cards with fill and filters with counts; a table view kept for desktop |
| Inbound / Outbound | then: documents as cards with progress, thumb-first actions on phones |
| Ledger, Audit | then: the tabs component; audit verdict as the hero |
| Map | chrome only (the 3D scene stays) |
| Landing, Floor app | align to v2 tokens |
