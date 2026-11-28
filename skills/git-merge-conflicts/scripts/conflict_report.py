#!/usr/bin/env python3
"""Report merge conflicts: the operation in progress, what ours/theirs mean, and every hunk.

In a repository it detects the merge/rebase/cherry-pick/revert/stash-pop in progress,
explains which side "ours" and "theirs" are for that operation, lists unmerged paths with
their conflict type (both modified, added by both, deleted by us/them), counts conflict
hunks per file, spots lockfiles and binaries that should be regenerated or picked whole,
and flags malformed markers. --check scans files (or the staged files) for leftover
conflict markers, for a pre-commit hook or CI. Read-only.

Exit codes: 0 = no conflicts/markers, 1 = conflicts or markers found, 2 = git/usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

START = re.compile(r"^<{7}(?: (.*))?$")
BASE = re.compile(r"^\|{7}(?: (.*))?$")
MID = re.compile(r"^={7}$")
END = re.compile(r"^>{7}(?: (.*))?$")
LOCKFILES = {
    "package-lock.json": "npm install",
    "npm-shrinkwrap.json": "npm install",
    "yarn.lock": "yarn install",
    "pnpm-lock.yaml": "pnpm install",
    "poetry.lock": "poetry lock --no-update",
    "uv.lock": "uv lock",
    "Pipfile.lock": "pipenv lock",
    "Cargo.lock": "cargo generate-lockfile (or cargo build)",
    "composer.lock": "composer update --lock",
    "Gemfile.lock": "bundle install",
    "go.sum": "go mod tidy",
}
STAGE_TYPES = {
    (1, 2, 3): "both modified",
    (2, 3): "both added",
    (1, 3): "deleted by us",
    (1, 2): "deleted by them",
    (2,): "added by us",
    (3,): "added by them",
    (1,): "deleted by both",
}
SIDES = {
    "merge": ("your current branch (HEAD)", "the branch being merged in (MERGE_HEAD)"),
    "rebase": ("the branch you are rebasing onto (upstream)", "your commit being replayed"),
    "cherry-pick": ("your current branch (HEAD)", "the commit being cherry-picked"),
    "revert": ("your current branch (HEAD)", "the inverse of the commit being reverted"),
    "stash": ("your working tree / HEAD", "the stash being applied"),
    "unknown": ("HEAD (stage 2)", "the incoming change (stage 3)"),
}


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


def _exists(repo: str, name: str) -> bool:
    path = git_ok(repo, "rev-parse", "--git-path", name)
    if not path:
        return False
    return os.path.exists(path if os.path.isabs(path) else os.path.join(repo, path))


def detect_operation(repo: str) -> dict:
    if _exists(repo, "rebase-merge") or _exists(repo, "rebase-apply"):
        op = "rebase"
        onto = None
        for name in ("rebase-merge/onto", "rebase-apply/onto"):
            p = git_ok(repo, "rev-parse", "--git-path", name)
            if p:
                full = p if os.path.isabs(p) else os.path.join(repo, p)
                if os.path.exists(full):
                    with open(full, encoding="utf-8") as fh:
                        onto = fh.read().strip()[:12]
        info = {"operation": op, "onto": onto}
        info.update({"continue": "git rebase --continue", "abort": "git rebase --abort", "skip": "git rebase --skip"})
    elif _exists(repo, "MERGE_HEAD"):
        info = {"operation": "merge", "continue": "git merge --continue (or git commit)", "abort": "git merge --abort"}
    elif _exists(repo, "CHERRY_PICK_HEAD"):
        info = {
            "operation": "cherry-pick",
            "continue": "git cherry-pick --continue",
            "abort": "git cherry-pick --abort",
            "skip": "git cherry-pick --skip",
        }
    elif _exists(repo, "REVERT_HEAD"):
        info = {"operation": "revert", "continue": "git revert --continue", "abort": "git revert --abort"}
    else:
        info = {
            "operation": "unknown",
            "continue": "git add <files> (then commit if needed)",
            "abort": "git checkout -m <file> recreates the conflict; git stash pop conflicts keep the stash",
        }
    ours, theirs = SIDES[info["operation"]]
    info["ours"], info["theirs"] = ours, theirs
    return info


def scan_text(text: str) -> dict:
    """Count conflict hunks and find malformed marker sequences."""
    hunks = []
    problems = []
    state = None
    current: dict = {}
    for i, line in enumerate(text.splitlines(), start=1):
        if START.match(line):
            if state is not None:
                problems.append(f"line {i}: '<<<<<<<' inside an open conflict")
            state = "ours"
            current = {"start": i, "ours_label": START.match(line).group(1), "ours": 0, "theirs": 0, "base": None}
        elif state is None:
            if END.match(line):
                problems.append(f"line {i}: '>>>>>>>' without '<<<<<<<'")
        elif BASE.match(line) and state == "ours":
            state = "base"
            current["base"] = 0
        elif MID.match(line) and state in ("ours", "base"):
            state = "theirs"
        elif END.match(line) and state == "theirs":
            current["end"] = i
            current["theirs_label"] = END.match(line).group(1)
            hunks.append(current)
            state = None
        elif END.match(line):
            problems.append(f"line {i}: '>>>>>>>' before '======='")
            state = None
        elif state == "ours":
            current["ours"] += 1
        elif state == "base":
            current["base"] += 1
        elif state == "theirs":
            current["theirs"] += 1
    if state is not None:
        problems.append(f"line {current['start']}: conflict opened here is never closed")
    return {"hunks": hunks, "problems": problems}


def read_file(path: str) -> tuple[str | None, bool]:
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return None, False
    if b"\x00" in data[:8000]:
        return None, True
    return data.decode("utf-8", errors="replace"), False


def unmerged(repo: str) -> dict[str, tuple]:
    out = git(repo, "ls-files", "-u", "-z")
    stages: dict[str, set] = {}
    for rec in out.split("\x00"):
        if not rec:
            continue
        meta, _, path = rec.partition("\t")
        stages.setdefault(path, set()).add(int(meta.split()[2]))
    return {p: tuple(sorted(s)) for p, s in stages.items()}


def report(repo: str) -> dict:
    git(repo, "rev-parse", "--git-dir")
    top = git(repo, "rev-parse", "--show-toplevel").strip()
    op = detect_operation(repo)
    files = []
    for path, stages in sorted(unmerged(repo).items()):
        kind = STAGE_TYPES.get(stages, "conflict")
        text, binary = read_file(os.path.join(top, path))
        scan = scan_text(text) if text is not None else {"hunks": [], "problems": []}
        name = path.rsplit("/", 1)[-1]
        advice = ""
        if name in LOCKFILES:
            advice = f"lockfile: take one side, then regenerate with `{LOCKFILES[name]}`"
        elif binary:
            advice = "binary: pick a side with `git checkout --ours|--theirs -- <file>`"
        elif kind.startswith("deleted"):
            advice = "decide keep (`git add <file>`) or delete (`git rm <file>`)"
        files.append(
            {
                "path": path,
                "type": kind,
                "binary": binary,
                "hunks": len(scan["hunks"]),
                "diff3": any(h["base"] is not None for h in scan["hunks"]),
                "lines": sum(h["ours"] + h["theirs"] for h in scan["hunks"]),
                "problems": scan["problems"],
                "advice": advice,
                "hunk_detail": scan["hunks"],
            }
        )
    style = git_ok(repo, "config", "merge.conflictStyle") or "merge"
    return {"operation": op, "conflict_style": style, "files": files}


def check_markers(paths: list[str]) -> list[dict]:
    found = []
    for path in paths:
        text, binary = read_file(path)
        if text is None or binary:
            continue
        scan = scan_text(text)
        if scan["hunks"] or scan["problems"]:
            found.append({"path": path, "hunks": len(scan["hunks"]), "problems": scan["problems"]})
            continue
        for i, line in enumerate(text.splitlines(), start=1):
            if START.match(line) or END.match(line):
                found.append({"path": path, "hunks": 0, "problems": [f"line {i}: stray conflict marker"]})
                break
    return found


def staged_files(repo: str) -> list[str]:
    top = git(repo, "rev-parse", "--show-toplevel").strip()
    out = git(repo, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    return [os.path.join(top, p) for p in out.split("\x00") if p]


def to_text(r: dict) -> str:
    op = r["operation"]
    out = [f"Operation: {op['operation']}" + (f" (onto {op['onto']})" if op.get("onto") else "")]
    out.append(f"  ours   = {op['ours']}")
    out.append(f"  theirs = {op['theirs']}")
    out.append(f"  continue: {op['continue']}   abort: {op['abort']}")
    out.append(f"Conflict style: {r['conflict_style']} (diff3/zdiff3 also shows the common base)")
    out.append("")
    if not r["files"]:
        out.append("No unmerged paths.")
    for f in r["files"]:
        extra = " binary" if f["binary"] else f" {f['hunks']} hunk(s), {f['lines']} lines"
        out.append(f"  {f['type']:16} {f['path']}{extra}")
        if f["advice"]:
            out.append(f"      -> {f['advice']}")
        for prob in f["problems"]:
            out.append(f"      ! {prob}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("paths", nargs="*", help="with --check: files to scan (default: staged files)")
    p.add_argument("--repo", default=".", help="repository path (default: current directory)")
    p.add_argument("--check", action="store_true", help="only scan for leftover conflict markers")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    try:
        if args.check:
            paths = args.paths or staged_files(args.repo)
            found = check_markers(paths)
            if args.json:
                print(json.dumps({"files_with_markers": found}, indent=2))
            elif found:
                for f in found:
                    print(f"{f['path']}: {f['hunks']} conflict hunk(s) " + "; ".join(f["problems"]))
                print("Conflict markers found: resolve them before committing.")
            return 1 if found else 0
        r = report(args.repo)
    except GitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(r, indent=2))
    else:
        print(to_text(r))
    return 1 if r["files"] else 0


if __name__ == "__main__":
    sys.exit(main())
