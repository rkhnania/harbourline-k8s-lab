#!/usr/bin/env bash
# The machine clients' Keycloak secrets: generate them, give them to Keycloak,
# seal them for the pods that use them - without anyone seeing them.
#
#   make oidc-clients
#
# Two clients sign in with client credentials (roadmap R0.4d):
#   plimsoll-deck    the RF gateway pods
#   plimsoll-smoke   the post-deployment smoke test (no realm role: read-only)
#
# EACH SECRET MUST BE IN THREE PLACES, IDENTICAL:
#   1. the live Keycloak realm - set here through kcadm, because a realm that
#      already exists is never re-imported
#   2. k8s/identity/keycloak-client-secrets-sealedsecret.yaml - Keycloak's
#      environment, which fills the realm import's ${...} placeholders, so a
#      rebuilt cluster agrees with (3) from its first boot
#   3. k8s/base/oidc-clients-sealedsecret.yaml - the harbourline namespace,
#      read by Deck and the smoke test
# A SealedSecret is bound to one namespace, hence two files for one value.
#
# Keycloak first, then the files: if kcadm fails, nothing is written and the
# repository still matches the cluster.
#
# Values are generated into shell variables and leave them only through pipes:
# printf is a shell builtin, so they never appear in a process listing, and
# they are never echoed or written to disk unencrypted.
#
# RE-RUNNING ROTATES BOTH (FORCE=1). Keycloak changes at once; pods read the
# secret when they start, so push the new sealed files and then
#   kubectl -n harbourline rollout restart deploy/harbourline-deck
# Until then Deck calls Core without a token: served in observe mode, a
# "core returned 401" on the scanner in enforce mode.
set -euo pipefail

CTX="${CTX:-kind-harbourline}"
OUT_ID="k8s/identity/keycloak-client-secrets-sealedsecret.yaml"
OUT_HL="k8s/base/oidc-clients-sealedsecret.yaml"

[ -d k8s/identity ] || { echo "ERROR: run this from the repo root."; exit 1; }
command -v kubeseal >/dev/null || { echo "ERROR: kubeseal not on PATH."; exit 1; }
command -v openssl >/dev/null || { echo "ERROR: openssl not on PATH."; exit 1; }
if { [ -f "$OUT_ID" ] || [ -f "$OUT_HL" ]; } && [ "${FORCE:-0}" != "1" ]; then
  echo "ERROR: sealed client secrets exist. Re-running ROTATES them - see the header. FORCE=1 to proceed."
  exit 1
fi

# Alphanumeric on purpose: the smoke test sends it in a form body unencoded.
gen() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-40; }
deck=$(gen); smoke=$(gen)
[ "${#deck}" -eq 40 ] && [ "${#smoke}" -eq 40 ] || { echo "ERROR: secret generation failed."; exit 1; }

# --- 1. the live realm --------------------------------------------------------
# Runs inside the Keycloak pod: kcadm authenticates with the pod's own
# bootstrap admin password, so no admin credential crosses to this machine.
# The two secrets arrive on stdin; the script itself is argv and holds none.
read -r -d '' INNER <<'SH' || true
set -eu
read -r DECK
read -r SMOKE
K=/opt/keycloak/bin/kcadm.sh
C="--config /tmp/kcadm-$$.config"
trap 'rm -f /tmp/kcadm-$$.config' EXIT
$K config credentials $C --server http://localhost:8080 --realm master \
   --user admin --password "$KC_BOOTSTRAP_ADMIN_PASSWORD" >/dev/null 2>&1
cid() { $K get clients $C -r plimsoll -q clientId="$1" --fields id --format csv --noquotes; }

id=$(cid plimsoll-deck)
[ -n "$id" ] || { echo "ERROR: client plimsoll-deck is not in realm plimsoll"; exit 1; }
printf '{"secret":"%s"}' "$DECK" | $K update "clients/$id" $C -r plimsoll -f -
echo "  plimsoll-deck    secret set"

id=$(cid plimsoll-smoke)
if [ -n "$id" ]; then
  printf '{"secret":"%s"}' "$SMOKE" | $K update "clients/$id" $C -r plimsoll -f -
  echo "  plimsoll-smoke   secret set"
else
  # Same definition as realm/plimsoll-realm.json - keep the two in step.
  printf '{"clientId":"plimsoll-smoke","name":"Post-deployment smoke test","enabled":true,"publicClient":false,"clientAuthenticatorType":"client-secret","secret":"%s","standardFlowEnabled":false,"directAccessGrantsEnabled":false,"serviceAccountsEnabled":true,"protocolMappers":[{"name":"audience: plimsoll-api","protocol":"openid-connect","protocolMapper":"oidc-audience-mapper","config":{"included.client.audience":"plimsoll-api","access.token.claim":"true","id.token.claim":"false"}}]}' "$SMOKE" \
    | $K create clients $C -r plimsoll -f - >/dev/null 2>&1
  [ -n "$(cid plimsoll-smoke)" ] || { echo "ERROR: could not create plimsoll-smoke"; exit 1; }
  echo "  plimsoll-smoke   created, secret set"
fi
SH

echo "Keycloak (realm plimsoll):"
printf '%s\n%s\n' "$deck" "$smoke" \
  | kubectl --context "$CTX" -n identity exec -i deploy/keycloak -- sh -c "$INNER"

# --- 2 and 3. the sealed files ------------------------------------------------
seal() { # <secret name> <namespace> <out file> <key1> <value1> <key2> <value2>
  printf '%s=%s\n%s=%s\n' "$4" "$5" "$6" "$7" \
    | kubectl create secret generic "$1" -n "$2" --from-env-file=/dev/stdin \
        --dry-run=client -o yaml \
    | kubeseal --context "$CTX" --format yaml > "$3"
  grep -q 'encryptedData' "$3" && grep -q "$4" "$3" && grep -q "$6" "$3" \
    || { echo "ERROR: $3 is missing ciphertext or a key."; rm -f "$3"; exit 1; }
  echo "  sealed -> $3"
}

echo "Sealed for Git:"
seal keycloak-client-secrets identity "$OUT_ID" \
  PLIMSOLL_DECK_SECRET "$deck" PLIMSOLL_SMOKE_SECRET "$smoke"
seal harbourline-oidc-clients harbourline "$OUT_HL" \
  DECK_CLIENT_SECRET "$deck" SMOKE_CLIENT_SECRET "$smoke"
unset deck smoke

echo "Done - 2 secrets, values never displayed."
