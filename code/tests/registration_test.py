import copy
import hashlib
import subprocess
import sys
import unittest

sys.path.insert(0, "tools")
from registration import registration, verify_registration


class Registration(unittest.TestCase):
    def test_drift(self):
        ca = subprocess.run(
            [
                "openssl",
                "req",
                "-config",
                "/dev/null",
                "-x509",
                "-nodes",
                "-newkey",
                "rsa:2048",
                "-days",
                "1",
                "-subj",
                "/CN=local-test",
                "-addext",
                "basicConstraints=critical,CA:TRUE",
                "-keyout",
                "/dev/null",
            ],
            check=True,
            capture_output=True,
        ).stdout
        c = dict(
            project="project-a",
            service="go-api",
            clusters={"stg": "cluster-a-stg", "prd": "cluster-a-prd"},
            namespaces={"stg": "project-a-stg", "prd": "project-a-prd"},
            argo_prd_user="system:serviceaccount:argocd:project-a-prd-sync",
            admission_url="https://gate.lab.test/validate",
            admission_ca_sha256=hashlib.sha256(ca).hexdigest(),
        )
        obj = registration(c["admission_url"], ca)
        verify_registration(obj, c)
        for field, changed in dict(
            failurePolicy="Ignore",
            namespaceSelector={},
            matchConditions=[],
            rules=[],
            objectSelector={"matchLabels": {"opt-in": "yes"}},
        ).items():
            mod = copy.deepcopy(obj)
            mod["webhooks"][0][field] = changed
            self.assertRaises(ValueError, verify_registration, mod, c)
        self.assertRaises(
            ValueError, verify_registration, obj, dict(c, admission_ca_sha256="0" * 64)
        )
        self.assertRaises(
            ValueError,
            verify_registration,
            obj,
            dict(c, admission_url="https://other.lab.test/validate"),
        )
        self.assertRaises(
            ValueError, registration, "http://insecure.lab.test/validate", ca
        )

    def test_rbac(self):
        from pathlib import Path

        import yaml

        sa, role, binding, reader, inspect, viewer, readonly, link = yaml.safe_load_all(
            Path("bootstrap/cloud-a/admission/rbac.yaml").read_text()
        )
        self.assertFalse(sa["automountServiceAccountToken"])
        self.assertEqual(role["metadata"]["namespace"], "project-a-prd")
        self.assertEqual(binding["subjects"][0]["name"], sa["metadata"]["name"])
        writes = set()
        for rule in role["rules"]:
            self.assertFalse(
                set(rule["verbs"]) & {"delete", "deletecollection", "*", "impersonate"}
            )
            if set(rule["verbs"]) & {"create", "update", "patch"}:
                writes.update(rule["resources"])
        self.assertEqual(writes, {"configmaps", "services", "deployments"})
        self.assertEqual(reader["rules"][0]["verbs"], ["get"])
        self.assertEqual(reader["rules"][0]["resourceNames"], ["project-a-prd-gate"])
        self.assertEqual(inspect["roleRef"]["name"], reader["metadata"]["name"])
        self.assertEqual(viewer["metadata"]["name"], inspect["subjects"][0]["name"])
        self.assertEqual(link["subjects"], inspect["subjects"])
        self.assertTrue(
            all(set(r["verbs"]) == {"get", "list", "watch"} for r in readonly["rules"])
        )


if __name__ == "__main__":
    unittest.main()
