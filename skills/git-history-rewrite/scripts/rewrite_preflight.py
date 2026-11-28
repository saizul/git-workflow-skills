#!/usr/bin/env python3
"""Pre-flight check before rewriting history (rebase, amend, fixup/autosquash, reset).

Reports what a rewrite of <base>..HEAD would touch: current branch, upstream and
ahead/behind, commits already pushed to any remote, merge commits in the range, fixup!/
squash! commits, uncommitted changes, stashes and an in-progress merge/rebase/cherry-pick/
bisect. Ends with a verdict (ok / caution / stop) and a backup command. Read-only.

Exit codes: 0 = ok, 1 = caution or stop, 2 = git/usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from fnmatch import fnmatch

PROTECTED = ["main", "master", "develop", "trunk", "release/*", "production", "staging"]
OPERATIONS = [
    ("rebase-merge", "rebase", "git rebase --continue | --skip | --abort"),
    ("rebase-apply", "rebase/am", "git rebase --continue | --abort  (or git am --abort)"),
    ("MERGE_HEAD", "merge", "git merge --continue | --abort"),
    ("CHERRY_PICK_HEAD", "cherry-pick", "git cherry-pick --continue | --skip | --abort"),
    ("REVERT_HEAD", "revert", "git revert --continue | --abort"),
    ("BISECT_LOG", "bisect", "git bisect reset"),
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


def in_progress(repo: str) -> list[dict]:
    found = []
    for name, op, how in OPERATIONS:
        path = git_ok(repo, "rev-parse", "--git-path", name)
        if path:
            full = path if os.path.isabs(path) else os.path.join(repo, path)
            if os.path.exists(full):
                found.append({"operation": op, "resolve": how})
    return found


def resolve_base(repo: str, base: str | None, upstream: str | None) -> str | None:
    if base:
        return base
    if upstream:
        return upstream
    for cand in ("origin/HEAD", "origin/main", "origin/master", "main", "master"):
        if git_ok(repo, "rev-parse", "--verify", "--quiet", cand + "^{commit}"):
            return cand
    return None


def preflight(repo: str, base: str | None = None, protect: list[str] | None = None) -> dict:
    git(repo, "rev-parse", "--git-dir")
    protect = protect or PROTECTED
    branch = git_ok(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    head = git(repo, "rev-parse", "HEAD").strip()
    upstream = git_ok(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}") if branch else None
    base_ref = resolve_base(repo, base, upstream)
    if base_ref and not git_ok(repo, "rev-parse", "--verify", "--quiet", base_ref + "^{commit}"):
        raise GitError(f"base not found: {base_ref}")

    status = git(repo, "status", "--porcelain=v1", "--untracked-files=normal")
    modified = [ln for ln in status.splitlines() if ln and not ln.startswith("??")]
    untracked = [ln for ln in status.splitlines() if ln.startswith("??")]
    stashes = len((git_ok(repo, "stash", "list") or "").splitlines())
    ops = in_progress(repo)

    commits: list[dict] = []
    if base_ref:
        log = git(repo, "log", "--format=%H%x1f%h%x1f%P%x1f%s", f"{base_ref}..HEAD")
        unpushed = set((git_ok(repo, "rev-list", "HEAD", f"^{base_ref}", "--not", "--remotes") or "").split())
        for line in log.splitlines():
            full, short, parents, subject = (line.split("\x1f") + ["", "", ""])[:4]
            commits.append(
                {
                    "sha": short,
                    "subject": subject,
                    "merge": len(parents.split()) > 1,
                    "pushed": full not in unpushed,
                    "autosquash": bool(re.match(r"^(fixup|squash|amend)! ", subject)),
                }
            )
    ahead = behind = None
    if upstream:
        counts = git_ok(repo, "rev-list", "--left-right", "--count", f"{upstream}...HEAD")
        if counts:
            behind, ahead = (int(x) for x in counts.split())

    problems: list[dict] = []

    def add(level: str, text: str) -> None:
        problems.append({"level": level, "text": text})

    for op in ops:
        add("stop", f"a {op['operation']} is in progress: finish or abort it first ({op['resolve']})")
    if not branch:
        add("caution", "detached HEAD: create a branch first (git switch -c <name>) or the result is easy to lose")
    if modified:
        add("stop", f"{len(modified)} uncommitted change(s): commit or `git stash push -m 'before rewrite'` first")
    if branch and any(fnmatch(branch, p) for p in protect):
        add("stop", f"'{branch}' is a shared/protected branch: rewrite a feature branch instead, use git revert here")
    pushed = [c for c in commits if c["pushed"]]
    if pushed:
        add(
            "caution",
            f"{len(pushed)} of {len(commits)} commit(s) are already on a remote: rewriting needs "
            "`git push --force-with-lease` and breaks clones of anyone who pulled this branch",
        )
    if any(c["merge"] for c in commits):
        add("caution", "range contains merge commits: plain rebase drops them; use --rebase-merges or rebase on main")
    if behind:
        add("caution", f"branch is {behind} commit(s) behind {upstream}: someone else pushed; fetch and look first")
    if not base_ref:
        add("caution", "no base found (no upstream, origin/HEAD, main or master): pass --base")
    if untracked:
        add(
            "info",
            f"{len(untracked)} untracked file(s): not affected by rebase, but `git clean` or reset --hard can be",
        )
    if stashes:
        add("info", f"{stashes} stash entr(y/ies) exist; they are not touched")
    if any(c["autosquash"] for c in commits):
        add(
            "info",
            "fixup!/squash! commits found: `git rebase -i --autosquash " + (base_ref or "<base>") + "` folds them",
        )

    levels = {p["level"] for p in problems}
    verdict = "stop" if "stop" in levels else ("caution" if "caution" in levels else "ok")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = f"git branch backup/{(branch or 'detached').replace('/', '-')}-{stamp} {head[:12]}"
    return {
        "branch": branch,
        "head": head,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "base": base_ref,
        "commits": commits,
        "modified": len(modified),
        "untracked": len(untracked),
        "stashes": stashes,
        "in_progress": ops,
        "problems": problems,
        "verdict": verdict,
        "backup_command": backup,
        "undo_hint": f"git reset --hard {head[:12]}   # or: git reflog, then git reset --hard HEAD@{{n}}",
    }


def to_text(r: dict) -> str:
    out = [f"Branch: {r['branch'] or '(detached HEAD)'} at {r['head'][:12]}"]
    if r["upstream"]:
        out.append(f"Upstream: {r['upstream']}  ahead {r['ahead']}, behind {r['behind']}")
    out.append(f"Base: {r['base'] or '(none)'} - {len(r['commits'])} commit(s) would be rewritten")
    for c in r["commits"]:
        tags = []
        if c["pushed"]:
            tags.append("pushed")
        if c["merge"]:
            tags.append("merge")
        if c["autosquash"]:
            tags.append("autosquash")
        out.append(f"  {c['sha']} {c['subject']}" + (f"  [{', '.join(tags)}]" if tags else ""))
    out.append("")
    for p in r["problems"]:
        out.append(f"  {p['level'].upper():7} {p['text']}")
    out.append("")
    out.append(f"Verdict: {r['verdict'].upper()}")
    out.append(f"Backup first: {r['backup_command']}")
    out.append(f"Undo later:   {r['undo_hint']}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".", help="repository path (default: current directory)")
    p.add_argument("--base", help="rewrite range is <base>..HEAD (default: upstream, origin/HEAD, main, master)")
    p.add_argument("--protect", action="append", default=[], help="extra protected branch glob (repeatable)")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    try:
        r = preflight(args.repo, args.base, PROTECTED + args.protect)
    except GitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if args.json else to_text(r))
    return 0 if r["verdict"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
