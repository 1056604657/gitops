"""Read only operator-managed routing. A job or release Issue cannot choose a target."""

import json
import re
from dataclasses import dataclass
from pathlib import Path


def check(ok, message):
    if not ok:
        raise ValueError(message)


def distinct(pairs):
    result = {}
    for key, value in pairs:
        check(
            isinstance(key, str) and key not in result,
            "invalid or duplicate configuration key",
        )
        result[key] = value
    return result


def strict_json(raw):
    def reject_constant(_):
        raise ValueError("invalid JSON number")

    return json.loads(raw, object_pairs_hook=distinct, parse_constant=reject_constant)


def identifier(value, length=63):
    check(
        isinstance(value, str)
        and 1 <= len(value) <= length
        and re.fullmatch("[a-z](?:[a-z0-9-]*[a-z0-9])?", value),
        "invalid routing identifier",
    )
    return value


@dataclass(frozen=True)
class Route:
    project: str
    service: str
    env: str
    cluster: str
    namespace: str

    def __post_init__(self):
        check(self.env in ("stg", "prd"), "environment")
        identifier(self.project, 30)
        identifier(self.service, 30)
        identifier(self.cluster)
        identifier(self.namespace, 48)
        check(
            not self.namespace.startswith("kube-")
            and self.namespace not in {"default", "argocd", "delivery-system"},
            "reserved namespace",
        )
        identifier(self.application)

    @property
    def application(self):
        return f"{self.project}-{self.env}-{self.service}"

    @property
    def base(self):
        return Path("projects") / self.project / self.service / self.env / self.cluster

    @property
    def gate(self):
        return self.namespace + "-gate"


def routes(config):
    entries = {}
    for key in ("clusters", "namespaces"):
        values = config[key]
        check(set(values) == {"stg", "prd"} and values["stg"] != values["prd"], key)
    for env in ("stg", "prd"):
        entries[env] = Route(
            config["project"],
            config["service"],
            env,
            config["clusters"][env],
            config["namespaces"][env],
        )
    check(
        config["argo_prd_user"]
        == "system:serviceaccount:argocd:" + entries["prd"].namespace + "-sync",
        "sync service account does not match registered PRD namespace",
    )
    return entries


def demo(service, env):
    # Only offline helpers use sample defaults. Delivery always requires routes(config).
    return Route("project-a", service, env, "cluster-a-" + env, "project-a-" + env)


def resolve(route, service, env):
    if route is None:
        return demo(service, env)
    check(route.service == service and route.env == env, "wrong service or environment")
    return route
