"""Write a local target in an isolated, single-writer rehearsal repo. No git push."""

import json
import re
import subprocess
from pathlib import Path

from snapshot import build, check, compile_snapshot, validate


def git(root, *args):
    return subprocess.check_output(["git", "-C", root, *args], text=True).strip()


def commit_only(root, paths, message):
    git(root, "add", "--", *paths)
    staged = git(root, "diff", "--cached", "--name-only").splitlines()
    check(set(staged) == set(paths), "unexpected staged files")
    git(root, "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD")


def prepare(root, service, env, digest, registry="registry.example.invalid/project-a"):
    check(not git(root, "status", "--porcelain"), "unclean repository")
    record = compile_snapshot(root, service, env, digest, registry)
    path = record["path"]
    files = [path + "/" + f for f in ["kustomization.yaml", "resources.yaml"]]
    if git(root, "status", "--porcelain", "--", path):
        record["revision"] = commit_only(root, files, "snapshot " + service + " " + env)
    else:
        record["revision"] = git(root, "log", "-1", "--format=%H", "--", path)
    return record


def activate(root, record, previous):
    check(not git(root, "status", "--porcelain"), "unclean repository")
    env, name = record["environment"], record["service"]
    key, rev = record["snapshot"], record["revision"]
    check(
        env in ("stg", "prd") and re.fullmatch("[a-z][a-z0-9-]{0,28}[a-z0-9]", name),
        "scope",
    )
    check(
        re.fullmatch("[0-9a-f]{64}", key) and re.fullmatch("[0-9a-f]{40}", rev),
        "format",
    )
    base = Path("projects/project-a") / name / env / ("cluster-a-" + env)
    path = str(base / "snapshots" / key)
    check(record["path"] == path and (root / path).resolve() == root / path, "path")
    git(root, "merge-base", "--is-ancestor", rev, "HEAD")
    git(root, "diff", "--exit-code", rev, "HEAD", "--", path)
    check(
        validate(build(root / path), name, env, record["image"]) == key,
        "snapshot drift",
    )
    pointer = root / base / "target.yaml"
    check(not pointer.is_symlink(), "symlink")
    actual = json.loads(pointer.read_text()) if pointer.exists() else None
    check(previous == actual, "stale target")
    change = {"revision": rev, "snapshot": key}
    check(change != previous, "duplicate change")
    pointer.write_text(json.dumps(change, indent=2) + "\n")
    commit_only(root, [str(pointer.relative_to(root))], "activate " + name + " " + env)
    return change
