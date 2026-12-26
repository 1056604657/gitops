"""Generate or compare the exact VWC for the registered PRD namespace (K8s 1.30+)."""

import argparse
import base64
import hashlib
import json
import re
import ssl
from pathlib import Path

from scope import check, demo, routes, strict_json


def registration(url, ca, route=None):
    if route is None:
        route = demo("go-api", "prd")
    check(route.env == "prd", "PRD gate only")
    check(
        re.fullmatch(r"https://[a-z0-9][a-z0-9.-]+(:[0-9]{1,5})?/validate", url),
        "internal HTTPS gateway required",
    )
    check(
        not url.split("/")[2].split(":")[0].endswith(".invalid"), "replace gateway host"
    )
    # Dedicated PEM CA certificate, never a private key or an OS trust bundle.
    check(
        re.fullmatch(
            rb"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*",
            ca,
        ),
        "one PEM certificate required",
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    before = ctx.cert_store_stats()["x509_ca"]
    ctx.load_verify_locations(cadata=ca.decode("ascii"))
    check(ctx.cert_store_stats()["x509_ca"] == before + 1, "CA certificate required")

    def rule(group, resources):
        return dict(
            apiGroups=[group],
            apiVersions=["v1"],
            operations=["CREATE", "UPDATE", "DELETE"],
            resources=resources,
            scope="Namespaced",
        )

    # Only Kubernetes' own controllers may maintain child objects outside a release.
    # If the distribution uses other usernames, stop and review the mapping.
    conditions = [
        (
            "system-ca",
            "!(request.resource.resource == 'configmaps' && request.name == 'kube-root-ca.crt' && request.userInfo.username == 'system:serviceaccount:kube-system:root-ca-cert-publisher')",
        ),
        (
            "replica-controller",
            "!(request.resource.resource == 'pods' && (!has(request.subResource) || request.subResource == '') && request.userInfo.username == 'system:serviceaccount:kube-system:replicaset-controller')",
        ),
        (
            "deployment-controller",
            "!(request.resource.resource == 'replicasets' && request.userInfo.username == 'system:serviceaccount:kube-system:deployment-controller')",
        ),
        (
            "revision",
            "!(request.resource.resource == 'deployments' && request.operation == 'UPDATE' && (!has(request.subResource) || request.subResource == '') && request.userInfo.username == 'system:serviceaccount:kube-system:deployment-controller' && object.spec == oldObject.spec)",
        ),
        (
            "child-gc",
            "!((request.resource.resource == 'pods' || request.resource.resource == 'replicasets') && request.operation == 'DELETE' && request.userInfo.username in ['system:serviceaccount:kube-system:generic-garbage-collector','system:serviceaccount:kube-system:pod-garbage-collector','system:serviceaccount:kube-system:taint-eviction-controller'])",
        ),
    ]
    webhook = dict(
        name="gate." + route.namespace + ".delivery.internal",
        admissionReviewVersions=["v1"],
        sideEffects="None",
        failurePolicy="Fail",
        matchPolicy="Equivalent",
        timeoutSeconds=20,
        clientConfig=dict(url=url, caBundle=base64.b64encode(ca).decode()),
        namespaceSelector={
            "matchLabels": {"kubernetes.io/metadata.name": route.namespace}
        },
        objectSelector={},
        matchConditions=[dict(name=k, expression=v) for k, v in conditions],
        rules=[
            rule(
                "apps",
                [
                    "deployments",
                    "deployments/scale",
                    "replicasets",
                    "replicasets/scale",
                    "statefulsets",
                    "daemonsets",
                ],
            ),
            rule(
                "",
                [
                    "pods",
                    "pods/ephemeralcontainers",
                    "pods/resize",
                    "replicationcontrollers",
                    "configmaps",
                    "services",
                ],
            ),
            rule("batch", ["jobs", "cronjobs"]),
        ],
    )
    return dict(
        apiVersion="admissionregistration.k8s.io/v1",
        kind="ValidatingWebhookConfiguration",
        metadata={"name": route.gate},
        webhooks=[webhook],
    )


def verify_registration(obj, config):
    ca = base64.b64decode(obj["webhooks"][0]["clientConfig"]["caBundle"], validate=True)
    check(
        hashlib.sha256(ca).hexdigest() == config["admission_ca_sha256"],
        "untrusted webhook CA",
    )
    route = routes(config)["prd"]
    expected = registration(config["admission_url"], ca, route)
    check(
        obj["metadata"]["name"] == route.gate
        and not obj["metadata"].get("deletionTimestamp"),
        "missing or terminating gate",
    )
    for field in ("kind", "apiVersion", "webhooks"):
        check(obj[field] == expected[field], "admission policy drift")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--url", help="offline example project only")
    group.add_argument("--config", type=Path, help="trusted service.json")
    parser.add_argument("--ca", type=Path, required=True)
    args = parser.parse_args()
    cfg = strict_json(args.config.read_text()) if args.config else None
    if args.config:
        result = registration(
            cfg["admission_url"], args.ca.read_bytes(), routes(cfg)["prd"]
        )
        verify_registration(result, cfg)
    else:
        result = registration(args.url, args.ca.read_bytes())
    print(json.dumps(result, indent=2))
