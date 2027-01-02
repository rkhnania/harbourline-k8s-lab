# Known gaps

Moved out of the README on 26 Dec 2026.


Kept visible on purpose. A lab that claims to be finished is a lab nobody
operated.

- **The cutover to a restored volume has not been rehearsed.** Both databases
  have been restored side by side and verified (19 Dec: Plimsoll 16 s, Keycloak
  22 s, every count identical - `make restore-drill`,
  [results](longhorn-backups.md#restore-drill--19-dec-2026)); swapping a
  restored volume in under the live database is still to do.
- **Sign-in runs over plain HTTP on kind** (`*.localtest.me`), so tokens cross
  the lab network in clear there (the VM cluster uses HTTPS), and RF operators are vouched for by the Deck gateway
  rather than signed in individually. Both are listed in
  [identity.md](identity.md#known-gaps).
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
  [rebuild](rebuild-test.md) passed by luck. Plimsoll goes *before* the
  platform rather than after it because a rebuilt cluster has apps that never
  go Healthy (no ingress controller; Kyverno synced by hand), and a wave cannot
  start until the previous one is Healthy. The cost: if Plimsoll cannot get
  healthy on a rebuild, monitoring and logging do not arrive either — debug
  with `kubectl`, not Grafana.
- **`docs/wms-architecture.md` covers the tiers, not the tables**: the ledger,
  its rules and the reconciliation report are described only in the code
  (`k8s/base/sql/`, `api/`, `reports/`).
- **An order's or a delivery's lines cannot be changed** once created: cancel it
  and make a new one. One that has been started cannot be cancelled either, so
  stock already picked has to be sent. Products cannot be deleted.
- **A supervisor can raise a product's correction limit** and then approve a
  bigger correction alone. Who last changed the product is kept in the database,
  but no page shows it and nobody is told.
- **Stock picked for an order that has not been sent cannot be corrected away**:
  there is no un-pick, so the order could be neither sent nor cancelled. Send it
  first. Damage found in the despatch lane has to be handled outside Plimsoll.
- **Corrections are one bay at a time.** No planned counts of an aisle. The Floor
  app reports one only while picking, when a bay holds less than Plimsoll says.
- **The Portal and the scanner gateway still let Core choose the bay** of a pick.
  Only the Floor app says which bay was scanned.
- **Floor needs a connection for every step.** A dropped one loses nothing and
  counts nothing twice, but nobody can go on without it.
- **A new kind of dangerous goods needs a database change**: its UN number, its
  class and a bay for it. The Portal offers only the two that have a bay.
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
- **`build` does not depend on `scan`**, so a Kubernetes misconfiguration fails
  the pipeline but an image is still published. Nothing deploys it. Making
  `build` wait would cost parallelism on every run to prevent an orphaned image
  on rare ones — a deliberate trade-off, not an oversight.
