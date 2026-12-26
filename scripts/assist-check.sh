#!/usr/bin/env bash
# Is the Assistant up, and are its walls real? Asked from inside a running pod,
# with the settings that pod has. Changes nothing; no password shown.
#
#   make assist-check
#
# Every wall is tested by trying to get through it. "Refused" must be the
# refusal we expect: a timeout where a permission error belongs, or the other
# way round, is a FAIL, because it means something else is broken.
set -euo pipefail
CTX="${CTX:-harbourline-vm}"
K="kubectl --context $CTX -n harbourline"

ready=$($K get deploy harbourline-assist -o jsonpath='{.status.readyReplicas}' 2>/dev/null || true)
if [ "${ready:-0}" -lt 1 ]; then
  echo "NOT RUNNING yet:"
  $K get pods -l app=harbourline-assist
  $K get databaserole,database.postgresql.cnpg.io plimsoll-assist 2>&1 || true
  exit 1
fi
pod=$($K get pods -l app=harbourline-assist --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}')
echo "The Assistant ($ready ready), from inside $pod:"
failed=0
$K exec -i "$pod" -- python - <<'PY' || failed=1
import os, socket, sys, urllib.error, urllib.request
import psycopg
e, bad = os.environ.get, 0

def check(name, ok, saw):
    global bad
    bad += not ok
    print(f"  {'ok  ' if ok else 'FAIL'}  {name:<44} {saw}")

def database(name):
    try:
        with psycopg.connect(host=e("DB_HOST"), port=e("DB_PORT", "5432"), user=e("DB_USER"), password=e("DB_PASSWORD"),
                             dbname=name, connect_timeout=5) as c:
            return "open, superuser: %s" % c.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user").fetchone()[0]
    except psycopg.OperationalError as x:
        said = [line.split("FATAL:")[-1].strip() for line in str(x).splitlines() if "FATAL:" in line]
        return said[0] if said else str(x).strip()

def status(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as x:
        return x.code
    except OSError as x:
        return x.__class__.__name__

saw = database("assist")
check("its own database", saw == "open, superuser: False", saw)
for name in ("plimsoll", "postgres"):
    saw = database(name)
    check(f"cannot open the database '{name}'", saw.startswith("permission denied for database"), saw)
for name, host in (("Core", "harbourline-api"), ("Insight", "harbourline-reports")):
    saw = status(f"http://{host}:8080/health")
    check(f"reaches {name}", saw == 200, saw)
saw = status("http://harbourline-api:8080/skus")
check("Core still wants a sign-in from it", saw == 401, saw)
saw = status(e("OIDC_JWKS_URL"))
check("reaches Keycloak's signing keys", saw == 200, saw)
mode, key = e("ASSIST_PROVIDER", "demo"), bool(e("ANTHROPIC_API_KEY"))
# IPv4 only. The pods have no IPv6, and create_connection reports the LAST address
# it tried: "no IPv6 route" hid whether the policy dropped the IPv4 one (24 Dec).
def door(host):
    try:
        address = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(address)
        return "open"
    except TimeoutError:
        return "blocked"
    except OSError as x:
        return f"{x.__class__.__name__}: {x}"

saw = door("api.anthropic.com")
check("the AI: open only when it has a key", saw == ("open" if key else "blocked"), f"{saw}, {'has a key' if key else 'no key'}, mode {mode}")
saw = door("github.com")
check("the rest of the internet", saw == "blocked", saw)
sys.exit(bool(bad))
PY

# The way in, as the browser takes it: the Portal's nginx passes the question
# on, and without a sign-in the Assistant says 401. 502 = nginx cannot reach it.
code=$($K exec deploy/harbourline-web -- sh -c 'wget -S -O /dev/null http://127.0.0.1:8080/assist/status 2>&1' 2>/dev/null | grep -oE 'HTTP/1\.[01] [0-9]{3}' | tail -1 | cut -d' ' -f2 || true)
if [ "$code" = "401" ]; then echo "  ok    the Portal reaches it, and it wants a sign-in  401"
else echo "  FAIL  the Portal reaches it (expected 401)          ${code:-no answer}"; failed=1; fi
[ "$failed" = 0 ] && echo "ALL GOOD" || { echo "SOMETHING FAILED - see the FAIL lines above"; exit 1; }
