"""Generate reviewable example inputs. Never writes targets or talks to a cluster."""

import argparse
from pathlib import Path

from inputs import inspect_inputs
from scope import check, demo, routes, strict_json

from bootstrap import generate


def init(name, web, config=None, root=None):
    root = Path.cwd() if root is None else root
    if config is None:
        targets = {env: demo(name, env) for env in ("stg", "prd")}
    else:
        targets = routes(config)
        check(config["service"] == name, "wrong service")
    service = root / targets["stg"].base.parents[1]
    check(service.absolute() == service.resolve(), "unsafe service path")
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
      app.kubernetes.io/name: "{name}"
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
        overlay = root / targets[env].base / "overlay"
        overlay.mkdir(parents=True)
        (
            overlay / "kustomization.yaml"
        ).write_text(f"""apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namePrefix: {name}-
namespace: "{targets[env].namespace}"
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
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("service", nargs="?", help="offline example only")
    group.add_argument(
        "--config", type=Path, help="trusted service.json, one namespace per service"
    )
    parser.add_argument("--web", action="store_true")
    parser.add_argument(
        "--bootstrap-out", type=Path, help="fresh directory outside GitOps"
    )
    parser.add_argument(
        "--bootstrap-only", action="store_true", help="keep existing service unchanged"
    )
    args = parser.parse_args()
    if args.config:
        if not args.bootstrap_out or args.bootstrap_out.resolve().is_relative_to(
            Path.cwd()
        ):
            parser.error("specify --bootstrap-out outside the GitOps worktree")
        config = strict_json(args.config.read_text())
        target = routes(config)["stg"]
        service = Path.cwd() / target.base.parents[1]
        check(
            args.bootstrap_only or not service.exists(),
            "service exists, review before --bootstrap-only",
        )
        if args.bootstrap_only:
            for route in routes(config).values():
                inspect_inputs(Path.cwd(), route)
        generate(config, args.bootstrap_out)
        if not args.bootstrap_only:
            init(config["service"], args.web, config)
    elif args.bootstrap_only or args.bootstrap_out:
        parser.error("bootstrap requires --config")
    else:
        init(args.service, args.web)
