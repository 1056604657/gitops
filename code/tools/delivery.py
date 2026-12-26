"""One-service adapter for an isolated project-a GitOps lab."""

import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

from observe import verify
from registration import NAME, verify_registration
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
        check(
            self.service
            in ("java-api", "node-api", "python-api", "go-api", "frontend-web"),
            "demo only",
        )
        self.root = Path(folder).resolve() / "repo"
        cmd(
            "git",
            "clone",
            "-q",
            "--single-branch",
            "-b",
            "main",
            "--",
            config["gitops"],
            str(self.root),
        )
        git(self.root, "config", "user.name", "GitOps lab controller")
        git(self.root, "config", "user.email", "pilot@example.invalid")
        self.head = git(self.root, "rev-parse", "HEAD")

    def base(self, env):
        check(env in ("stg", "prd"), "environment")
        return Path("projects/project-a") / self.service / env / ("cluster-a-" + env)

    def pointer(self, env):
        path = self.root / self.base(env) / "target.yaml"
        check(path.resolve() == path, "target link")
        if not path.exists():
            return None
        obj = json.loads(path.read_text())
        check(
            set(obj) == {"revision", "snapshot"}
            and re.fullmatch("[a-f0-9]{64}", obj["snapshot"])
            and re.fullmatch("[a-f0-9]{40}", obj["revision"]),
            "pointer",
        )
        return obj

    def prepare(self, env, digest):
        return prepare(self.root, self.service, env, digest, self.c["registry"])

    def manifest(self, record):
        env = record["environment"]
        path = self.base(env) / "snapshots" / record["snapshot"]
        check(
            str(path) == record["path"] and record["service"] == self.service, "record"
        )
        data = build(self.root / path)
        check(
            validate(data, self.service, env, record["image"]) == record["snapshot"],
            "content drift",
        )
        return data

    def push(self, record, previous, guard, bind=True):
        env = record["environment"]
        base = self.base(env)
        check(self.pointer(env) == previous, "baseline changed")
        self.manifest(record)
        if bind:
            activate(self.root, record, previous)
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
        namespace = "argocd" if management else "project-a-" + env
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
        return json.loads(result) if result else None

    def app(self, env):
        return self.read(
            env, True, "applications.argoproj.io", f"project-a-{env}-{self.service}"
        )

    def mapping(self, app, record):
        env = record["environment"]
        spec = app["spec"]
        source = spec["source"]
        check(
            spec["project"] == "project-a-" + env
            and source["repoURL"] == self.c["gitops"]
            and not spec.get("sources")
            and source["path"] == record["path"]
            and source["targetRevision"] == record["revision"]
            and set(source) <= {"repoURL", "path", "targetRevision"},
            "Argo source",
        )
        check(
            spec["destination"]
            == {"name": "cluster-a-" + env, "namespace": "project-a-" + env},
            "Argo target",
        )
        if env == "prd":
            check(spec.get("syncPolicy", {}).get("automated") is None, "PRD auto-sync")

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
                with urllib.request.build_opener(RejectRedirect).open(
                    url + route, timeout=10
                ) as response:
                    check(
                        response.status == 200
                        and response.read(256).decode().strip() == expected,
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
            NAME,
            "-o",
            "json",
            timeout=12,
        )
        verify_registration(json.loads(raw), self.c)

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
                    "project-a-prd-" + self.service,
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
                    self.unchanged()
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
