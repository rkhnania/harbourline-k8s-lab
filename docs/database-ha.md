# Database high availability (VM cluster)

Status, 24 Dec 2026: stages 1 to 4. Plimsoll runs on `plimsoll-db`; the old
single Postgres (`harbourline-db`) is kept, read-only, as the way back.

## Why

One Postgres pod serves every tier. When its node dies, Kubernetes waits about
five minutes before it moves the pod, and nobody can receive, pick or move
stock until then. CloudNativePG keeps a second, live copy on the other worker
and promotes it.

This does not protect against the PC being off: all three VMs run on it.

## Design

| Choice | Decision | Reason |
| --- | --- | --- |
| Copies | 2: a primary and a standby, one per worker | Only two workers have data disks. A third copy would share a node with another |
| Replication | Synchronous while the standby is up, `preferred` durability | A confirmed stock movement is on both nodes. If the standby is down, work carries on |
| Storage | Longhorn, 1 replica, strict-local | Postgres already keeps the second copy. Two Longhorn replicas each would store everything four times |
| Login | A normal `plimsoll` login that owns its own database | Core and Insight connect as the superuser today |
| kind | Stays on the single StatefulSet | It is the dev cluster |

Checked locally on Postgres 16 before any of this reached a cluster: a dump
restored without owners into a database owned by a non-superuser is identical
(rows, triggers, constraints); migrations and seed run under that login; the
Core and Insight test suites pass under it.

## Stages

1. **Operator.** `k8s/vm-apps/apps/cnpg-operator.yaml`. Touches no data.
2. **New database beside the old one.** Import a copy, compare the two.
   Plimsoll does not use it yet.
3. **Back it up and restore it**, before anything depends on it. The new
   volumes join the S3 backup group through labels in `cluster.yaml`;
   `make restore-drill TARGET=plimsoll-db` proves a backup opens.
4. **Switch over.** Stop writes, import again, point Plimsoll at the new
   database. The old one is kept, stopped, as the way back.
5. **Lose a node.** Stop a worker and time it.
6. **Continuous backup to S3**, so a restore can go to any minute instead of
   the last half-hourly backup. Needs cert-manager. Costs cents a month.
7. **Keycloak's database**, the same way.

## Checking the copy

    make db-compare

Row counts and a checksum of every row in every table, on the live database,
the new primary and the new standby. Also the next ids, constraints and
triggers. A table that changed on the live side after the import shows as
DIFFERENT. That is expected until the switchover imports again.

## Network

`harbourline` denies all traffic by default. `plimsoll-db/networkpolicies.yaml`
opens the operator to the database pods, the two pods to each other, the
one-time read from the live database, and the Kubernetes API. That last one is
a CiliumNetworkPolicy, because Cilium does not match the API server by IP.

## The switchover

    make db-freeze && git push        # the push that adds values-vm-db.yaml
    make db-in-use                    # every Core and Insight pod: plimsoll-db-rw

`db-freeze` first proves that Core and Insight can sign in to the new database
and write to it. Then it makes the old one read-only and compares every row. If
anything fails, the push does not happen. If it says DIFFERENT, somebody worked
in Plimsoll after the import: `make db-resync` copies everything again, then
run the first line again. During the rollout, lookups work and
a stock movement is refused, so nothing can be written to the wrong side.

**Going back.** Until the first movement is recorded on the new database:
remove `values-vm-db.yaml` from the api and reports Applications and the Job
patch from `k8s/vm-apps/harbourline/kustomization.yaml`, push, then
`make db-unfreeze`. After that the old database is missing those movements, so
going back means a dump of the new one first.

The old database stays, read-only, until the new one has proved itself.

## Test results

`make db-failover-test` deletes the primary while a Core pod writes to a scratch
database on it, and reports the interruption and any confirmed write that was
lost.

| Date | Test | Result |
| --- | --- | --- |
| 23 Dec 2026 | Import and first start | Healthy in 93 s; every table the same on both copies |
| 23 Dec 2026 | Primary pod deleted | Standby promoted about 2 s later; old primary back as standby within the minute; every table the same. Nothing was writing at the time |
| 24 Dec 2026 | All three nodes rebooted (with the PC) | Both copies came back by themselves; every table the same |
| 24 Dec 2026 | Restore from S3 (`make restore-drill TARGET=plimsoll-db`) | Restored in 22 s, answering 9 s after its pod was created; movements, stock, locations, orders and receipts the same as live |
| 24 Dec 2026 | Switchover | First attempt stopped by `db-freeze`: a movement had been recorded since the import. `db-resync`, then every table the same with 28 movements. All 5 Core and Insight pods on `plimsoll-db-rw`, no superuser. The next real move was on both copies |
| 24 Dec 2026 | Primary pod deleted while Core was writing (`make db-failover-test`) | Nothing could be saved for 1.8 s; 344 writes confirmed, 8 refused, 0 confirmed writes lost |

## To do when the old database is retired

Scale the `harbourline-db` StatefulSet to 0, take its volume out of
`make longhorn-backup-volumes` and the backup alert, and remove the import
rules from `networkpolicies.yaml`.
