#!/bin/sh
# Tests for migrate.sh, run against a throwaway Postgres by `make
# test-migrations` locally and by the test-migrations job in CI.
#
# It runs the REAL runner on the REAL migrations directory, then proves the
# three properties the runner exists for: apply once, never half-apply, never
# silently accept an edited history. Plus one guard that has nothing to do
# with SQL: every migration file must be listed in kustomization.yaml, or the
# cluster simply never sees it while every test here stays green.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
mig="$here/migrations"
q() { psql -X -q -v ON_ERROR_STOP=1 -t -A "$@"; }
pass=0; fail=0
ok()  { echo "PASS  $1"; pass=$((pass + 1)); }
bad() { echo "FAIL  $1"; fail=$((fail + 1)); }
export PGOPTIONS="${PGOPTIONS:-} -c client_min_messages=warning"
fresh() { q -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" >/dev/null; }
expected=$(ls "$mig"/*.sql | wc -l)

# 1. A fresh database gets every migration, once.
fresh
out=$(sh "$here/migrate.sh" "$mig" 2>&1) || true
echo "$out" | grep -q "migrations: $expected applied" && ok "fresh database: all $expected applied" || bad "fresh database: $out"
[ "$(q -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name <> 'schema_migrations';")" -ge 9 ] \
  && ok "baseline tables exist" || bad "baseline tables missing"

# 2. Running again changes nothing. The db-init Job runs on EVERY sync.
out=$(sh "$here/migrate.sh" "$mig" 2>&1) || true
echo "$out" | grep -q "migrations: 0 applied" && ok "second run is a no-op" || bad "second run: $out"

# 3. The live-cluster case on 2 Dec 2026: the baseline's tables exist (made by
#    the old schema.sql) but schema_migrations does not. The baseline must adopt
#    them, and every later migration must then apply normally.
#    Built from 001 ALONE. Re-running every migration over a full schema was the
#    first version of this check, and it broke the day 002 arrived: only the
#    baseline is written to tolerate existing tables - a real migration must not.
fresh
q -v ON_ERROR_STOP=1 -f "$mig/001_baseline.sql" >/dev/null
out=$(sh "$here/migrate.sh" "$mig" 2>&1) || true
echo "$out" | grep -q "migrations: $expected applied" && ok "existing schema adopted by the baseline, later migrations applied" || bad "adoption: $out"

# 4. A failing migration rolls back completely and is not recorded.
work=$(mktemp -d)
cp "$mig"/*.sql "$work"/
chmod u+w "$work"/*.sql   # copies of a read-only mount stay read-only
cat > "$work/998_half_broken.sql" <<'SQL'
CREATE TABLE should_not_survive (x int);
SELECT 1 / 0;
SQL
if sh "$here/migrate.sh" "$work" >/dev/null 2>&1; then
  bad "a failing migration reported success"
else
  [ "$(q -c "SELECT to_regclass('should_not_survive') IS NULL;")" = "t" ] && ok "failed migration rolled back (no half-applied table)" || bad "half-applied table survived"
  [ "$(q -c "SELECT count(*) FROM schema_migrations WHERE version = '998_half_broken';")" = "0" ] && ok "failed migration not recorded" || bad "failed migration was recorded"
fi
rm -f "$work/998_half_broken.sql"

# 5. An applied migration that is edited afterwards stops the run.
first=$(ls "$work"/*.sql | sort | head -1)
echo "-- an innocent-looking edit" >> "$first"
out=$(sh "$here/migrate.sh" "$work" 2>&1) && bad "edited migration accepted" || {
  echo "$out" | grep -q "changed after it was applied" && ok "edited migration refused (checksum)" || bad "edited migration failed for the wrong reason: $out"; }

# 6. A badly named file is refused before anything runs.
work2=$(mktemp -d)
cp "$mig"/*.sql "$work2"/
chmod u+w "$work2"/*.sql
echo "SELECT 1;" > "$work2/add_column.sql"
sh "$here/migrate.sh" "$work2" >/dev/null 2>&1 && bad "badly named migration accepted" || ok "badly named migration refused"
rm -rf "$work" "$work2"

# 8. The seed runs after the migrations on EVERY sync, against a warehouse that
#    has been working. Regression test for 2 Dec 2026: it used to book opening
#    balances for any stock row without one - including lanes emptied by real
#    work (a 0-unit movement, refused) - and that failure was invisible.
fresh
sh "$here/migrate.sh" "$mig" >/dev/null
q -v ON_ERROR_STOP=1 -f "$here/seed.sql" >/dev/null && ok "seed applies to a fresh database" || bad "seed failed on a fresh database"
opening=$(q -c "SELECT count(*) FROM movements WHERE actor = 'seed/opening-balance';")
[ "$opening" -gt 0 ] && ok "seed books an opening balance per seeded stock row ($opening)" || bad "no opening balances booked"
# The warehouse operates: 300 received and fully put away (RECV-01 left at 0),
# 12 received and still on the dock - each with its own ledger entries.
# Put away into A-02-01 (90 of 800), not A-01-02 (600 of 800): since migration
# 003 the database refuses to overfill a location, and this setup used to.
q -c "INSERT INTO stock VALUES ('HL-CRT-0002', 'RECV-01', 0), ('HL-STR-0005', 'RECV-02', 12);
      INSERT INTO movements (sku, to_location, qty, reason, actor) VALUES
        ('HL-CRT-0002', 'RECV-01', 300, 'RECEIPT', 'test'),
        ('HL-STR-0005', 'RECV-02',  12, 'RECEIPT', 'test');
      INSERT INTO movements (sku, from_location, to_location, qty, reason, actor) VALUES
        ('HL-CRT-0002', 'RECV-01', 'A-02-01', 300, 'PUTAWAY', 'test');
      INSERT INTO stock VALUES ('HL-CRT-0002', 'A-02-01', 300);" >/dev/null
before=$(q -c "SELECT count(*) FROM movements;")
if q -v ON_ERROR_STOP=1 -f "$here/seed.sql" >/dev/null 2>&1; then ok "seed re-runs cleanly on an operated warehouse"; else bad "seed fails on an operated warehouse"; fi
[ "$(q -c "SELECT count(*) FROM movements;")" = "$before" ] && ok "re-run books nothing" || bad "re-run added ledger entries"
drift=$(q -c "SELECT count(*) FROM (
          SELECT s.sku, s.location, s.qty,
                 coalesce((SELECT sum(qty) FROM movements m WHERE m.sku = s.sku AND m.to_location = s.location), 0)
               - coalesce((SELECT sum(qty) FROM movements m WHERE m.sku = s.sku AND m.from_location = s.location), 0) AS ledger
          FROM stock s) x WHERE qty <> ledger;")
[ "$drift" = "0" ] && ok "ledger still reconciles to the balance" || bad "$drift stock rows disagree with the ledger"

# 6b. Migration 003: the database itself refuses to overfill a location, and
# names the rule - whatever service, script or person does the write.
err=$(q -c "UPDATE stock SET qty = qty + 500 WHERE sku = 'HL-CRT-0002' AND location = 'A-01-02';" 2>&1) || true
echo "$err" | grep -q "location_capacity\|is full" && ok "overfilling a location is refused (location_capacity)" || bad "overfill was accepted: $err"

# 6c. Migration 004: a pick face refuses a second SKU (the seed gives B-01-01
# pallet wrap, so cartons may not join it), while bulk takes any mix.
err=$(q -c "INSERT INTO stock VALUES ('HL-CRT-0002', 'B-01-01', 1);" 2>&1) || true
echo "$err" | grep -q "pick_face_one_sku\|cannot go there" && ok "a second SKU on a pick face is refused (pick_face_one_sku)" || bad "pick face took a second SKU: $err"

# 6d. Migration 005: the approved layout became locations (11 Dec 2026). On
# this operated warehouse 005 ran BEFORE the seed; the cluster runs it after a
# seed has already created today's nine. Both orders must give one row per
# slot: a kept code is never duplicated under its full code.
[ "$(q -c "SELECT count(*) FROM locations WHERE full_code IS NOT NULL;")" = "464" ] && ok "layout created 464 locations (462, and the 2 dangerous goods bays of 006)" || bad "layout locations: $(q -c "SELECT count(*) FROM locations WHERE full_code IS NOT NULL;")"
[ "$(q -c "SELECT full_code FROM locations WHERE code = 'A-01-02';")" = "WH01-A01-R01-B01-L02" ] && ok "today's A-01-02 kept, mapped to WH01-A01-R01-B01-L02" || bad "A-01-02 not mapped"
[ "$(q -c "SELECT count(*) FROM locations WHERE code = 'WH01-A01-R01-B01-L02';")" = "0" ] && ok "a kept slot is not created twice" || bad "kept slot duplicated under its full code"
[ "$(q -c "SELECT count(*) FROM locations WHERE area IN ('QC','RT','QU');")" = "0" ] && ok "QC, returns and quarantine not yet pickable locations" || bad "a hold area became a location"
err=$(q -c "INSERT INTO stock VALUES ('HL-CRT-0002', 'WH01-A02-R01-B06-L04', 801);" 2>&1) || true
echo "$err" | grep -q "location_capacity\|is full" && ok "a new rack position has its type's capacity (800)" || bad "new location capacity not enforced: $err"

# 6e. Migration 006: dangerous goods only in a bay for their class, and only
# that class in it. HL-BAT-0003 is class 9, HL-FLU-0004 class 3.
dg() { q -c "BEGIN; INSERT INTO stock VALUES ('$1', '$2', 1) ON CONFLICT (sku, location) DO UPDATE SET qty = stock.qty + 1; ROLLBACK;" 2>&1 || true; }
refused() { case "$(dg "$1" "$2")" in *"$3"*) ok "refused: $4";; *) bad "$4 was not refused: $(dg "$1" "$2")";; esac; }
allowed() { r=$(dg "$1" "$2"); [ -z "$r" ] && ok "allowed: $3" || bad "$3 was refused: $r"; }
allowed HL-BAT-0003 WH01-DG-01 "class 9 in the class 9 bay"
allowed HL-FLU-0004 WH01-DG-02 "class 3 in the class 3 bay"
allowed HL-FLU-0004 RECV-01    "dangerous goods in a receiving lane"
allowed HL-BAT-0003 DISP-01    "dangerous goods in the despatch lane"
refused HL-BAT-0003 A-02-01    "is an ordinary bay"      "class 9 in ordinary bulk"
refused HL-BAT-0003 WH01-DG-02 "takes class 3 only"      "class 9 in the class 3 bay"
refused HL-CRT-0002 WH01-DG-01 "dangerous goods only"    "cartons in a dangerous goods bay"
q -c "INSERT INTO skus VALUES ('HL-UNK-0009', 'Unlisted UN number', 'EA', 'UN9999');"
refused HL-UNK-0009 WH01-DG-01 "no class on file"        "a UN number with no class on file"

# 6f. The live clusters on 23 Dec: seeded long ago with the cells in A-02-01,
#     before 006. Applying it must keep that stock, book nothing new for it in
#     the DG bay on the next sync, and let it be moved out.
fresh
old=$(mktemp -d); cp "$mig"/00[1-5]_*.sql "$old"/
sh "$here/migrate.sh" "$old" >/dev/null
q -c "INSERT INTO skus VALUES ('HL-BAT-0003', 'Cells', 'EA', 'UN3480');
      INSERT INTO stock VALUES ('HL-BAT-0003', 'A-02-01', 90);
      INSERT INTO movements (sku, to_location, qty, reason, actor) VALUES ('HL-BAT-0003', 'A-02-01', 90, 'ADJUST', 'seed/opening-balance');"
rm -rf "$old"
sh "$here/migrate.sh" "$mig" >/dev/null && ok "006 applies to a warehouse holding cells in bulk" || bad "006 failed on an operated warehouse"
q -f "$here/seed.sql" >/dev/null
[ "$(q -c "SELECT string_agg(location || '=' || qty, ',') FROM stock WHERE sku = 'HL-BAT-0003';")" = "A-02-01=90" ] \
  && ok "the next seed books no phantom cells in the DG bay" || bad "cells after seed: $(q -c "SELECT location, qty FROM stock WHERE sku = 'HL-BAT-0003';")"
q -c "UPDATE stock SET qty = 0 WHERE sku = 'HL-BAT-0003' AND location = 'A-02-01';
      INSERT INTO stock VALUES ('HL-BAT-0003', 'WH01-DG-01', 90);" >/dev/null 2>&1 \
  && ok "misplaced cells can be moved to their bay" || bad "misplaced cells are stuck"

# 6g. The layout file draws the Map and feeds the demo; the database decides.
#     They must agree on which class each bay accepts.
csv="$here/../../../layout/harbourline-sydney-lab/floor_locations.csv"
want=$(awk -F, 'NR > 1 { sub(/\r$/, "", $8); if ($8 != "") print $1 "=" $8 }' "$csv" | sort | tr '\n' ' ')
have=$(q -c "SELECT code || '=' || dg_class FROM locations WHERE dg_class IS NOT NULL ORDER BY code;" | tr '\n' ' ')
[ -n "$want" ] && [ "$want" = "$have" ] && ok "layout file and database agree on dangerous goods bays ($have)" || bad "layout file says '$want', database '$have'"

# 6h. Migration 007: the database numbers orders and deliveries. On a new
#     cluster it runs before the seed, on the live ones long after; neither may
#     ever hand out a number that is taken.
next_id() { q -c "INSERT INTO $1 ($2) VALUES ('Test') RETURNING id;" | head -1; }
fresh
sh "$here/migrate.sh" "$mig" >/dev/null; q -f "$here/seed.sql" >/dev/null
[ "$(next_id orders customer) $(next_id receipts carrier)" = "ORD-7002 RCV-5002" ] && ok "a new cluster: first created are ORD-7002 and RCV-5002" || bad "first numbers after the seed are wrong"
q -f "$here/seed.sql" >/dev/null
[ "$(q -c "SELECT count(*) FROM orders;")" = "2" ] && ok "a second seed adds no order" || bad "the seed changed the orders"
fresh
old=$(mktemp -d); cp "$mig"/00[1-6]_*.sql "$old"/
sh "$here/migrate.sh" "$old" >/dev/null; q -f "$here/seed.sql" >/dev/null
q -c "INSERT INTO orders (id, customer) VALUES ('ORD-9120', 'Typed in by hand'), ('ORD-OLD', 'No number'); INSERT INTO receipts (id, carrier) VALUES ('RCV-5050', 'x');"
rm -rf "$old"
sh "$here/migrate.sh" "$mig" >/dev/null && ok "007 applies to an operated warehouse" || bad "007 failed on an operated warehouse"
[ "$(next_id orders customer) $(next_id receipts carrier)" = "ORD-9121 RCV-5051" ] && ok "numbers continue after the highest in use" || bad "numbers do not continue"
[ "$(q -c "SELECT count(*) FROM receipts WHERE id = 'RCV-5001' AND created_at IS NULL AND created_by IS NULL;")" = "1" ] && ok "older deliveries keep an empty created date, not today's" || bad "an older delivery was given a made-up date"
q -c "INSERT INTO orders (customer, due_on) VALUES ('x', '0202-01-06');" >/dev/null 2>&1 && bad "a year 202 was accepted" || ok "refused: a send-by date in the year 202"

# 6i. Migration 008: cancelling and editing survive the seed, which runs again
#     on every sync and must neither fail on them nor put anything back.
fresh
sh "$here/migrate.sh" "$mig" >/dev/null; q -f "$here/seed.sql" >/dev/null
q -c "UPDATE orders SET status = 'CANCELLED', cancelled_at = now(), cancelled_by = 'x' WHERE id = 'ORD-7001';
      UPDATE receipts SET status = 'CANCELLED', cancelled_at = now(), cancelled_by = 'x' WHERE id = 'RCV-5001';
      UPDATE skus SET description = 'Renamed' WHERE sku = 'HL-CRT-0002';"
q -f "$here/seed.sql" >/dev/null 2>&1 && ok "the seed runs again after its own order and delivery were cancelled" || bad "a cancelled seed document breaks every later sync"
[ "$(q -c "SELECT (SELECT status FROM orders WHERE id = 'ORD-7001') || (SELECT status FROM receipts WHERE id = 'RCV-5001') || (SELECT description FROM skus WHERE sku = 'HL-CRT-0002');")" = "CANCELLEDCANCELLEDRenamed" ] \
  && ok "and puts nothing back" || bad "the seed undid a cancellation or a new name"
q -c "UPDATE skus SET hazard_class = NULL WHERE sku = 'HL-BAT-0003';" >/dev/null 2>&1 && bad "stored batteries lost their dangerous goods marking" || ok "refused: unmarking dangerous goods while they are in stock"
q -c "UPDATE orders SET status = 'CANCELLED' WHERE id = 'ORD-7001';
      INSERT INTO orders (id, customer, status) VALUES ('ORD-9', 'x', 'CANCELLED');" >/dev/null 2>&1 && bad "cancelled with nobody's name" || ok "refused: cancelled without a name and a time"

# 6j. Migration 009: corrections, on a warehouse that is already running.
[ "$(q -c "SELECT count(*) FROM skus WHERE second_from <> 50;")" = "0" ] && ok "every product starts with a limit of 50" || bad "a product has no limit of 50"
q -c "INSERT INTO corrections (sku, location, said, counted, reason, reported_by) VALUES ('HL-PAL-0001', 'A-01-01', 240, 180, 'MISSING', 'user/a');" >/dev/null
q -c "INSERT INTO corrections (sku, location, said, counted, reason, reported_by) VALUES ('HL-PAL-0001', 'A-01-01', 240, 239, 'MISSING', 'user/a');" >/dev/null 2>&1 && bad "two open corrections for one bay" || ok "refused: a second open correction for the same bay"
yes_by() { q -c "UPDATE corrections SET status = 'APPROVED', needs_second = true, decided_by = '$1', decided_at = now(), was = 240, now = $2, movement_id = (SELECT max(id) FROM movements) WHERE status = 'WAITING';" >/dev/null 2>&1; }
yes_by user/a 180 && bad "a big correction approved by whoever reported it" || ok "refused: a big correction approved by whoever reported it"
yes_by user/b 200 && bad "a correction that does not add up" || ok "refused: a correction that does not add up"
yes_by user/b 180 && ok "approved by somebody else" || bad "a second person could not approve it"
q -c "UPDATE corrections SET note = 'changed afterwards';" >/dev/null 2>&1 && bad "a decided correction was edited" || ok "refused: changing a decided correction"
q -f "$here/seed.sql" >/dev/null 2>&1 && ok "the seed still runs" || bad "the seed fails after a correction"

# 7. Every migration is shipped to the cluster.
for f in "$mig"/*.sql; do
  b=$(basename "$f")
  grep -q "sql/migrations/$b" "$here/../kustomization.yaml" && ok "$b listed in kustomization.yaml" || bad "$b NOT in kustomization.yaml - the cluster would never apply it"
done

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
