"""Run from the root of the internal GitOps example, without a cluster."""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "tools")
from snapshot import build, check, compile_snapshot

args = argparse.ArgumentParser()
args.add_argument("--schema", action="store_true")
options = args.parse_args()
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
            ["kubeconform", "-strict", "-summary", "-kubernetes-version", "1.32.0"],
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
