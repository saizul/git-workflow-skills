#!/usr/bin/env python3
"""List the largest files ever committed to a repository, including deleted ones.

Runs `git rev-list --objects --all` | `git cat-file --batch-check` (or reads that output
from --input) and reports blobs at or above --min-mb with their path, size, whether the
path still exists in HEAD, and the total size of history. Use it to find what bloats a
clone before migrating to Git LFS or rewriting history. Read-only.

Exit codes: 0 = nothing above --fail-mb, 1 = blobs at or above --fail-mb, 2 = git/usage error.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

MB = 1024 * 1024


class GitError(RuntimeError):
    pass


def git(repo: str, *args: str, stdin: str | None = None) -> str:
    r = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        input=stdin,
        check=False,
    )
    if r.returncode != 0:
        raise GitError(r.stderr.strip() or f"git {' '.join(args)} failed")
    return r.stdout


def parse_batch_check(text: str) -> list[dict]:
    """Parse lines of '%(objecttype) %(objectname) %(objectsize) %(rest)'."""
    blobs: dict[str, dict] = {}
    for line in text.splitlines():
        parts = line.split(" ", 3)
        if len(parts) < 3 or parts[0] != "blob":
            continue
        sha, size = parts[1], int(parts[2])
        path = parts[3] if len(parts) > 3 else ""
        entry = blobs.setdefault(sha, {"sha": sha, "size": size, "paths": []})
        if path and path not in entry["paths"]:
            entry["paths"].append(path)
    return list(blobs.values())


def collect(repo: str, rev: list[str]) -> list[dict]:
    objects = git(repo, "rev-list", "--objects", *(rev or ["--all"]))
    batch = git(repo, "cat-file", "--batch-check=%(objecttype) %(objectname) %(objectsize) %(rest)", stdin=objects)
    return parse_batch_check(batch)


def head_paths(repo: str) -> set[str]:
    try:
        return set(git(repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines())
    except GitError:
        return set()


def human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{n} B"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".", help="repository path (default: current directory)")
    p.add_argument("--input", help="read cat-file --batch-check output from this file ('-' = stdin)")
    p.add_argument("--rev", action="append", default=[], help="revisions to walk (default --all)")
    p.add_argument("--min-mb", type=float, default=1.0, help="report blobs at or above this size (default 1)")
    p.add_argument("--fail-mb", type=float, default=None, help="exit 1 if any blob is at or above this size")
    p.add_argument("--top", type=int, default=25, help="show at most this many blobs (default 25)")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    try:
        if args.input:
            if args.input == "-":
                text = sys.stdin.read()
            else:
                with open(args.input, encoding="utf-8") as fh:
                    text = fh.read()
            blobs = parse_batch_check(text)
            in_head: set[str] = set()
        else:
            blobs = collect(args.repo, args.rev)
            in_head = head_paths(args.repo)
    except (GitError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    total = sum(b["size"] for b in blobs)
    big = sorted((b for b in blobs if b["size"] >= args.min_mb * MB), key=lambda b: -b["size"])
    for b in big:
        b["in_head"] = any(path in in_head for path in b["paths"]) if not args.input else None
        b["size_human"] = human(b["size"])
    shown = big[: args.top]
    if args.json:
        print(json.dumps({"total_blob_bytes": total, "blob_count": len(blobs), "large": shown}, indent=2))
    else:
        print(f"{len(blobs)} blobs, {human(total)} uncompressed in history; {len(big)} at or above {args.min_mb} MB")
        for b in shown:
            state = "" if b["in_head"] is None else ("in HEAD" if b["in_head"] else "deleted, history only")
            print(f"  {b['size_human']:>10}  {b['sha'][:10]}  {', '.join(b['paths']) or '?'}  {state}")
        if big:
            print("\nNext: Git LFS for files you still need, filter-repo for history-only bloat (see the skill).")
    if args.fail_mb is not None and any(b["size"] >= args.fail_mb * MB for b in blobs):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
