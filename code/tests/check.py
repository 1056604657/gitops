"""Run from the root of the internal GitOps example, without a cluster."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "tools")
from snapshot import build, check, compile_snapshot

args = argparse.ArgumentParser()
args.add_argument("--schema", type=Path, metavar="SCHEMA_DIR")
options = args.parse_args()


def local_refs(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in {"$ref", "$dynamicRef", "$recursiveRef"}:
                check(
                    isinstance(value, str) and value.startswith("#"),
                    "external schema reference",
                )
            local_refs(value)
    elif isinstance(node, list):
        for item in node:
            local_refs(item)


if options.schema:
    directory = options.schema.resolve(strict=True)
    check(directory.is_dir(), "expected a local schema directory")
    for kind in ("deployment", "service", "configmap"):
        schema = directory / (kind + ".json")
        check(
            schema.is_file() and not schema.is_symlink(),
            "missing local schema: " + kind,
        )
        local_refs(json.loads(schema.read_text()))

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    for folder in ("components", "projects"):
        shutil.copytree(
            folder,
            root / folder,
            ignore=shutil.ignore_patterns("snapshots", "target.yaml"),
        )
    manifests = []
    for service in sorted((root / "projects/project-a").iterdir()):
        for env in ["stg", "prd"]:
            record = compile_snapshot(root, service.name, env, "sha256:" + "a" * 64)
            path = root / record["path"]
            data = build(path)
            check(
                record["snapshot"] == hashlib.sha256(data).hexdigest(),
                "not reproducible",
            )
            manifests.append(data)
            print(service.name, env, record["snapshot"][:12])
    check(len(manifests) >= 10, "missing fixtures")
    if options.schema:
        subprocess.run(
            [
                "kubeconform",
                "-strict",
                "-summary",
                "-kubernetes-version",
                "1.32.0",
                "-schema-location",
                str(directory / "{{.ResourceKind}}.json"),
            ],
            input=b"---\n".join(manifests),
            check=True,
        )
    (root / "components/workload/service.yaml").write_text("invalid")
    check(build(path) == data, "mutable input leaked into snapshot")
    for bad in ["latest", "main", "sha256:012"]:
        try:
            compile_snapshot(root, "go-api", "prd", bad)
        except ValueError:
            continue
        raise RuntimeError("tag accepted")
