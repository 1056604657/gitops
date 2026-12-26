import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from observe import verify


class Observation(unittest.TestCase):
    def test_running_digest(self):
        digest = "sha256:" + "a" * 64
        image = "registry.example.invalid/project-a/go-api@" + digest
        spec = {"containers": [{"image": image}]}
        deploy = {
            "metadata": {"generation": 2},
            "spec": {"template": {"spec": spec}, "replicas": 1},
            "status": {
                "observedGeneration": 2,
                "replicas": 1,
                "availableReplicas": 1,
                "updatedReplicas": 1,
                "readyReplicas": 1,
            },
        }
        container = {"ready": True, "imageID": image}
        pods = {
            "items": [
                {
                    "metadata": {},
                    "spec": spec,
                    "status": {"containerStatuses": [container]},
                }
            ]
        }
        app = {
            "status": {
                "sync": {"status": "Synced", "revision": "b" * 40},
                "health": {"status": "Healthy"},
            }
        }
        params = app, deploy, pods, "go-api", "b" * 40, digest
        self.assertIn("matches", verify(*params))
        container["imageID"] = "old"
        self.assertRaises(ValueError, verify, *params)


if __name__ == "__main__":
    unittest.main()
