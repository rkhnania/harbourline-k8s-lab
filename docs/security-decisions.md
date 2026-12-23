# Security decisions

Findings from `trivy config` on the rendered Kustomize output, and what was
done about each. Re-run with:

    kubectl kustomize k8s/base > /tmp/rendered.yaml
    trivy config /tmp/rendered.yaml --severity HIGH,CRITICAL

Scan the RENDERED output, not the bases. Scanning templates produces findings
that the template system was going to fix anyway (wrong namespace, missing
image tags).

## Fixed

| Finding | Workloads | What was done |
|---|---|---|
| KSV-0118 default security context | api, reports, web, db, db-init | Explicit pod and container securityContext on all five |
| KSV-0012 runAsNonRoot | api, reports, web, db, db-init | `runAsNonRoot: true` with an explicit uid: 1001 (api, reports), 101 (web), 70 (postgres) |
| KSV-0001 allowPrivilegeEscalation | all | `allowPrivilegeEscalation: false` |
| KSV-0104 seccomp | all | `seccompProfile: RuntimeDefault` |
| KSV-0014 readOnlyRootFilesystem | api, reports, web, db-init | `true`, with emptyDir mounts for the paths each image genuinely writes |
| DS-0002 no USER in Dockerfile | web | Moved to `nginxinc/nginx-unprivileged:alpine` |
| KSV-0117 containerPort < 1024 | web | nginx now listens on 8080; Service targetPort updated, Ingress unchanged |

### Things that were not guessable

- The uid differs per image. `postgres:16-alpine` is **70**; the Debian-based
  Postgres image is 999. Wrong uid means the database cannot read its own
  data directory.
- `fsGroup: 70` is required for non-root Postgres on a PVC, so the kubelet
  sets group ownership on the mounted volume.
- Python writes `__pycache__` next to its source on import. With a read-only
  root that fails, so `PYTHONDONTWRITEBYTECODE=1` is required.
- Shell heredocs are written to a temporary file. The db-init Job's `<<'SQL'`
  block needs a writable `/tmp` or it dies on a line that looks unrelated.
- `nginx-unprivileged` redirects its temp paths under `/tmp`, which is why a
  single emptyDir there is enough.

## Accepted

### KSV-0014 — readOnlyRootFilesystem on PostgreSQL

**Accepted.** PostgreSQL writes its unix socket to `/var/run/postgresql` and
scratch files to `/tmp`, neither of which is on the data volume. It is
achievable with two more emptyDir mounts, but the value is low: this is a
single-tenant stateful workload whose data volume must be writable in any
case, so an immutable root filesystem removes little attacker capability here.

Revisit if the database is ever multi-tenant or internet-reachable.
Review date: 2027-01-07.

### AWS-0132 — S3 backup bucket without a customer managed KMS key (2026-12-17)

**Accepted.** The Longhorn backup bucket is encrypted with S3-managed keys
(SSE-S3) and denies non-TLS requests. A customer managed key would add
rotation under our control, a key policy for who may decrypt, and CloudTrail
records of every decrypt - at about US$1 a month before requests, which is the
lab's whole budget. Not silenced with `alias/aws/s3`: that is an AWS managed
key and would pass the check without providing what it asks for.

Production: SSE-KMS with a CMK and an S3 bucket key.
Review date: 2027-06-17.

### KSV-0037, KSV-0118 — the vendored metrics-server file (2026-12-22)

`k8s/metrics-server/components.yaml` is the upstream v0.7.2 release, kept
unmodified so an upgrade is a file swap. Trivy reports that it lives in
`kube-system` (it belongs there) and that the pod has no pod-level
`securityContext` (the container's own runs non-root, read-only, with no
capabilities and the default seccomp profile). The config scan skips this one
file (`skip-files` in `scan-manifests.yaml`) instead of ignoring the two rules everywhere.

**Known cost:** a real problem in a future version of that file would not be
reported. Read the diff when upgrading it. **Review date:** 2027-06-22.

**How it was found:** added 19 Dec, noticed 22 Dec, when two Dependabot pull
requests failed on it. CI does not run for a push that only changes `k8s/`, so
`main` was undeployable for three days and nothing said so. **Closed 23 Dec:**
the config scan is its own workflow (`scan-manifests.yaml`), started by any
push or pull request that touches `k8s/` or `helm/`, and called by CI before a
deploy - one definition, so the exceptions cannot drift apart. It also builds
every kustomization and checks the sync waves.

### AWS-0090 — bucket versioning (2026-12-17): fixed, not accepted

Versioning is on, with old versions expired after 14 days. Longhorn's key can
`DeleteObject` but not `DeleteObjectVersion`, so a leaked key can hide backups
behind delete markers but cannot destroy them. That is the property a backup
needs most and the scanner was right to ask for it.

## Noise, not accepted-with-reason

These were judged false positives for this environment and are not tracked:

- **KSV-0125 untrusted registry** — means `ghcr.io` is not on Trivy's default
  allow-list. Configure the list rather than change anything.
- **KSV-01010 sensitive value in ConfigMap** — flags `DB_PORT`. A port number
  is not a secret.
- **KSV-0013 no image tag** — an artefact of scanning the base rather than the
  rendered output; Kustomize sets the tag.

## Enforced by Kyverno

As of 2026-10-15 the decisions above are not only recorded here, they are an
admission control: [`k8s/policies/harbourline-baseline.yaml`](../k8s/policies/harbourline-baseline.yaml).

Four rules, all `failureAction: Enforce`, scoped to the `harbourline` namespace:
runAsNonRoot, allowPrivilegeEscalation, seccompProfile RuntimeDefault, and
readOnlyRootFilesystem - the last carrying the PostgreSQL exception below as an
explicit `exclude` block, so the accepted risk is a named object rather than a
paragraph someone has to remember.

Policies were installed in **Audit** first and the PolicyReport read before
anything was switched to Enforce. The result on the running cluster:

| Pod | Pass | Fail |
|---|---|---|
| api, web, reports (all replicas) | 4 | 0 |
| `harbourline-db-0` | 3 | 0 (one rule excluded by design) |
| `probe` - created by hand, never in Git | **0** | **4** |

Everything the pipeline creates was already compliant. The only violation was a
debug pod typed at a terminal during the NetworkPolicy work. That is the case
for admission control in one line: documents do not stop the second kind.

Two operational notes:

- Admission control has no power over objects already persisted. Switching to
  Enforce did not evict `probe`; it only blocks new requests.
- Enforce rules attach to the `validate.kyverno.svc-fail` webhook
  (`failurePolicy: Fail`). **If Kyverno is unavailable, every create and update
  of a matched resource is rejected** - an unavailable policy engine becomes an
  admission outage. `Ignore` fails open instead and silently stops enforcing.
  Scope `match` blocks narrowly and run more than one replica.

### Mutating policies fight GitOps

Demonstrated deliberately on 2026-10-15. A mutating ClusterPolicy set
`spec.replicas: 2` on `harbourline-api`, which the Helm chart declares as 3.

Argo CD applies 3, the API server accepts the request, Kyverno rewrites it to 2
before it is persisted, and the Application sits **`Sync OK` and `OutOfSync` at
the same time** - both statements true. Nothing errors. The app stays Healthy.

> Whatever mutates a field at runtime must own it, and Git must not declare it.

The same rule as the HPA conflict of 2026-10-11, reached from the opposite
direction: there an autoscaler owned `spec.replicas`, here an admission webhook
did. Three resolutions, depending on why you are mutating:

| Situation | Fix |
|---|---|
| Policy sets a field Git also declares | Do not. Pick one owner. |
| Mutation required and Git must keep declaring it | Argo `ignoreDifferences` on that path |
| Policy sets defaults on resources Git does not manage | Fine - that is what mutation is for |

The third row is the legitimate use: injecting a default securityContext onto
pods created by hand, cost-allocation labels, `imagePullSecrets`. Had such a
policy existed, the `probe` pod would have been corrected rather than rejected.

Forensics: Kyverno stamps every object it mutates with
`policies.kyverno.io/last-applied-patches`, naming the policy and rule. When a
field does not match Git and nobody knows why, that annotation is the trail.

`kyverno.io/v1 ClusterPolicy` is deprecated as of v1.19 in favour of CEL-based
`ValidatingPolicy` under `policies.kyverno.io`, aligning with upstream
`ValidatingAdmissionPolicy`. The policy here still uses ClusterPolicy, which is
what the ecosystem overwhelmingly runs today.

## Known gaps, not yet addressed

- The `fs` scan (dependency CVEs and secrets) is still report-only.
- `harbourline-db-init` is a plain Job, so it is immutable and blocks syncs
  when its spec changes. It should be an Argo CD sync hook:
  `argocd.argoproj.io/hook: Sync` with
  `argocd.argoproj.io/hook-delete-policy: BeforeHookCreation`.
- `api` uses `envFrom: secretRef`, which injects every key in the Secret and
  fails silently when one is missing. `secretKeyRef` per key fails loudly and
  is preferred.
- The policy set is not yet under Argo CD - it is applied by hand, which is the
  same gap it was written to close.

## VM cluster exposure (2026-10-16)

Every service on the VM cluster used to sit on its own MetalLB address with no
name, no TLS and, in one case, no authentication. All of it now goes through a
single Traefik front door on `192.168.0.241` - see
[vm-cluster-access.md](vm-cluster-access.md).

**Closed:** the Longhorn UI had **no authentication at all** while reachable by
anything on the LAN, and it can delete volumes. It is now behind a Traefik
`basicAuth` Middleware (`longhorn-basic-auth` Secret, hash only, not in Git).
Verified by response code, not by eyeballing the page:

    curl -sSk -o /dev/null -w '%{http_code}\n' \
      --resolve longhorn.hl.internal:443:192.168.0.241 https://longhorn.hl.internal/
    401

A `200` there would mean the Middleware silently failed to attach - the
annotation format is `<namespace>-<name>@kubernetescrd` and a typo in it does
not error, it just does nothing.

**Still open:** `prometheus.hl.internal` has **no authentication**, same as the
address it replaced. Read-only metrics rather than a delete button, so it was
left out of this change to keep it reviewable - but metrics leak topology,
hostnames and workload names. Fix is the same Middleware plus `basicAuth` in the
kind cluster's Grafana datasource config.

**Still open:** TLS is a self-signed wildcard for `*.hl.internal`, so every
browser warns and `tlsSkipVerify: true` is set on the Grafana datasource. A
warning users are trained to click through is worth little. Fix is cert-manager
with a local CA issuer, already on the backlog.

**ingress-nginx was rejected for this.** Kubernetes SIG Network retired it -
best-effort maintenance ended March 2026, with no further releases, bugfixes or
security patches, and the charts and images still download without warning. An
unpatchable edge proxy is not a reasonable thing to make the single entry point
to a cluster. Traefik is maintained and also speaks Gateway API, which is the
longer-term destination. The **kind cluster still runs ingress-nginx** and is a
known debt to migrate.
https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/

## SonarCloud findings: accepted exceptions (2026-10-20)

First SonarCloud analysis reported **Security rating E**, 30 security issues,
40 open issues over 2.3k lines. Triaged before any quality gate was switched
on, because a gate tuned to an unread baseline either blocks everything or
gets turned off within a week.

Twelve issues at Blocker/High impact. Six were genuinely right and are fixed
(SHA-pinning every GitHub Action). Two were trivial and fixed (`[[` in
`teardown-check.sh`). **Four are accepted exceptions, recorded here.**

### S8392 — "Avoid binding the application to all network interfaces" (BLOCKER x2)

`api/app.py:46`, `reports/app.py:49` — `app.run(host="0.0.0.0", ...)`

**Accepted.** A containerised application MUST bind `0.0.0.0`. Each container
has its own network namespace; binding `127.0.0.1` means the listener is
reachable only from inside that namespace, so kube-proxy, the Service, the
kubelet's probes and every other pod get connection refused. The pod would
pass its own health check and serve nobody.

The rule is written for processes on a shared host, where binding all
interfaces exposes a service beyond its intended network. In Kubernetes that
boundary is enforced by the network namespace, the Service, and the
NetworkPolicies in `k8s/base/networkpolicies.yaml` - not by the bind address.

**Both of the project's Blockers are this rule.** The E rating is driven
almost entirely by a finding that is wrong for this deployment model.

**Review: 2027-04-20**, or sooner if these services are ever run outside a
container.

### S4502 — "Make sure disabling CSRF protection is safe here" (HIGH x2)

`api/app.py:4`, `reports/app.py:4` — `app = Flask(__name__)`

**Accepted.** The rule flags any Flask app without Flask-WTF CSRF protection.
CSRF requires three things to be exploitable: a state-changing request, a
browser that attaches credentials automatically (a cookie or HTTP auth), and
a victim session. These services have none of them:

  - every route is **GET** and read-only - `/health`, `/config`, `/dbcheck`,
    `/shipments`, `/reports/summary`, `/reports/carriers`
  - no cookies, no sessions, no `flask_login`, no authentication of any kind
  - responses are JSON, consumed by nginx and by `curl`

Adding Flask-WTF would add a dependency and a token flow that protects
nothing.

**This exception is void the moment a POST, PUT, PATCH or DELETE route is
added, or any form of session cookie appears.** That is the trigger to
revisit, not the review date.

**Review: 2027-04-20.**

### How these are recorded

Marked in SonarCloud as **won't fix / accepted** with a comment pointing at
this file. Both halves matter: suppressing in the tool alone hides the
reasoning from anyone reading the repository, and documenting here alone
leaves the quality gate failing forever on findings that were deliberately
accepted.

## Committed kubeconfig — 2026-11-01, found 2026-11-08

A kubeconfig containing `client-key-data` was committed to this public
repository in `34bb8eb` and again in `7ec45f0`. The `tehcyx/kind` Terraform
provider writes the new cluster's kubeconfig beside the module as
`harbourline-tf-config`, and a `git add -A` after `terraform apply` swept it
in. Nobody looked at what was being staged.

**Assessed impact: none, by luck rather than design.** The credential
authenticates to `kind-harbourline-tf` at `https://127.0.0.1:44813` — a
loopback address on one workstation — and that cluster has been destroyed and
rebuilt twice since, taking its CA with it. The certificate cannot be used
against anything that still exists, and could never have been reached from
outside the machine that created it.

**Not rewriting history.** `git filter-repo` on a published repository
invalidates every clone and every commit hash downstream, and here it would
remove a credential that is already void. The honest record is worth more than
a clean one.

**That reasoning does not generalise.** For a credential with a reachable
endpoint, removing the commit is the *least* important step and on its own
achieves nothing: anyone who cloned the repository, and GitHub's own cached
views, still hold it. **Rotate the credential first**, then clean history if
it is worth the disruption. A deleted commit is not a revoked key.

**Prevention:** `.gitignore` now carries `terraform/**/*-config`,
`*.kubeconfig` and `kubeconfig`. The underlying habit is the real fix — `git
add -A` in a directory a tool writes into stages whatever that tool left
behind. `git status` before `git add` costs two seconds.

**Review date:** 2027-05-08 — confirm no further credential material has been
committed, with `git log --all --name-only | sort -u | grep -iE 'config$|key|cred|secret'`.

## Two scanners changed their rules on the same day — 2026-11-14

A commit adding a new service failed both security gates. Neither failure was
caused by the new service.

**Trivy** raised `KSV-0125` on `curlimages/curl:8.11.1` in a lab manifest
written on 2026-10-31 that had passed every build since. Trivy's bundled
policy set had updated.

**SonarCloud** failed the quality gate with Security Rating C. Its own banner
explained it: *"the quality profile assigned to this project has changed"*.
SonarCloud **deprecated Security Hotspots and converted them into Issues** —
and Issues count toward the Security Rating while Hotspots never did. The 20
Medium hotspots that had sat on the backlog since October became 33 issues
inside the 25-day new-code window, and the gate started failing on code nobody
had touched.

### The lesson, which is bigger than either finding

**A scanner's rule set is an unpinned dependency.**

This project pins its action SHAs, its chart versions, its container base
images and its Python packages. The *rules those scanners apply* are pinned
nowhere, and they are what decides whether a build is green.

So: **a green build is a statement about the rules on the day it ran, not a
property of the code.** Worth knowing before telling anyone `main` is always
releasable, and worth saying out loud when a pipeline is sold as a guarantee.

Pinning them is possible — Trivy's policy bundle has versions, Sonar supports
a custom quality profile rather than the built-in "Sonar way" — and the trade
is the usual one: pinned rules do not surface new classes of problem until
someone bumps them. Not pinning is defensible. Not *knowing* is not.

### What was fixed rather than accepted

`pip install --only-binary=:all:` in both Dockerfiles and in CI. Without it pip
may fall back to a source distribution and execute its `setup.py` during the
build — arbitrary code from a package index running inside the image, with
network access. Wheels are data; sdists are programs.

The cost: a dependency with no wheel for the platform now fails the build
rather than silently compiling. Failing is the better half of that trade.

### Still open

- **`"PASSWORD" detected`** in `ci.yaml` (L47, L77) — `TEST_DB_PASSWORD:
  postgres`, the credential for a throwaway Postgres service container that
  exists for the length of one job. A genuine test fixture, and the right
  resolution is to mark it Accepted in SonarCloud with that reasoning rather
  than to rename the variable so the heuristic stops matching.
- **Transitive dependencies are unlocked.** `flask==3.0.3` is pinned; what
  Flask pulls in is not. The fix is a compiled lock file with hashes
  (`pip-compile --generate-hashes`), which also makes the build reproducible —
  the same argument as `.terraform.lock.hcl`, one ecosystem over.

**Review date:** 2027-05-14.

### SonarCloud downgraded to advisory — 2026-11-14

The quality gate stopped blocking the pipeline. Recorded here because removing
enforcement is a security decision and should look like one.

**What forced it.** The reclassification above. Twenty Medium hotspots became
33 issues inside the new-code window and the gate failed on untouched code.
The blocking findings were triaged and accepted; the gate stayed red on
remaining items that are real but not urgent — chiefly unlocked transitive
dependencies.

**The reasoning.** A gate that turns red without a commit is not a gate on
this repository. It is a gate on SonarSource's release schedule. For an hour
it blocked every deploy over findings already recorded, already assessed, and
already carrying a review date.

**What is lost, stated plainly.** A genuine new vulnerability introduced in
Python code can now reach GHCR. Trivy still blocks on filesystem, config and
image scans, so the pipeline is weakened rather than open — but it *is*
weakened, and the README no longer claims every stage can refuse.

**The correct fix, not yet done.** Define a quality gate owned by this project
rather than inheriting SonarCloud's "Sonar way", and re-enable blocking
against it. A gate you own does not move when the vendor's does. Inheriting a
vendor's default was the actual mistake; the reclassification only exposed it.

**Review date:** 2027-02-14 — sooner than the usual twelve months, because
this one removes a control rather than accepting a finding.
