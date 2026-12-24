#!/usr/bin/env bash
# Stop and restart writes on the OLD database (harbourline-db), for the
# switchover to plimsoll-db (docs/database-ha.md).
#
#   make db-freeze      read-only from now on, then compare it with the new one.
#                       People can still look things up; a move, pick or receipt
#                       is refused until the switch, or until db-unfreeze.
#   make db-unfreeze    writes allowed again (the way back)
#
# It changes one setting on the database, not a single row.
set -euo pipefail

CTX="${CTX:-harbourline-vm}"
K="kubectl --context $CTX -n harbourline"
psql_old() { $K exec harbourline-db-0 -c postgres -- "$@"; }
# As the application would connect: whatever the database's setting says.
probe() { psql_old psql -X -q -tA -v ON_ERROR_STOP=1 -U postgres -d postgres -c "UPDATE skus SET sku = sku WHERE false" 2>&1 || true; }
# For changing the setting itself, which a read-only session may not do.
admin() { psql_old env PGOPTIONS='-c default_transaction_read_only=off' psql -X -q -tA -v ON_ERROR_STOP=1 -U postgres -d postgres -c "$1"; }

# Before anything is stopped: can Core and Insight really sign in to the new
# database, from their own pods, through the network rules? The password goes
# from the Secret into the pod's stdin, never onto a screen or a command line.
preflight() {
  local app pod
  for app in harbourline-api harbourline-reports; do
    pod=$($K get pods -l app=$app --field-selector=status.phase=Running -o name | head -1)
    $K get secret plimsoll-db-app -o jsonpath='{.data.password}' | base64 -d \
      | $K exec -i "$pod" -- python -c '
import sys, psycopg
pw = sys.stdin.read()
with psycopg.connect(host="plimsoll-db-rw", user="plimsoll", dbname="plimsoll", password=pw, connect_timeout=5) as c:
    c.execute("UPDATE skus SET sku = sku WHERE false")
' && echo "$app: can sign in to the new database and write" \
      || { echo "STOPPED: $app cannot use the new database. Nothing was changed."; exit 1; }
  done
}

case "${1:-}" in
  freeze)
    preflight
    admin "ALTER DATABASE postgres SET default_transaction_read_only = on"
    # Open connections keep the old setting until they reconnect.
    admin "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity
           WHERE datname = 'postgres' AND pid <> pg_backend_pid() AND backend_type = 'client backend'" >/dev/null
    # The test write matches no row, and is refused before it looks for one.
    out=$(probe)
    case "$out" in
      *"read-only transaction"*) echo "OLD DATABASE: read-only (a test write was refused)" ;;
      *) echo "FAILED: the old database did not refuse a test write. $out"; exit 1 ;;
    esac
    bash scripts/db-compare.sh ;;
  unfreeze)
    admin "ALTER DATABASE postgres RESET default_transaction_read_only"
    out=$(probe)
    [ -z "$out" ] || { echo "FAILED: $out"; exit 1; }
    echo "OLD DATABASE: accepts writes again" ;;
  *) echo "usage: $0 freeze|unfreeze"; exit 2 ;;
esac
