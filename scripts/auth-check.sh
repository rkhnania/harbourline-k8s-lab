#!/usr/bin/env bash
# End-to-end proof that Core verifies Keycloak tokens on the live cluster.
#
#   make auth-check
#
# 1. Reads the plimsoll-deck client secret INSIDE the Keycloak pod (kcadm,
#    admin credential from the pod's own environment) into a shell variable.
# 2. Gets an access token with client credentials, through the public URL -
#    so the token carries the public issuer Core checks against.
# 3. Calls Core with and without it, and with a tampered token, and prints
#    only Core's verdict header. Neither the secret nor the token is printed.
#
# A pass proves the whole chain: Keycloak signs, the token crosses the ingress,
# Core fetches the JWKS in-cluster (allow-api-to-keycloak-egress), and PyJWT
# accepts issuer, audience, signature and expiry.
set -euo pipefail

CTX="${CTX:-kind-harbourline}"
KC=http://keycloak.localtest.me/realms/plimsoll
API=http://harbourline.localtest.me/api/v1/stock

secret=$(kubectl --context "$CTX" -n identity exec deploy/keycloak -- sh -c '
  K=/opt/keycloak/bin/kcadm.sh; C="--config /tmp/kcadm-$$.config"
  trap "rm -f /tmp/kcadm-$$.config" EXIT
  $K config credentials $C --server http://localhost:8080 --realm master \
     --user admin --password "$KC_BOOTSTRAP_ADMIN_PASSWORD" >/dev/null 2>&1
  id=$($K get clients $C -r plimsoll -q clientId=plimsoll-deck --fields id --format csv --noquotes)
  $K get "clients/$id/client-secret" $C -r plimsoll --fields value --format csv --noquotes')

token=$(curl -sf -d grant_type=client_credentials -d client_id=plimsoll-deck \
  --data-urlencode "client_secret=$secret" "$KC/protocol/openid-connect/token" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
unset secret

verdict() { curl -s -o /dev/null -D - "$@" "$API" | tr -d '\r' | sed -n 's/^[Xx]-[Pp]limsoll-[Aa]uth: //p'; }

with=$(verdict -H "Authorization: Bearer $token")
without=$(verdict)
tampered=$(verdict -H "Authorization: Bearer ${token%?????}AAAAA")
unset token

printf '%-26s %-10s expected %s\n' "with a Keycloak token:" "$with" verified
printf '%-26s %-10s expected %s\n' "without a token:" "$without" none
printf '%-26s %-10s expected %s\n' "with a tampered token:" "$tampered" invalid
[ "$with" = verified ] && [ "$without" = none ] && [ "$tampered" = invalid ] \
  && echo "AUTH CHECK PASSED" || { echo "AUTH CHECK FAILED"; exit 1; }
