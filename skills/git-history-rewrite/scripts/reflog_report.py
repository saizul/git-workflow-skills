#!/usr/bin/env python3
"""Find restore points in the reflog to undo a rebase, reset, amend, merge or pull.

Lists recent reflog entries of HEAD (or a branch) and marks the entry just before each
history-changing operation as a restore point, with the exact command to go back to it.
--dangling also lists unreachable commits (lost stashes, commits from deleted branches)
via git fsck. Read-only: it only prints commands.

Exit codes: 0 = ok, 2 = git/usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

OPERATIONS = [
    (re.compile(r"^rebase( -i| \(interactive\))? \(start\)|^rebase: checkout"), "rebase"),
    (re.compile(r"^pull[^(]*: |^pull.*\(start\)"), "pull"),
    (re.compile(r"^reset: moving to"), "reset"),
    (re.compile(r"^commit \(amend\)"), "amend"),
    (re.compile(r"^merge "), "merge"),
    (re.compile(r"^cherry-pick"), "cherry-pick"),
    (re.compile(r"^revert"), "revert"),
    (re.compile(r"^commit \(merge\)"), "merge"),
    (re.compile(r"^branch: Reset to"), "branch-reset"),
]


class GitError(RuntimeError):
    pass


def git(repo: str, *args: str) -> str:
    r = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if r.returncode != 0:
        raise GitError(r.stderr.strip() or f"git {' '.join(args)} failed")
    return r.stdout


def operation_of(action: str) -> str | None:
    for rx, name in OPERATIONS:
        if rx.search(action):
            return name
    return None


def parse_reflog(text: str) -> list[dict]:
    entries = []
    for line in text.splitlines():
        parts = line.split("\x1f")
        if len(parts) < 5:
            continue
        sha, selector, action, date, subject = parts[:5]
        entries.append(
            {
                "sha": sha[:12],
                "selector": selector,
                "action": action,
                "date": date,
                "subject": subject,
                "operation": operation_of(action),
            }
        )
    return entries


def restore_points(entries: list[dict]) -> list[dict]:
    """For each operation, the entry right after it (older) is the state before it."""
    points = []
    for i, e in enumerate(entries):
        op = e["operation"]
        if op is None or i + 1 >= len(entries):
            continue
        before = entries[i + 1]
        points.append(
            {
                "operation": op,
                "at": e["selector"],
                "action": e["action"],
                "restore_to": before["selector"],
                "restore_sha": before["sha"],
                "restore_subject": before["subject"],
                "date": e["date"],
                "command": f"git reset --hard {before['sha']}   # = {before['selector']}",
            }
        )
    return points


def dangling_commits(repo: str, limit: int) -> list[dict]:
    out = git(repo, "fsck", "--no-reflogs", "--unreachable", "--no-progress")
    shas = [ln.split()[2] for ln in out.splitlines() if ln.startswith("unreachable commit ")]
    result = []
    for sha in shas[: limit * 3]:
        info = git(repo, "show", "-s", "--format=%h%x1f%ci%x1f%s", sha).strip().split("\x1f")
        if len(info) == 3:
            result.append({"sha": info[0], "date": info[1], "subject": info[2]})
    result.sort(key=lambda d: d["date"], reverse=True)
    return result[:limit]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".", help="repository path (default: current directory)")
    p.add_argument("--ref", default="HEAD", help="reflog to read: HEAD (default) or a branch name")
    p.add_argument("--limit", type=int, default=30, help="number of reflog entries (default 30)")
    p.add_argument("--grep", help="only entries whose action or subject contains this text (case-insensitive)")
    p.add_argument("--dangling", action="store_true", help="also list unreachable commits (git fsck)")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    try:
        git(args.repo, "rev-parse", "--git-dir")
        text = git(
            args.repo,
            "reflog",
            "show",
            f"-n{args.limit}",
            "--date=iso",
            "--format=%H%x1f%gd%x1f%gs%x1f%cd%x1f%s",
            args.ref,
            "--",
        )
        entries = parse_reflog(text)
        points = restore_points(entries)
        dangling = dangling_commits(args.repo, 20) if args.dangling else []
    except GitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.grep:
        needle = args.grep.lower()
        entries = [e for e in entries if needle in e["action"].lower() or needle in e["subject"].lower()]
    if args.json:
        print(
            json.dumps({"ref": args.ref, "entries": entries, "restore_points": points, "dangling": dangling}, indent=2)
        )
        return 0
    print(f"Reflog of {args.ref} (newest first):")
    for e in entries:
        mark = f"  <- {e['operation']}" if e["operation"] else ""
        print(f"  {e['selector']:14} {e['sha']}  {e['action'][:70]}{mark}")
    if points:
        print("\nRestore points (state just before each operation):")
        for pt in points:
            print(
                f"  before {pt['operation']} at {pt['at']} ({pt['date']}): {pt['restore_sha']} {pt['restore_subject']}"
            )
            print(f"      {pt['command']}")
    else:
        print("\nNo rebase/reset/amend/merge found in these entries; raise --limit.")
    if dangling:
        print("\nUnreachable commits (not on any branch or reflog):")
        for d in dangling:
            print(f"  {d['sha']} {d['date']} {d['subject']}   -> git branch rescue/{d['sha']} {d['sha']}")
    print("\nBefore resetting: commit or stash uncommitted work; reset --hard discards it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
