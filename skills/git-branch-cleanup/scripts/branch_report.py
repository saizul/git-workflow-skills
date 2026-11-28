#!/usr/bin/env python3
"""Report local (and optionally remote) branches that are merged, gone upstream or stale.

Dry run only: prints the git commands to delete branches but never runs them. Branches
are classified as:
  merged        fully merged into the base (safe: git branch -d)
  patch-merged  every commit has an equivalent patch in base (rebased / cherry-picked;
                needs -D, verify first)
  gone          upstream branch was deleted on the remote (often merged via squash)
  stale         no commit for --stale-days and not merged
  keep          everything else
Protected names (main, master, develop, release/*, ...), the current branch and
branches checked out in other worktrees are never suggested for deletion.

Exit codes: 0 = ok, 1 = candidates found and --fail-if-any, 2 = git/usage error.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from fnmatch import fnmatch

DEFAULT_PROTECT = [
    "main",
    "master",
    "develop",
    "dev",
    "trunk",
    "staging",
    "production",
    "prod",
    "release/*",
    "hotfix/*",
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


def git_ok(repo: str, *args: str) -> str | None:
    try:
        return git(repo, *args).strip()
    except GitError:
        return None


def default_base(repo: str) -> str | None:
    for cand in ("main", "master", "trunk", "develop"):
        if git_ok(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{cand}"):
            return cand
    head = git_ok(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    return head or None


def worktree_branches(repo: str) -> set[str]:
    out = git_ok(repo, "worktree", "list", "--porcelain") or ""
    return {
        line.split(" ", 1)[1].replace("refs/heads/", "", 1) for line in out.splitlines() if line.startswith("branch ")
    }


def is_protected(name: str, patterns: list[str]) -> bool:
    return any(fnmatch(name, p) for p in patterns)


def list_refs(repo: str, namespace: str) -> list[dict]:
    fmt = "%00".join(
        [
            "%(refname:short)",
            "%(objectname:short)",
            "%(committerdate:unix)",
            "%(upstream:short)",
            "%(upstream:track)",
            "%(subject)",
        ]
    )
    out = git(repo, "for-each-ref", f"--format={fmt}", namespace)
    refs = []
    for line in out.splitlines():
        parts = (line.split("\x00") + [""] * 6)[:6]
        name, sha, date, upstream, track, subject = parts
        if namespace.startswith("refs/remotes") and (name.endswith("/HEAD") or "/" not in name):
            continue
        refs.append(
            {
                "name": name,
                "sha": sha,
                "last_commit": int(date or 0),
                "upstream": upstream or None,
                "gone": track.strip() == "[gone]",
                "subject": subject,
            }
        )
    return refs


def ahead_behind(repo: str, base: str, ref: str) -> tuple[int, int]:
    out = git_ok(repo, "rev-list", "--left-right", "--count", f"{base}...{ref}") or "0\t0"
    behind, ahead = (int(x) for x in out.split())
    return ahead, behind


def patch_merged(repo: str, base: str, ref: str) -> bool:
    out = git_ok(repo, "cherry", base, ref)
    if out is None:
        return False
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return bool(lines) and all(ln.startswith("-") for ln in lines)


def classify(repo: str, base: str, refs: list[dict], protect: list[str], stale_days: int, now: float, remote: bool):
    current = None if remote else git_ok(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    in_worktrees = set() if remote else worktree_branches(repo)
    base_short = base.split("/", 1)[1] if remote and "/" in base else base
    results = []
    for ref in refs:
        name = ref["name"]
        short = name.split("/", 1)[1] if remote else name
        ahead, behind = ahead_behind(repo, base, name)
        age_days = int((now - ref["last_commit"]) // 86400) if ref["last_commit"] else None
        item = {**ref, "ahead": ahead, "behind": behind, "age_days": age_days, "reason": ""}
        if short == base_short or name == base or is_protected(short, protect):
            item["status"], item["reason"] = "protected", "protected name"
        elif name == current:
            item["status"], item["reason"] = "current", "checked out here"
        elif name in in_worktrees:
            item["status"], item["reason"] = "worktree", "checked out in another worktree"
        elif ahead == 0:
            item["status"], item["reason"] = "merged", f"fully merged into {base}"
        elif patch_merged(repo, base, name):
            item["status"], item["reason"] = "patch-merged", f"all {ahead} commit(s) already in {base} as patches"
        elif ref["gone"]:
            item["status"], item["reason"] = "gone", f"upstream {ref['upstream']} deleted; {ahead} unmerged commit(s)"
        elif age_days is not None and age_days >= stale_days:
            item["status"], item["reason"] = "stale", f"last commit {age_days} days ago; {ahead} unmerged commit(s)"
        else:
            item["status"], item["reason"] = "keep", f"{ahead} unmerged commit(s), active"
        results.append(item)
    order = {
        "merged": 0,
        "patch-merged": 1,
        "gone": 2,
        "stale": 3,
        "keep": 4,
        "current": 5,
        "worktree": 6,
        "protected": 7,
    }
    results.sort(key=lambda r: (order[r["status"]], r["name"]))
    return results


def commands(local: list[dict], remote: list[dict]) -> list[str]:
    cmds = []
    merged = [r["name"] for r in local if r["status"] == "merged"]
    if merged:
        cmds.append("# fully merged: safe, git refuses if not merged")
        cmds.append("git branch -d " + " ".join(merged))
    for r in local:
        if r["status"] in ("patch-merged", "gone", "stale"):
            cmds.append(f"# {r['name']}: {r['reason']} - review first: git log --oneline {r['name']} --not <base>")
            cmds.append(f"# git tag archive/{r['name']} {r['name']} && git branch -D {r['name']}")
    by_remote: dict[str, list[str]] = {}
    for r in remote:
        if r["status"] == "merged":
            rem, _, short = r["name"].partition("/")
            by_remote.setdefault(rem, []).append(short)
    for rem, names in sorted(by_remote.items()):
        cmds.append(f"# merged branches on {rem} (affects everyone, confirm with the team)")
        cmds.append(f"git push {rem} --delete " + " ".join(names))
    if any(r["gone"] for r in local) or remote:
        cmds.insert(0, "git fetch --prune   # refresh remote-tracking branches first")
    return cmds


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".", help="repository path (default: current directory)")
    p.add_argument("--base", help="branch to compare against (default: main/master/trunk/develop, then origin/HEAD)")
    p.add_argument("--stale-days", type=int, default=90, help="unmerged and older than this = stale (default 90)")
    p.add_argument("--protect", action="append", default=[], help="extra protected branch glob (repeatable)")
    p.add_argument("--remote", action="store_true", help="also report remote-tracking branches (refs/remotes)")
    p.add_argument("--remote-base", help="remote base for --remote (default origin/<base>)")
    p.add_argument("--fail-if-any", action="store_true", help="exit 1 when there are deletion candidates")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    protect = DEFAULT_PROTECT + args.protect
    now = time.time()
    try:
        git(args.repo, "rev-parse", "--git-dir")
        base = args.base or default_base(args.repo)
        if not base or not git_ok(args.repo, "rev-parse", "--verify", "--quiet", base + "^{commit}"):
            raise GitError(f"base branch not found: {base or '(none)'}; pass --base")
        local = classify(args.repo, base, list_refs(args.repo, "refs/heads"), protect, args.stale_days, now, False)
        remote: list[dict] = []
        if args.remote:
            rbase = args.remote_base or (base if "/" in base else f"origin/{base}")
            if not git_ok(args.repo, "rev-parse", "--verify", "--quiet", rbase + "^{commit}"):
                raise GitError(f"remote base not found: {rbase}; pass --remote-base")
            remote = classify(
                args.repo, rbase, list_refs(args.repo, "refs/remotes"), protect, args.stale_days, now, True
            )
    except GitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    cmds = commands(local, remote)
    candidates = [r for r in local + remote if r["status"] in ("merged", "patch-merged", "gone", "stale")]
    if args.json:
        print(json.dumps({"base": base, "local": local, "remote": remote, "commands": cmds}, indent=2))
    else:
        print(f"Base: {base}   (dry run - nothing was deleted)")
        for title, rows in (("Local branches", local), ("Remote-tracking branches", remote)):
            if not rows:
                continue
            print(f"\n{title}:")
            for r in rows:
                age = f"{r['age_days']}d" if r["age_days"] is not None else "?"
                print(f"  {r['status']:12} {r['name']:40} {age:>6}  +{r['ahead']}/-{r['behind']}  {r['reason']}")
        if cmds:
            print("\nSuggested commands (review, then run yourself):")
            for c in cmds:
                print(f"  {c}")
        else:
            print("\nNothing to clean up.")
    return 1 if (args.fail_if_any and candidates) else 0


if __name__ == "__main__":
    sys.exit(main())
