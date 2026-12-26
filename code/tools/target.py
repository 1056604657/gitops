"""Write a local target in an isolated, single-writer rehearsal repo. No git push."""

import json
import re
import subprocess

from scope import resolve, strict_json
from snapshot import build, check, compile_snapshot, validate


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", root, *args], text=True, timeout=90
    ).strip()


def commit_only(root, paths, message):
    git(root, "add", "--", *paths)
    staged = git(root, "diff", "--cached", "--name-only").splitlines()
    check(set(staged) == set(paths), "unexpected staged files")
    git(root, "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD")


def prepare(
    root,
    service,
    env,
    digest,
    registry="registry.example.invalid/project-a",
    route=None,
):
    check(not git(root, "status", "--porcelain"), "unclean repository")
    record = compile_snapshot(root, service, env, digest, registry, route)
    path = record["path"]
    files = [path + "/" + f for f in ["kustomization.yaml", "resources.yaml"]]
    if git(root, "status", "--porcelain", "--", path):
        record["revision"] = commit_only(root, files, "snapshot " + service + " " + env)
    else:
        record["revision"] = git(root, "log", "-1", "--format=%H", "--", path)
    return record


def activate(root, record, previous, route=None):
    check(not git(root, "status", "--porcelain"), "unclean repository")
    env, name = record["environment"], record["service"]
    key, rev = record["snapshot"], record["revision"]
    route = resolve(route, name, env)
    check(
        re.fullmatch("[0-9a-f]{64}", key) and re.fullmatch("[0-9a-f]{40}", rev),
        "format",
    )
    base = route.base
    path = str(base / "snapshots" / key)
    check(record["path"] == path and (root / path).resolve() == root / path, "path")
    git(root, "merge-base", "--is-ancestor", rev, "HEAD")
    git(root, "diff", "--exit-code", rev, "HEAD", "--", path)
    check(
        validate(build(root / path), name, env, record["image"], route) == key,
        "snapshot drift",
    )
    pointer = root / base / "target.yaml"
    check(not pointer.is_symlink(), "symlink")
    actual = strict_json(pointer.read_text()) if pointer.exists() else None
    check(previous == actual, "stale target")
    change = {"revision": rev, "snapshot": key}
    check(change != previous, "duplicate change")
    pointer.write_text(json.dumps(change, indent=2) + "\n")
    commit_only(root, [str(pointer.relative_to(root))], "activate " + name + " " + env)
    return change
