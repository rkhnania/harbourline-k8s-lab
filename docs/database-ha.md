# Database high availability (VM cluster)

Status, 23 Dec 2026: stage 1, the operator. Plimsoll still runs on its single
Postgres (`harbourline-db`), and nothing here has changed that yet.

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
3. **Switch over.** Stop writes, import again, point Plimsoll at the new
   database. The old one is kept, stopped, as the way back.
4. **Prove it.** Kill the primary, then the node, and time both.
5. **Continuous backup to S3**, so a restore can go to any minute instead of
   the last four-hourly backup. Needs cert-manager. Costs cents a month.
6. **Keycloak's database**, the same way.

## To get right in stage 2

- `harbourline` denies all traffic by default. The operator needs ports 8000
  and 5432 on the database pods, the two database pods need each other, and
  both need the Kubernetes API. On Cilium that last one is a
  CiliumNetworkPolicy (`kube-apiserver` entity), not an ipBlock.
- Alerts, `make restore-drill` and `make longhorn-backup-volumes` name the old
  StatefulSet and its volume. They change at the switchover.
