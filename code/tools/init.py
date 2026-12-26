"""Generate reviewable example inputs. Never writes targets or talks to a cluster."""

import argparse
import re
from pathlib import Path


def init(name, web):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,28}[a-z0-9]", name):
        raise SystemExit("invalid service")
    service = Path("projects/project-a") / name
    service.mkdir(parents=True, exist_ok=False)
    base = service / "base"
    base.mkdir()
    content = f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../../../../components/workload
labels:
  - includeSelectors: true
    pairs:
      app.kubernetes.io/name: {name}
"""
    if web:
        content += """patches:
  - target: {kind: Deployment}
    patch: |-
      - op: add
        path: /spec/template/spec/volumes/-
        value:
          name: config
          configMap:
            name: runtime
            items: [{key: config.json, path: config.json}]
      - op: add
        path: /spec/template/spec/containers/0/volumeMounts/-
        value: {name: config, mountPath: /usr/share/nginx/html/runtime, readOnly: true}
"""
    (base / "kustomization.yaml").write_text(content)
    for env, count in (("stg", 1), ("prd", 2)):
        overlay = service / env / f"cluster-a-{env}" / "overlay"
        overlay.mkdir(parents=True)
        (
            overlay / "kustomization.yaml"
        ).write_text(f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namePrefix: {name}-
namespace: project-a-{env}
resources:
  - ../../../base
replicas:
  - name: app
    count: {count}
configMapGenerator:
  - name: runtime
    literals:
      - environment={env}
      - 'config.json={{"environment":"{env}"}}'
""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service")
    parser.add_argument("--web", action="store_true")
    args = parser.parse_args()
    init(args.service, args.web)
