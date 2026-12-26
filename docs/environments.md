# Environments

Moved out of the README on 26 Dec 2026.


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
[`terraform/kind-bootstrap`](../terraform/kind-bootstrap/) — a cluster, Argo CD,
and one Application that hands everything else over to GitOps. `terraform
destroy` removes it; `apply` brings it back in four minutes.

Underneath all of it sits **`pve1`**, a Proxmox VE hypervisor, and
[`terraform/proxmox`](../terraform/proxmox/) creates VMs on it from code — a cloud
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

![Proxmox — the hypervisor as code, and watched](images/diagram-proxmox.png)

The same diagrams, with the VM cluster's networking, MetalLB and Longhorn, are
on the [architecture board](https://miro.com/app/board/uXjVEaGZDfM=/).

Every command names its context explicitly — `--context kind-harbourline`,
`--context harbourline-vm`, `--context kind-harbourline-tf`. The lab cluster is
registered **only in WSL's kubeconfig**; see
[`docs/kind-cluster-access.md`](kind-cluster-access.md).

## Delivery

![Delivery — from git push to a running pod](images/diagram-delivery.png)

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
[`docs/security-decisions.md`](security-decisions.md).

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
