# VM cluster - access

Three-node kubeadm cluster `harbourline-vm` on Hyper-V. Every browser endpoint is
reached by **hostname**, through a single Traefik front door on `192.168.0.241`
served by MetalLB in L2 mode from the pool `192.168.0.240-.250`
([`k8s/vm-cluster/metallb.yaml`](../k8s/vm-cluster/metallb.yaml)).

> **Every command on this page carries `--context harbourline-vm`.**
> There are two clusters in this kubeconfig and both have an `argocd` and a
> `monitoring` namespace. A command without the context flag reads from whichever
> cluster happens to be current, so it returns a confusing `NotFound` against the
> wrong cluster instead of an obvious failure.
>
> Run git commands from `~/harbourline`, not the Windows clone at
> `/mnt/c/Users/Ramsin/Claude/harbourline-k8s-lab`.

## Nodes

| Node | Address | Role |
|---|---|---|
| hl-cp1 | 192.168.0.201 | control plane |
| hl-w1 | 192.168.0.202 | worker, Longhorn replica |
| hl-w2 | 192.168.0.203 | worker, Longhorn replica |

SSH: `ssh ramsin@192.168.0.201` (and .202, .203).

## Web endpoints

**One address, five names.** Traefik ([`k8s/vm-cluster/traefik-values.yaml`](../k8s/vm-cluster/traefik-values.yaml))
holds `192.168.0.241` and routes by `Host` header. Routing is declared in
[`k8s/vm-cluster/platform-ingress.yaml`](../k8s/vm-cluster/platform-ingress.yaml)
and, for Plimsoll, [`k8s/vm-apps/`](../k8s/vm-apps/).

| Service | URL | User | Password |
|---|---|---|---|
| Argo CD | https://argocd.hl.internal | `admin` | see below |
| Longhorn UI | https://longhorn.hl.internal | `admin` | BasicAuth - **cannot be read back**, see below |
| Prometheus | https://prometheus.hl.internal | - | **none - known gap, see Security** |
| Plimsoll Portal | https://harbourline.hl.internal | your Keycloak user | yours - see [Plimsoll](#plimsoll-on-the-vm-cluster) |
| Keycloak admin console | https://keycloak.hl.internal | `admin` | `make keycloak-admin-password CTX=harbourline-vm` |

**No credentials are stored in this repository.**

> **Grafana is not on this cluster.** There is exactly ONE Grafana for the whole
> project, on the kind cluster at http://grafana.localtest.me, with this
> cluster's Prometheus as a second datasource. The VM cluster ran a second,
> redundant Grafana until 2026-10-16; it showed the same data to the same person
> and cost 10Gi of the Longhorn pool.

TLS is one self-signed wildcard certificate for `*.hl.internal`, held by Traefik's
`TLSStore` in the `traefik` namespace. Browsers warn; that is expected.
**Debt:** replace with cert-manager and a local CA issuer.

### Why `.internal`

ICANN reserved `.internal` for private use. **Not `.local`** - that is
mDNS/Bonjour, and using it for unicast DNS causes intermittent resolution
failures that are miserable to debug. **Not `.lan`** - unreserved, and could be
delegated as a real gTLD.

### Name resolution: two clients, two mechanisms

A hostname is only canonical if the **client** can resolve it, and there are two
kinds of client:

| Client | Resolves via | Configured in |
|---|---|---|
| Your browser | Windows hosts file | `C:\Windows\System32\drivers\etc\hosts` |
| A pod (e.g. Grafana) | the **kind** cluster's CoreDNS | [`k8s/kind/coredns.yaml`](../k8s/kind/coredns.yaml) |

Both point `argocd`/`longhorn`/`prometheus`.`hl.internal` at `192.168.0.241`.
`harbourline` and `keycloak`.`hl.internal` are in the hosts file only: no pod
needs them (Plimsoll fetches Keycloak's keys through the in-cluster Service).

Hosts file entries must sit **below** Docker Desktop's `# End of section`
marker - Docker rewrites everything inside that block, and your entries vanish
on its next restart with no warning.

Add them from an **administrator** PowerShell:

```
$h="$env:WINDIR\System32\drivers\etc\hosts"; $c=@((Get-Content $h) -notmatch 'hl\.internal'); $c+="192.168.0.241 argocd.hl.internal","192.168.0.241 longhorn.hl.internal","192.168.0.241 prometheus.hl.internal","192.168.0.241 harbourline.hl.internal","192.168.0.241 keycloak.hl.internal"; Set-Content -Encoding ASCII $h $c
```

If a name fails to resolve in Chrome but `ping` resolves it, the cause is
Chrome's own DNS cache or its **Secure DNS** setting, which bypasses the hosts
file. Clear `chrome://net-internals/#dns` and turn off Secure DNS in
`chrome://settings/security`.

The command removes **every** `hl.internal` line before adding the list back,
so the list must name all five. Add a sixth name here, not by hand, or the
next run deletes it.

### Testing routing without DNS

```
curl -sSk -o /dev/null -w '%{http_code}\n' --resolve argocd.hl.internal:443:192.168.0.241 https://argocd.hl.internal/
```

`--resolve` sends the real `Host` header and TLS SNI while skipping DNS, which
**separates "routing is broken" from "the name does not resolve"**. Prove the
proxy first, add DNS second.

Expected: Argo CD `200`, Longhorn `401` (BasicAuth), Prometheus `302`,
Plimsoll `200`, Keycloak `302` (to its admin console).
A `404` means Traefik has no router for that Host; a `503` means the router
exists but the backing Service has no endpoints.

### Confirming which addresses are in use

```
kubectl --context harbourline-vm get svc -A --field-selector spec.type=LoadBalancer \
  -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,IP:.status.loadBalancer.ingress[0].ip'
```

Should return exactly one row: `traefik` on `192.168.0.241`.

## Argo CD password

Bootstrap password, while the Secret still exists:

```
kubectl --context harbourline-vm -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d; echo
```

The trailing `; echo` matters - the Secret holds no newline, so without it the
password runs straight into the shell prompt and you cannot see where it ends.

That Secret is a **one-time bootstrap credential** and sits in etcd in plaintext.
Change the password in the UI (User Info -> Update Password), then delete it:

```
kubectl --context harbourline-vm -n argocd delete secret argocd-initial-admin-secret
```

### Resetting a lost admin password

`Error from server (NotFound)` means the bootstrap Secret is gone - either
deleted deliberately, or you are querying the wrong cluster. Check which:

```
kubectl config current-context
```

If it really is gone, clear the stored password fields and restart the server.
Argo CD then behaves as if freshly installed: it generates a new random password
and recreates `argocd-initial-admin-secret`. No bcrypt tooling needed.

```
kubectl --context harbourline-vm -n argocd patch secret argocd-secret \
  -p '{"data":{"admin.password":null,"admin.passwordMtime":null}}'
```

```
kubectl --context harbourline-vm -n argocd rollout restart deploy/argocd-server
```

Wait about 45 seconds, then read the new password with the command above.

If the patch prints `patched (no change)`, the fields were already empty - an
earlier reset cleared them but the server was never restarted, so **no** admin
password worked. The restart alone fixes it (seen 17 Dec 2026).

To log in without the password ever appearing on screen, copy it straight to the
Windows clipboard from WSL and paste it into the login page:

```
p=$(kubectl --context harbourline-vm -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}') && [ -n "$p" ] && printf %s "$p" | base64 -d | clip.exe && echo "Copied to clipboard"; unset p
```

## Longhorn UI password

**It cannot be read back.** The `longhorn-basic-auth` Secret holds an `apr1`
hash, which is one-way - nothing in the cluster, and nobody, knows the
plaintext. There is no bootstrap Secret to fall back on, unlike Argo CD. If you
do not remember it, setting a new one is the only option. Do not go looking.

### Set or reset it - one command

Run the whole thing; it prompts for the new password without echoing it, so it
never lands in shell history or in this file. It writes the Secret, waits for
Traefik to reload it, then logs in with the password it just set and prints the
result.

```
read -rsp 'New Longhorn password: ' LHPW && echo && printf 'admin:%s\n' "$(openssl passwd -apr1 "$LHPW")" > /tmp/users && kubectl --context harbourline-vm -n longhorn-system create secret generic longhorn-basic-auth --from-file=/tmp/users --dry-run=client -o yaml | kubectl --context harbourline-vm -n longhorn-system apply -f - && rm -f /tmp/users && sleep 5 && curl -k -s -o /dev/null -w 'login test: %{http_code}\n' -u admin:"$LHPW" https://longhorn.hl.internal/
```

`login test: 200` - done. Log in as `admin` with that password **in an incognito
window**. A normal tab caches BasicAuth credentials per origin and keeps
replaying the old ones, which is indistinguishable from a wrong password.

`login test: 401` on a password you just set means Traefik is holding a stale
copy of the Secret:

```
kubectl --context harbourline-vm -n traefik rollout restart deploy/traefik
```

### Two things that cause a permanent 401

- **The Secret's key must be exactly `users`.** Traefik ignores any other key,
  so a Secret built with `--from-file=auth` authenticates nobody, whatever
  password you type. Check with
  `kubectl --context harbourline-vm -n longhorn-system get secret longhorn-basic-auth -o jsonpath='{.data}'`.
- **`create --dry-run=client -o yaml | apply -f -` is not decoration.**
  `kubectl create secret` refuses to touch an object that already exists, and
  `kubectl apply` cannot build a Secret from a file. Neither rotates a
  file-based Secret alone, so `create` renders the YAML without sending it and
  `apply` submits it.

### Is the password wrong, or is the proxy stale?

A BasicAuth `401` has two causes that look identical. Hash the candidate
password against the **stored salt** to tell them apart - it is the only thing
that does. Read the stored line:

```
kubectl --context harbourline-vm -n longhorn-system get secret longhorn-basic-auth -o jsonpath='{.data.users}' | base64 -d
```

It looks like `admin:$apr1$<salt>$<digest>`. Take the salt - the field between
the second and third `$` - and recompute:

```
openssl passwd -apr1 -salt '<salt>' '<candidate password>'
```

Same digest means the password is correct and the fault is Traefik or the
browser cache. Different digest means the password is wrong, and no amount of
restarting will help.

**Debt:** `apr1` is Apache's MD5 variant. Traefik also accepts bcrypt, which is
stronger - `htpasswd -nbB admin "$LHPW"` produces it.

## Plimsoll on the VM cluster

Since 2026-12-12 the VM cluster runs a second, complete Plimsoll: database,
Core, Insight, Deck, Portal and its **own** Keycloak. kind stays the dev
cluster. Both follow `main`, and both run the same images: tags live in
`helm/harbourline/values-<release>.yaml`, which CI bumps once for both.

| | kind (dev) | VM cluster |
|---|---|---|
| Portal | http://harbourline.localtest.me | https://harbourline.hl.internal |
| Keycloak | http://keycloak.localtest.me | https://keycloak.hl.internal |
| Postgres volume | hostPath (`standard`), pinned to `tier=database` | Longhorn `longhorn-2`, 2 replicas, unpinned |
| Ingress | ingress-nginx | Traefik, `*.hl.internal` wildcard |
| Sealed Secrets | kind's controller | its own controller, own key |
| Metrics | kind Prometheus | VM Prometheus (`ServiceMonitor` `plimsoll-api`) |

Everything is an overlay on kind's manifests ([`k8s/vm-apps/`](../k8s/vm-apps/)),
plus one values file ([`helm/harbourline/values-vm.yaml`](../helm/harbourline/values-vm.yaml)).
`make vm-render` renders it all without a cluster.

**The hostname is load-bearing.** The Portal finds its Keycloak by turning
`harbourline.<domain>` into `keycloak.<domain>` (`web/js/auth.js`, and nginx's
CSP does the same). Serve it under any other name and the sign-in gate and the
landing page disappear.

**First visit in a browser:** open https://keycloak.hl.internal once and accept
the certificate warning, then https://harbourline.hl.internal. The Portal asks
Keycloak for tokens in the background, and Chrome refuses that silently until
the certificate has been accepted on that host.

### Passwords

**None is stored in this repository or written down.** Each is fetched from
where it lives, or reset.

| Password | Lives in | Get it back |
|---|---|---|
| Keycloak `admin` (admin console, realm `master`) | Secret `identity/keycloak-secrets` | `make keycloak-admin-password CTX=harbourline-vm` copies it to the clipboard, never printed |
| Your Portal user (realm `plimsoll`) | only Keycloak, as a hash | cannot be read back; reset with `make keycloak-user CTX=harbourline-vm KC_USER=ramsin KC_ROLE=admin` |
| Postgres, Deck and smoke-test client secrets | SealedSecrets in `k8s/vm-apps/` | not needed by a person |

Your Portal user does not exist in the admin console's realm (`master`), so
typing it there always fails. That is expected, not a broken password.

The admin console shows a **temporary admin** banner: `admin` is the bootstrap
account. **Debt:** create a permanent admin and delete the bootstrap one.

### The sealing key - back it up

Every file in `k8s/vm-apps/` ending in `-sealedsecret.yaml` opens only with
**this cluster's** controller key (kind's cannot open them, and the reverse).
Rebuild the cluster without that key and they are unreadable; the only way back
is new passwords, which an existing database will not accept. Back the key up
**outside** the repository:

```
mkdir -p ~/secure-backup && chmod 700 ~/secure-backup && kubectl --context harbourline-vm -n kube-system get secret -l sealedsecrets.bitnami.com/sealed-secrets-key -o yaml > ~/secure-backup/harbourline-vm-sealing-key.yaml && chmod 600 ~/secure-backup/harbourline-vm-sealing-key.yaml && echo "backed up (not printed)"
```

Restore on a rebuilt cluster: `kubectl --context harbourline-vm apply -f` the
file, then `kubectl --context harbourline-vm -n kube-system rollout restart
deploy/sealed-secrets-controller` so the controller loads it.

`scripts/vm-seal-secrets.sh` made the four files. Re-running it **rotates every
value** and is only safe before the first sync (it refuses without `FORCE=1`).

### What the first sync taught (2026-12-12)

- **`harbourline-db-0` Pending, PVC Bound.** "2 node(s) didn't match Pod's node
  affinity/selector": the base pins Postgres to `tier=database`, a label only
  kind's Terraform applies. Fixed in the overlay by removing the pin, not by
  labelling a node: Longhorn keeps a replica on each worker, so the pod must be
  free to move to the surviving one.
- **The fix did not arrive.** The first sync was still `Running`, "waiting for
  healthy state of apps/StatefulSet/harbourline-db", on the old commit. An
  Application runs one operation at a time, so the fix queued behind a sync
  that could never finish. Terminate it (UI: app, **Terminate**; or
  `kubectl patch application <app> --type merge -p '{"status":{"operationState":{"phase":"Terminating"}}}'`).
- **StatefulSet forced rollback.** With the template fixed, the Pending pod was
  still not replaced: a StatefulSet does not replace a pod that never became
  Ready. Delete it by hand (safe - it never started, so it holds no data).
- **This Argo CD has no Application health check** (kind's has one), so sync
  waves order the start but do not wait. Core started before its database;
  the Applications retry (`retry:` in each) instead of failing the first sync.

### Failover drill: drain the database's node (2026-12-12)

The reason for unpinning Postgres, tested. Postgres, Keycloak and its database,
Traefik and Prometheus were all on `hl-w1`. Baseline fingerprint first (row
counts + md5 of every row of `movements`, `stock`, `locations`), after one real
stock move in the Portal so recent writes were part of the test.

```
kubectl --context harbourline-vm drain hl-w1 --ignore-daemonsets --delete-emptydir-data --timeout=300s
```

| | Result |
|---|---|
| Drain | finished on its own, after waiting on **two PodDisruptionBudgets** |
| Postgres | Ready on `hl-w2` **122 s** after the drain started |
| Data | **identical** - 15 movements, 12 stock rows, 462 locations, same md5 |
| Portal page | **1 s** of errors in 133 s |
| Volumes while `hl-w1` was out | all 5 `degraded` (1 of 2 replicas), attached on `hl-w2` |
| After `uncordon` | all 5 `healthy` in **42 s** - Longhorn reused the old replicas and synced only the changed blocks |
| Pods after `uncordon` | **stayed on `hl-w2`** - nothing moves back by itself |

What it showed:

- **The eviction errors were the protection working.** Core's PDB
  (`maxUnavailable: 1`) refused a second eviction until the first replacement
  was Ready. Longhorn's PDB on its `instance-manager` held until every volume
  had detached from `hl-w1` - evicting it earlier would pull the disks out from
  under running databases. Drain retries every 5 s until both allow it.
- **A replica is not a backup.** Longhorn writes both replicas at once, which is
  why nothing was lost - and why a `DROP TABLE` would be lost twice. Backups
  (point-in-time, elsewhere) are a separate job: **not configured yet.**
- **Storage replication is not database HA.** One Postgres process, so a move
  is stop, detach, attach, start: about two minutes. Seconds would need a
  running standby (e.g. CloudNativePG) - a different design, not a setting.
- **A green front page is not a working service.** The probe fetched the
  Portal's static page (2 nginx replicas) and saw 1 s of errors; anything that
  needed data failed for most of those two minutes. A probe must touch the
  database to measure what users feel.
- **The scheduler places, it does not rebalance.** After `uncordon`, `hl-w1`
  was nearly empty and `hl-w2` ran everything: a second failure now would take
  the lot. `kubectl rollout restart` on the Deployments spreads them again
  (Postgres can stay put - moving it costs another two minutes); the
  Descheduler does it continuously.

**Debt found:** Traefik runs **one replica** (every `*.hl.internal` name
shares it); Core's replicas have no topology spread (2 of 3 were on `hl-w1`);
no Longhorn backup target; no probe that exercises the database.

### Checks

```
K="kubectl --context harbourline-vm"; $K -n argocd get applications; $K -n harbourline exec harbourline-db-0 -- psql -U postgres -Atc "SELECT max(version) FROM schema_migrations; SELECT count(*) FROM locations;"
```

Expected: every Application `Synced`/`Healthy`, the latest migration, and the
same location count as kind (462 after migration 005).

## Gotchas

- **`argocd-server` runs with `--insecure`.** It speaks plain HTTP inside the
  cluster and Traefik terminates TLS at the edge. Without this it issues its own
  HTTP->HTTPS redirect, which fights the proxy's and produces
  `ERR_TOO_MANY_REDIRECTS` - the most-reported Argo CD issue. Set in the
  `argocd-cmd-params-cm` ConfigMap; externally you still get HTTPS.
- **The old addresses are gone on purpose.** `https://192.168.0.242` now gives
  `ERR_CONNECTION_RESET`, because something *is* listening and it rejected a TLS
  handshake it no longer speaks. Refused = nothing on that port; timeout =
  nothing at that address; **reset = listening, but rejected what you sent**.
- **The Longhorn UI is behind BasicAuth** (Traefik `Middleware`, credentials in
  the `longhorn-basic-auth` Secret, never in Git). It previously had no
  authentication at all while reachable by anything on the LAN. Longhorn itself
  has no authentication whatsoever - that Middleware is the entire protection,
  and anything that bypasses it can delete volumes and backups. The password
  **cannot be recovered**, only replaced: see *Longhorn UI password*.
- `argocd-application-controller` is a **StatefulSet**, not a Deployment - a
  deliberate singleton so two controllers never fight over the same Application.
  `kubectl rollout restart deploy/...` will not match it.

## GitOps

Argo CD manages the cluster's own platform config from this repository:

| Application | Source path | Policy |
|---|---|---|
| `vm-platform` | [`k8s/vm-cluster/`](../k8s/vm-cluster/) | automated, selfHeal on, **prune off** |
| `plimsoll` (app-of-apps) | [`k8s/vm-apps/apps/`](../k8s/vm-apps/apps/) | automated, selfHeal on, prune on |

Prune is deliberately **off**. This Application owns the MetalLB IPAddressPool
that serves Argo CD's own UI - with pruning enabled, a renamed file or a bad
path would delete the load balancer and take away the way back in.
`plimsoll` is a separate root for that reason: Plimsoll can be pruned, the
platform it stands on cannot.

See also [monitoring.md](monitoring.md) and [vm-cluster.md](vm-cluster.md).
