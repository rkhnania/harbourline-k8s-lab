#!/usr/bin/env bash
# Generate and seal Keycloak's two credentials - without anyone seeing them.
#
#   make keycloak-seal
#
# DB_PASSWORD     Keycloak <-> its PostgreSQL. No human ever needs it.
# ADMIN_PASSWORD  The bootstrap `admin` in the master realm. Read it when you
#                 need it with `make keycloak-admin-password`, which copies it
#                 to the Windows clipboard instead of printing it.
#
# Both are random, generated here, piped straight into kubeseal and dropped.
# They are never echoed, never written to disk unencrypted, never in Git -
# the lesson of 29 Nov, when three credentials had to be rotated because they
# had been displayed and pasted.
#
# RE-RUNNING ROTATES BOTH. The database password is only applied by PostgreSQL
# when its volume is first initialised, so re-sealing on a running cluster
# leaves Keycloak with a password the database does not accept. Rotate the DB
# password with ALTER USER first; this script refuses to overwrite an existing
# sealed file unless FORCE=1.
set -euo pipefail

CTX="${CTX:-kind-harbourline}"
OUT="k8s/identity/keycloak-sealedsecret.yaml"

[ -d k8s/identity ] || { echo "ERROR: run this from the repo root."; exit 1; }
command -v kubeseal >/dev/null || { echo "ERROR: kubeseal not on PATH."; exit 1; }
command -v openssl >/dev/null || { echo "ERROR: openssl not on PATH."; exit 1; }
if [ -f "$OUT" ] && [ "${FORCE:-0}" != "1" ]; then
  echo "ERROR: $OUT exists. Re-sealing rotates both passwords - see the header. FORCE=1 to proceed."
  exit 1
fi

gen() { openssl rand -base64 32 | tr -d '/+=\n' | cut -c1-32; }

kubectl create secret generic keycloak-secrets -n identity \
  --from-literal=DB_PASSWORD="$(gen)" \
  --from-literal=ADMIN_PASSWORD="$(gen)" \
  --dry-run=client -o yaml \
  | kubeseal --context "$CTX" --format yaml > "$OUT"

grep -q 'encryptedData' "$OUT" || { echo "ERROR: no ciphertext produced."; rm -f "$OUT"; exit 1; }
grep -q 'DB_PASSWORD' "$OUT" && grep -q 'ADMIN_PASSWORD' "$OUT" \
  || { echo "ERROR: sealed file is missing a key."; rm -f "$OUT"; exit 1; }

echo "Sealed -> $OUT  (2 keys: DB_PASSWORD, ADMIN_PASSWORD; values never displayed)"
echo "Next:  git add k8s/identity k8s/argocd/apps/identity.yaml && git commit -m 'R0.4a Keycloak' && git push"
