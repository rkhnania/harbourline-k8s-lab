#!/usr/bin/env bash
# Which database are Core and Insight really using? Asked from inside every
# running pod, with the settings that pod has. Read-only; no password shown.
#
#   make db-in-use
set -euo pipefail
CTX="${CTX:-harbourline-vm}"
K="kubectl --context $CTX -n harbourline"
for app in harbourline-api harbourline-reports; do
  for pod in $($K get pods -l app=$app --field-selector=status.phase=Running -o name); do
    printf '%-46s ' "${pod#pod/}"
    $K exec -i "$pod" -- python - <<'PY'
import os, psycopg
e = os.environ.get
with psycopg.connect(host=e("DB_HOST"), port=e("DB_PORT", "5432"), user=e("DB_USER"),
                     password=e("DB_PASSWORD"), dbname=e("DB_NAME"), connect_timeout=5) as c:
    u, d, sup, standby, moves = c.execute(
        "SELECT current_user, current_database(), (SELECT rolsuper FROM pg_roles WHERE rolname = current_user),"
        " pg_is_in_recovery(), (SELECT count(*) FROM movements)").fetchone()
print(f"{e('DB_HOST')} / {d}  login {u}{' (SUPERUSER)' if sup else ''}{'  STANDBY' if standby else ''}  {moves} movements")
PY
  done
done
