-- 005: the warehouse layout becomes data (11 Dec 2026, warehouse map M1).
--
-- Until now Plimsoll knew nine locations and nothing about where they are.
-- This loads the APPROVED lab layout (layout/harbourline-sydney-lab, every
-- number lab data, approved by Ramsin 8 Dec 2026) and creates the locations it
-- describes, so stock can be put away into them and the Portal's Map shows them
-- live. The CSVs are the source; this file was generated from them once and,
-- like every migration, is never edited after it is applied.
--
-- WHAT THIS DOES
--   1. Layout tables: warehouses, location_types, areas, racks.
--   2. locations gains its place in the building: full_code (the hierarchical
--      code, WH01-A01-R01-B01-L01), area, aisle, rack, bay, level, type.
--   3. Today's nine codes are KEPT (decision 8 Dec): upserted with their place
--      in the hierarchy. On a live database they exist and only gain columns;
--      on a fresh one they are created here and seed.sql's ON CONFLICT DO
--      NOTHING leaves them alone. Either order gives the same rows.
--   4. Every other rack bay is generated from the rack rows (bays x levels),
--      skipping any slot a kept code already occupies. Floor lanes and floor
--      bulk bays come from the layout's floor list.
--
-- WHAT IT DOES NOT DO, ON PURPOSE
--   QC, returns, quarantine and the DG store (7 locations) are in the layout
--   tables but NOT created as locations yet. The zone list is RECV, BULK, PICK,
--   DISP, and picking allocates from BULK and PICK: a quarantine bay zoned BULK
--   would be picked from. Those wait for stock status (roadmap R1).
--
-- Capacities come from location_types; the kept codes keep their own.

CREATE TABLE warehouses (
    code          text    PRIMARY KEY,
    name          text    NOT NULL,
    width_m       numeric NOT NULL CHECK (width_m > 0),
    depth_m       numeric NOT NULL CHECK (depth_m > 0),
    code_template text    NOT NULL,
    data_source   text    NOT NULL
);

CREATE TABLE location_types (
    code           text    PRIMARY KEY,
    name           text    NOT NULL,
    capacity_units integer NOT NULL CHECK (capacity_units > 0),
    max_weight_kg  numeric NOT NULL CHECK (max_weight_kg > 0),
    max_volume_m3  numeric NOT NULL CHECK (max_volume_m3 > 0),
    storable       boolean NOT NULL,
    pickable       boolean NOT NULL,
    notes          text
);

CREATE TABLE areas (
    code         text    PRIMARY KEY,
    warehouse    text    NOT NULL REFERENCES warehouses(code),
    name         text    NOT NULL,
    type         text    NOT NULL,
    x_m          numeric NOT NULL, y_m numeric NOT NULL,
    w_m          numeric NOT NULL CHECK (w_m > 0), h_m numeric NOT NULL CHECK (h_m > 0),
    restrictions text
);

CREATE TABLE racks (
    aisle         text    NOT NULL,
    rack          text    NOT NULL,
    area          text    NOT NULL REFERENCES areas(code),
    x_m           numeric NOT NULL, y_m numeric NOT NULL,
    depth_m       numeric NOT NULL CHECK (depth_m > 0),
    bay_width_m   numeric NOT NULL CHECK (bay_width_m > 0),
    bays          integer NOT NULL CHECK (bays > 0),
    levels        integer NOT NULL CHECK (levels > 0),
    face          text    NOT NULL CHECK (face IN ('E', 'W', 'N', 'S')),
    location_type text    NOT NULL REFERENCES location_types(code),
    PRIMARY KEY (aisle, rack)
);

ALTER TABLE locations
    ADD COLUMN full_code     text UNIQUE,
    ADD COLUMN warehouse     text REFERENCES warehouses(code),
    ADD COLUMN area          text REFERENCES areas(code),
    ADD COLUMN aisle         text,
    ADD COLUMN rack          text,
    ADD COLUMN bay           integer CHECK (bay > 0),
    ADD COLUMN level         integer CHECK (level > 0),
    ADD COLUMN location_type text REFERENCES location_types(code);

INSERT INTO warehouses VALUES ('WH01', 'Harbourline Sydney DC', 72, 48, '{wh}-{aisle}-{rack}-{bay}-{level}', 'LAB - drafted 2026-12-08, not measured');

INSERT INTO location_types VALUES
  ('PALLET_RACK', 'Pallet rack position', 800, 1000, 1.7, true, false, '1 pallet 1.2 x 1.0 x 1.4 m'),
  ('FLOOR_BULK', 'Floor block-stack bay', 3200, 4000, 6.7, true, false, '4 pallets, 2 high'),
  ('PICK_SHELF', 'Pick-face shelf bin', 200, 150, 0.6, true, true, 'hand-pick height'),
  ('DOCK_LANE', 'Staging lane', 2000, 8000, 13.4, true, false, '8 pallets on the floor'),
  ('DESPATCH_LANE', 'Despatch lane', 5000, 8000, 13.4, true, false, 'marshalled orders'),
  ('QC_BAY', 'Inspection bay', 400, 1000, 1.7, true, false, 'held for checks'),
  ('RETURNS_BAY', 'Returns bay', 400, 1000, 1.7, true, false, 'awaiting disposition'),
  ('QUARANTINE_BAY', 'Quarantine bay', 400, 1000, 1.7, true, false, 'blocked stock only'),
  ('DG_BAY', 'Dangerous goods bay', 400, 1000, 1.7, true, false, 'segregated; class 9 (e.g. UN3480) allowed');

INSERT INTO areas VALUES
  ('DR01', 'WH01', 'Receiving door 1', 'RECEIVING_DOCK', 4, 0, 3, 1, NULL),
  ('DR02', 'WH01', 'Receiving door 2', 'RECEIVING_DOCK', 9, 0, 3, 1, NULL),
  ('DR03', 'WH01', 'Receiving door 3', 'RECEIVING_DOCK', 14, 0, 3, 1, NULL),
  ('DR04', 'WH01', 'Despatch door 4', 'DESPATCH_DOCK', 55, 0, 3, 1, NULL),
  ('DR05', 'WH01', 'Despatch door 5', 'DESPATCH_DOCK', 60, 0, 3, 1, NULL),
  ('DR06', 'WH01', 'Despatch door 6', 'DESPATCH_DOCK', 65, 0, 3, 1, NULL),
  ('GI', 'WH01', 'Goods-in staging', 'STAGING', 2, 1.5, 22, 8, NULL),
  ('QC', 'WH01', 'Quality control', 'QC', 25, 1.5, 8, 8, NULL),
  ('PK', 'WH01', 'Packing stations', 'PACKING', 34, 1.5, 10, 8, NULL),
  ('DS', 'WH01', 'Despatch marshalling', 'DESPATCH_STAGING', 46, 1.5, 24, 8, NULL),
  ('XA', 'WH01', 'Main forklift aisle', 'FORKLIFT_ROUTE', 2, 10, 68, 4, 'two-way'),
  ('RA', 'WH01', 'Pallet racking', 'RACKING', 2, 14, 26, 24, NULL),
  ('BK', 'WH01', 'Floor bulk', 'BULK', 29, 14, 15, 24, NULL),
  ('RP', 'WH01', 'Replenishment drop zone', 'REPLENISHMENT', 45, 14, 2, 24, 'bulk to pick-face hand-off'),
  ('PF', 'WH01', 'Pick faces', 'PICK', 48, 14, 22, 18, 'pedestrian picking'),
  ('RT', 'WH01', 'Returns', 'RETURNS', 48, 33, 8, 13, NULL),
  ('QU', 'WH01', 'Quarantine', 'QUARANTINE', 57, 33, 6, 13, 'blocked stock only'),
  ('DG', 'WH01', 'DG store', 'HAZARDOUS', 64, 33, 6, 13, 'segregated; class 9 only'),
  ('RR', 'WH01', 'Rear forklift aisle', 'FORKLIFT_ROUTE', 2, 39, 45, 3, 'one-way, westbound'),
  ('WW', 'WH01', 'Pedestrian walkway', 'WALKWAY', 2, 43, 45, 2.5, 'no forklifts');

INSERT INTO racks VALUES
  ('A01', 'R01', 'RA', 3.0, 15, 1.1, 2.7, 8, 4, 'E', 'PALLET_RACK'),
  ('A01', 'R02', 'RA', 7.5, 15, 1.1, 2.7, 8, 4, 'W', 'PALLET_RACK'),
  ('A02', 'R01', 'RA', 8.8, 15, 1.1, 2.7, 8, 4, 'E', 'PALLET_RACK'),
  ('A02', 'R02', 'RA', 13.3, 15, 1.1, 2.7, 8, 4, 'W', 'PALLET_RACK'),
  ('A03', 'R01', 'RA', 14.6, 15, 1.1, 2.7, 8, 4, 'E', 'PALLET_RACK'),
  ('A03', 'R02', 'RA', 19.1, 15, 1.1, 2.7, 8, 4, 'W', 'PALLET_RACK'),
  ('A04', 'R01', 'RA', 20.4, 15, 1.1, 2.7, 8, 4, 'E', 'PALLET_RACK'),
  ('A04', 'R02', 'RA', 24.9, 15, 1.1, 2.7, 8, 4, 'W', 'PALLET_RACK'),
  ('B01', 'R01', 'PF', 49.0, 15.5, 0.6, 1.8, 8, 3, 'E', 'PICK_SHELF'),
  ('B01', 'R02', 'PF', 51.6, 15.5, 0.6, 1.8, 8, 3, 'W', 'PICK_SHELF'),
  ('B02', 'R01', 'PF', 52.4, 15.5, 0.6, 1.8, 8, 3, 'E', 'PICK_SHELF'),
  ('B02', 'R02', 'PF', 55.0, 15.5, 0.6, 1.8, 8, 3, 'W', 'PICK_SHELF'),
  ('B03', 'R01', 'PF', 55.8, 15.5, 0.6, 1.8, 8, 3, 'E', 'PICK_SHELF'),
  ('B03', 'R02', 'PF', 58.4, 15.5, 0.6, 1.8, 8, 3, 'W', 'PICK_SHELF'),
  ('B04', 'R01', 'PF', 59.2, 15.5, 0.6, 1.8, 8, 3, 'E', 'PICK_SHELF'),
  ('B04', 'R02', 'PF', 61.8, 15.5, 0.6, 1.8, 8, 3, 'W', 'PICK_SHELF');

-- 3. today's codes, kept: their place in the building
INSERT INTO locations (code, zone, capacity, full_code, warehouse, area, aisle, rack, bay, level, location_type) VALUES
  ('RECV-01', 'RECV', 2000, 'WH01-GI-01', 'WH01', 'GI', NULL, NULL, NULL, NULL, 'DOCK_LANE'),
  ('RECV-02', 'RECV', 2000, 'WH01-GI-02', 'WH01', 'GI', NULL, NULL, NULL, NULL, 'DOCK_LANE'),
  ('A-01-01', 'BULK', 800, 'WH01-A01-R01-B01-L01', 'WH01', 'RA', 'A01', 'R01', 1, 1, 'PALLET_RACK'),
  ('A-01-02', 'BULK', 800, 'WH01-A01-R01-B01-L02', 'WH01', 'RA', 'A01', 'R01', 1, 2, 'PALLET_RACK'),
  ('A-02-01', 'BULK', 800, 'WH01-A01-R01-B02-L01', 'WH01', 'RA', 'A01', 'R01', 2, 1, 'PALLET_RACK'),
  ('B-01-01', 'PICK', 200, 'WH01-B01-R01-B01-L01', 'WH01', 'PF', 'B01', 'R01', 1, 1, 'PICK_SHELF'),
  ('B-01-02', 'PICK', 200, 'WH01-B01-R01-B01-L02', 'WH01', 'PF', 'B01', 'R01', 1, 2, 'PICK_SHELF'),
  ('B-02-01', 'PICK', 200, 'WH01-B01-R01-B02-L01', 'WH01', 'PF', 'B01', 'R01', 2, 1, 'PICK_SHELF'),
  ('DISP-01', 'DISP', 5000, 'WH01-DS-01', 'WH01', 'DS', NULL, NULL, NULL, NULL, 'DESPATCH_LANE')
ON CONFLICT (code) DO UPDATE SET
    full_code = EXCLUDED.full_code, warehouse = EXCLUDED.warehouse, area = EXCLUDED.area,
    aisle = EXCLUDED.aisle, rack = EXCLUDED.rack, bay = EXCLUDED.bay, level = EXCLUDED.level,
    location_type = EXCLUDED.location_type;

-- 4a. every rack bay, from the rack rows, except slots a kept code holds
INSERT INTO locations (code, zone, capacity, full_code, warehouse, area, aisle, rack, bay, level, location_type)
SELECT g.code, CASE r.location_type WHEN 'PICK_SHELF' THEN 'PICK' ELSE 'BULK' END, t.capacity_units,
       g.code, 'WH01', r.area, r.aisle, r.rack, b, l, r.location_type
FROM racks r
JOIN location_types t ON t.code = r.location_type
CROSS JOIN LATERAL generate_series(1, r.bays) AS b
CROSS JOIN LATERAL generate_series(1, r.levels) AS l
CROSS JOIN LATERAL (SELECT format('WH01-%s-%s-B%s-L%s', r.aisle, r.rack, lpad(b::text, 2, '0'), lpad(l::text, 2, '0')) AS code) g
WHERE NOT EXISTS (SELECT 1 FROM locations x WHERE x.full_code = g.code);

-- 4b. floor lanes and floor bulk bays (QC, returns, quarantine, DG wait: see top)
INSERT INTO locations (code, zone, capacity, full_code, warehouse, area, location_type)
SELECT v.code, v.zone, v.capacity, v.code, 'WH01', v.area, v.location_type
FROM (VALUES
  ('WH01-GI-01', 'RECV', 2000, 'GI', 'DOCK_LANE'),
  ('WH01-GI-02', 'RECV', 2000, 'GI', 'DOCK_LANE'),
  ('WH01-GI-03', 'RECV', 2000, 'GI', 'DOCK_LANE'),
  ('WH01-GI-04', 'RECV', 2000, 'GI', 'DOCK_LANE'),
  ('WH01-DS-01', 'DISP', 5000, 'DS', 'DESPATCH_LANE'),
  ('WH01-DS-02', 'DISP', 5000, 'DS', 'DESPATCH_LANE'),
  ('WH01-DS-03', 'DISP', 5000, 'DS', 'DESPATCH_LANE'),
  ('WH01-DS-04', 'DISP', 5000, 'DS', 'DESPATCH_LANE'),
  ('WH01-BLK-01', 'BULK', 3200, 'BK', 'FLOOR_BULK'),
  ('WH01-BLK-02', 'BULK', 3200, 'BK', 'FLOOR_BULK'),
  ('WH01-BLK-03', 'BULK', 3200, 'BK', 'FLOOR_BULK'),
  ('WH01-BLK-04', 'BULK', 3200, 'BK', 'FLOOR_BULK'),
  ('WH01-BLK-05', 'BULK', 3200, 'BK', 'FLOOR_BULK'),
  ('WH01-BLK-06', 'BULK', 3200, 'BK', 'FLOOR_BULK')
) AS v(code, zone, capacity, area, location_type)
WHERE NOT EXISTS (SELECT 1 FROM locations x WHERE x.full_code = v.code);
