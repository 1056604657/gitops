"""Scope each delivery worker to one registered service in a shared GitOps repository."""

import re
import subprocess
import time
import urllib.request
from pathlib import Path

from observe import verify
from registration import verify_registration
from scope import routes, strict_json
from snapshot import build, check, validate
from target import activate, git, prepare


def cmd(*args, timeout=45):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


class RejectRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Delivery:
    def __init__(self, config, folder):
        self.c = config
        self.service = config["service"]
        self.routes = routes(config)
        check(config["contexts"]["stg"] != config["contexts"]["prd"], "same context")
        self.root = Path(folder).resolve() / "repo"
        cmd(
            "git",
            "-c",
            "http.followRedirects=false",
            "clone",
            "--no-recurse-submodules",
            "-q",
            "--single-branch",
            "-b",
            "main",
            "--",
            config["gitops"],
            str(self.root),
        )
        git(self.root, "config", "http.followRedirects", "false")
        git(self.root, "config", "user.name", "GitOps controller")
        git(self.root, "config", "user.email", "pilot@example.invalid")
        self.head = git(self.root, "rev-parse", "HEAD")

    def base(self, env):
        check(env in ("stg", "prd"), "environment")
        return self.routes[env].base

    def pointer(self, env):
        path = self.root / self.base(env) / "target.yaml"
        check(path.resolve() == path, "target link")
        if not path.exists():
            return None
        obj = strict_json(path.read_text())
        check(
            set(obj) == {"revision", "snapshot"}
            and re.fullmatch("[a-f0-9]{64}", obj["snapshot"])
            and re.fullmatch("[a-f0-9]{40}", obj["revision"]),
            "pointer",
        )
        return obj

    def prepare(self, env, digest):
        return prepare(
            self.root, self.service, env, digest, self.c["registry"], self.routes[env]
        )

    def manifest(self, record):
        env = record["environment"]
        check(
            re.fullmatch("[0-9a-f]{64}", record["snapshot"])
            and re.fullmatch("[0-9a-f]{40}", record["revision"]),
            "invalid snapshot identifiers",
        )
        check(
            record["image"].startswith(self.c["registry"] + "/" + self.service + "@"),
            "wrong repository",
        )
        path = self.base(env) / "snapshots" / record["snapshot"]
        check(
            str(path) == record["path"] and record["service"] == self.service, "record"
        )
        # Both current and pinned trees must contain these same self-contained files.
        git(self.root, "merge-base", "--is-ancestor", record["revision"], "HEAD")
        git(
            self.root,
            "diff",
            "--exit-code",
            record["revision"],
            "HEAD",
            "--",
            str(path),
        )
        data = build(self.root / path)
        check(
            validate(data, self.service, env, record["image"], self.routes[env])
            == record["snapshot"],
            "content drift",
        )
        return data

    def push(self, record, previous, guard, bind=True):
        env = record["environment"]
        base = self.base(env)
        check(self.pointer(env) == previous, "baseline changed")
        self.manifest(record)
        if bind:
            activate(self.root, record, previous, self.routes[env])
        paths = set(
            git(self.root, "diff", "--name-only", self.head, "HEAD").splitlines()
        )
        expected = {str(base / "target.yaml")} if bind else set()
        files = {
            str(base / "snapshots" / record["snapshot"] / f)
            for f in ("resources.yaml", "kustomization.yaml")
        }
        check(paths == expected or paths == expected | files, "cross-target diff")
        if not paths:
            return
        remote = git(
            self.root, "ls-remote", "--exit-code", "origin", "refs/heads/main"
        ).split()[0]
        check(remote == self.head, "remote advanced")
        guard()
        # A concurrent push is rejected as a non-fast-forward. Never force.
        cmd(
            "git",
            "-C",
            str(self.root),
            "push",
            "origin",
            "HEAD:refs/heads/main",
            timeout=90,
        )
        self.head = git(self.root, "rev-parse", "HEAD")
        check(
            git(self.root, "ls-remote", "origin", "refs/heads/main").split()[0]
            == self.head,
            "push uncertain",
        )

    def read(self, env, management, *resource):
        context = self.c["management" if management else "contexts"][env]
        namespace = "argocd" if management else self.routes[env].namespace
        result = cmd(
            "kubectl",
            "--context",
            context,
            "-n",
            namespace,
            "get",
            *resource,
            "--ignore-not-found=true",
            "-o",
            "json",
        )
        return strict_json(result) if result else None

    def app(self, env):
        return self.read(
            env, True, "applications.argoproj.io", self.routes[env].application
        )

    def mapping(self, app, record):
        env = record["environment"]
        route = self.routes[env]
        check(
            app["metadata"]["name"] == route.application
            and app["metadata"]["namespace"] == "argocd"
            and not app["metadata"].get("deletionTimestamp"),
            "Argo application",
        )
        spec = app["spec"]
        source = spec["source"]
        check(
            spec["project"] == route.application
            and source["repoURL"] == self.c["gitops"]
            and not spec.get("sources")
            and source["path"] == record["path"]
            and source["targetRevision"] == record["revision"]
            and set(source) <= {"repoURL", "path", "targetRevision"},
            "Argo source",
        )
        check(
            spec["destination"]
            == {"name": route.cluster, "namespace": route.namespace},
            "Argo target",
        )
        policy = spec["syncPolicy"]
        expected_policy = {"syncOptions": ["FailOnSharedResource=true"]}
        if env == "stg":
            # Argo's Go serializer can omit false boolean fields.
            auto = policy["automated"]
            check(
                set(auto) <= {"selfHeal", "prune"}
                and auto.get("selfHeal") is True
                and auto.get("prune", False) is False,
                "unexpected STG automation",
            )
            expected_policy["automated"] = auto
        check(
            policy == expected_policy and not spec.get("ignoreDifferences"),
            "unexpected Argo sync policy",
        )

    def pods(self, env):
        return self.read(
            env, False, "pods", "-l", "app.kubernetes.io/name=" + self.service
        )

    def baseline(self, previous):
        deployment = self.read("prd", False, "deployment", self.service + "-app")
        app = self.app("prd")
        if previous is None:
            check(
                not deployment
                and not app
                and not self.pods("prd")["items"]
                and not self.read("prd", False, "service", self.service + "-http"),
                "not an empty target",
            )
            return None
        path = str(self.base("prd") / "snapshots" / previous["snapshot"])
        image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
        record = dict(
            previous, service=self.service, environment="prd", path=path, image=image
        )
        self.manifest(record)
        self.confirm(record)
        return record

    def confirm(self, record, sha=None):
        env = record["environment"]
        app = self.app(env)
        check(app is not None, "application missing")
        self.mapping(app, record)
        deployment = self.read(env, False, "deployment", self.service + "-app")
        check(
            deployment["metadata"]["namespace"] == self.routes[env].namespace
            and deployment["metadata"]["name"] == self.service + "-app",
            "unexpected workload",
        )
        digest = record["image"].split("@")[1]
        verify(
            app,
            deployment,
            self.pods(env),
            self.service,
            record["revision"],
            digest,
            self.c["registry"],
        )
        if sha:
            url = self.c["smoke"][env]
            check(url.startswith("https://"), "smoke URL")
            for route, expected in [("/healthz", "ok"), ("/version", sha)]:
                with urllib.request.build_opener(
                    urllib.request.ProxyHandler({}), RejectRedirect
                ).open(url + route, timeout=10) as response:
                    check(
                        response.status == 200
                        and response.read(len(expected) + 3)
                        in {
                            expected.encode(),
                            (expected + "\n").encode(),
                            (expected + "\r\n").encode(),
                        },
                        "probe",
                    )

    def unchanged(self):
        check(
            git(
                self.root, "ls-remote", "--exit-code", "origin", "refs/heads/main"
            ).split()[0]
            == self.head,
            "remote changed before confirmation",
        )

    def admission_ready(self):
        raw = cmd(
            "kubectl",
            "--context",
            self.c["contexts"]["prd"],
            "get",
            "validatingwebhookconfiguration.admissionregistration.k8s.io",
            self.routes["prd"].gate,
            "-o",
            "json",
            timeout=12,
        )
        verify_registration(strict_json(raw), self.c)

    def stable_target(self, record):
        # Observation alone can span other services' independent pushes. Verify
        # every intervening commit, not just the tip (also reject change-revert).
        env = record["environment"]
        check(
            self.pointer(env) == {key: record[key] for key in ("revision", "snapshot")},
            "unexpected target",
        )

        def tip():
            return git(
                self.root, "ls-remote", "--exit-code", "origin", "refs/heads/main"
            ).split()[0]

        remote = tip()
        if remote == self.head:
            return
        check(re.fullmatch("[a-f0-9]{40}", remote), "invalid remote revision")
        cmd(
            "git",
            "-C",
            str(self.root),
            "fetch",
            "--no-tags",
            "--no-recurse-submodules",
            "--no-write-fetch-head",
            "origin",
            "refs/heads/main",
            timeout=90,
        )
        git(self.root, "merge-base", "--is-ancestor", self.head, remote)
        changes = git(
            self.root,
            "rev-list",
            "--full-history",
            "-1",
            self.head + ".." + remote,
            "--",
            str(self.base(env)),
        )
        check(not changes and tip() == remote, "target changed during observation")

    def sync(self, record, guard):
        check(record["environment"] == "prd", "explicit PRD sync only")
        until = time.monotonic() + 180
        while time.monotonic() < until:
            app = self.app("prd")
            if app and app["spec"]["source"]["targetRevision"] == record["revision"]:
                self.mapping(app, record)
                check(not app.get("operation"), "pending sync")
                self.unchanged()
                guard()
                # No override, arbitrary revision or prune flag.
                cmd(
                    "argocd",
                    "app",
                    "sync",
                    self.routes["prd"].application,
                    "--server",
                    self.c["argo_server"],
                    "--async",
                    "--retry-limit",
                    "0",
                )
                return
            time.sleep(3)
        raise TimeoutError("ApplicationSet did not select snapshot")

    def observe(self, record, sha):
        end = time.monotonic() + 420
        stable = None
        while time.monotonic() < end:
            try:
                self.confirm(record, sha)
                if stable is None:
                    stable = time.monotonic()
                if time.monotonic() - stable >= self.c["observe_seconds"]:
                    self.stable_target(record)
                    return
            except (
                ValueError,
                KeyError,
                TypeError,
                OSError,
                subprocess.SubprocessError,
            ):
                if stable is not None:
                    raise
            time.sleep(5)
        raise TimeoutError("rollout unknown")
