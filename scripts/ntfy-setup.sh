#!/usr/bin/env bash
# Alerts to the phone: a private ntfy topic, sealed for the VM cluster.
#
#   make ntfy-setup        (once; FORCE=1 makes a NEW topic - re-subscribe the phone)
#
# The topic name is the only thing protecting the alerts on the public ntfy.sh
# server - whoever knows it can read them - so it is random (16 characters,
# ~82 bits), sealed straight into k8s/vm-cluster/alertmanager-ntfy-sealedsecret.yaml
# (Secret alertmanager-ntfy in monitoring, key url), and shown ONCE here because
# you have to type it into the ntfy app. It is also copied to the clipboard.
#
# Then: commit + push the sealed file, let Argo CD (vm-platform) create the
# Secret, and run make kps-upgrade so Alertmanager mounts it. Runbook:
# docs/monitoring.md.
set -euo pipefail
CTX="${CTX:-harbourline-vm}"
OUT="k8s/vm-cluster/alertmanager-ntfy-sealedsecret.yaml"
[ -d k8s/vm-cluster ] || { echo "ERROR: run this from the repo root."; exit 1; }
for c in kubectl kubeseal curl; do command -v "$c" >/dev/null || { echo "ERROR: $c not on PATH."; exit 1; }; done
if [ -f "$OUT" ] && [ "${FORCE:-0}" != "1" ]; then
  echo "ERROR: $OUT exists. FORCE=1 makes a new topic (the phone must re-subscribe)."; exit 1
fi
kubeseal --context "$CTX" --fetch-cert >/dev/null || { echo "ERROR: no sealed-secrets controller on $CTX."; exit 1; }

# python's secrets module, not `tr </dev/urandom | head`: under pipefail that
# pipeline dies of SIGPIPE (exit 141) the moment head has its 16 characters.
topic="hl$(python3 -c "import secrets,string; print(''.join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(16)))")"
printf 'url=https://ntfy.sh/%s?template=alertmanager\n' "$topic" \
  | kubectl create secret generic alertmanager-ntfy -n monitoring --from-env-file=/dev/stdin \
      --dry-run=client -o yaml \
  | kubeseal --context "$CTX" --format yaml > "$OUT"
grep -q "^    url: " "$OUT" || { echo "ERROR: $OUT has no url."; rm -f "$OUT"; exit 1; }
echo "  sealed -> $OUT"

# A test notification, so the phone can be checked before Alertmanager is touched.
curl -fsS -H "Title: Harbourline alerts connected" -H "Tags: white_check_mark" \
  -d "Test from make ntfy-setup. Warning and critical alerts from the VM cluster arrive here." \
  "https://ntfy.sh/$topic" >/dev/null && echo "  test notification sent"

command -v clip.exe >/dev/null && printf '%s' "$topic" | clip.exe && echo "  topic copied to the clipboard"
echo
echo "  In the ntfy app: + (subscribe), server ntfy.sh (the default), topic:"
echo
echo "      $topic"
echo
echo "  Treat it like a password. It will not be shown again."
