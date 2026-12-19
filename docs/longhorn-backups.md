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
Postgres volume ─ every 4 hours ─▶ Longhorn backup (only changed blocks) ─▶ s3://harbourline-longhorn-backups-<account>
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
| RecurringJob `plimsoll-nightly-backup` — every 4 hours (`0 */4 * * *`), keep 42, group `plimsoll` | same file | Argo CD (vm-platform) |
| Which volumes: PVC labels | Plimsoll's Postgres, Keycloak's Postgres | `make longhorn-backup-volumes` |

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
make longhorn-backup-now        # a backup now, instead of waiting for 03:00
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

**The lesson:** schedule work for when the system actually runs, and alert on
the *age of the newest backup*, not on failed backup jobs - a job that never
starts never fails. (Follow-up: a Prometheus alert when the newest Plimsoll
backup is older than 8 hours.)
