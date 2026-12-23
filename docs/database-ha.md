# Database high availability (VM cluster)

Status, 23 Dec 2026: stages 1 and 2 done. The new database
(`k8s/vm-apps/plimsoll-db/`) runs beside the old one and matches it row for
row. Plimsoll still runs on its single Postgres (`harbourline-db`).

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
   volumes join the 4-hourly S3 group through labels in `cluster.yaml`;
   `make restore-drill TARGET=plimsoll-db` proves a backup opens.
4. **Switch over.** Stop writes, import again, point Plimsoll at the new
   database. The old one is kept, stopped, as the way back.
5. **Lose a node.** Stop a worker and time it.
6. **Continuous backup to S3**, so a restore can go to any minute instead of
   the last four-hourly backup. Needs cert-manager. Costs cents a month.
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

## Test results

| Date | Test | Result |
| --- | --- | --- |
| 23 Dec 2026 | Import and first start | Healthy in 93 s; every table the same on both copies |
| 23 Dec 2026 | Primary pod deleted | Standby promoted about 2 s later; old primary back as standby within the minute; every table the same. Nothing was writing at the time |

## To change at the switchover

Alerts and `make longhorn-backup-volumes` still name the old StatefulSet and
its volume.
