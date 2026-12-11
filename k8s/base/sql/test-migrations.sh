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
[ "$(q -c "SELECT count(*) FROM locations WHERE full_code IS NOT NULL;")" = "462" ] && ok "layout created 462 locations" || bad "layout locations: $(q -c "SELECT count(*) FROM locations WHERE full_code IS NOT NULL;")"
[ "$(q -c "SELECT full_code FROM locations WHERE code = 'A-01-02';")" = "WH01-A01-R01-B01-L02" ] && ok "today's A-01-02 kept, mapped to WH01-A01-R01-B01-L02" || bad "A-01-02 not mapped"
[ "$(q -c "SELECT count(*) FROM locations WHERE code = 'WH01-A01-R01-B01-L02';")" = "0" ] && ok "a kept slot is not created twice" || bad "kept slot duplicated under its full code"
[ "$(q -c "SELECT count(*) FROM locations WHERE area IN ('QC','RT','QU','DG');")" = "0" ] && ok "QC, returns, quarantine and DG not yet pickable locations" || bad "a hold area became a location"
err=$(q -c "INSERT INTO stock VALUES ('HL-CRT-0002', 'WH01-A02-R01-B06-L04', 801);" 2>&1) || true
echo "$err" | grep -q "location_capacity\|is full" && ok "a new rack position has its type's capacity (800)" || bad "new location capacity not enforced: $err"

# 7. Every migration is shipped to the cluster.
for f in "$mig"/*.sql; do
  b=$(basename "$f")
  grep -q "sql/migrations/$b" "$here/../kustomization.yaml" && ok "$b listed in kustomization.yaml" || bad "$b NOT in kustomization.yaml - the cluster would never apply it"
done

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
