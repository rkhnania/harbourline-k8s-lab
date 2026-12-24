#!/usr/bin/env bash
# Take the primary database away while it is being written to, and measure what
# Core would have felt: how long nothing could be saved, and whether anything
# that WAS confirmed got lost.
#
#   make db-failover-test
#
# The writes go to a scratch database (failover_test) on the same two copies,
# made and removed by this script. Plimsoll's own tables are not written to, but
# Plimsoll is really without a database for the same seconds.
#
# They come from inside a Core pod, with Core's login, address and timeout, a
# new connection each time - exactly as Core works.
set -euo pipefail

CTX="${CTX:-harbourline-vm}"
SECONDS_TOTAL="${SECONDS_TOTAL:-75}"
K="kubectl --context $CTX -n harbourline"
primary() { $K get cluster.postgresql.cnpg.io plimsoll-db -o jsonpath='{.status.currentPrimary}'; }
admin() { $K exec "$(primary)" -c postgres -- psql -X -q -v ON_ERROR_STOP=1 -U postgres -d postgres -c "$1"; }

ready=$($K get cluster.postgresql.cnpg.io plimsoll-db -o jsonpath='{.status.readyInstances}')
[ "$ready" = "2" ] || { echo "STOPPED: $ready of 2 copies ready. There must be a standby to take over."; exit 1; }
before=$(primary)
core=$($K get pods -l app=harbourline-api --field-selector=status.phase=Running -o name | head -1)

admin "DROP DATABASE IF EXISTS failover_test"
admin "CREATE DATABASE failover_test OWNER plimsoll"
out=$(mktemp)
trap 'rm -f "$out"; admin "DROP DATABASE IF EXISTS failover_test WITH (FORCE)" >/dev/null 2>&1 || echo "NOTE: remove the scratch database by hand: failover_test"' EXIT

echo "Primary now: $before. Writing 5 times a second for $SECONDS_TOTAL s; it is deleted after 10 s."
$K exec -i "$core" -- python - "$SECONDS_TOTAL" > "$out" 2>&1 <<'PY' &
import os, sys, time, datetime, psycopg
e = os.environ.get
def connect():
    return psycopg.connect(host=e("DB_HOST"), port=e("DB_PORT", "5432"), user=e("DB_USER"),
                           password=e("DB_PASSWORD"), dbname="failover_test", connect_timeout=3)
with connect() as c:
    c.execute("CREATE TABLE writes (n int PRIMARY KEY, at timestamptz DEFAULT now())")
confirmed, failed, last_ok, gaps, reasons = [], 0, time.monotonic(), [], {}
end, n, down = last_ok + float(sys.argv[1]), 0, False
while time.monotonic() < end:
    n += 1
    try:
        with connect() as c:
            c.execute("INSERT INTO writes (n) VALUES (%s)", (n,))
        now = time.monotonic()
        if down:
            gaps.append(now - last_ok); down = False
        confirmed.append(n); last_ok = now
    except psycopg.Error as x:
        failed += 1; down = True
        reasons[type(x).__name__] = reasons.get(type(x).__name__, 0) + 1
    time.sleep(0.2)
if down:
    print("STILL DOWN at the end of the test")
else:
    with connect() as c:
        have = {r[0] for r in c.execute("SELECT n FROM writes")}
    lost = [x for x in confirmed if x not in have]
    print(f"writes confirmed: {len(confirmed)}   refused: {failed} {reasons if failed else ''}")
    print(f"longest time nothing could be saved: {max(gaps):.1f} s" if gaps else "no interruption seen")
    print(f"confirmed writes lost: {len(lost)}" + (f"  {lost}" if lost else ""))
PY
job=$!
sleep 10
kill -0 $job 2>/dev/null || { echo "STOPPED: the writer did not start. Nothing was deleted."; cat "$out"; exit 1; }
$K delete pod "$before" --wait=false
wait $job || { echo "The writer failed:"; cat "$out"; exit 1; }
echo; cat "$out"; echo "Primary now: $(primary)"
