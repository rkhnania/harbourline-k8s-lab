# Every link, and where each password comes from

Moved out of the README on 26 Dec 2026.

**Plimsoll** — on the VM cluster (Longhorn, Traefik, its own Keycloak)

| | |
|---|---|
| Portal | **[harbourline.hl.internal](https://harbourline.hl.internal)** — sign in with your Keycloak user |
| Portal views | [Map](https://harbourline.hl.internal/#map) · [Overview](https://harbourline.hl.internal/#overview) · [Stock](https://harbourline.hl.internal/#stock) · [Inbound](https://harbourline.hl.internal/#inbound) · [Outbound](https://harbourline.hl.internal/#outbound) · [Ledger](https://harbourline.hl.internal/#ledger) · [Audit](https://harbourline.hl.internal/#audit) |
| Floor app (phones) | **[harbourline.hl.internal/floor/](https://harbourline.hl.internal/floor/)** — scan-first Pick, Replenish, Put away and Move; [test labels](https://harbourline.hl.internal/floor/labels.html) · [how it works](floor-app.md) · **[try it on an iPhone](floor-iphone-guide.md)** ([public demo](https://plimsoll-floor.harbourline-lab.workers.dev)) |
| Core API (`/api/`) | [`stock`](https://harbourline.hl.internal/api/stock) · [`orders`](https://harbourline.hl.internal/api/orders) · [`receipts`](https://harbourline.hl.internal/api/receipts) · [`movements`](https://harbourline.hl.internal/api/movements) · [`locations`](https://harbourline.hl.internal/api/locations) · [`skus`](https://harbourline.hl.internal/api/skus) · [`health`](https://harbourline.hl.internal/api/health) |
| Insight (`/reports/`) | [`reconciliation`](https://harbourline.hl.internal/reports/reconciliation) · [`stock`](https://harbourline.hl.internal/reports/stock) · [`throughput`](https://harbourline.hl.internal/reports/throughput) · [`open-orders`](https://harbourline.hl.internal/reports/open-orders) · [`summary`](https://harbourline.hl.internal/reports/summary) |
| Dev copy (kind) | [harbourline.localtest.me](http://harbourline.localtest.me) — the same paths, over plain HTTP |

The first visit needs two certificate warnings accepted, Keycloak's first —
[why](vm-cluster-access.md#plimsoll-on-the-vm-cluster). Behind sign-in, the
API and report links answer `401` in a plain browser tab; the Portal sends the
token.

**Platform**

| Service | URL | Cluster | Sign-in |
|---|---|---|---|
| Argo CD — dev applications | [argocd.localtest.me](http://argocd.localtest.me) | kind | `admin` — [how to get the password](kind-cluster-access.md) |
| Keycloak — identity (realm `plimsoll`) | [keycloak.hl.internal](https://keycloak.hl.internal/admin/) | VM | `admin` — `make keycloak-admin-password CTX=harbourline-vm` copies it to the clipboard |
| Keycloak — dev | [keycloak.localtest.me](http://keycloak.localtest.me/admin/) | kind | `admin` — `make keycloak-admin-password` |
| Grafana — both clusters + Proxmox | [grafana.localtest.me](http://grafana.localtest.me) | kind | `admin` — [how to get the password](../k8s/monitoring/README.md) |
| Argo CD — VM platform + Plimsoll | [argocd.hl.internal](https://argocd.hl.internal) | VM | `admin` — [vm-cluster-access.md](vm-cluster-access.md#argo-cd-password) |
| Longhorn | [longhorn.hl.internal](https://longhorn.hl.internal) | VM | `admin` — [set or reset](vm-cluster-access.md#longhorn-ui-password) |
| Longhorn backups | S3 bucket `harbourline-longhorn-backups-<account>` (Sydney) | VM → AWS | `make longhorn-backup-status` — [runbook](longhorn-backups.md) |
| Prometheus | [prometheus.hl.internal](https://prometheus.hl.internal) | VM | none — see [known gaps](known-gaps.md) |
| Argo CD — Terraform lab | `http://localhost:8080` (port-forward) | `kind-harbourline-tf` | [kind-cluster-access.md](kind-cluster-access.md) |
| Proxmox VE | [192.168.0.50:8006](https://192.168.0.50:8006) | hypervisor | `root`, realm Linux PAM |

No credentials are stored in this repository; each link above says where the
password comes from. Your own Portal user is the exception: Keycloak keeps only
a hash, so it is reset, never recovered
([how](vm-cluster-access.md#passwords)).

`*.hl.internal` resolves through the workstation's hosts file **and** the kind
cluster's CoreDNS — browsers and pods are different clients and resolve
differently. Five names, one address (`192.168.0.241`, Traefik). See [`docs/vm-cluster-access.md`](vm-cluster-access.md).
The Terraform lab cluster has no Ingress, so it needs a port-forward and is
reachable from WSL only.

History: [commits on `main`](https://github.com/rkhnania/harbourline-k8s-lab/commits/main).
