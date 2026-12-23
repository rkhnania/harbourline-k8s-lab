#!/usr/bin/env bash
# Is the new database the same as the live one? Read-only, both sides.
#
#   make db-compare
#
# For every table: the row count and a checksum of every row, from the live
# Postgres (harbourline-db) and from BOTH copies of the new one (plimsoll-db).
# Also each sequence (the next id), and the number of rules (constraints and
# triggers). A table that changed on the live side after the import shows as
# DIFFERENT; that is expected until the switchover imports again.
set -euo pipefail

CTX="${CTX:-harbourline-vm}"
K="kubectl --context $CTX -n harbourline"

SQL=$(cat <<'EOS'
SET timezone = 'UTC'; SET datestyle = 'ISO, YMD';
SELECT format('SELECT %L, count(*), md5(coalesce(string_agg(t::text, chr(10) ORDER BY t::text COLLATE "C"), '''')) FROM public.%I t', tablename, tablename)
  FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename COLLATE "C" \gexec
SELECT 'seq:' || sequencename, coalesce(last_value, 0), '-' FROM pg_sequences WHERE schemaname = 'public' ORDER BY sequencename COLLATE "C";
SELECT 'rules:constraints', count(*), '-' FROM pg_constraint WHERE connamespace = 'public'::regnamespace;
SELECT 'rules:triggers', count(*), '-' FROM pg_trigger WHERE NOT tgisinternal;
EOS
)
fingerprint() { # <pod> <container> <database>
  printf '%s\n' "$SQL" | $K exec -i "$1" -c "$2" -- psql -X -q -tA -F' ' -v ON_ERROR_STOP=1 -U postgres -d "$3"
}

primary=$($K get cluster.postgresql.cnpg.io plimsoll-db -o jsonpath='{.status.currentPrimary}')
[ -n "$primary" ] || { echo "The new database has no primary yet."; exit 1; }
standby=$($K get cluster.postgresql.cnpg.io plimsoll-db -o jsonpath='{range .status.instanceNames[*]}{@}{"\n"}{end}' | grep -vx "$primary" | head -1 || true)
[ -n "$standby" ] || { echo "The new database has no standby yet."; exit 1; }

live=$(fingerprint harbourline-db-0 postgres postgres)
new=$(fingerprint "$primary" postgres plimsoll)
copy=$(fingerprint "$standby" postgres plimsoll)
# An empty answer must never count as a match.
[ -n "$live" ] && [ -n "$new" ] && [ -n "$copy" ] || { echo "FAILED: one side returned nothing."; exit 1; }

echo "live: harbourline-db-0   primary: $primary   standby: $standby"
bad=0
printf '%-26s %8s %8s %8s  %s\n' TABLE LIVE PRIMARY STANDBY RESULT
names=$(printf '%s\n%s\n%s\n' "$live" "$new" "$copy" | awk 'NF{print $1}' | LC_ALL=C sort -u)
for t in $names; do
  l=$(awk -v t="$t" '$1==t{print $2" "$3}' <<<"$live"); n=$(awk -v t="$t" '$1==t{print $2" "$3}' <<<"$new"); c=$(awk -v t="$t" '$1==t{print $2" "$3}' <<<"$copy")
  if [ -n "$l" ] && [ "$l" = "$n" ] && [ "$n" = "$c" ]; then r=same; else r=DIFFERENT; bad=$((bad + 1)); fi
  printf '%-26s %8s %8s %8s  %s\n' "$t" "${l%% *}" "${n%% *}" "${c%% *}" "$r"
done
if [ "$bad" -eq 0 ]; then echo "ALL THE SAME"; else echo "$bad DIFFERENT"; exit 1; fi
