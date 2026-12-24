# Longhorn backups to Amazon S3 — the VM cluster

**Replicas are not backups.** Longhorn keeps two live copies of each volume
(the 12 Dec failover drill lost nothing when a node was drained), but both are
written at the same instant: a bad migration or a `DROP TABLE` lands on both.
A backup is a separate, point-in-time copy kept somewhere else.

| | Protects against | Lives |
|---|---|---|
| Replica (`longhorn-2`, 2 copies) | a node dying | inside the cluster |
| Backup (this) | mistakes, corruption, losing the whole lab | Amazon S3, Sydney |

```
Postgres volume ─ every 30 minutes ─▶ Longhorn backup (only changed blocks) ─▶ s3://harbourline-longhorn-backups-<account>
                                                                              │
                                                    restore ◀─────────────────┘
```

## The pieces

| Piece | Where | Made by |
|---|---|---|
| Bucket (private, encrypted, TLS-only, no expiry rule) | AWS | `terraform/aws-backups` |
| IAM user `harbourline-longhorn-backup` — this bucket only | AWS | `terraform/aws-backups` |
| Budget `harbourline-lab-monthly` — email above US$1/month | AWS | `terraform/aws-backups` |
| Access key → SealedSecret `longhorn-s3-backup` | `k8s/vm-cluster/longhorn-backup-sealedsecret.yaml` | `make longhorn-s3-key` |
| BackupTarget `default` → the bucket | `k8s/vm-cluster/longhorn-backup.yaml` | Argo CD (vm-platform) |
| RecurringJob `plimsoll-nightly-backup` — every 30 minutes (`*/30 * * * *`), keep 96, group `plimsoll` | same file | Argo CD (vm-platform) |
| Which volumes: PVC labels | Plimsoll's Postgres, Keycloak's Postgres | `make longhorn-backup-volumes` |
| Which volumes: the two-copy database | both `plimsoll-db` volumes | labels in `k8s/vm-apps/plimsoll-db/cluster.yaml`, copied by the operator |

## Decisions

- **No S3 expiry rule.** Longhorn backups are incremental: each stores only the
  changed blocks and points at blocks stored by older backups. S3 deleting
  objects by age would leave newer backups pointing at nothing — and nobody
  would know until a restore. Retention is Longhorn's `retain: 7`.
- **The access key is not in Terraform.** Terraform keeps every attribute in
  its state file in plain text. The key goes from the AWS CLI's one-time answer
  straight into kubeseal. On EKS there would be no key at all (IRSA — a pod
  assumes an IAM role); a cluster at home cannot, so the next best thing is a
  user that can touch one bucket and nothing else. The script proves both.
- **Only the databases.** The default group would also back up Prometheus and
  Alertmanager, whose data churns all day — big uploads for data nobody
  restores.
- **Cost:** about US$0.025 per GB-month in Sydney; two small databases with a
  week of incrementals is cents a month. The budget emails above US$1.

## Runbook

```
make longhorn-s3-key            # once: create the key, seal it, prove it (value never shown)
git add k8s/vm-cluster/longhorn-backup-sealedsecret.yaml && git commit && git push
make longhorn-backup-volumes    # once: put the two Postgres volumes in the "plimsoll" group
make longhorn-backup-now        # a backup now, instead of waiting for the next one
make longhorn-backup-status     # the target, the backups Longhorn knows, what is in S3
```

**Rotate the key:** `FORCE=1 make longhorn-s3-key`, push, let Argo sync, check a
backup succeeds, then delete the old key (the script prints its id).

**Remove everything:** delete `longhorn-backup*.yaml` from `k8s/vm-cluster/`
(vm-platform has prune off, so also `kubectl delete` the RecurringJob and clear
the BackupTarget URL), then `terraform -chdir=terraform/aws-backups destroy`.

## First backup — 14 Dec 2026

| Volume | Backup | |
|---|---|---|
| Plimsoll's Postgres (`pgdata-harbourline-db-0`) | 115 MB | Completed |
| Keycloak's Postgres (`data-keycloak-db-0`) | 151 MB | Completed |
| **In S3** | **88 objects, 21.9 MB** | about US$0.0005 a month |

266 MB of backups is 22 MB in S3 because Longhorn compresses each block and
stores it once, and most of a small database's disk is empty. Each night after
this uploads only the blocks that changed.

**What it taught:**
- The key was proven before Longhorn used it: it reached the bucket and could
  not list the account's other buckets (least privilege, checked, not assumed).
- **A race.** The first `make longhorn-backup-now` ran seconds after the PVCs
  were labelled; Longhorn had not yet copied the labels onto its volumes, so
  the job logged *Found 0 volumes* and did nothing — a green job that backed up
  nothing. `make longhorn-backup-volumes` now waits until both volumes carry
  the group label. The lesson: check what a backup job *backed up*, not that
  it ran.

## Restore drill — 19 Dec 2026

### Finding 1, before restoring anything: there was nothing new to restore

`make longhorn-backup-status` listed exactly two backups, both from the manual
run on 14 Dec, and S3 still held the same 88 objects. The CronJob Longhorn
made from the RecurringJob said `LAST SCHEDULE <none>` after 4 days 17 hours:
**it had never run.**

The schedule was `0 16 * * *` - 03:00 in Sydney, chosen as "the quietest
hour". This cluster is three VMs on a PC that is off overnight. At 03:00 there
was no cluster, so there was no backup, every night, and nothing said so: a
CronJob that never fires has no failed Job to alert on.

**Fix:** every 4 hours (`0 */4 * * *`), keep 42 (a week). Any time of day the
PC is on now gets backups, and an unchanged volume costs almost nothing.
(Not enough, as it turned out: see 23 Dec at the end.)

**The lesson:** schedule work for when the system actually runs, and alert on
the *age of the newest backup*, not on failed backup jobs - a job that never
starts never fails. (Done the same day: `PlimsollBackupTooOld` in
`k8s/vm-cluster/longhorn-backup.yaml` fires when the newest backup is over
8 hours old, and `PlimsollBackupNeverSucceeded` when there has never been one.)

### Finding 2: two backup runs at once delete each other's snapshots

With the schedule fixed, a manual `make longhorn-backup-now` and the CronJob's
catch-up run started within seconds of each other. Both hung at "Running
recurring backup". The log showed why: each run's snapshot clean-up (retain
42 *per job*) deleted the snapshot the other run had just taken - "Cleaned up
snapshot CR" one second after it was created. Neither ever got a snapshot to
upload.

**Fix on the day:** delete both stuck Jobs, wait, run one backup alone. Both
volumes backed up at 03:16 UTC (S3 88 -> 116 objects, +2.5 MB: incremental).

**The lesson:** never start a manual backup while a scheduled one is running.
(Done the same day: `make longhorn-backup-now` now refuses while a backup Job
is active. It narrows the window, it does not close it - a scheduled run can
still start a second later.)

### The restore - side by side, never in place

`make restore-drill` ([script](../scripts/restore-drill.sh)) restores the newest
backup of Plimsoll's Postgres into a **new** Longhorn volume, bound to a PVC in
namespace `restore-drill`. `make restore-drill-verify` starts a throwaway
Postgres on it (non-root, uid 70) and prints the same fingerprint from the live
and the restored database. `make restore-drill-clean` deletes it all. The live
database is not touched at any point, so the drill is safe to repeat.

| | 19 Dec 2026 |
|---|---|
| Backup restored | 2026-12-19 03:16:44 UTC, 1 GiB volume |
| Restore from S3 to a new volume | **16 s** |
| Postgres answering on the copy | **9 s** (includes WAL replay - the backup was taken live) |
| Fingerprint, live vs restored | **identical** - 21 movements (max id 21), 15 stock lines / 1,366 units, 462 locations, 1 order, 1 receipt |
| RPO | up to 4 hours (the schedule then; 30 minutes since 23 Dec); the backup was 5 min old |
| Clean-up | namespace, PV and Longhorn volume deleted; live DB and S3 untouched |

**RTO, honestly:** 25 seconds is machine time. A real recovery also needs
someone to notice, decide to restore, and cut Plimsoll over to the restored
volume (scale the StatefulSet to 0, point the claim at the new volume, scale
up). End-to-end that is minutes plus human reaction time - the cutover is the
next thing to rehearse.

**Keycloak's database, the same afternoon** (`make restore-drill TARGET=keycloak`):
backup of 04:00 UTC restored in **22 s** (151 MB of data against Plimsoll's 117 MB -
restore time follows the data in the backup, not the 1 GiB volume size), Postgres
up in 9 s, fingerprint identical: 2 realms, 4 users (2 of them service accounts),
2 credentials, 17 clients, 95 roles. The backup was 212 min old - inside the
4-hour RPO.

**Not yet rehearsed:** the cutover - swapping a restored volume in under the live
StatefulSet. Deferred on purpose: the restore itself is proven for both databases.

## Four days without a backup — found 23 Dec 2026

`make longhorn-backup-status` showed nothing between 19 Dec 04:00 and 23 Dec
08:39 UTC for Plimsoll's live database, with the 4-hourly schedule on.

| Cluster on (UTC, from Prometheus) | Minutes after the 04:00 run |
| --- | --- |
| 19 Dec 04:00 to 04:08 | 8 |
| 19 Dec 04:28 to 04:48 | 20 |
| 19 Dec 07:28 to 08:33, across a scheduled time | 65 |
| 22 Dec 08:53 to 09:43 | 50 |
| 23 Dec 07:08 to 08:39, when the backup started | 91 |
| **Total** | **234, about the 240 of the schedule** |

The samples are 5 minutes apart, so the total is good to a few minutes per row.

**Cause.** The VMs are paused with the PC, not shut down (every node has been
"Ready" since October, as far as Kubernetes knows). The timer for
the next run counts only the time they are running. "Every 4 hours" was really
"after every 4 hours switched on".

**Fix.** Every 30 minutes, keep 96, and an alert when no backup completes in a
session. The alert itself worked: `PlimsollBackupTooOld` was firing from
22 Dec 09:23.

**Still to prove:** a backup within 30 minutes of the PC's next start.

### 24 Dec 2026: a job that says Complete and skipped three volumes

Next start, a full reboot this time. The run started by itself at 03:03 UTC,
one minute after the Kubernetes API came back, while Longhorn was still
attaching disks. It backed up 1 of 4 volumes, logged `Cannot create job for
... volume in state detaching` for the others, and ended `Complete`.

Longhorn only backs up attached volumes, so the next run picks them up. The
real gap was the alert: it watched the job, and the job had "succeeded".
`PlimsollBackupTooOld` now watches `longhorn_volume_last_backup_at` for every
volume in `harbourline` and `identity`, and `PlimsollBackupNotMeasured` fires if
that figure disappears. (It replaces `PlimsollBackupNeverSucceeded`.)
