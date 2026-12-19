#!/usr/bin/env python3
"""Fail if an Application in a NEGATIVE sync wave renders an Ingress.

    make check-waves        (also the first step of the weekly rebuild)

Why: on the rebuilt cluster there is no ingress controller, so an Ingress is
never Healthy, and a wave does not start until every Application before it
is Healthy. An Ingress in a negative wave therefore stops Plimsoll from ever
deploying - silently: Progressing is not a failure state. It happened on
8 Nov (harbourline) and again from 30 Nov (identity); both times the fix was
to move the Ingress to k8s/platform (wave 0). This turns that lesson from a
paragraph in docs/rebuild-test.md into a check that fails in seconds instead
of a rebuild that times out after 30 minutes.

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


bad, checked = [], 0
for f in sorted(glob.glob(os.path.join(APPS, "*.yaml"))):
    for app in yaml.safe_load_all(open(f)):
        if not app or app.get("kind") != "Application":
            continue
        wave = int((app["metadata"].get("annotations") or {}).get("argocd.argoproj.io/sync-wave", "0"))
        src = app["spec"].get("source")
        if wave >= 0 or not src or src.get("chart"):          # wave 0+, or a chart from a remote repo
            continue
        checked += 1
        for doc in yaml.safe_load_all(render(src)):
            if doc and doc.get("kind") == "Ingress":
                bad.append(f'{app["metadata"]["name"]} (wave {wave}): Ingress {doc["metadata"]["name"]}')

if bad:
    print("FAIL - an Ingress in a negative sync wave blocks every later wave on a cluster without an")
    print("ingress controller (the weekly rebuild). Move it to k8s/platform (wave 0):")
    for b in bad:
        print("  " + b)
    sys.exit(1)
print(f"OK - {checked} Applications in negative waves, none renders an Ingress")
