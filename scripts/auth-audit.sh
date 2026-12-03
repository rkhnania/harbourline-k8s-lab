#!/usr/bin/env bash
# Who calls Plimsoll Core, and how were they identified? (roadmap R0.4d)
#
#   make auth-audit             the last 30 minutes
#   make auth-audit SINCE=2h
#
# Reads Core's access log from every api pod - gunicorn writes auth=<verdict>
# on each line, the X-Plimsoll-Auth header - and counts requests by verdict and
# caller. Probes and /health are left out: they stay public in enforce mode.
#
# THE POINT. Before AUTH_MODE=enforce, every row here must say `verified`. A
# `none` row is a caller that enforce mode would lock out; an `invalid` row is
# a caller sending a token Core refuses (wrong issuer, audience, or expired).
# A signed-out browser shows as `none` and is expected until the Portal's
# sign-in screen exists.
set -euo pipefail
CTX="${CTX:-kind-harbourline}"
SINCE="${SINCE:-30m}"

# --tail=100000, not -1: with a label selector kubectl treats -1 as "unset"
# and silently returns the last 10 lines per pod - all health probes, which
# are filtered out below, so whole callers vanish from the report (3 Dec).
out=$(kubectl --context "$CTX" -n harbourline logs -l app=harbourline-api \
        --since="$SINCE" --tail=100000 --max-log-requests=10 2>/dev/null \
  | awk -F'"' '/ auth=/ && $6 !~ /kube-probe/ && $2 !~ /health/ {
      split($6, ua, " "); who = ua[1]
      if (who ~ /^Python-urllib/) who = "Deck (" who ")"
      else if (who ~ /^curl/)     who = "smoke test / auth-check (" who ")"
      else if (who ~ /^Mozilla/)  who = "Portal (browser)"
      match($7, /auth=[a-z]+/); v = substr($7, RSTART + 5, RLENGTH - 5)
      n[v "|" who]++ }
    END { for (k in n) { split(k, p, "|"); printf "%7d  %-9s %s\n", n[k], p[1], p[2] } }' \
  | sort -k2,2 -k1,1nr)

echo "Core requests in the last $SINCE, by verdict and caller:"
if [ -z "$out" ]; then
  echo "  none with an auth= field - is the R0.4d api image deployed, and has anything called it?"
else
  echo "  requests  verdict   caller"
  echo "$out"
fi
