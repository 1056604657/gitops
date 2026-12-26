"""Offline compiler for vetted GitOps inputs. No credentials, push or cluster access."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

import yaml


def check(ok, message):
    if not ok:
        raise ValueError(message)


def build(path):
    return subprocess.check_output(["kustomize", "build", str(path)], timeout=45)


def validate(data, name, env, image):
    objects = list(yaml.safe_load_all(data))
    docs = {obj["kind"]: obj for obj in objects}
    check(
        len(objects) == 3 and set(docs) == {"ConfigMap", "Service", "Deployment"},
        "resource set",
    )
    check(
        all(obj["metadata"]["namespace"] == f"project-a-{env}" for obj in objects),
        "namespace",
    )
    deploy = docs["Deployment"]["spec"]
    service = docs["Service"]["spec"]
    labels = deploy["template"]["metadata"]["labels"]
    check(
        service["selector"] == deploy["selector"]["matchLabels"] == labels, "selector"
    )
    check(labels["app.kubernetes.io/name"] == name, "service")
    check(deploy["replicas"] == (2 if env == "prd" else 1), "replicas")
    pod = deploy["template"]["spec"]
    check(
        len(pod["containers"]) == 1 and not pod.get("initContainers"),
        "unexpected container",
    )
    app = pod["containers"][0]
    check(app["image"] == image, "digest")
    check(pod["automountServiceAccountToken"] is False, "token")
    check(app["securityContext"]["readOnlyRootFilesystem"] is True, "filesystem")
    check(app["securityContext"]["allowPrivilegeEscalation"] is False, "privileges")
    cfg = docs["ConfigMap"]
    check(cfg["data"]["environment"] == env, "environment")
    check(
        json.loads(cfg["data"]["config.json"]) == {"environment": env},
        "web environment",
    )
    ref = cfg["metadata"]["name"]
    check(app["env"][0]["valueFrom"]["configMapKeyRef"]["name"] == ref, "env ref")
    for volume in pod["volumes"]:
        if "configMap" in volume:
            check(volume["configMap"]["name"] == ref, "volume ref")
    return hashlib.sha256(data).hexdigest()


def compile_snapshot(
    root, name, env, digest, registry="registry.example.invalid/project-a"
):
    check(re.fullmatch(r"[a-z][a-z0-9-]{0,28}[a-z0-9]", name), "name")
    check(env in ("stg", "prd"), "environment")
    check(re.fullmatch("sha256:[a-f0-9]{64}", digest), "digest required")
    target = root / "projects/project-a" / name / env / f"cluster-a-{env}"
    check(target.resolve() == target.absolute(), "symlink")
    repo = registry + "/" + name
    image = repo + "@" + digest
    docs = list(yaml.safe_load_all(build(target / "overlay")))
    (deploy,) = [d for d in docs if d["kind"] == "Deployment"]
    app = deploy["spec"]["template"]["spec"]["containers"][0]
    check(
        app["image"] == "registry.example.invalid/placeholder:unbound", "unknown input"
    )
    app["image"] = image
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)
        (path / "resources.yaml").write_text(yaml.safe_dump_all(docs, sort_keys=True))
        (path / "kustomization.yaml").write_text(
            "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\nresources: [resources.yaml]\n"
        )
        manifest = build(path)
        key = validate(manifest, name, env, image)
        destination = target / "snapshots" / key
        check(destination.resolve() == destination.absolute(), "snapshot symlink")
        files = {f.name: f.read_bytes() for f in path.iterdir()}
        if destination.exists():
            check(
                all(p.is_file() and not p.is_symlink() for p in destination.iterdir()),
                "unexpected path",
            )
            check(
                files == {p.name: p.read_bytes() for p in destination.iterdir()},
                "snapshot changed",
            )
        else:
            destination.mkdir(parents=True, exist_ok=False)
            for filename, content in files.items():
                with (destination / filename).open("xb") as f:
                    f.write(content)
    return {
        "service": name,
        "environment": env,
        "snapshot": key,
        "image": image,
        "path": str(destination.relative_to(root)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service")
    parser.add_argument("environment", choices=["stg", "prd"])
    parser.add_argument("digest")
    args = parser.parse_args()
    print(
        json.dumps(
            compile_snapshot(Path.cwd(), args.service, args.environment, args.digest)
        )
    )
