# What was built, and what it taught

Moved out of the README on 26 Dec 2026.

Numbers are from the day each line was written.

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
