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
out=$(sh "$here/migrate.sh" "$mig")
echo "$out" | grep -q "migrations: $expected applied" && ok "fresh database: all $expected applied" || bad "fresh database: $out"
[ "$(q -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name <> 'schema_migrations';")" -ge 9 ] \
  && ok "baseline tables exist" || bad "baseline tables missing"

# 2. Running again changes nothing. The db-init Job runs on EVERY sync.
out=$(sh "$here/migrate.sh" "$mig")
echo "$out" | grep -q "migrations: 0 applied" && ok "second run is a no-op" || bad "second run: $out"

# 3. The live-cluster case: tables already exist, schema_migrations does not.
#    The baseline must adopt them, not fail on them.
q -c "DROP TABLE schema_migrations;" >/dev/null
out=$(sh "$here/migrate.sh" "$mig")
echo "$out" | grep -q "migrations: $expected applied" && ok "existing schema adopted by the baseline" || bad "adoption: $out"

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

# 7. Every migration is shipped to the cluster.
for f in "$mig"/*.sql; do
  b=$(basename "$f")
  grep -q "sql/migrations/$b" "$here/../kustomization.yaml" && ok "$b listed in kustomization.yaml" || bad "$b NOT in kustomization.yaml - the cluster would never apply it"
done

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
