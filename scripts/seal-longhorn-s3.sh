#!/usr/bin/env bash
# Longhorn's key to its S3 backup bucket: created, sealed for the VM cluster,
# checked - without anyone seeing it.
#
#   make longhorn-s3-key        (or: bash scripts/seal-longhorn-s3.sh)
#
# The bucket and the IAM user come from terraform/aws-backups. The ACCESS KEY
# is made here, not in Terraform, because Terraform would keep the secret in
# its state file in plain text. Here it goes from the AWS CLI's answer, through
# shell variables, straight into kubeseal - never echoed, never on disk
# unencrypted, never in a process listing.
#
# Output: k8s/vm-cluster/longhorn-backup-sealedsecret.yaml - Secret
# longhorn-s3-backup in longhorn-system, applied by the vm-platform Argo CD
# Application with the BackupTarget that names it (longhorn-backup.yaml).
#
# ROTATING: an IAM user may hold two keys, which is what makes rotation safe.
# FORCE=1 makes a second key and seals it; push, let Argo sync, check a backup,
# then delete the old key (its id is printed - an id is not a secret):
#   aws iam delete-access-key --user-name harbourline-longhorn-backup --access-key-id <old id>
set -euo pipefail

CTX="${CTX:-harbourline-vm}"
IAM_USER="${IAM_USER:-harbourline-longhorn-backup}"
OUT="k8s/vm-cluster/longhorn-backup-sealedsecret.yaml"

[ -d k8s/vm-cluster ] || { echo "ERROR: run this from the repo root."; exit 1; }
for c in aws kubectl kubeseal; do command -v "$c" >/dev/null || { echo "ERROR: $c not on PATH."; exit 1; }; done
[ "$CTX" = "harbourline-vm" ] || [ "${ANY_CTX:-0}" = "1" ] \
  || { echo "ERROR: CTX=$CTX - this key is for harbourline-vm's Longhorn (ANY_CTX=1 to override)."; exit 1; }
kubeseal --context "$CTX" --fetch-cert >/dev/null \
  || { echo "ERROR: no sealed-secrets controller answering on $CTX."; exit 1; }

old=$(aws iam list-access-keys --user-name "$IAM_USER" --query 'AccessKeyMetadata[].AccessKeyId' --output text)
if [ -n "$old" ] && [ "$old" != "None" ] && [ "${FORCE:-0}" != "1" ]; then
  echo "ERROR: $IAM_USER already has a key ($old). Re-running ROTATES it - see the header. FORCE=1 to proceed."
  exit 1
fi

# The key. AWS shows the secret exactly once, in this answer; it goes into two
# shell variables and nowhere else.
read -r akid secret < <(aws iam create-access-key --user-name "$IAM_USER" \
  --query 'AccessKey.[AccessKeyId,SecretAccessKey]' --output text)
[ -n "${akid:-}" ] && [ -n "${secret:-}" ] || { echo "ERROR: AWS did not return a key."; exit 1; }
# A key that never reached the cluster is useless and should not linger.
trap 'echo "Sealing failed - deleting the unused key $akid."; aws iam delete-access-key --user-name "$IAM_USER" --access-key-id "$akid"; rm -f "$OUT"' ERR

printf 'AWS_ACCESS_KEY_ID=%s\nAWS_SECRET_ACCESS_KEY=%s\n' "$akid" "$secret" \
  | kubectl create secret generic longhorn-s3-backup -n longhorn-system --from-env-file=/dev/stdin \
      --dry-run=client -o yaml \
  | kubeseal --context "$CTX" --format yaml > "$OUT"
for k in AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY; do
  grep -q "^    $k: " "$OUT" || { echo "ERROR: $OUT is missing $k."; false; }
done
trap - ERR
echo "  sealed -> $OUT  (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY)"

# Prove the key does what it should - and only that. A new IAM key takes a few
# seconds to work everywhere, hence the retries. Only verdicts are printed.
bucket="harbourline-longhorn-backups-$(aws sts get-caller-identity --query Account --output text)"
# A subshell with the key in its ENVIRONMENT (not on a command line, where ps
# would show it). AWS_PROFILE is unset because a set profile makes the CLI
# ignore environment keys and test the operator's own admin credentials.
as_longhorn() ( unset AWS_PROFILE AWS_SESSION_TOKEN; export AWS_ACCESS_KEY_ID="$akid" AWS_SECRET_ACCESS_KEY="$secret"; aws "$@" )
for i in 1 2 3 4 5 6; do as_longhorn s3api head-bucket --bucket "$bucket" >/dev/null 2>&1 && break; sleep 5; done
if as_longhorn s3api head-bucket --bucket "$bucket" >/dev/null 2>&1; then echo "  check: the key can reach $bucket            OK"
else echo "  check: the key cannot reach $bucket yet - IAM can take a minute; Longhorn retries by itself"; fi
if as_longhorn s3api list-buckets >/dev/null 2>&1; then echo "  check: the key can list the account's buckets  UNEXPECTED - review the IAM policy"
else echo "  check: the key cannot list other buckets        OK (least privilege)"; fi
unset akid secret

[ -n "$old" ] && [ "$old" != "None" ] && echo "Rotated. After Argo syncs and a backup succeeds, delete the old key: $old"
echo "Done - key sealed for $CTX, value never displayed."
