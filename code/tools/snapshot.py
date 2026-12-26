"""Offline compiler for vetted GitOps inputs. No credentials, push or cluster access."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

import yaml
from inputs import FROZEN, inspect_inputs, inspect_snapshot
from scope import check, resolve, strict_json


# Never enable automatic deletion to retire a previous runtime config. Exclude
# only old, immutable, content-named ConfigMaps from Argo's orphan comparison.
# The active ConfigMap is still part of the reviewed snapshot and admission check.
RETAINED_CONFIG = {"argocd.argoproj.io/compare-options": "IgnoreExtraneous"}


def build(path):
    inspect_snapshot(Path(path))
    return _build(path)


def _build(path):
    return subprocess.check_output(["kustomize", "build", str(path)], timeout=45)


def validate(data, name, env, image, route=None):
    route = resolve(route, name, env)
    objects = list(yaml.safe_load_all(data))
    docs = {obj["kind"]: obj for obj in objects}
    check(
        len(objects) == 3 and set(docs) == {"ConfigMap", "Service", "Deployment"},
        "resource set",
    )
    check(
        all(obj["metadata"]["namespace"] == route.namespace for obj in objects),
        "namespace",
    )
    check(
        docs["Deployment"]["metadata"]["name"] == name + "-app"
        and docs["Service"]["metadata"]["name"] == name + "-http"
        and re.fullmatch(
            re.escape(name) + r"-runtime-[a-z0-9]{10}",
            docs["ConfigMap"]["metadata"]["name"],
        ),
        "unexpected object name",
    )
    for obj in objects:
        check(
            obj["apiVersion"] == ("apps/v1" if obj["kind"] == "Deployment" else "v1"),
            "unsupported object API",
        )
        check(
            not set(obj["metadata"])
            & {"ownerReferences", "finalizers", "generateName"},
            "unexpected object ownership",
        )
        argo = {
            k: v
            for k, v in obj["metadata"].get("annotations", {}).items()
            if k.startswith("argocd.argoproj.io/")
        }
        if obj["kind"] == "ConfigMap":
            check(
                argo == RETAINED_CONFIG and obj.get("immutable") is True,
                "config retention policy",
            )
        else:
            check(not argo, "Argo hooks and sync overrides forbidden")
    deploy = docs["Deployment"]["spec"]
    service = docs["Service"]["spec"]
    labels = deploy["template"]["metadata"]["labels"]
    check(
        service["selector"] == deploy["selector"]["matchLabels"] == labels, "selector"
    )
    check(labels["app.kubernetes.io/name"] == name, "service")
    check(
        type(deploy["replicas"]) is int
        and deploy["replicas"] >= (2 if env == "prd" else 1),
        "replicas",
    )
    check(
        service.get("type") == "ClusterIP" and not service.get("externalIPs"),
        "internal service only",
    )
    check(
        deploy["strategy"].get("type", "RollingUpdate") == "RollingUpdate"
        and deploy["strategy"]["rollingUpdate"]["maxUnavailable"] == 0,
        "rolling update required",
    )
    pod = deploy["template"]["spec"]
    check(
        len(pod["containers"]) == 1 and not pod.get("initContainers"),
        "unexpected container",
    )
    app = pod["containers"][0]
    check(
        app["image"] == image
        and re.fullmatch(
            r"[a-z0-9_./:-]+/" + re.escape(name) + r"@sha256:[a-f0-9]{64}", image
        ),
        "digest",
    )
    check(
        not any(
            pod.get(k)
            for k in (
                "hostNetwork",
                "hostPID",
                "hostIPC",
                "ephemeralContainers",
                "serviceAccountName",
                "serviceAccount",
            )
        ),
        "pod identity",
    )
    check(
        not set(app) & {"command", "args", "lifecycle", "envFrom", "volumeDevices"},
        "use the signed image entrypoint and reviewed runtime config",
    )
    for entry in app["env"]:
        if "valueFrom" in entry:
            check(
                set(entry["valueFrom"]) == {"configMapKeyRef"}
                and entry["valueFrom"]["configMapKeyRef"]["name"]
                == docs["ConfigMap"]["metadata"]["name"],
                "external environment reference",
            )
    check(
        pod["securityContext"]["runAsNonRoot"] is True
        and pod["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"},
        "pod security",
    )
    check(
        not app["securityContext"].get("privileged")
        and app["securityContext"]["capabilities"] == {"drop": ["ALL"]},
        "capabilities",
    )
    check(
        not any(
            k in app["securityContext"]
            for k in ("runAsUser", "runAsNonRoot", "seccompProfile")
        )
        and not any(p.get("hostPort") for p in app["ports"]),
        "container override",
    )
    for key in ("limits", "requests"):
        check(
            all(app["resources"][key].get(resource) for resource in ("cpu", "memory")),
            "resources",
        )
    for key in ("startupProbe", "readinessProbe", "livenessProbe"):
        check(
            "httpGet" in app[key] and not app[key]["httpGet"].get("host"),
            "local http probes",
        )
    check(pod["automountServiceAccountToken"] is False, "token")
    check(app["securityContext"]["readOnlyRootFilesystem"] is True, "filesystem")
    check(app["securityContext"]["allowPrivilegeEscalation"] is False, "privileges")
    cfg = docs["ConfigMap"]
    check(cfg["data"]["environment"] == env, "environment")
    check(
        strict_json(cfg["data"]["config.json"]) == {"environment": env},
        "web environment",
    )
    ref = cfg["metadata"]["name"]
    check(app["env"][0]["valueFrom"]["configMapKeyRef"]["name"] == ref, "env ref")
    for volume in pod["volumes"]:
        check(
            set(volume) in ({"name", "emptyDir"}, {"name", "configMap"}),
            "unexpected volume",
        )
        if "configMap" in volume:
            check(volume["configMap"]["name"] == ref, "volume ref")
    return hashlib.sha256(data).hexdigest()


def compile_snapshot(
    root, name, env, digest, registry="registry.example.invalid/project-a", route=None
):
    route = resolve(route, name, env)
    check(env in ("stg", "prd"), "environment")
    check(re.fullmatch("sha256:[a-f0-9]{64}", digest), "digest required")
    target = root / route.base
    check(target.resolve() == target.absolute(), "symlink")
    repo = registry + "/" + name
    image = repo + "@" + digest
    inspect_inputs(root, route)
    docs = list(yaml.safe_load_all(_build(target / "overlay")))
    (deploy,) = [d for d in docs if d["kind"] == "Deployment"]
    app = deploy["spec"]["template"]["spec"]["containers"][0]
    check(
        app["image"] == "registry.example.invalid/placeholder:unbound", "unknown input"
    )
    app["image"] = image
    (config,) = [d for d in docs if d["kind"] == "ConfigMap"]
    check(not config["metadata"].get("annotations"), "unapproved ConfigMap annotations")
    config["metadata"]["annotations"] = RETAINED_CONFIG.copy()
    config["immutable"] = True
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)
        (path / "resources.yaml").write_text(yaml.safe_dump_all(docs, sort_keys=True))
        (path / "kustomization.yaml").write_text(FROZEN)
        manifest = build(path)
        key = validate(manifest, name, env, image, route)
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
