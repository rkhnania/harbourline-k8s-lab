#!/usr/bin/env bash
# Every secret Plimsoll needs on the VM cluster, generated fresh and sealed for
# THAT cluster's controller - without anyone seeing a value.
#
#   make vm-seal-secrets            (or: scripts/vm-seal-secrets.sh)
#
# Four SealedSecrets, the same names and keys as kind's, new values:
#   k8s/vm-apps/identity/keycloak-sealedsecret.yaml            keycloak-secrets
#   k8s/vm-apps/identity/keycloak-client-secrets-sealedsecret.yaml
#   k8s/vm-apps/harbourline/db-secret-sealedsecret.yaml        harbourline-db-secret
#   k8s/vm-apps/harbourline/oidc-clients-sealedsecret.yaml     harbourline-oidc-clients
#
# WHY NOT COPY KIND'S FILES: a SealedSecret opens only with the private key of
# the controller it was sealed for. kind's files are noise to the VM cluster.
# And new values per cluster means one leaked password opens one cluster.
#
# The two client secrets (Deck, smoke test) must be IDENTICAL in identity and
# harbourline: Keycloak's realm import fills its ${PLIMSOLL_DECK_SECRET} from
# one, Deck sends the other. A SealedSecret is bound to one namespace, hence
# two files for one value. Unlike scripts/oidc-clients.sh there is no kcadm
# step: on a new cluster the realm does not exist yet, so the import sets them.
#
# Values live in shell variables and leave only through pipes into kubeseal
# (printf is a builtin: never in a process list, never echoed, never on disk).
#
# RE-RUNNING ROTATES EVERYTHING (FORCE=1) and is only safe BEFORE the first
# sync. Afterwards the database and the realm already hold the old values: a
# new DB_PASSWORD locks Core out of Postgres, new client secrets are ignored
# by a realm that is never re-imported.
set -euo pipefail

CTX="${CTX:-harbourline-vm}"
ID=k8s/vm-apps/identity
HL=k8s/vm-apps/harbourline

[ -d k8s/vm-apps ] || { echo "ERROR: run this from the repo root."; exit 1; }
command -v kubeseal >/dev/null || { echo "ERROR: kubeseal not on PATH."; exit 1; }
command -v openssl  >/dev/null || { echo "ERROR: openssl not on PATH."; exit 1; }

# Refuse to seal for the wrong cluster: kind's context would produce files the
# VM cluster can never open, and the failure would only show at sync time.
[ "$CTX" = "harbourline-vm" ] || [ "${ANY_CTX:-0}" = "1" ] \
  || { echo "ERROR: CTX=$CTX - these files are for harbourline-vm (ANY_CTX=1 to override)."; exit 1; }
kubeseal --context "$CTX" --fetch-cert >/dev/null \
  || { echo "ERROR: no sealed-secrets controller answering on $CTX - apply k8s/vm-apps/apps/sealed-secrets.yaml first."; exit 1; }

if ls "$ID"/*sealedsecret.yaml "$HL"/*sealedsecret.yaml >/dev/null 2>&1 && [ "${FORCE:-0}" != "1" ]; then
  echo "ERROR: VM sealed files exist. Re-running ROTATES them - see the header. FORCE=1 to proceed."
  exit 1
fi

# Alphanumeric: the smoke test sends its client secret in a form body unencoded.
gen() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-"$1"; }
db=$(gen 32); kcdb=$(gen 32); kcadmin=$(gen 32); deck=$(gen 40); smoke=$(gen 40)
for v in "$db" "$kcdb" "$kcadmin"; do [ "${#v}" -eq 32 ] || { echo "ERROR: generation failed."; exit 1; }; done
for v in "$deck" "$smoke"; do [ "${#v}" -eq 40 ] || { echo "ERROR: generation failed."; exit 1; }; done

seal() { # <secret> <namespace> <out file> KEY=value ... (pairs arrive on stdin)
  local name=$1 ns=$2 out=$3; shift 3
  kubectl create secret generic "$name" -n "$ns" --from-env-file=/dev/stdin \
      --dry-run=client -o yaml \
    | kubeseal --context "$CTX" --format yaml > "$out"
  grep -q 'encryptedData' "$out" || { echo "ERROR: $out has no ciphertext."; rm -f "$out"; exit 1; }
  for k in "$@"; do
    grep -q "^    $k: " "$out" || { echo "ERROR: $out is missing $k."; rm -f "$out"; exit 1; }
  done
  echo "  sealed -> $out  ($*)"
}

echo "Sealing for $CTX:"
printf 'DB_PASSWORD=%s\nADMIN_PASSWORD=%s\n' "$kcdb" "$kcadmin" \
  | seal keycloak-secrets identity "$ID/keycloak-sealedsecret.yaml" DB_PASSWORD ADMIN_PASSWORD
printf 'PLIMSOLL_DECK_SECRET=%s\nPLIMSOLL_SMOKE_SECRET=%s\n' "$deck" "$smoke" \
  | seal keycloak-client-secrets identity "$ID/keycloak-client-secrets-sealedsecret.yaml" PLIMSOLL_DECK_SECRET PLIMSOLL_SMOKE_SECRET
printf 'DB_PASSWORD=%s\n' "$db" \
  | seal harbourline-db-secret harbourline "$HL/db-secret-sealedsecret.yaml" DB_PASSWORD
printf 'DECK_CLIENT_SECRET=%s\nSMOKE_CLIENT_SECRET=%s\n' "$deck" "$smoke" \
  | seal harbourline-oidc-clients harbourline "$HL/oidc-clients-sealedsecret.yaml" DECK_CLIENT_SECRET SMOKE_CLIENT_SECRET
unset db kcdb kcadmin deck smoke

echo "Done - 4 SealedSecrets, 7 values, none displayed."
