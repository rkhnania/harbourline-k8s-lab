# Dangerous goods

Plimsoll stores dangerous goods only in a bay marked for their class, and puts
nothing else in that bay. Added 23 December 2026 (migration 006).

| Bay | Accepts | Today |
|---|---|---|
| `WH01-DG-01` | Class 9 | HL-BAT-0003, lithium-ion cells (UN3480) |
| `WH01-DG-02` | Class 3 | HL-FLU-0004, hydraulic fluid (UN1268) |

## The rule

1. Dangerous goods may be stored only in a bay for their class.
2. A dangerous goods bay takes only that class: no ordinary stock, no other class.
3. Receiving and despatch lanes are exempt, because every delivery passes through.
4. A UN number with no class on file is refused everywhere but the lanes.
   Unknown is not the same as safe.
5. Goods already in the wrong bay can always be moved out, and never added to.

The rule is a trigger on `stock`, so it holds for the Portal, the Floor app, the
Deck scanners, and a person typing SQL. Before it, the Portal and Floor
*suggested* a safe bay and Core accepted any; the lab's own lithium cells sat in
ordinary bulk.

## What each part does

| Where | What you see |
|---|---|
| Core | 409, `constraint: dangerous_goods`, with the class, the reason in words, and the bays that would accept the goods |
| Portal, Overview | Goods in the wrong bay are a critical task and the first suggestion, with the right bay filled in |
| Portal, Move | Only the right bays and the lanes are offered |
| Floor | One suggestion, the right bay. A wrong one is refused with "Take it to WH01-DG-01" |
| Deck | `ERR  A-02-01 no dangerous goods - go to WH01-DG-01` |
| Map | The bays are live, and say what they accept |

## Two decisions

**The bays are zone `BULK`.** Dangerous goods are good, sellable stock, and
picking takes from pick faces and bulk. What is special about these bays is what
they accept, so that is a column of its own (`locations.dg_class`). Returns, QC
and quarantine are the opposite case, stock that must *not* be picked, and wait
for stock status.

**The migration moved no stock.** Changing a row does not move a pallet. The
Portal lists what is in the wrong place; an operator moves it, and the ledger
records who and when.

## Adding a UN number

Add it to `un_numbers` in a new migration, with its class from the Australian
Dangerous Goods Code or the safety data sheet. Until then the SKU can be
received and nothing else.

## Limits

- **This is a lab rule, not compliance advice.** It separates goods by class. It
  does not cover quantity limits, placards, bunding, fire protection, packing
  groups, subsidiary risks or distances between bays.
- One class per bay. A real store may allow compatible classes together.
- A SKU cannot be marked or unmarked while any of it is in the warehouse
  (migration 008). A bay whose class changes later is not re-checked against
  stock already there; the Portal would show it as misplaced.
