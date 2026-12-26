"""Emit one narrow Argo and Kubernetes policy per registered service, never apply it."""

import re

import yaml
from scope import check, routes

RBAC = "rbac.authorization.k8s.io"
API = RBAC + "/v1"


def resource(api, kind, name, ns=None, **values):
    meta = {"name": name}
    if ns:
        meta["namespace"] = ns
    return dict(apiVersion=api, kind=kind, metadata=meta, **values)


def project(route, url):
    return resource(
        "argoproj.io/v1alpha1",
        "AppProject",
        route.application,
        "argocd",
        spec=dict(
            sourceRepos=[url],
            destinations=[dict(name=route.cluster, namespace=route.namespace)],
            clusterResourceWhitelist=[],
            namespaceResourceWhitelist=[
                dict(group="apps", kind="Deployment"),
                dict(group="", kind="Service"),
                dict(group="", kind="ConfigMap"),
            ],
        ),
    )


def pinned(key, digits):
    # Reject arbitrary Git revisions and paths even before the controller runs.
    return (
        '{{ if not (regexMatch "^[0-9a-f]{'
        + str(digits)
        + '}$" .'
        + key
        + ') }}{{ fail "invalid '
        + key
        + '" }}{{ end }}{{ .'
        + key
        + " }}"
    )


def applications(route, url):
    sync = {"syncOptions": ["FailOnSharedResource=true"]}
    if route.env == "stg":
        sync["automated"] = {"prune": False, "selfHeal": True}
    spec = dict(
        project=route.application,
        source=dict(
            repoURL=url,
            targetRevision=pinned("revision", 40),
            path=str(route.base / "snapshots") + "/" + pinned("snapshot", 64),
        ),
        destination=dict(name=route.cluster, namespace=route.namespace),
        syncPolicy=sync,
    )
    return resource(
        "argoproj.io/v1alpha1",
        "ApplicationSet",
        route.application,
        "argocd",
        spec=dict(
            goTemplate=True,
            goTemplateOptions=["missingkey=error"],
            generators=[
                dict(
                    git=dict(
                        repoURL=url,
                        revision="main",
                        files=[dict(path=str(route.base / "target.yaml"))],
                    )
                )
            ],
            syncPolicy=dict(
                preserveResourcesOnDeletion=True, applicationsSync="create-update"
            ),
            template=dict(metadata={"name": route.application}, spec=spec),
        ),
    )


def permissions(route):
    ns = route.namespace
    sync = ns + "-sync"
    reader = ns + "-read"
    gate = ns + "-inspect-gate"
    read = ["get", "list", "watch"]

    def rule(group, resources, write=False):
        return dict(
            apiGroups=[group],
            resources=resources,
            verbs=read + (["create", "update", "patch"] if write else []),
        )

    def binding(role, account, source_ns, cluster=False):
        kind = "ClusterRole" if cluster else "Role"
        return resource(
            API,
            kind + "Binding",
            role,
            None if cluster else ns,
            roleRef=dict(apiGroup=RBAC, kind=kind, name=role),
            subjects=[dict(kind="ServiceAccount", namespace=source_ns, name=account)],
        )

    return [
        resource(
            "v1", "ServiceAccount", sync, "argocd", automountServiceAccountToken=False
        ),
        resource(
            API,
            "Role",
            sync,
            ns,
            rules=[
                rule("apps", ["deployments"], True),
                rule("", ["configmaps", "services"], True),
                rule("apps", ["replicasets"]),
                rule("", ["pods"]),
            ],
        ),
        binding(sync, sync, "argocd"),
        resource(
            API,
            "ClusterRole",
            gate,
            rules=[
                dict(
                    apiGroups=["admissionregistration.k8s.io"],
                    resources=["validatingwebhookconfigurations"],
                    resourceNames=[route.gate],
                    verbs=["get"],
                )
            ],
        ),
        binding(gate, reader, "delivery-system", True),
        resource(
            "v1",
            "ServiceAccount",
            reader,
            "delivery-system",
            automountServiceAccountToken=False,
        ),
        resource(
            API,
            "Role",
            reader,
            ns,
            rules=[rule("apps", ["deployments"]), rule("", ["pods", "services"])],
        ),
        binding(reader, reader, "delivery-system"),
    ]


def generate(config, out):
    url = config["gitops"]
    check(
        re.fullmatch(
            r"https://[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)+[A-Za-z0-9_-][A-Za-z0-9._-]*",
            url,
        ),
        "HTTPS repository without credentials required",
    )
    targets = routes(config)
    check(out.resolve() == out.absolute(), "unsafe output path")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for env, route in targets.items():
        folder = out / env
        folder.mkdir()
        for filename, obj in [
            ("project", project(route, url)),
            ("applications", applications(route, url)),
        ]:
            (folder / (filename + ".yaml")).write_text(
                yaml.safe_dump(obj, sort_keys=False, width=200)
            )
    (out / "admission").mkdir()
    (out / "admission/rbac.yaml").write_text(
        yaml.safe_dump_all(permissions(targets["prd"]), sort_keys=False)
    )
