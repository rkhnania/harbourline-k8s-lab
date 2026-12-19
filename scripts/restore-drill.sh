#!/usr/bin/env bash
# Restore drill for Plimsoll's database, on the VM cluster - SIDE BY SIDE, never
# in place. The live database is not touched at any point.
#
#   make restore-drill          1. newest backup of Plimsoll's Postgres -> a NEW Longhorn
#                                  volume (restore-drill-pgdata), bound to a PVC in the
#                                  namespace restore-drill. Prints how long the restore took.
#   make restore-drill-verify   2. a throwaway Postgres on that copy; the same fingerprint
#                                  from the live and the restored database, side by side,
#                                  plus how old the backup was (the most data you would lose).
#   make restore-drill-clean    3. delete the pod, the PVC, the PV, the volume, the namespace.
#
# Written for the first drill, 19 Dec 2026 (docs/longhorn-backups.md). A backup
# only counts once it has been restored from.
set -euo pipefail

CTX="${CTX:-harbourline-vm}"
K="kubectl --context $CTX"
NS=restore-drill
VOL=restore-drill-pgdata
FP="select 'movements', count(*), coalesce(max(id),0) from movements
    union all select 'stock lines / units', count(*), coalesce(sum(qty),0) from stock
    union all select 'locations', count(*), 0 from locations
    union all select 'orders', count(*), 0 from orders
    union all select 'receipts', count(*), 0 from receipts"

live_volume() { $K -n harbourline get pvc pgdata-harbourline-db-0 -o jsonpath='{.spec.volumeName}'; }

newest_backup() {   # prints "<createdAt> <url>" of the newest Completed backup of the live volume
  $K -n longhorn-system get backups.longhorn.io \
    -o jsonpath="{range .items[?(@.status.volumeName==\"$(live_volume)\")]}{.status.state} {.status.backupCreatedAt} {.status.url}{\"\n\"}{end}" \
    | awk '$1=="Completed"{print $2, $3}' | sort | tail -1
}

restore() {
  local src created url size t0
  src=$(live_volume)
  read -r created url < <(newest_backup)
  [ -n "${url:-}" ] || { echo "No completed backup of $src - run make longhorn-backup-now first."; exit 1; }
  size=$($K -n longhorn-system get volumes.longhorn.io "$src" -o jsonpath='{.spec.size}')
  echo "Live volume:  $src ($((size / 1024 / 1024)) MiB)"
  echo "Backup:       taken $created"
  echo "Restoring into a NEW volume '$VOL' (1 replica) - the live one is not touched."
  t0=$(date +%s)
  $K apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Namespace
metadata:
  name: $NS
---
apiVersion: longhorn.io/v1beta2
kind: Volume
metadata:
  name: $VOL
  namespace: longhorn-system
spec:
  fromBackup: "$url"
  size: "$size"
  numberOfReplicas: 1
  frontend: blockdev
  accessMode: rwo
  dataEngine: v1
EOF
  printf "Restoring"
  for _ in $(seq 1 180); do
    st=$($K -n longhorn-system get volumes.longhorn.io $VOL -o jsonpath='{.status.state}/{.status.restoreRequired}' 2>/dev/null || true)
    [ "$st" = "detached/false" ] && break
    printf "."; sleep 5
  done; echo
  [ "$st" = "detached/false" ] || { echo "Restore not finished after 15 min (state: $st)."; exit 1; }
  $K apply -f - >/dev/null <<EOF
apiVersion: v1
kind: PersistentVolume
metadata:
  name: $VOL
spec:
  capacity:
    storage: "$size"
  volumeMode: Filesystem
  accessModes: [ReadWriteOnce]
  persistentVolumeReclaimPolicy: Retain
  storageClassName: ""
  claimRef:
    namespace: $NS
    name: pgdata
  csi:
    driver: driver.longhorn.io
    fsType: ext4
    volumeHandle: $VOL
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: pgdata
  namespace: $NS
spec:
  accessModes: [ReadWriteOnce]
  storageClassName: ""
  volumeName: $VOL
  resources:
    requests:
      storage: "$size"
EOF
  echo "Restored in $(( $(date +%s) - t0 )) s. Next: make restore-drill-verify"
}

verify() {
  local t0 created age
  t0=$(date +%s)
  $K apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: pg-restored
  namespace: $NS
spec:
  securityContext:
    runAsNonRoot: true
    runAsUser: 70
    runAsGroup: 70
    fsGroup: 70
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: postgres
      image: postgres:16-alpine
      env:
        # The data directory already exists, so this is never used: Postgres
        # only reads it on a first start with an empty directory.
        - name: POSTGRES_PASSWORD
          value: unused-on-an-existing-data-directory
        - name: PGDATA
          value: /var/lib/postgresql/data/pgdata
      securityContext:
        allowPrivilegeEscalation: false
        capabilities:
          drop: ["ALL"]
      volumeMounts:
        - name: data
          mountPath: /var/lib/postgresql/data
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: pgdata
EOF
  $K -n $NS wait pod/pg-restored --for=condition=Ready --timeout=300s >/dev/null
  for _ in $(seq 1 30); do $K -n $NS exec pg-restored -- pg_isready -q && break; sleep 2; done
  echo "Restored database answering $(( $(date +%s) - t0 )) s after its pod was created."
  echo
  # label|count|max from each side -> one row per label: live count/max, restored count/max
  paste -d'|' \
    <(echo "|LIVE now|"; $K -n harbourline exec harbourline-db-0 -- psql -U postgres -At -c "$FP") \
    <(echo "|RESTORED|"; $K -n $NS exec pg-restored -- psql -U postgres -At -c "$FP" | cut -d'|' -f2-) \
    | column -t -s'|'
  echo
  read -r created _ < <(newest_backup)
  age=$(( $(date +%s) - $(date -d "$created" +%s) ))
  echo "Backup taken $created - $((age / 60)) min ago. Anything written since then is what a restore would lose."
  echo "Done looking? make restore-drill-clean"
}

clean() {
  $K delete namespace $NS --ignore-not-found --wait=true
  $K delete pv $VOL --ignore-not-found
  $K -n longhorn-system delete volumes.longhorn.io $VOL --ignore-not-found
  echo "Drill resources removed. The live database and its backups are untouched."
}

case "${1:-}" in
  restore) restore ;;
  verify)  verify ;;
  clean)   clean ;;
  *) echo "usage: $0 restore|verify|clean"; exit 2 ;;
esac
