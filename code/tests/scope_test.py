"""Offline tests for installation and delivery across two isolated project profiles."""

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, "tools")
from delivery import Delivery
from init import init
from scope import routes, strict_json
from snapshot import build, compile_snapshot, validate
from target import activate, git

from bootstrap import applications, generate

DIGEST = "sha256:" + "d" * 64


def config(project="retail", name="billing-api"):
    envs = ("stg", "prd")
    return {
        "project": project,
        "service": name,
        "registry": "registry.lab.test:5000/tools_" + project,
        "clusters": {env: f"cloud-{project}-{env}" for env in envs},
        "contexts": {env: f"client-{project}-{env}" for env in envs},
        "namespaces": {env: f"{project}-{name}-{env}" for env in envs},
        "argo_prd_user": f"system:serviceaccount:argocd:{project}-{name}-prd-sync",
        "gitops": "https://git.lab.test/group/deployments.git",
    }


class Scope(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "gitops"
        shutil.copytree("components", self.root / "components")
        self.c = config()
        self.name = self.c["service"]
        self.r = routes(self.c)["prd"]
        init(self.name, False, self.c, self.root)

    def prepare(self):
        return compile_snapshot(
            self.root, self.name, "prd", DIGEST, self.c["registry"], self.r
        )

    def test_install(self):
        cfg = self.base / "service.json"
        cfg.write_text(json.dumps(config("factory", "status-web")))
        out = self.base / "profile"
        command = [
            sys.executable,
            str(Path("tools/init.py").resolve()),
            "--config",
            str(cfg),
            "--web",
            "--bootstrap-out",
            str(out),
        ]
        subprocess.run(command, cwd=self.root, check=True)
        route = routes(config("factory", "status-web"))["prd"]
        self.assertTrue(
            (self.root / route.base / "overlay/kustomization.yaml").exists()
        )
        self.assertFalse(any(self.root.rglob("target.yaml")))
        self.assertFalse(any(self.root.rglob("snapshots")))
        app = yaml.safe_load((out / "prd/applications.yaml").read_text())["spec"]
        self.assertEqual(
            app["generators"][0]["git"]["files"],
            [{"path": str(route.base / "target.yaml")}],
        )
        self.assertNotIn("automated", app["template"]["spec"]["syncPolicy"])
        self.assertIn("regexMatch", app["template"]["spec"]["source"]["targetRevision"])
        permit = yaml.safe_load((out / "prd/project.yaml").read_text())["spec"]
        self.assertEqual(
            permit["destinations"],
            [{"name": route.cluster, "namespace": route.namespace}],
        )
        self.assertEqual(permit["clusterResourceWhitelist"], [])
        self.assertNotIn("retail", (out / "admission/rbac.yaml").read_text())
        self.assertIn(route.gate, (out / "admission/rbac.yaml").read_text())
        self.assertRaises(FileExistsError, generate, self.c, out)

    def test_static_bootstrap_matches_generator(self):
        cfg = {
            "project": "project-a",
            "service": "go-api",
            "clusters": {"stg": "cluster-a-stg", "prd": "cluster-a-prd"},
            "namespaces": {"stg": "project-a-stg", "prd": "project-a-prd"},
            "argo_prd_user": "system:serviceaccount:argocd:project-a-prd-sync",
            "gitops": "https://gitlab.example.invalid/platform/gitops.git",
        }
        out = self.base / "profile"
        generate(cfg, out)
        files = list(out.rglob("*.yaml"))
        self.assertEqual(len(files), 5)
        for f in files:
            self.assertEqual(
                f.read_bytes(),
                (Path("bootstrap/cloud-a") / f.relative_to(out)).read_bytes(),
            )

    def test_reject_ambiguous_routes(self):
        for field, value in [
            ("project", "../outside"),
            ("service", "other/prd"),
            ("clusters", {"stg": "same", "prd": "same"}),
            ("namespaces", {"stg": "kube-system", "prd": self.r.namespace}),
            ("argo_prd_user", "system:serviceaccount:argocd:other-sync"),
        ]:
            self.assertRaises(ValueError, routes, {**self.c, field: value})
        self.assertRaises(
            ValueError,
            generate,
            {**self.c, "gitops": "https://user@host/repo.git"},
            self.base / "out",
        )

    def test_one_repository_two_projects(self):
        other = config("factory")
        init(self.name, True, other, self.root)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "test")
        git(self.root, "config", "user.email", "test@example.invalid")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "initial inputs")
        remote = self.base / "remote.git"
        git(self.root, "clone", "--bare", "-q", str(self.root), str(remote))
        first = Delivery({**self.c, "gitops": str(remote)}, self.base / "one")
        record = first.prepare("stg", DIGEST)
        first.push(record, None, lambda: None)
        second = Delivery({**other, "gitops": str(remote)}, self.base / "two")
        self.assertIsNone(second.pointer("stg"))
        self.assertRaises(ValueError, second.manifest, record)
        self.assertRaises(
            ValueError, activate, second.root, record, None, second.routes["stg"]
        )
        next_record = second.prepare("prd", DIGEST)
        second.push(next_record, None, lambda: None, False)
        self.assertIsNone(second.pointer("prd"))
        second.push(next_record, None, lambda: None)
        changed = git(remote, "diff", "--name-only", first.head, "main").splitlines()
        self.assertEqual(len(changed), 3)
        self.assertTrue(
            all(p.startswith(str(second.base("prd")) + "/") for p in changed)
        )

        # Service A's observation may outlast B's rollout. Writes remain strict.
        first.stable_target(record)
        self.assertRaises(ValueError, first.unchanged)
        pointer = second.root / first.base("stg") / "target.yaml"
        original = pointer.read_bytes()
        for content in (original + b" ", original):
            pointer.write_bytes(content)
            git(second.root, "commit", "-qam", "change A")
        git(second.root, "push", "-q", "origin", "main")
        self.assertRaises(ValueError, first.stable_target, record)

    def rollback_fixture(self):
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "test")
        git(self.root, "config", "user.email", "test@example.invalid")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "initial inputs")
        remote = self.base / "remote.git"
        git(self.root, "clone", "--bare", "-q", str(self.root), str(remote))
        d = Delivery({**self.c, "gitops": str(remote)}, self.base / "rollback")
        before = d.prepare("prd", DIGEST)
        d.push(before, None, lambda: None)
        failed = d.prepare("prd", "sha256:" + "e" * 64)
        d.push(failed, d.pointer("prd"), lambda: None)
        app = applications(self.r, str(remote))["spec"]["template"]
        app["metadata"]["namespace"] = "argocd"
        app["spec"]["source"].update(
            path=failed["path"], targetRevision=failed["revision"]
        )
        app["status"] = {
            "operationState": {"phase": "Failed"},
            "sync": {"revision": failed["revision"], "status": "OutOfSync"},
        }
        objects = {
            obj["kind"].lower(): obj for obj in yaml.safe_load_all(d.manifest(failed))
        }
        pods = []
        for record in (before, failed):
            deploy = next(
                obj
                for obj in yaml.safe_load_all(d.manifest(record))
                if obj["kind"] == "Deployment"
            )
            pod = deploy["spec"]["template"]
            pod["metadata"]["namespace"] = self.r.namespace
            pod["status"] = {
                "containerStatuses": [
                    {"imageID": record["image"], "ready": record == before}
                ]
            }
            pods.append(pod)
        d.read = lambda env, management, kind, name: objects[kind]
        d.app = lambda env: app
        d.pods = lambda env: {"items": pods}
        return remote, d, failed, before, app, objects, pods

    def test_rollback_changes_only_the_failed_pointer(self):
        remote, d, failed, before, app, objects, _ = self.rollback_fixture()
        pointer_commit = d.head
        # A change outside the frozen snapshots must not be re-rendered.
        overlay = d.root / self.r.base / "overlay/kustomization.yaml"
        overlay.write_text("invalid: []\n")
        git(d.root, "commit", "-qam", "next release inputs")
        git(d.root, "push", "-q", "origin", "main")
        d.head = git(d.root, "rev-parse", "HEAD")
        previous = d.head
        objects["service"]["spec"].update(
            clusterIP="10.0.0.1",
            clusterIPs=["10.0.0.1"],
            ipFamilies=["IPv4"],
            sessionAffinity="None",
        )
        objects["deployment"]["spec"]["template"]["spec"].update(restartPolicy="Always")
        calls = []
        d.rollback(failed, before, pointer_commit, lambda: calls.append("authorized"))
        self.assertEqual(calls, ["authorized"])
        self.assertEqual(d.head, git(remote, "rev-parse", "main"))
        self.assertEqual(
            git(remote, "diff", "--name-only", previous, "main"),
            str(self.r.base / "target.yaml"),
        )
        self.assertEqual(
            d.pointer("prd"), {k: before[k] for k in ("snapshot", "revision")}
        )
        self.assertRaises(ValueError, d.rollback_ready, failed, before, pointer_commit)
        self.assertFalse(app.get("operation"))

    def test_rollback_requires_matching_release_and_quiet_argo(self):
        _, d, failed, before, app, objects, pods = self.rollback_fixture()
        for candidate in (
            None,
            failed,
            {**before, "environment": "stg"},
            {**before, "path": failed["path"]},
            {**before, "image": failed["image"]},
            {**before, "revision": failed["revision"]},
        ):
            self.assertRaises(ValueError, d.rollback_ready, failed, candidate, d.head)
        self.assertRaises(
            ValueError, d.rollback_ready, failed, before, failed["revision"]
        )
        template = objects["deployment"]["spec"]["template"]["spec"]
        for field, key, value in [
            (app, "operation", {"sync": {}}),
            (app["status"], "operationState", {"phase": "Running"}),
            (app["status"]["sync"], "revision", "a" * 40),
            (app["spec"]["destination"], "namespace", "unrelated"),
            (objects["service"]["spec"], "type", "NodePort"),
            (template["containers"][0], "command", ["other"]),
            (pods[0]["status"]["containerStatuses"][0], "imageID", failed["image"]),
            (pods[0]["spec"]["containers"][0], "image", "unrelated"),
        ]:
            with self.subTest(key=key):
                saved = field.copy()
                field[key] = value
                self.assertRaises(ValueError, d.rollback_ready, failed, before, d.head)
                field.clear()
                field.update(saved)
        d.rollback_ready(failed, before, d.head)

    def test_rollback_rejects_intervening_pointer_changes(self):
        _, d, failed, before, *_ = self.rollback_fixture()
        original = d.head
        d.push(before, d.pointer("prd"), lambda: None)
        d.push(failed, d.pointer("prd"), lambda: None)
        self.assertRaisesRegex(
            ValueError, "stale rollback", d.rollback_ready, failed, before, original
        )
        d.rollback_ready(failed, before, d.head)

    def test_rollback_rechecks_guard_before_push(self):
        remote, d, failed, before, *_ = self.rollback_fixture()
        original = d.head

        def withdrawn():
            raise ValueError("withdrawn")

        self.assertRaisesRegex(
            ValueError, "withdrawn", d.rollback, failed, before, original, withdrawn
        )
        self.assertEqual(git(remote, "rev-parse", "main"), original)

    def test_stg_defaults(self):
        runner = Delivery.__new__(Delivery)
        runner.c = self.c
        runner.routes = routes(self.c)
        route = runner.routes["stg"]
        app = applications(route, self.c["gitops"])["spec"]["template"]
        app["metadata"]["namespace"] = "argocd"
        record = {
            "environment": "stg",
            "path": str(route.base / "snapshots" / ("a" * 64)),
            "revision": "1" * 40,
        }
        app["spec"]["source"].update(
            path=record["path"], targetRevision=record["revision"]
        )
        auto = app["spec"]["syncPolicy"]["automated"]
        del auto["prune"]
        runner.mapping(app, record)
        auto["prune"] = True
        self.assertRaises(ValueError, runner.mapping, app, record)

    def test_bootstrap_only_matches_inputs(self):
        cfg = self.base / "service.json"
        cfg.write_text(json.dumps(self.c))
        out = self.base / "bootstrap"
        command = [
            sys.executable,
            str(Path("tools/init.py").resolve()),
            "--config",
            str(cfg),
            "--bootstrap-only",
            "--bootstrap-out",
            str(out),
        ]
        subprocess.run(command, cwd=self.root, check=True)
        self.assertTrue((out / "prd/applications.yaml").is_file())
        self.assertFalse(any(self.root.rglob("target.yaml")))
        cfg.write_text(json.dumps(config("another")))
        bad = self.base / "wrong"
        result = subprocess.run(
            [*command[:-1], str(bad)], check=False, cwd=self.root, capture_output=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(bad.exists())

    def test_application_drift(self):
        runner = Delivery.__new__(Delivery)
        runner.c = self.c
        runner.routes = routes(self.c)
        app = applications(self.r, self.c["gitops"])["spec"]["template"]
        app["metadata"]["namespace"] = "argocd"
        record = {
            "environment": "prd",
            "path": str(self.r.base / "snapshots" / ("a" * 64)),
            "revision": "1" * 40,
        }
        app["spec"]["source"].update(
            path=record["path"], targetRevision=record["revision"]
        )
        runner.mapping(app, record)
        for field, value in [
            ("project", "factory"),
            ("destination", {"name": "other", "namespace": self.r.namespace}),
            ("ignoreDifferences", [{}]),
            ("syncPolicy", {"automated": {"selfHeal": True}}),
            ("sources", [{}]),
        ]:
            mod = copy.deepcopy(app)
            mod["spec"][field] = value
            self.assertRaises(ValueError, runner.mapping, mod, record)

    def test_cross_target_input(self):
        overlay = self.root / self.r.base / "overlay/kustomization.yaml"
        content = overlay.read_text()
        for source in ["../../../../elsewhere", "https://example.invalid/external"]:
            overlay.write_text(content.replace("../../../base", source))
            self.assertRaises(ValueError, self.prepare)
        overlay.write_text(content.replace(self.r.namespace, "other"))
        self.assertRaises(ValueError, self.prepare)
        overlay.write_text(content + "\nresources: [../../../base]\n")
        self.assertRaises(ValueError, self.prepare)
        self.assertRaises(ValueError, strict_json, '{"project":"a","project":"b"}')
        overlay.unlink()
        overlay.symlink_to(self.root / "components/workload/kustomization.yaml")
        self.assertRaises(ValueError, self.prepare)

    def test_config_retention(self):
        def current():
            record = self.prepare()
            return list(yaml.safe_load_all(build(self.root / record["path"])))

        first = current()
        config = next(o for o in first if o["kind"] == "ConfigMap")
        self.assertIs(config["immutable"], True)
        self.assertEqual(
            config["metadata"]["annotations"],
            {"argocd.argoproj.io/compare-options": "IgnoreExtraneous"},
        )
        overlay = self.root / self.r.base / "overlay/kustomization.yaml"
        overlay.write_text(overlay.read_text() + "      - feature=enabled\n")
        changed = current()
        newer = next(o for o in changed if o["kind"] == "ConfigMap")
        self.assertNotEqual(config["metadata"]["name"], newer["metadata"]["name"])
        deploy = next(o for o in changed if o["kind"] == "Deployment")
        self.assertEqual(
            deploy["spec"]["template"]["spec"]["containers"][0]["env"][0]["valueFrom"][
                "configMapKeyRef"
            ]["name"],
            newer["metadata"]["name"],
        )
        newer["metadata"]["annotations"]["argocd.argoproj.io/hook"] = "PreSync"
        self.assertRaises(
            ValueError,
            validate,
            yaml.safe_dump_all(changed),
            self.name,
            "prd",
            deploy["spec"]["template"]["spec"]["containers"][0]["image"],
            self.r,
        )

    def test_workload_policy(self):
        record = self.prepare()
        path = self.root / record["path"]
        objects = list(yaml.safe_load_all(build(path)))
        for mutate in [
            lambda p: p.update(hostNetwork=True),
            lambda p: p.update(volumes=[{"name": "tmp", "hostPath": {"path": "/tmp"}}]),
            lambda p: p["containers"][0]["securityContext"].update(privileged=True),
            lambda p: p["containers"][0].update(command=["unapproved"]),
            lambda p: p["containers"][0].update(
                envFrom=[{"secretRef": {"name": "unknown"}}]
            ),
            lambda p: p["containers"][0]["readinessProbe"]["httpGet"].update(
                host="elsewhere"
            ),
            lambda p: p["containers"][0]["securityContext"]["capabilities"].update(
                add=["NET_ADMIN"]
            ),
        ]:
            changed = copy.deepcopy(objects)
            deploy = next(o for o in changed if o["kind"] == "Deployment")
            mutate(deploy["spec"]["template"]["spec"])
            self.assertRaises(
                ValueError,
                validate,
                yaml.safe_dump_all(changed),
                self.name,
                "prd",
                record["image"],
                self.r,
            )
        (path / "kustomization.yaml").write_text("resources: [../../elsewhere]\n")
        self.assertRaises(ValueError, build, path)


if __name__ == "__main__":
    unittest.main()
