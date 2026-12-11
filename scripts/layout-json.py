#!/usr/bin/env python3
"""Turn a layout folder (CSV, approved configuration) into the JSON the Portal's Map view draws.

    python3 scripts/layout-json.py layout/harbourline-sydney-lab web/data/layout.json

The CSVs stay the source of truth; this file is generated, committed so the
Portal image has no build step, and checked for drift in CI (web tests). The
next step (M1, migration 005) loads the same CSVs into Core, and the Map then
reads GET /v1/layout instead of this file - the drawing code does not change.
"""
import csv, json, pathlib, sys

src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
rd = lambda f: list(csv.DictReader(open(src / f, newline="", encoding="utf-8")))
data = {"warehouse": rd("warehouse.csv")[0], "types": rd("location_types.csv"), "areas": rd("areas.csv"),
        "racks": rd("racks.csv"), "floor": rd("floor_locations.csv"), "existing": rd("existing_codes.csv")}
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
print(f"{out}: {len(data['racks'])} racks, {len(data['floor'])} floor locations, {len(data['existing'])} kept codes")
