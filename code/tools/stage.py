"""Build the two Git commits for a lab STG update. Never pushes, never edits PRD."""

import argparse
import json
from pathlib import Path

from snapshot import check
from target import activate, git, prepare


def stage(root, service, digest, expected_head):
    check(
        git(root, "rev-parse", "--show-toplevel") == str(root),
        "run at internal gitops root",
    )
    check(
        git(root, "rev-parse", "HEAD") == expected_head,
        "branch advanced, recheck baseline",
    )
    record = prepare(root, service, "stg", digest)
    pointer = root / record["path"]
    pointer = pointer.parents[1] / "target.yaml"
    check(not pointer.is_symlink(), "invalid pointer")
    prior = json.loads(pointer.read_text()) if pointer.exists() else None
    if prior and prior["snapshot"] == record["snapshot"]:
        return {"result": "already desired", "target": prior}
    return {"result": "local commits only", "target": activate(root, record, prior)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service")
    parser.add_argument("digest")
    parser.add_argument("expected_head")
    args = parser.parse_args()
    print(json.dumps(stage(Path.cwd(), args.service, args.digest, args.expected_head)))
