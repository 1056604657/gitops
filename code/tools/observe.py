"""Read-only post-sync checks for the single-platform, one-container STG lab."""

import argparse
import json
import re
import subprocess

from snapshot import check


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
    for pod in pods["items"]:
        check(not pod["metadata"].get("deletionTimestamp"), "terminating pod")
        check(
            (
                len(pod["spec"]["containers"]) == 1
                and pod["spec"]["containers"][0]["image"] == image
            ),
            "pod image",
        )
        (container,) = pod["status"]["containerStatuses"]
        check(
            container["ready"] and container["imageID"].endswith("@" + digest),
            "running digest",
        )
    return "STG rollout matches this single-platform manifest"


def main():
    parser = argparse.ArgumentParser()
    for name in ("argo_context", "stg_context", "service", "revision", "digest"):
        parser.add_argument(name)
    args = parser.parse_args()
    check(re.fullmatch("[a-z][a-z0-9-]{0,28}[a-z0-9]", args.service), "service")
    check(re.fullmatch("[0-9a-f]{40}", args.revision), "revision")
    check(re.fullmatch("sha256:[0-9a-f]{64}", args.digest), "digest")

    def get(context, namespace, *resource):
        return json.loads(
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
        args.argo_context,
        "argocd",
        "applications.argoproj.io",
        "project-a-stg-" + args.service,
    )
    deployment = get(
        args.stg_context, "project-a-stg", "deployment", args.service + "-app"
    )
    pods = get(
        args.stg_context,
        "project-a-stg",
        "pods",
        "-l",
        "app.kubernetes.io/name=" + args.service,
    )
    print(verify(app, deployment, pods, args.service, args.revision, args.digest))


if __name__ == "__main__":
    main()
