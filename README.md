# Harbourline Logistics — Container & Kubernetes Lab

[![CI](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/ci.yaml/badge.svg)](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/ci.yaml)
[![Rebuild from nothing](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/rebuild.yaml/badge.svg)](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/rebuild.yaml)

**Plimsoll** — a warehouse management system for Harbourline Logistics, used as
the workload for building, breaking and
operating **three Kubernetes environments**: a local `kind` cluster for GitOps and
application work, a **bare-metal multi-node cluster built from scratch with
kubeadm**, and **Amazon EKS**, stood up and torn down per session.

Plimsoll is a working WMS, not a placeholder: nine tables, invariants enforced
by the database, an append-only ledger and a report that audits the stock
against it. It refuses to overfill a bay, to mix products on a pick face, and to
store [dangerous goods](docs/dangerous-goods.md) anywhere but a bay for their
class. Just as much of the work is everything around it — delivery,
storage, networking, policy, observability, and what happens when each of those
breaks.

**Plimsoll runs on two of them at once:** the VM cluster is its home, on
Longhorn storage behind Traefik with TLS and its own Keycloak, and kind is the
dev cluster. Both follow `main` through their own Argo CD and run the same
images.

A fourth, disposable cluster is built **from nothing by Terraform** in four
minutes, to test whether any of this is actually reproducible.

**It is.** A git clone, `terraform apply`, and one key file produce a cluster
that seeds its own database and proves it works by running its own
post-deployment smoke test. **Since 29 Nov that is re-proven every week by a
scheduled workflow** on an empty GitHub runner, not just claimed. Getting there took
[three rebuilds](docs/rebuild-test.md) and found five gaps — the last of which
left every health signal green while the application returned 500 to every
request. It then went red for three weeks in December, which is the point of
running it: Keycloak's Ingress in the wrong sync wave, and behind it a
metrics-server that had only ever been installed by hand. Both fixed, both
now caught by `make check-waves`; green again on 19 Dec in 3 min 18 s.

---

## Quick links

**Plimsoll** — on the VM cluster (Longhorn, Traefik, its own Keycloak)

| | |
|---|---|
| Portal | **[harbourline.hl.internal](https://harbourline.hl.internal)** — sign in with your Keycloak user |
| Portal views | [Map](https://harbourline.hl.internal/#map) · [Overview](https://harbourline.hl.internal/#overview) · [Stock](https://harbourline.hl.internal/#stock) · [Inbound](https://harbourline.hl.internal/#inbound) · [Outbound](https://harbourline.hl.internal/#outbound) · [Ledger](https://harbourline.hl.internal/#ledger) · [Audit](https://harbourline.hl.internal/#audit) |
| Floor app (phones) | **[harbourline.hl.internal/floor/](https://harbourline.hl.internal/floor/)** — scan-first Replenish, Put away and Move; [test labels](https://harbourline.hl.internal/floor/labels.html) · [how it works](docs/floor-app.md) · **[try it on an iPhone](docs/floor-iphone-guide.md)** ([public demo](https://plimsoll-floor.harbourline-lab.workers.dev)) |
| Core API (`/api/`) | [`stock`](https://harbourline.hl.internal/api/stock) · [`orders`](https://harbourline.hl.internal/api/orders) · [`receipts`](https://harbourline.hl.internal/api/receipts) · [`movements`](https://harbourline.hl.internal/api/movements) · [`locations`](https://harbourline.hl.internal/api/locations) · [`skus`](https://harbourline.hl.internal/api/skus) · [`health`](https://harbourline.hl.internal/api/health) |
| Insight (`/reports/`) | [`reconciliation`](https://harbourline.hl.internal/reports/reconciliation) · [`stock`](https://harbourline.hl.internal/reports/stock) · [`throughput`](https://harbourline.hl.internal/reports/throughput) · [`open-orders`](https://harbourline.hl.internal/reports/open-orders) · [`summary`](https://harbourline.hl.internal/reports/summary) |
| Dev copy (kind) | [harbourline.localtest.me](http://harbourline.localtest.me) — the same paths, over plain HTTP |

The first visit needs two certificate warnings accepted, Keycloak's first —
[why](docs/vm-cluster-access.md#plimsoll-on-the-vm-cluster). Behind sign-in, the
API and report links answer `401` in a plain browser tab; the Portal sends the
token.

**Platform**

| Service | URL | Cluster | Sign-in |
|---|---|---|---|
| Argo CD — dev applications | [argocd.localtest.me](http://argocd.localtest.me) | kind | `admin` — [how to get the password](docs/kind-cluster-access.md) |
| Keycloak — identity (realm `plimsoll`) | [keycloak.hl.internal](https://keycloak.hl.internal/admin/) | VM | `admin` — `make keycloak-admin-password CTX=harbourline-vm` copies it to the clipboard |
| Keycloak — dev | [keycloak.localtest.me](http://keycloak.localtest.me/admin/) | kind | `admin` — `make keycloak-admin-password` |
| Grafana — both clusters + Proxmox | [grafana.localtest.me](http://grafana.localtest.me) | kind | `admin` — [how to get the password](k8s/monitoring/README.md) |
| Argo CD — VM platform + Plimsoll | [argocd.hl.internal](https://argocd.hl.internal) | VM | `admin` — [vm-cluster-access.md](docs/vm-cluster-access.md#argo-cd-password) |
| Longhorn | [longhorn.hl.internal](https://longhorn.hl.internal) | VM | `admin` — [set or reset](docs/vm-cluster-access.md#longhorn-ui-password) |
| Longhorn backups | S3 bucket `harbourline-longhorn-backups-<account>` (Sydney) | VM → AWS | `make longhorn-backup-status` — [runbook](docs/longhorn-backups.md) |
| Prometheus | [prometheus.hl.internal](https://prometheus.hl.internal) | VM | none — see Known gaps |
| Argo CD — Terraform lab | `http://localhost:8080` (port-forward) | `kind-harbourline-tf` | [kind-cluster-access.md](docs/kind-cluster-access.md) |
| Proxmox VE | [192.168.0.50:8006](https://192.168.0.50:8006) | hypervisor | `root`, realm Linux PAM |

No credentials are stored in this repository; each link above says where the
password comes from. Your own Portal user is the exception: Keycloak keeps only
a hash, so it is reset, never recovered
([how](docs/vm-cluster-access.md#passwords)).

`*.hl.internal` resolves through the workstation's hosts file **and** the kind
cluster's CoreDNS — browsers and pods are different clients and resolve
differently. Five names, one address (`192.168.0.241`, Traefik). See [`docs/vm-cluster-access.md`](docs/vm-cluster-access.md).
The Terraform lab cluster has no Ingress, so it needs a port-forward and is
reachable from WSL only.

**Project**

| | |
|---|---|
| CI runs | [GitHub Actions](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/ci.yaml) |
| Weekly rebuild from nothing | [rebuild.yaml](https://github.com/rkhnania/harbourline-k8s-lab/actions/workflows/rebuild.yaml) |
| Container images | [GHCR packages](https://github.com/rkhnania?tab=packages&repo_name=harbourline-k8s-lab) |
| Code quality | [SonarCloud](https://sonarcloud.io/project/overview?id=rkhnania_harbourline-k8s-lab) |
| History | [Commits on `main`](https://github.com/rkhnania/harbourline-k8s-lab/commits/main) |
| Operator commands | `make help` — [`Makefile`](Makefile) |
| Architecture board | [Miro — all seven diagrams](https://miro.com/app/board/uXjVEaGZDfM=/) |

**Start here:** [WMS architecture](docs/wms-architecture.md) ·
[runtime architecture](docs/architecture.md) ·
[rebuild from nothing](docs/rebuild-test.md) ·
[security decisions](docs/security-decisions.md) ·
[triage a broken cluster](docs/triage.md)

---

### Why Plimsoll

The Plimsoll line is the mark on a ship's hull showing maximum safe loading.
Samuel Plimsoll got it written into law in 1876 to stop owners sending
overloaded ships to sea. A warehouse system is about how much can safely be
held and moved.

Its architecture is modelled on a conventional tier-3 WMS — Portal, middleware,
database with a standby — and
[`docs/wms-architecture.md`](docs/wms-architecture.md) works through what
translates to Kubernetes and what does not. Oracle RAC does not, and saying so
is more useful than a diagram where everything fits.

![Plimsoll WMS — how one pick moves through the tiers](docs/images/diagram-plimsoll.png)

---

## Plimsoll Portal

![Plimsoll Portal — Overview](docs/images/portal-overview.png)

The operator's console for the whole warehouse loop — **receive → putaway →
pick → dispatch** — with a button for every verb. Plain HTML, one stylesheet and
a script per concern (`web/js/`: sign-in, API, charts, search, one file per
view), served by nginx with **no framework, no build step, no external
requests**: no CDN, icons drawn inline, and its typeface (Barlow, SIL OFL)
shipped in the image. Nothing for Trivy to scan and nothing to break when a
third party moves. With no inline code, nginx sends
a strict **Content-Security-Policy** (`script-src 'self'`), and the UI tests run
under that same policy.

- **Design (v3, 17 Dec 2026).** Dark-first (light mode on a toggle), smoked
  glass on a blue-grey ground, round controls, and **objects whose fill is the
  data**: every pick face is a drum filled to its level, each card glowing its
  state — green stocked, orange low, graphite empty, red over capacity or mixed
  — and the four zones are shipping containers filled by bays in use. The page
  uses the whole window, from a 2560 px monitor to a phone with a floating
  bottom bar. Rules and rationale: [design system](docs/design-system.md).
- **Overview** leads with the **pick faces** (tabs with counts: low, empty,
  needs a move), each with its one action — replenish from bulk, or move the
  excess out. Beside them, **Suggestions** (the next thing to do, as a sentence
  with its button) and **Tasks**: discrepancies first, then orders ready to
  dispatch, picks, receipts due and faces running low. Below, **stock on hand
  day by day** (7/14/30 days, hover or arrow keys to read a day, a table view)
  rebuilt from the movement ledger by Insight's `/reports/daily`.
- **Search anywhere** (`Ctrl K` or `/`): SKUs, locations, orders and receipts,
  straight to the document.
- **A panel per SKU**: every location it is in, its own 30-day history and its
  latest movements, one click from any stock line.
- **Pick lists**: each open order line says which locations to pick from, by
  Core's own rule (pick face first, then the smallest bulk holding), allocated
  oldest order first so two orders never claim the same units — and a
  shortfall is shown before anyone walks to an empty bay.
- **The ledger by period** (today / 7 / 30 days / all), paged from Core, and
  **exported to CSV** in the browser with the same filters.
- **Sign-in required.** Keycloak single sign-on (OIDC, PKCE): signed out, the
  Portal shows a sign-in screen and calls nothing. Every movement is written to
  the ledger as `user/<username>` — taken from the verified token, in the same
  transaction as the stock change. See [identity](docs/identity.md).
- **Refusals are shown verbatim.** The database enforces the invariants; when it
  declines (409), the Portal shows the constraint and the numbers rather than a
  generic error.
- **The integrity pill** in the top bar is the reconciliation verdict, live — an
  inconsistent warehouse is visible before any dashboard alerts.
- Works from 375px phones to wide desktops, light and dark, keyboard included
  (`/` search, `R` refresh). Each view has its own URL.

| Stock — every bay as a drum (or a table), zone tabs, dangerous-goods badges | Audit — when the ledger and the balance disagree |
|---|---|
| ![Stock](docs/images/portal-stock.png) | ![Audit out of balance](docs/images/portal-audit-out-of-balance.png) |

![Light mode on a laptop, and an iPad](docs/images/portal-dark-and-tablet.png)
![Phone: the Overview, the pick faces, and Stock](docs/images/portal-phone.png)

### Plimsoll Floor — the operator app for phones

![Plimsoll Floor on an iPhone: home, the load line, over the line](docs/images/floor-strip.png)

Scan-first Replenish, Put away and Move, installable from Safari or Chrome. The
**load line is a drum**: what is in the bay, what you are adding (striped), and
anything past the line spilling over the lid in red — "will it fit?" answered
before anything is lifted, and refused in the warehouse's own words when it
won't. [How it works](docs/floor-app.md) ·
**[try it on an iPhone](docs/floor-iphone-guide.md)** ·
[public demo](https://plimsoll-floor.harbourline-lab.workers.dev)

**Tested in a browser on every push**: 245 checks in headless Chromium against a
stand-in for Core and Insight that mirrors their refusal bodies and date format
— navigation, every warehouse verb, validation, the audit turning
OUT-OF-BALANCE, dark mode, and no horizontal scrolling on any view at tablet or
phone width, sign-in with PKCE against a stand-in Keycloak, the Floor app's
flows on an iPhone, and real layout codes on screens from 390 to 2560 px wide.
`make test-web` runs the same suite locally; `make docs-images` regenerates
every screenshot in this README from the same stand-in.

**Every screen in Figma**, captured from the running Portal as editable layers
at desktop, tablet and phone width:
[Plimsoll WMS — Portal screens](https://www.figma.com/design/daP7CNjdXlz5OhCTpCVsce).
`make figma-capture` regenerates the import files when the Portal changes.

---

## Warehouse digital map (in progress)

![Harbourline Sydney DC in 3D: pallet racking, pick-face shelving, docks and staging](docs/images/warehouse-3d.png)

The next standout capability: open Plimsoll, see the whole warehouse, click any
rack, see its stock and free space, and direct someone to put away or pick.

- **The layout is data, not a drawing.** [`layout/harbourline-sydney-lab/`](layout/harbourline-sydney-lab/)
  describes a 72 × 48 m distribution centre as CSV: six docks, staging,
  QC, packing, four pallet aisles (8 bays × 4 levels a side), four pick-face
  aisles, floor bulk, returns, quarantine and a segregated dangerous-goods store.
  **469 locations**, each with a code from its place in the hierarchy
  (`WH01-A01-R01-B01-L01`) and a short form for the rack label. Every number is
  lab data, marked as such and approved for the lab; real measurements replace
  it through the same import.
- **Today's nine locations are kept**, not renamed: `existing_codes.csv` maps
  each into its slot, so the ledger's history stays valid.
- **3D, generated from those files** ([`3d.html`](layout/harbourline-sydney-lab/3d.html),
  three.js): blue-and-orange pallet racking with braced end frames, teal pick
  shelving, docks with trailers, painted zones and floor tape. Click any bay for
  its code, type, capacity, free space and load line. A forklift and pickers
  move on their routes; that layer is a labelled simulation until tasks exist.
- **Next (M1):** layout tables in a migration, an importer for the folder,
  `GET /v1/layout` and live occupancy from `GET /v1/map/state`, and a 3D Map
  view in the Portal with three.js self-hosted (the CSP stays `script-src 'self'`).
  Then pick faces and replenishment, directed putaway confirmed by scan, pick
  routes, heatmaps and a layout editor.

---

## Environments

| | **kind** `harbourline` | **VM cluster** `harbourline-vm` | **AWS** |
|---|---|---|---|
| Built with | `kind` (Docker, WSL2) | **`kubeadm` v1.37, from scratch** | `eksctl` |
| Nodes | 1 control plane + 2 workers | 3 Hyper-V VMs (Ubuntu 24.04) | managed control plane + 2 × t3.medium |
| CNI | kindnet | **Cilium** | VPC CNI |
| Storage | local-path | **Longhorn** (iSCSI, 2 replicas) — Plimsoll's and Keycloak's Postgres | EBS CSI (gp3) |
| Backups | — | **every 30 minutes to Amazon S3** (Longhorn, keep the last 96; bucket by Terraform) | — |
| Load balancing | Ingress via host ports | **MetalLB L2** → Traefik | Classic LB |
| Registry | GHCR (pull secret) | GHCR (public packages) | **ECR (no pull secret — node IAM role)** |
| Plimsoll | dev — `harbourline.localtest.me` | **home — `harbourline.hl.internal`** | per session |
| Purpose | GitOps, apps, policy, logging | what Kubernetes is *made of*, and Plimsoll on it | cloud integration |
| Cost | £0 | £0 | **destroyed after every session** |

A fifth environment exists on demand: **`kind-harbourline-tf`**, created by
[`terraform/kind-bootstrap`](terraform/kind-bootstrap/) — a cluster, Argo CD,
and one Application that hands everything else over to GitOps. `terraform
destroy` removes it; `apply` brings it back in four minutes.

Underneath all of it sits **`pve1`**, a Proxmox VE hypervisor, and
[`terraform/proxmox`](terraform/proxmox/) creates VMs on it from code — a cloud
image downloaded by the node, a static address, an SSH key injected by
cloud-init, `apply` and `destroy` both proven. That closes the last hand-built
layer: everything above the hypervisor was already declarative while the
machines themselves were clicked together in Hyper-V. The intended end state is

> Terraform → Proxmox VMs → kubeadm → cluster → Argo CD → Plimsoll

The hypervisor is monitored by the same Grafana as everything else, through
`prometheus-pve-exporter` in the kind cluster. The exporter runs *in the
cluster* rather than on the hypervisor because WSL2 is NAT'd — the cluster can
reach the LAN, nothing on the LAN can reach into WSL — so the cluster is always
the client. The same constraint decided the cross-cluster Grafana datasource.

![Proxmox — the hypervisor as code, and watched](docs/images/diagram-proxmox.png)

The same diagrams, with the VM cluster's networking, MetalLB and Longhorn, are
on the [architecture board](https://miro.com/app/board/uXjVEaGZDfM=/).

Every command names its context explicitly — `--context kind-harbourline`,
`--context harbourline-vm`, `--context kind-harbourline-tf`. The lab cluster is
registered **only in WSL's kubeconfig**; see
[`docs/kind-cluster-access.md`](docs/kind-cluster-access.md).

---

## Delivery pipeline

![Delivery — from git push to a running pod](docs/images/diagram-delivery.png)

**Most stages can refuse.** A failing test, a HIGH vulnerability or a
Kubernetes misconfiguration each stop the pipeline — verified by opening a
pull request with a known-vulnerable dependency and watching it blocked,
rather than by assuming.

**SonarCloud is advisory, and that is a downgrade.** It blocked until
2026-11-14, when SonarCloud deprecated Security Hotspots and converted them
into Issues — which count toward the Security Rating where Hotspots did not.
A gate that had been green failed on code nobody had touched, and kept failing.
A gate that can turn red without a commit is a gate on the vendor's release
schedule, not on this repository. The analysis still runs and the findings are
still visible; enforcement is gone until the backlog is triaged and a
*project-owned* quality gate replaces the inherited one. See
[`docs/security-decisions.md`](docs/security-decisions.md).

**No cluster credentials exist in CI.** The pipeline's last step is a commit that
bumps an image tag; Argo CD pulls. A compromised runner cannot reach a cluster.

**Every action is pinned to a commit SHA**, not a tag. A tag is a mutable label
the owner can re-point; a SHA is the content.

**The deployment is validated inside the cluster**, not by CI — which holds no
credentials and cannot look. A `PostSync` hook runs five checks through the
real front door — the page, web → api → Postgres, stock, the reports tier, and
**the ledger reconciling to the stock balance**, so a deployment that leaves the
warehouse inconsistent fails too. If any check fails the Application goes red. It was built because on 12
October the site showed "Loading…" for hours while every health signal stayed
green.

---

## What this demonstrates

**Delivery and configuration**
Helm chart serving three services from one template · Kustomize base for shared
infrastructure · Argo CD app-of-apps with `selfHeal` (measured: reverts live
drift in under 5 seconds) · sync hooks, including the `PreSync`/`Sync`/`PostSync`
distinction learned by deadlocking a sync · migration from Kustomize to Helm
proven byte-identical with `kubectl diff`

**Availability and scaling**
PodDisruptionBudgets · topology spread constraints · HorizontalPodAutoscaler,
and the conflict between an HPA and GitOps both claiming `spec.replicas` ·
rolling updates and rollback · a Deployment→StatefulSet migration that preserved
the live PersistentVolume

**Networking**
Default-deny **ingress and egress** NetworkPolicies, 22 policies, proven in both
directions · MetalLB L2 failover demonstrated with 96 consecutive 200s through a
handover · Traefik as a single front door with TLS termination, HTTP→HTTPS
redirect and BasicAuth · CoreDNS customisation so pods resolve LAN hostnames

**Storage**
Longhorn across dedicated disks, survived a hard power-off as *Degraded, not
Faulted* · EBS CSI on EKS with `WaitForFirstConsumer` · PV reclaim policies and
what `Retain` is actually for

**Testing and delivery gates**
65 pytest tests across Core, Insight and Deck — unit via Flask's
`test_client`, integration against a **real Postgres** service container rather
than a mock, because mocking means the SQL never runs · **69 browser checks** on
the Portal in headless Chromium · a test that asserts a **security property** (`/config` must never
expose the password), verified by deliberately breaking it · SonarCloud analysis
(advisory since 14 Nov — see above) · Trivy filesystem, config and image scans, all
**blocking**, with accepted exceptions documented and dated · least-privilege
per-job `permissions`, deny by default

**Security**
**Keycloak OIDC in front of every Plimsoll call** — users by authorization code +
PKCE, machines by client credentials, roles checked per verb, rolled out
observe-then-enforce and proven on live traffic before the switch ·
All workloads hardened — non-root, read-only root filesystem, dropped
capabilities, seccomp · **Kyverno** admission policies derived from the project's
own security decisions, with one documented, dated exception · Trivy image, fs
and config scanning in CI · Secret encryption at rest · RBAC

**Observability**
kube-prometheus-stack on both clusters, **one Grafana** reading both · Loki +
Alloy for logs · the `up == 0` query that exposes silently-missing scrape targets ·
**application metrics** from Core (calls by route template, latency histogram, warehouse
verbs by outcome, refusals by reason) summed across gunicorn workers, a dashboard as code,
and symptom alerts on the 5xx ratio and p95 latency

**Infrastructure as code**
Terraform builds a cluster, installs Argo CD and hands over — **the boundary is
the design**: Argo CD manages everything *except itself*, because two owners of
one field is permanent drift with both parties correct · provider versions
pinned by committed lock file, not by constraint · a CRD and a custom resource
of that kind cannot be created in one step, learned by walking into it from both
directions · a **rebuild test** that turned "we use GitOps" into four named,
measured gaps

**Cloud**
Full `Developer → image → ECR → EKS → Load Balancer → Application` flow, verified
end to end · IRSA · a `teardown-check.sh` that fails loudly if anything is still
billing

---

## Repository layout

```
Makefile                 operator verbs: make status, make smoke, make test-web, make render
api/ web/ reports/ deck/ four services, each with a Dockerfile
assist/                  the Assistant: read-only answers from Plimsoll's own records (test mode, not deployed yet)
web/tests/               Portal UI checks: Playwright + a mock Core and Insight
web/floor/               Plimsoll Floor: the installable operator app for phones and handhelds
cloudflare/floor-demo/   the Floor app as a public demo on Cloudflare Workers (Core stand-in)
helm/harbourline/        one chart, a values file per service + values-vm.yaml
k8s/base/                Kustomize: db, config, ingress, NetworkPolicies
k8s/argocd/              Argo CD Applications (app-of-apps)
k8s/platform/            kind cluster Ingresses (Grafana, Argo CD)
k8s/monitoring/          kube-prometheus-stack, Loki, cross-cluster datasource
k8s/policies/            Kyverno ClusterPolicy
k8s/kind/                CoreDNS customisation (applied by hand, not by Argo)
k8s/vm-cluster/          MetalLB, Longhorn, Traefik, platform Ingresses
k8s/vm-apps/             Plimsoll on the VM cluster: app-of-apps + overlays, secrets sealed for it
k8s/eks/                 eksctl ClusterConfig, app manifests, teardown check
k8s/labs/rbac/           RBAC labs and a privileged-permission audit
terraform/kind-bootstrap/  a cluster + Argo CD, from nothing, in four minutes
terraform/proxmox/       VMs as code on the Proxmox hypervisor
terraform/aws-backups/   S3 bucket, a bucket-only IAM user and a US$1 budget alert for Longhorn backups
scripts/                 sealing a credential without it touching disk
docs/                    architecture, security decisions, runbooks
docs/images/             Portal screenshots and architecture diagrams
layout/                  warehouse layouts as data (CSV) + a 3D view generated from them
tools/                   node prep, a kubectl plugin, a network probe
```

---

## Running the application locally

```bash
docker network create harbour-net
docker volume create hl-pgdata
docker run -d --name hl-db --network harbour-net \
  -e POSTGRES_PASSWORD=changeme \
  -v hl-pgdata:/var/lib/postgresql/data postgres:16-alpine
docker build -t harbourline/api:latest ./api
docker run -d --name hl-api --network harbour-net -p 8080:8080 \
  --env-file api/db.env harbourline/api:latest
```

`api/db.env` holds credentials and is intentionally not committed — see
`api/db.env.example`.

**Core** (`/api/v1/` behind the Portal, described by [`/api/v1/openapi.json`](http://harbourline.localtest.me/api/v1/openapi.json); the unversioned `/api/` paths still work for the Portal and Deck) — reads: `/stock` · `/skus` · `/locations` ·
`/movements` · `/receipts` · `/orders` · `/shipments`; the four transactional
verbs: `POST /receipts/<id>/receive` · `POST /putaway` ·
`POST /orders/<id>/pick` · `POST /orders/<id>/dispatch`; plus `/health`,
`/config` (non-sensitive effective configuration) and `/dbcheck`.

**Insight** (`/reports/`): `reconciliation` · `stock` · `throughput` · `daily` · `suggestions` ·
`open-orders` · `summary` · `carriers`.

**Tests:** `make test-api` · `make test-reports` · `make test-deck` ·
`make test-web` · `make test-migrations` — each in a throwaway container on CI's Python, never WSL's.

---

## Documentation

| Document | What it covers |
|---|---|
| [`dangerous-goods.md`](docs/dangerous-goods.md) | which bay takes which class, refused by the database, and what the rule does not cover |
| [`identity.md`](docs/identity.md) | Keycloak sign-in for people and machines, observe vs enforce, the way back |
| [`database-migrations.md`](docs/database-migrations.md) | numbered schema migrations: how they apply, how to add one |
| [`database-ha.md`](docs/database-ha.md) | the move to a primary and a standby database: design, stages, status |
| [`assistant.md`](docs/assistant.md) | the Assistant: how a question is answered, what stops it doing harm, what leaves the building |
| [`wms-architecture.md`](docs/wms-architecture.md) | the tier-3 WMS, and what translates to Kubernetes and what does not |
| [`architecture.md`](docs/architecture.md) | runtime topology, security boundaries, delivery pipeline |
| [`security-decisions.md`](docs/security-decisions.md) | every hardening decision, and the exceptions **with review dates** |
| [`vm-cluster.md`](docs/vm-cluster.md) | building the kubeadm cluster, and what actually bit |
| [`vm-cluster-access.md`](docs/vm-cluster-access.md) | endpoints, name resolution, credential recovery |
| [`floor-app.md`](docs/floor-app.md) | the operator app: scan-first flow, refusals, camera, install, Workers demo |
| [`floor-iphone-guide.md`](docs/floor-iphone-guide.md) | deploy the Floor demo and test it on an iPhone, step by step, with scannable test labels |
| [`longhorn-backups.md`](docs/longhorn-backups.md) | off-site backups of the databases to S3: why replicas are not backups, the pieces, runbook |
| [`monitoring.md`](docs/monitoring.md) | the stack, and the kubelet x509 failure |
| [`logging.md`](docs/logging.md) | Loki and Alloy; why Loki indexes labels, not content |
| [`triage.md`](docs/triage.md) | diagnosing a broken cluster |
| [`etcd-restore.md`](docs/etcd-restore.md) | snapshot and full restore, performed not just read |
| [`cluster-state-not-in-git.md`](docs/cluster-state-not-in-git.md) | **every imperative change, and why each one is a landmine** |
| [`ci-cd.md`](docs/ci-cd.md) | the pipeline: stages, gates, secrets, and how to troubleshoot a failing one |
| [`kind-cluster-access.md`](docs/kind-cluster-access.md) | reaching both kind clusters; why a dead port-forward looks like a crash |
| [`rebuild-test.md`](docs/rebuild-test.md) | **building this from nothing, and the four things that did not come back** |
| [`cis-benchmark.md`](docs/cis-benchmark.md) | kube-bench, and why 34 warnings were not 34 findings |
| [`rbac-audit.md`](docs/rbac-audit.md) | who holds the permissions that grant more permissions |

---

## Known gaps

Kept visible on purpose. A lab that claims to be finished is a lab nobody
operated.

- **The cutover to a restored volume has not been rehearsed.** Both databases
  have been restored side by side and verified (19 Dec: Plimsoll 16 s, Keycloak
  22 s, every count identical - `make restore-drill`,
  [results](docs/longhorn-backups.md#restore-drill--19-dec-2026)); swapping a
  restored volume in under the live database is still to do.
- **Sign-in runs over plain HTTP on kind** (`*.localtest.me`), so tokens cross
  the lab network in clear there (the VM cluster uses HTTPS), and RF operators are vouched for by the Deck gateway
  rather than signed in individually. Both are listed in
  [identity.md](docs/identity.md#known-gaps).
- **The kind cluster still runs ingress-nginx**, which Kubernetes
  [retired in March 2026](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)
  — no further security patches. The VM cluster has moved to Traefik; kind has not.
- **The VM cluster's Keycloak still uses its bootstrap `admin`** (the console's
  "temporary admin" banner). A permanent admin, then delete the bootstrap one.
- **etcd, kube-scheduler and kube-controller-manager are not monitored** on the
  VM cluster. kubeadm binds their metrics to `127.0.0.1`, which Prometheus
  cannot reach, so their monitors were turned off (19 Dec) rather than page
  the phone with false alarms. The fix is binding them to the node IP in
  `/etc/kubernetes/manifests`.
- **Alert links on the phone do not open.** ntfy notifications link to
  Prometheus by its in-cluster address; setting Prometheus' `externalUrl` (and
  reaching it from the phone) would fix it.
- **Prometheus on the VM cluster has no authentication.** Read-only metrics, but
  they leak topology and workload names.
- **TLS on `*.hl.internal` is a self-signed wildcard**, so the Grafana datasource
  runs with `tlsSkipVerify` and a browser warns on the Portal and Keycloak. cert-manager with a local CA issuer is the fix.
- **`cilium` and `metallb` have no values files** — their install-time `--set`
  flags exist only in shell history, which is exactly how a Helm upgrade
  silently reverted a Service and broke a datasource on 16 Oct. `kps`, `loki`
  and `alloy` have since been given values files and adopted by Argo CD; these
  two have not.
- metrics-server runs with `--kubelet-insecure-tls`; the real fix is
  `serverTLSBootstrap` plus CSR approval.
- kubeadm certificate renewal has not been exercised.
- **On a rebuild, the platform waits for Plimsoll.** Sync waves put Plimsoll
  first — database and seed, then Core/Insight/Deck, then the Portal and its
  smoke test — which removed the race the first
  [rebuild](docs/rebuild-test.md) passed by luck. Plimsoll goes *before* the
  platform rather than after it because a rebuilt cluster has apps that never
  go Healthy (no ingress controller; Kyverno synced by hand), and a wave cannot
  start until the previous one is Healthy. The cost: if Plimsoll cannot get
  healthy on a rebuild, monitoring and logging do not arrive either — debug
  with `kubectl`, not Grafana.
- **`docs/wms-architecture.md` predates the 28 Nov rebuild** of the WMS
  itself — nine tables, the ledger and the reconciliation report are not in it
  yet.
- **Headlamp's ServiceAccount is bound to `cluster-admin`** — the only
  non-built-in subject there. Not yet a decision; currently a default.
- **The Proxmox Terraform provider logs into the hypervisor as `root`.** The
  Proxmox API has no endpoint for importing a disk image into a VM, so the
  provider SSHes in and runs `qm importdisk`. The tighter arrangement is a
  dedicated system user with a narrow sudoers entry for the few commands it
  shells out to.
- **`pve1` runs Proxmox 9.1, not 9.2.** The 9.2-1 installer ISO ships without
  the Hyper-V kernel modules, so it cannot see its own installation media in a
  Hyper-V guest ([Bugzilla #8027](https://bugzilla.proxmox.com/show_bug.cgi?id=8027)).
  9.1 was installed instead; the in-place upgrade is outstanding.
- **The Debian cloud image is pulled from `/latest/`.** The checksum is pinned,
  so a rebuilt image fails the apply loudly rather than silently installing a
  different operating system — but pinning the dated path and treating the bump
  as a reviewed change is the honest version.
- **20 Medium SonarCloud security issues have never been triaged.** They are
  what holds the overall Security rating at C.
- **The Helm chart is excluded from the config scan** (`skip-dirs: helm`),
  because Trivy renders it with placeholder defaults no deployment uses.
  Rendering it with its real values and scanning the output is the proper fix.
- **SHA-pinned actions never update themselves** — the cost of pinning. Needs
  Dependabot to bump them and keep the version comments honest.
- **`build` does not depend on `scan`**, so a Kubernetes misconfiguration fails
  the pipeline but an image is still published. Nothing deploys it. Making
  `build` wait would cost parallelism on every run to prevent an orphaned image
  on rare ones — a deliberate trade-off, not an oversight.
