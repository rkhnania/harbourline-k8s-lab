#!/usr/bin/env python3
"""Production-readiness audit of the running cluster - what would hurt if a node,
a pod or a person disappeared. Read-only.

    make prod-audit                      (VM cluster)
    make prod-audit CTX=kind-harbourline

One row per Deployment/StatefulSet in the namespaces that make up Plimsoll and
the platform it depends on. A cross is a finding, not necessarily a bug: a
database with 1 replica is a known single point of failure until it has HA.

Columns
  REPL    ready/desired replicas; 1 = single point of failure
  PDB     a PodDisruptionBudget covers it (a node drain cannot take every pod)
  SPREAD  topologySpreadConstraints or pod anti-affinity (replicas not all on one node)
  READY   readinessProbe on every container (no traffic before it can serve)
  LIVE    livenessProbe on every container (a hung process gets restarted)
  REQ     cpu+memory requests (the scheduler knows what it needs)
  MEMLIM  memory limit (one leak cannot starve the node)
  NONROOT runAsNonRoot (pod or every container)
  TAG     image pinned to a tag or digest, not :latest / no tag
"""
import json, os, subprocess, sys

CTX = os.environ.get("CTX", "harbourline-vm")
NAMESPACES = os.environ.get("NAMESPACES", "harbourline identity traefik argocd monitoring longhorn-system").split()
OK, NO = "yes", "NO"


def kube(*args):
    r = subprocess.run(["kubectl", "--context", CTX, *args, "-o", "json"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else {"items": []}


def selects(selector, labels):
    ml = (selector or {}).get("matchLabels") or {}
    return bool(ml) and all(labels.get(k) == v for k, v in ml.items())


rows, spofs = [], []
for ns in NAMESPACES:
    pdbs = kube("-n", ns, "get", "pdb")["items"]
    for kind in ("deployments", "statefulsets"):
        for w in kube("-n", ns, "get", kind)["items"]:
            name, spec = w["metadata"]["name"], w["spec"]
            tpl = spec["template"]
            labels = tpl["metadata"].get("labels") or {}
            pod = tpl["spec"]
            cs = pod.get("containers", [])
            want = spec.get("replicas", 1)
            ready = w.get("status", {}).get("readyReplicas", 0) or 0
            aff = (pod.get("affinity") or {}).get("podAntiAffinity")
            psc = pod.get("securityContext") or {}
            nonroot = psc.get("runAsNonRoot") or all((c.get("securityContext") or {}).get("runAsNonRoot") for c in cs)

            def every(f):
                return OK if cs and all(f(c) for c in cs) else NO

            def tag_ok(c):
                img = c.get("image", "")
                return "@sha256:" in img or (":" in img.rsplit("/", 1)[-1] and not img.endswith(":latest"))

            row = [
                ns, f"{kind[:-1].replace('deployment', 'deploy').replace('statefulset', 'sts')}/{name}",
                f"{ready}/{want}",
                OK if any(selects(p["spec"].get("selector"), labels) for p in pdbs) else NO,
                OK if pod.get("topologySpreadConstraints") or aff else NO,
                every(lambda c: c.get("readinessProbe")),
                every(lambda c: c.get("livenessProbe")),
                every(lambda c: ((c.get("resources") or {}).get("requests") or {}).keys() >= {"cpu", "memory"}),
                every(lambda c: ((c.get("resources") or {}).get("limits") or {}).get("memory")),
                OK if nonroot else NO,
                every(tag_ok),
            ]
            rows.append(row)
            if want <= 1:
                spofs.append(f"{ns}/{name}")

head = ["NAMESPACE", "WORKLOAD", "REPL", "PDB", "SPREAD", "READY", "LIVE", "REQ", "MEMLIM", "NONROOT", "TAG"]
widths = [max(len(str(r[i])) for r in rows + [head]) for i in range(len(head))]
for r in [head] + rows:
    print("  ".join(str(v).ljust(widths[i]) for i, v in enumerate(r)))

nos = sum(r.count(NO) for r in rows)
print(f"\n{len(rows)} workloads, {nos} NO cells.")
print("Single replica (one pod restart = an outage of that component):")
for s in spofs:
    print("  " + s)
