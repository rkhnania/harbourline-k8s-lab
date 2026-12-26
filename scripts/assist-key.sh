#!/usr/bin/env bash
# The Assistant's Claude API key: typed once, checked, sealed for the VM
# cluster - and never shown.
#
#   make assist-key          (FORCE=1 replaces the key you have)
#
# You paste the key at a hidden prompt. It goes through a shell variable into
# kubeseal: not echoed, not on disk, not in a command line another program could
# read. What is written is the sealed file, which only the cluster can open.
#
# Also adds the sealed key and the door to the AI (ai-egress.yaml) to
# k8s/vm-apps/assist/kustomization.yaml. It does NOT switch the real AI on: that
# is ASSIST_PROVIDER in helm/harbourline/values-assist.yaml.
#
# To stop everything at once, delete the key in the Claude Console.
set -euo pipefail
CTX="${CTX:-harbourline-vm}"
MODEL="claude-sonnet-5-6"
API="${API:-https://api.anthropic.com}"
DIR=k8s/vm-apps/assist
OUT=$DIR/ai-key-sealedsecret.yaml
KUST=$DIR/kustomization.yaml

[ -d "$DIR" ] || { echo "ERROR: run this from the repo root."; exit 1; }
for c in kubectl kubeseal curl python3; do command -v "$c" >/dev/null || { echo "ERROR: $c not on PATH."; exit 1; }; done
if [ -f "$OUT" ] && [ "${FORCE:-0}" != "1" ]; then echo "ERROR: there is a key already. FORCE=1 replaces it."; exit 1; fi
kubeseal --context "$CTX" --fetch-cert >/dev/null || { echo "ERROR: no sealed-secrets controller answering on $CTX."; exit 1; }

echo "Paste the Claude API key and press Enter. Nothing will show while you paste."
IFS= read -rs key; echo
key=$(printf '%s' "$key" | tr -d '[:space:]')
case "$key" in
  sk-ant-*) ;;
  "") echo "Nothing was pasted. Run it again."; exit 1;;
  *) echo "That does not look like a Claude API key (they start with sk-ant-). Nothing was saved."; exit 1;;
esac

# A free question: may this key use the model? The header goes in on stdin, not
# on the command line.
answer=$(printf 'header = "x-api-key: %s"\nheader = "anthropic-version: 2023-06-01"\n' "$key" \
  | curl -sS -m 20 -K - -w '\n%{http_code}' "$API/v1/models/$MODEL") || { echo "ERROR: could not reach $API. Nothing was saved."; exit 1; }
code=${answer##*$'\n'}
case "$code" in
  200) echo "  check: the key works, and may use $MODEL";;
  401|403) echo "The key was refused ($code). Copy it again in the Claude Console. Nothing was saved."; exit 1;;
  404) echo "The key works, but this account cannot use $MODEL. Nothing was saved."; exit 1;;
  *) echo "Unexpected answer $code. Nothing was saved."; exit 1;;
esac

tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
printf 'api-key=%s\n' "$key" \
  | kubectl create secret generic plimsoll-assist-ai -n harbourline --from-env-file=/dev/stdin --dry-run=client -o yaml \
  | kubeseal --context "$CTX" --format yaml > "$tmp"
grep -q '^    api-key: ' "$tmp" || { echo "ERROR: sealing failed. Nothing was saved."; exit 1; }
if grep -qF "$key" "$tmp"; then echo "ERROR: the key is readable in the result. Nothing was saved."; exit 1; fi
unset key
cat "$tmp" > "$OUT"
for f in ai-key-sealedsecret.yaml ai-egress.yaml; do
  grep -qx "  - $f" "$KUST" || printf '  - %s\n' "$f" >> "$KUST"
done
echo "  sealed -> $OUT"
# The key is still on the Windows clipboard, for anything to paste.
if command -v clip.exe >/dev/null; then printf ' ' | clip.exe && echo "  clipboard cleared"; fi
echo "Done. The key was never shown, and it cannot be read back from this repository."
