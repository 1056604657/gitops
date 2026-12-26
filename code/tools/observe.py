"""Read-only post-sync checks for the registered single-platform, one-container service."""

import argparse
import re
import subprocess
from pathlib import Path

from scope import check, routes, strict_json


def verify(
    app,
    deployment,
    pods,
    service,
    revision,
    digest,
    registry="registry.example.invalid/project-a",
):
    status = app["status"]
    sync = status["sync"]
    check(sync["status"] == "Synced" and sync["revision"] == revision, "Argo revision")
    check(status["health"]["status"] == "Healthy", "Argo health")
    check(
        not app.get("operation")
        and status.get("operationState", {}).get("phase", "Succeeded") == "Succeeded",
        "pending or failed synchronization",
    )
    spec, progress = deployment["spec"], deployment["status"]
    check(
        progress["observedGeneration"] == deployment["metadata"]["generation"],
        "generation",
    )
    desired = spec["replicas"]
    check(
        desired > 0
        and all(
            progress.get(k, 0) == desired
            for k in (
                "readyReplicas",
                "availableReplicas",
                "updatedReplicas",
                "replicas",
            )
        ),
        "rollout",
    )
    image = registry + "/" + service + "@" + digest
    template = spec["template"]["spec"]
    check(
        len(template["containers"]) == 1
        and template["containers"][0]["image"] == image,
        "desired image",
    )
    check(len(pods["items"]) == desired, "pod count")
    check(
        not deployment["metadata"].get("deletionTimestamp")
        and not template.get("initContainers"),
        "unexpected deployment",
    )
    for pod in pods["items"]:
        check(not pod["metadata"].get("deletionTimestamp"), "terminating pod")
        check(
            (
                len(pod["spec"]["containers"]) == 1
                and pod["spec"]["containers"][0]["image"] == image
            ),
            "pod image",
        )
        check(
            not pod["spec"].get("initContainers")
            and not pod["spec"].get("ephemeralContainers"),
            "unexpected runtime container",
        )
        (container,) = pod["status"]["containerStatuses"]
        check(
            container["ready"] and container["imageID"].endswith("@" + digest),
            "running digest",
        )
    return "Rollout matches this single-platform manifest"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("environment", choices=("stg", "prd"))
    parser.add_argument("revision")
    parser.add_argument("digest")
    args = parser.parse_args()
    config = strict_json(args.config.read_text())
    route = routes(config)[args.environment]
    context = config["contexts"][args.environment]
    check(re.fullmatch("[0-9a-f]{40}", args.revision), "revision")
    check(re.fullmatch("sha256:[0-9a-f]{64}", args.digest), "digest")

    def get(context, namespace, *resource):
        return strict_json(
            subprocess.check_output(
                [
                    "kubectl",
                    "--context",
                    context,
                    "-n",
                    namespace,
                    "get",
                    *resource,
                    "-o",
                    "json",
                ],
                timeout=30,
            )
        )

    app = get(
        config["management"][args.environment],
        "argocd",
        "applications.argoproj.io",
        route.application,
    )
    deployment = get(context, route.namespace, "deployment", route.service + "-app")
    pods = get(
        context,
        route.namespace,
        "pods",
        "-l",
        "app.kubernetes.io/name=" + route.service,
    )
    print(
        verify(
            app,
            deployment,
            pods,
            route.service,
            args.revision,
            args.digest,
            config["registry"],
        )
    )


if __name__ == "__main__":
    main()
