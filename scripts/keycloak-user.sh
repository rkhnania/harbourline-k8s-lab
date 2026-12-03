#!/usr/bin/env bash
# Create a Plimsoll user in Keycloak with one role, without the password ever
# appearing on screen, in shell history, or in a process list outside the pod.
#
#   make keycloak-user KC_USER=ramsin KC_ROLE=admin
#
# Roles: operator, supervisor (includes operator), manager (includes
# supervisor), admin (includes manager), integration (machines only).
#
# How the secrets travel:
# - The new user's password is typed at a hidden prompt and piped over
#   `kubectl exec -i` stdin - never an argument, so never in `ps` or history.
# - The admin credential never leaves the cluster: kcadm inside the Keycloak pod
#   reads it from the pod's own KC_BOOTSTRAP_ADMIN_PASSWORD environment.
# Users are not in the realm JSON on purpose: a password in Git, even a
# "temporary" one, is a password in Git.
set -euo pipefail

CTX="${CTX:-kind-harbourline}"
U="${KC_USER:-}"; R="${KC_ROLE:-}"

[[ "$U" =~ ^[a-z][a-z0-9._-]{1,31}$ ]] || { echo "ERROR: KC_USER must be 2-32 chars, lowercase, start with a letter."; exit 1; }
case "$R" in operator|supervisor|manager|admin|integration) ;; *)
  echo "ERROR: KC_ROLE must be one of operator supervisor manager admin integration."; exit 1 ;;
esac

read -rsp "Password for $U (12+ characters, not the username): " PW; echo
read -rsp "Again: " PW2; echo
[ "$PW" = "$PW2" ] || { echo "ERROR: passwords differ."; exit 1; }
[ "${#PW}" -ge 12 ] || { echo "ERROR: 12 characters minimum (realm password policy)."; exit 1; }
unset PW2

printf '%s\n' "$PW" | kubectl --context "$CTX" -n identity exec -i deploy/keycloak -- sh -c '
  set -e
  IFS= read -r P
  K=/opt/keycloak/bin/kcadm.sh
  C="--config /tmp/kcadm-$$.config"
  trap "rm -f /tmp/kcadm-$$.config" EXIT
  $K config credentials $C --server http://localhost:8080 --realm master \
     --user admin --password "$KC_BOOTSTRAP_ADMIN_PASSWORD" >/dev/null 2>&1
  if $K get users $C -r plimsoll -q exact=true -q username="$1" --fields id | grep -q "\"id\""; then
    echo "user $1 exists - updating password and adding role $2"
  else
    $K create users $C -r plimsoll -s username="$1" -s enabled=true >/dev/null
    echo "created user $1"
  fi
  $K set-password $C -r plimsoll --username "$1" --new-password "$P" >/dev/null
  $K add-roles $C -r plimsoll --uusername "$1" --rolename "$2"
  echo "role $2 granted to $1 in realm plimsoll"
' _ "$U" "$R"
unset PW
