# Harbourline Sydney DC: lab reference layout (approved 8 Dec 2026)

**Every number in this folder is lab data, drafted on 8 Dec 2026. None of it is measured from a real building.** The warehouse map brief (section 12 K) rules out inventing a layout, so this is offered as configuration for Ramsin to approve, change or replace. Ramsin approved it on 8 Dec 2026, after reviewing it in 3D (`3d.html`). Real measurements can replace it later through the same CSV import without any change to the map code.

Plan: https://claude.ai/artifact/2zmatiZnSq1QiHbErpW1Ui

![preview](preview.png)

## What it describes

- A 72 × 48 m building. Origin is the north-west corner; x runs east and y runs south, in metres.
- Six dock doors on the north wall: three receiving and three despatch (U-flow, one yard).
- Goods-in staging (4 lanes), QC, packing and despatch marshalling (4 lanes) run along the docks.
- The main forklift aisle runs east–west behind them.
- Pallet racking:
    - aisles A01–A04, two racks per aisle (back-to-back between aisles)
    - 8 bays × 4 levels per rack, bays 2.7 m wide
    - 256 locations
- Floor bulk: 6 block-stack bays.
- A replenishment drop zone sits between bulk and the pick faces.
- Pick-face shelving:
    - aisles B01–B04, 8 bays × 3 levels per rack, bays 1.8 m wide
    - 192 locations
- Returns, quarantine and a segregated dangerous-goods store.
- A rear one-way forklift aisle and a pedestrian walkway.
- **469 locations** in total.

## Files (the M1 importer reads these)

| File | Rows | Holds |
| --- | --- | --- |
| `warehouse.csv` | 1 | WH01, size, the code template `{wh}-{aisle}-{rack}-{bay}-{level}` |
| `location_types.csv` | 9 | Capacity in units, max kg, max m³, storable/pickable per type |
| `areas.csv` | 20 | Docks, areas, routes and walkway as rectangles |
| `racks.csv` | 16 | Each rack run: position, depth, bay width, bays, levels, the aisle it faces |
| `floor_locations.csv` | 21 | Lanes, QC, floor bulk, returns, quarantine, DG bays |
| `existing_codes.csv` | 9 | Today's codes, kept, and the slot each occupies (decision 8 Dec) |

`preview.svg`/`preview.png` are drawn from the same data by `gen.py` (kept outside the repo).

## Today's nine codes

They are kept as they are and mapped into the hierarchy:

- `RECV-01` and `RECV-02` are goods-in lanes 1 and 2.
- `A-01-01`, `A-01-02` and `A-02-01` are the first two bays of rack A01-R01.
- `B-01-01`, `B-01-02` and `B-02-01` are the first two bays of pick rack B01-R01.
- `DISP-01` is despatch lane 1.

Their capacities stay as they are today (800, 200, 2000 and 5000 units).

## To approve or change

- [ ] Building size, and docks on one wall (U-flow) rather than opposite walls (I-flow).
- [ ] Rack counts: 4 pallet aisles × 8 bays × 4 levels; 4 pick aisles × 8 bays × 3 levels.
- [ ] Capacities per location type (`location_types.csv`).
- [x] A dangerous-goods store exists, one class per bay (23 Dec 2026): `WH01-DG-01` takes class 9 (HL-BAT-0003, UN3480), `WH01-DG-02` class 3 (HL-FLU-0004, UN1268). The class is the `dg_class` column of `floor_locations.csv`; Core enforces it (migration 006).
- [ ] The rear forklift aisle is one-way westbound; the walkway is pedestrian-only.
