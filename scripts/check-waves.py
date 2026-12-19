#!/usr/bin/env python3
"""Fail if an Application in a NEGATIVE sync wave depends on something that is not there yet.

  1. An Ingress in a negative wave (no ingress controller until the platform, wave 0).
  2. A HorizontalPodAutoscaler in a wave that is not AFTER metrics-server's.

    make check-waves        (also the first step of the weekly rebuild)

Why: on the rebuilt cluster there is no ingress controller, so an Ingress is
never Healthy, and a wave does not start until every Application before it
is Healthy. An Ingress in a negative wave therefore stops Plimsoll from ever
deploying - silently: Progressing is not a failure state. It happened on
8 Nov (harbourline) and again from 30 Nov (identity); both times the fix was
to move the Ingress to k8s/platform (wave 0). This turns that lesson from a
paragraph in docs/rebuild-test.md into a check that fails in seconds instead
of a rebuild that times out after 30 minutes.

The HPA rule (19 Dec 2026): an HPA that cannot read metrics is Degraded in
Argo CD. metrics-server was installed by hand on the dev cluster, so the
rebuilt cluster had none and Insight (wave -2) blocked harbourline-web for 30
minutes. metrics-server is now an Application (wave -4); this keeps it first.

Renders each Application the way Argo CD would: kustomize for a directory
with a kustomization, helm template for a chart, plain YAML otherwise.
Needs kustomize (or kubectl) and helm on PATH.
"""
import glob, os, shutil, subprocess, sys
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = os.path.join(ROOT, "k8s", "argocd", "apps")


def render(src):
    path = os.path.join(ROOT, src["path"])
    if os.path.exists(os.path.join(path, "kustomization.yaml")):
        cmd = ["kustomize", "build", path] if shutil.which("kustomize") else ["kubectl", "kustomize", path]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    if os.path.exists(os.path.join(path, "Chart.yaml")):
        h = src.get("helm", {})
        cmd = ["helm", "template", h.get("releaseName", "x"), path]
        for v in h.get("valueFiles", []):
            cmd += ["-f", os.path.join(path, v)]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return "\n---\n".join(open(f).read() for f in sorted(glob.glob(os.path.join(path, "*.y*ml"))))


bad, checked, hpas, metrics_waves = [], 0, [], []
for f in sorted(glob.glob(os.path.join(APPS, "*.yaml"))):
    for app in yaml.safe_load_all(open(f)):
        if not app or app.get("kind") != "Application":
            continue
        wave = int((app["metadata"].get("annotations") or {}).get("argocd.argoproj.io/sync-wave", "0"))
        src = app["spec"].get("source")
        if wave >= 0 or not src or src.get("chart"):          # wave 0+, or a chart from a remote repo
            continue
        checked += 1
        name = app["metadata"]["name"]
        for doc in yaml.safe_load_all(render(src)):
            if not doc:
                continue
            if doc.get("kind") == "Ingress":
                bad.append(f'{name} (wave {wave}): Ingress {doc["metadata"]["name"]} - move it to k8s/platform (wave 0)')
            if doc.get("kind") == "HorizontalPodAutoscaler":
                hpas.append((name, wave, doc["metadata"]["name"]))
            if doc.get("kind") == "APIService" and doc["metadata"]["name"].endswith(".metrics.k8s.io"):
                metrics_waves.append(wave)

for name, wave, hpa in hpas:
    if not any(m < wave for m in metrics_waves):
        bad.append(f'{name} (wave {wave}): HPA {hpa} - needs metrics-server in an EARLIER wave '
                   f'(metrics-server: {metrics_waves or "no Application"})')

if bad:
    print("FAIL - each of these is never Healthy on a cluster rebuilt from Git, and a sync wave")
    print("does not start until every Application before it is Healthy:")
    for b in bad:
        print("  " + b)
    sys.exit(1)
print(f"OK - {checked} Applications in negative waves: no Ingress; "
      f"{len(hpas)} HPA(s), all after metrics-server (wave {min(metrics_waves) if metrics_waves else '-'})")
