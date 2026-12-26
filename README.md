# Plimsoll WMS on Kubernetes

[![CI](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/ci.yaml/badge.svg)](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/ci.yaml)
[![Rebuild from nothing](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/rebuild.yaml/badge.svg)](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/rebuild.yaml)

**Plimsoll** is a working warehouse management system for the fictional
Harbourline Logistics: receive, put away, pick and dispatch, on a web Portal and
a phone app. It runs on a Kubernetes cluster built from scratch with kubeadm.
Everything around it is here too: delivery, storage, networking, sign-in,
backups and monitoring.

The Plimsoll line is the mark on a ship's hull for its maximum safe load.

![Plimsoll Portal, the Overview](docs/images/portal-overview.png)

## What it does

- **The database enforces the rules.** A bay can't be overfilled, a pick face
  holds one item, and [dangerous goods](docs/dangerous-goods.md) go only where
  their class is allowed.
- **Every movement is on a ledger**, with who did it, and an audit rebuilds the
  stock from it.
- **[Portal](docs/portal.md)** for the desk, **[Floor](docs/floor-app.md)** for
  phones and scanners, and a [3D map](docs/warehouse-map.md) of every bay.
- **[The Assistant](docs/assistant.md)** answers questions from Plimsoll's own
  records. It can read, never change. In test mode for now.
- **[Two live copies of the database](docs/database-ha.md)**: a failover under
  load took 1.8 seconds and lost nothing.
  [Backups](docs/longhorn-backups.md) go to Amazon S3 every 30 minutes.

![Plimsoll Floor on an iPhone](docs/images/floor-strip.png)

## Links

`*.hl.internal` and `*.localtest.me` open only from the lab's own computer.
**[Every link, and where each password comes from](docs/links.md)**

| Plimsoll | |
|---|---|
| Portal | [harbourline.hl.internal](https://harbourline.hl.internal) |
| Floor app | [harbourline.hl.internal/floor/](https://harbourline.hl.internal/floor/) · [public demo](https://plimsoll-floor.harbourline-lab.workers.dev) · [try it on an iPhone](docs/floor-iphone-guide.md) · [test labels](https://harbourline.hl.internal/floor/labels.html) |
| API | [description (OpenAPI)](https://harbourline.hl.internal/api/v1/openapi.json) · [endpoints](docs/portal.md#running-it-locally-and-the-api) |
| Dev copy (kind) | [harbourline.localtest.me](http://harbourline.localtest.me) |

| Platform | VM cluster | kind (dev) |
|---|---|---|
| Argo CD | [argocd.hl.internal](https://argocd.hl.internal) | [argocd.localtest.me](http://argocd.localtest.me) |
| Keycloak | [keycloak.hl.internal](https://keycloak.hl.internal/admin/) | [keycloak.localtest.me](http://keycloak.localtest.me/admin/) |
| Monitoring | [Prometheus](https://prometheus.hl.internal) | [Grafana, both clusters](http://grafana.localtest.me) |
| Storage | [Longhorn](https://longhorn.hl.internal) | |
| Hypervisor | [Proxmox](https://192.168.0.50:8006) | |

| Project | |
|---|---|
| Pipeline | [CI runs](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/ci.yaml) · [weekly rebuild](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/rebuild.yaml) · [images](https://github.com/rkhnania?tab=packages&repo_name=harbourline-k8s-lab) · [SonarCloud](https://sonarcloud.io/project/overview?id=rkhnania_harbourline-k8s-lab) |
| Design | [Figma, every screen](https://www.figma.com/design/daP7CNjdXlz5OhCTpCVsce) · [Miro, every diagram](https://miro.com/app/board/uXjVEaGZDfM=/) |

No passwords are stored in this repository.

## How it runs

| | Built with | Used for |
|---|---|---|
| **VM cluster** | kubeadm, Cilium, Longhorn, MetalLB, Traefik | Plimsoll's home |
| **kind** | Docker on WSL2 | development |
| **Amazon EKS** | eksctl | cloud sessions, deleted after each one |
| **Terraform lab** | Terraform and kind | proving weekly that it all rebuilds from nothing |

A push is tested, scanned and built by GitHub Actions. The last step is a commit
with the new image tag, and Argo CD on each cluster pulls it. CI holds no cluster
credentials. [More on the environments](docs/environments.md) ·
[the pipeline](docs/ci-cd.md)

## In this repository

| Folder | |
|---|---|
| `api/` `reports/` `deck/` `assist/` | Core, Insight, the scanner gateway and the Assistant |
| `web/` | the Portal, the Floor app and their browser tests |
| `helm/` `k8s/` | the chart, and everything Argo CD applies |
| `terraform/` | the rebuild lab, Proxmox VMs, the S3 backup bucket |
| `layout/` | the warehouse as data |
| `scripts/` `Makefile` | operator commands: `make help` |

Run the tests with `make test-api`, `test-reports`, `test-deck`, `test-web` or
`test-migrations`. [Run it locally](docs/portal.md#running-it-locally-and-the-api)

## Documentation

| Topic | |
|---|---|
| **Start here** | [WMS architecture](docs/wms-architecture.md) · [runtime architecture](docs/architecture.md) · [what was built](docs/what-was-built.md) · [rebuild from nothing](docs/rebuild-test.md) |
| **Plimsoll** | [Portal](docs/portal.md) · [Floor app](docs/floor-app.md) · [Assistant](docs/assistant.md) · [map](docs/warehouse-map.md) · [dangerous goods](docs/dangerous-goods.md) · [design system](docs/design-system.md) |
| **Data** | [two-copy database](docs/database-ha.md) · [backups and restores](docs/longhorn-backups.md) · [migrations](docs/database-migrations.md) · [etcd restore](docs/etcd-restore.md) |
| **Security** | [decisions and exceptions](docs/security-decisions.md) · [sign-in](docs/identity.md) · [secrets](docs/secrets.md) · [RBAC audit](docs/rbac-audit.md) · [CIS benchmark](docs/cis-benchmark.md) |
| **Running it** | [fix a broken cluster](docs/triage.md) · [all links](docs/links.md) · [VM cluster](docs/vm-cluster.md) and [access](docs/vm-cluster-access.md) · [kind access](docs/kind-cluster-access.md) · [monitoring](docs/monitoring.md) · [logging](docs/logging.md) · [changes not in Git](docs/cluster-state-not-in-git.md) |

**What isn't finished** is listed openly in [known gaps](docs/known-gaps.md).
