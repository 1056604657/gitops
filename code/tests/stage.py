import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "tools")
from snapshot import check
from stage import stage
from target import git

with tempfile.TemporaryDirectory() as work:
    root = Path(work).resolve()
    for folder in ("components", "projects"):
        shutil.copytree(
            folder,
            root / folder,
            ignore=shutil.ignore_patterns("snapshots", "target.yaml"),
        )
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "local")
    git(root, "config", "user.email", "local@example.invalid")
    git(root, "config", "commit.gpgSign", "false")
    git(root, "add", ".")
    git(root, "commit", "-qm", "initial")
    start = git(root, "rev-parse", "HEAD")
    result = stage(root, "go-api", "sha256:" + "d" * 64, start)
    head = git(root, "rev-parse", "HEAD")
    changed = git(root, "diff", "--name-only", start, head).splitlines()
    check(
        len(changed) == 3
        and all(f.startswith("projects/project-a/go-api/stg/") for f in changed),
        "scope",
    )
    check(result["target"]["revision"] == git(root, "rev-parse", "HEAD^"), "pin")
    check(
        stage(root, "go-api", "sha256:" + "d" * 64, head)["result"]
        == "already desired",
        "duplicate",
    )
    try:
        stage(root, "go-api", "sha256:" + "e" * 64, start)
    except ValueError:
        pass
    else:
        raise RuntimeError("stale update")
    check(head == git(root, "rev-parse", "HEAD"), "unexpected write")
    print("STG only, pinned revision, duplicate and stale head checks passed")
