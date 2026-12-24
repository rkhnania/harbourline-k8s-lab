#!/usr/bin/env bash
# Bring the new database (plimsoll-db) up to date with the old one, before the
# switchover (docs/database-ha.md). For when make db-freeze says DIFFERENT:
# somebody worked in Plimsoll after the first import.
#
#   make db-resync
#
# Replaces everything in the new database with a fresh copy of the old one, in
# one transaction: it either all arrives or nothing changes. Refuses if the old
# one still accepts writes (it could change during the copy), or if the new one
# has movements the old one lacks (it is then in use, and this would lose them).
set -euo pipefail

CTX="${CTX:-harbourline-vm}"
K="kubectl --context $CTX -n harbourline"
primary=$($K get cluster.postgresql.cnpg.io plimsoll-db -o jsonpath='{.status.currentPrimary}')
[ -n "$primary" ] || { echo "STOPPED: the new database has no primary."; exit 1; }
old() { $K exec harbourline-db-0 -c postgres -- psql -X -q -tA -v ON_ERROR_STOP=1 -U postgres -d postgres -c "$1"; }
new() { $K exec "$primary" -c postgres -- psql -X -q -tA -v ON_ERROR_STOP=1 -U postgres -d plimsoll -c "$1"; }

out=$(old "UPDATE skus SET sku = sku WHERE false" 2>&1 || true)
case "$out" in *"read-only transaction"*) ;; *) echo "STOPPED: the old database still accepts writes. Run make db-freeze first."; exit 1 ;; esac

ids="SELECT coalesce(string_agg(md5(m::text), ',' ORDER BY id), '') FROM movements m"
o=$(old "SET timezone='UTC'; $ids"); n=$(new "SET timezone='UTC'; $ids")
[ -n "$o" ] || { echo "STOPPED: the old database returned no movements."; exit 1; }
# Everything the new one has must be the beginning of what the old one has.
case "$o" in "$n"*) ;; *) echo "STOPPED: the new database has movements the old one does not. Is it in use already? Nothing was changed."; exit 1 ;; esac

echo "Copying $(old 'SELECT count(*) FROM movements') movements and everything else from the old database..."
# To a file first, and only used if it ends the way a complete dump ends: a copy
# cut off halfway would otherwise be loaded, and committed, as far as it got.
dump=$(mktemp); trap 'rm -f "$dump"' EXIT
$K exec harbourline-db-0 -c postgres -- pg_dump -U postgres -d postgres --clean --if-exists --no-owner --no-acl > "$dump"
grep -q "^-- PostgreSQL database dump complete" "$dump" || { echo "STOPPED: the copy did not arrive complete. Nothing was changed."; exit 1; }
{ echo "SET ROLE plimsoll;"; cat "$dump"; } \
  | $K exec -i "$primary" -c postgres -- psql -X -q -v ON_ERROR_STOP=1 --single-transaction -U postgres -d plimsoll >/dev/null
echo "Copied. Check: make db-compare"
