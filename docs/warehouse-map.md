# The warehouse map

Moved out of the README on 26 Dec 2026.

![Harbourline Sydney DC in 3D: pallet racking, pick-face shelving, docks and staging](images/warehouse-3d.png)

Open Plimsoll, see the whole warehouse, click any rack, see its stock and free
space.

- **The layout is data, not a drawing.** [`layout/harbourline-sydney-lab/`](../layout/harbourline-sydney-lab/)
  describes a 72 × 48 m distribution centre as CSV: six docks, staging,
  QC, packing, four pallet aisles (8 bays × 4 levels a side), four pick-face
  aisles, floor bulk, returns, quarantine and a segregated dangerous-goods store.
  **469 locations**, each with a code from its place in the hierarchy
  (`WH01-A01-R01-B01-L01`) and a short form for the rack label. Every number is
  lab data, marked as such and approved for the lab; real measurements replace
  it through the same import.
- **Today's nine locations are kept**, not renamed: `existing_codes.csv` maps
  each into its slot, so the ledger's history stays valid.
- **3D, generated from those files** ([`3d.html`](../layout/harbourline-sydney-lab/3d.html),
  three.js): blue-and-orange pallet racking with braced end frames, teal pick
  shelving, docks with trailers, painted zones and floor tape. Click any bay for
  its code, type, capacity, free space and load line. A forklift and pickers
  move on their routes; that layer is a labelled simulation until tasks exist.
- **Live in the Portal** as the [Map](https://harbourline.hl.internal/#map): the
  layout is imported into the database (migrations 005 and 006) and the colours
  come from the stock records.
- **Not built:** pick routes, heatmaps and a layout editor.
