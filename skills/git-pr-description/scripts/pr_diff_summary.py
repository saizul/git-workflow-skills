#!/usr/bin/env python3
"""Summarise a branch diff for a pull request: commits, files by area, size and review flags.

Compares <base>...<head> (merge-base diff, what a PR shows) or the staged changes, groups
files (source, tests, docs, ci, deps, migrations, config), and flags things reviewers
should know: debug statements, focused/skipped tests, conflict markers, new TODOs,
possible secrets (masked), lockfile without manifest, source without tests, large diffs.
--markdown prints a PR description draft. Read-only: runs only git log/diff/rev-parse.

Exit codes: 0 = ok, 1 = flags at or above --fail-on, 2 = git/usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from fnmatch import fnmatch

SEVERITY = {"info": 0, "low": 1, "medium": 2, "high": 3}
LOCKFILES = {
    "package-lock.json": "package.json",
    "npm-shrinkwrap.json": "package.json",
    "yarn.lock": "package.json",
    "pnpm-lock.yaml": "package.json",
    "bun.lockb": "package.json",
    "poetry.lock": "pyproject.toml",
    "uv.lock": "pyproject.toml",
    "Pipfile.lock": "Pipfile",
    "Cargo.lock": "Cargo.toml",
    "composer.lock": "composer.json",
    "Gemfile.lock": "Gemfile",
    "go.sum": "go.mod",
}
MANIFESTS = {
    "package.json",
    "pyproject.toml",
    "Pipfile",
    "Cargo.toml",
    "composer.json",
    "Gemfile",
    "go.mod",
    "requirements.txt",
    "setup.py",
    "setup.cfg",
    "build.gradle",
    "build.gradle.kts",
    "pom.xml",
}
CATEGORY_RULES = [
    ("migrations", ["*/migrations/*", "migrations/*", "*/migrate/*", "db/migrate/*", "*.sql", "*/alembic/versions/*"]),
    (
        "tests",
        [
            "test/*",
            "tests/*",
            "*/test/*",
            "*/tests/*",
            "*/__tests__/*",
            "spec/*",
            "*/spec/*",
            "test_*.py",
            "*/test_*.py",
            "*_test.py",
            "*_test.go",
            "*.test.*",
            "*.spec.*",
            "*Test.java",
            "*Tests.cs",
        ],
    ),
    (
        "ci",
        [".github/workflows/*", ".gitlab-ci.yml", ".circleci/*", "Jenkinsfile", "azure-pipelines.yml", ".buildkite/*"],
    ),
    ("docs", ["*.md", "*.mdx", "*.rst", "docs/*", "*/docs/*", "*.adoc", "LICENSE*", "CHANGELOG*"]),
    ("deps", [*LOCKFILES, *MANIFESTS, "requirements*.txt", "*/requirements*.txt"]),
    (
        "config",
        [
            "*.yml",
            "*.yaml",
            "*.toml",
            "*.ini",
            "*.cfg",
            "*.conf",
            "*.env.example",
            "Dockerfile",
            "*/Dockerfile",
            "*.dockerfile",
            "docker-compose*.yml",
            "compose*.yaml",
            "Makefile",
            ".*rc",
            "*.json",
            "*.tf",
        ],
    ),
]
ADDED_LINE_RULES = [
    ("medium", "debug.statement", re.compile(r"\bconsole\.log\(|\bdebugger;|\bbinding\.pry\b|\bbyebug\b"), "*"),
    ("medium", "debug.statement", re.compile(r"\bbreakpoint\(\)|\bpdb\.set_trace\(\)|\bipdb\.set_trace\(\)"), "*.py"),
    ("medium", "debug.statement", re.compile(r"\b(var_dump|dd|dump)\("), "*.php"),
    ("high", "test.focused", re.compile(r"\b(it|describe|test|context)\.only\(|\bf(it|describe)\("), "*"),
    ("low", "test.skipped", re.compile(r"\b(it|describe|test)\.skip\(|\bx(it|describe)\(|@pytest\.mark\.skip\b"), "*"),
    ("high", "conflict.marker", re.compile(r"^(<{7}|>{7})( |$)"), "*"),
    ("info", "todo.added", re.compile(r"\b(TODO|FIXME|XXX|HACK)\b"), "*"),
]
SECRET_RULES = [
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("stripe-live-key", re.compile(r"\b[rs]k_live_[A-Za-z0-9]{20,}")),
    ("private-key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    (
        "assigned-secret",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*['\"]([^'\"\s]{8,})['\"]"
        ),
    ),
]
PLACEHOLDER_RE = re.compile(r"(?i)(example|changeme|placeholder|dummy|your[_-]|xxx|\*\*\*|<|\$\{|\{\{|test|fake)")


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
    head = git_ok(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head
    for cand in ("origin/main", "origin/master", "main", "master", "trunk", "develop"):
        if git_ok(repo, "rev-parse", "--verify", "--quiet", cand + "^{commit}"):
            return cand
    return None


def categorize(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    for category, patterns in CATEGORY_RULES:
        for pat in patterns:
            if fnmatch(path, pat) or ("/" not in pat and fnmatch(name, pat)):
                return category
    return "source"


def mask(value: str) -> str:
    return f"{value[:4]}...({len(value)} chars)"


def parse_numstat(text: str) -> list[dict]:
    files = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added, deleted, path = parts[0], parts[1], "\t".join(parts[2:])
        old = None
        if " => " in path:  # rename: "dir/{a => b}.py" or "a.py => b.py"
            m = re.match(r"^(.*)\{(.*) => (.*)\}(.*)$", path)
            if m:
                old = (m.group(1) + m.group(2) + m.group(4)).replace("//", "/")
                path = (m.group(1) + m.group(3) + m.group(4)).replace("//", "/")
            else:
                old, path = path.split(" => ", 1)
        binary = added == "-"
        files.append(
            {
                "path": path,
                "old_path": old,
                "added": 0 if binary else int(added),
                "deleted": 0 if binary else int(deleted),
                "binary": binary,
                "category": categorize(path),
            }
        )
    return files


def parse_name_status(text: str) -> dict[str, str]:
    status = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            status[parts[-1]] = parts[0][0]
    return status


def scan_added_lines(diff: str) -> list[dict]:
    flags = []
    path = None
    lineno = 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
            continue
        if line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) if m else 0
            continue
        if path is None or not line.startswith("+"):
            continue
        text = line[1:]
        for severity, rule, rx, glob in ADDED_LINE_RULES:
            if glob != "*" and not fnmatch(path, glob):
                continue
            if rule in ("debug.statement", "test.focused") and categorize(path) == "docs":
                continue
            if rx.search(text):
                flags.append(
                    {"severity": severity, "rule": rule, "path": path, "line": lineno, "text": text.strip()[:120]}
                )
        for rule, rx in SECRET_RULES:
            m = rx.search(text)
            if not m:
                continue
            value = m.group(1) if m.groups() else m.group(0)
            if rule == "assigned-secret" and PLACEHOLDER_RE.search(value):
                continue
            flags.append(
                {
                    "severity": "high",
                    "rule": "secret.possible",
                    "path": path,
                    "line": lineno,
                    "text": f"{rule}: {mask(value)}",
                }
            )
        lineno += 1
    return flags


def file_flags(files: list[dict], status: dict[str, str], large_lines: int) -> list[dict]:
    flags = []
    names = {f["path"].rsplit("/", 1)[-1]: f for f in files}
    cats = {f["category"] for f in files}
    total = sum(f["added"] + f["deleted"] for f in files if f["category"] not in ("deps",))
    if total > large_lines:
        flags.append(
            {
                "severity": "medium",
                "rule": "size.large",
                "path": None,
                "line": None,
                "text": f"{total} changed lines (excluding lockfiles); consider splitting (threshold {large_lines})",
            }
        )
    if "source" in cats and "tests" not in cats:
        flags.append(
            {
                "severity": "low",
                "rule": "tests.missing",
                "path": None,
                "line": None,
                "text": "source files changed but no test files changed",
            }
        )
    for lock, manifest in LOCKFILES.items():
        if lock in names and manifest not in names:
            flags.append(
                {
                    "severity": "low",
                    "rule": "deps.lock_only",
                    "path": names[lock]["path"],
                    "line": None,
                    "text": f"{lock} changed without {manifest}: unintended upgrade or a merge artefact?",
                }
            )
    if "migrations" in cats:
        for f in files:
            if f["category"] == "migrations":
                flags.append(
                    {
                        "severity": "info",
                        "rule": "migration.present",
                        "path": f["path"],
                        "line": None,
                        "text": "database migration: describe rollout and rollback in the PR",
                    }
                )
    for f in files:
        if f["binary"] and status.get(f["path"]) == "A":
            flags.append(
                {
                    "severity": "info",
                    "rule": "binary.added",
                    "path": f["path"],
                    "line": None,
                    "text": "binary file added (consider Git LFS for large assets)",
                }
            )
        if f["category"] == "ci":
            flags.append(
                {
                    "severity": "info",
                    "rule": "ci.changed",
                    "path": f["path"],
                    "line": None,
                    "text": "CI/workflow file changed: review permissions and secrets usage",
                }
            )
    return flags


def summarize(repo: str, base: str | None, head: str, staged: bool, large_lines: int = 400) -> dict:
    if staged:
        spec: list[str] = ["--cached"]
        commits: list[dict] = []
        base_label = "staged"
    else:
        if not base:
            raise GitError("cannot find a base branch; pass --base (e.g. origin/main)")
        git(repo, "rev-parse", "--verify", "--quiet", base + "^{commit}")
        git(repo, "rev-parse", "--verify", "--quiet", head + "^{commit}")
        spec = [f"{base}...{head}"]
        base_label = base
        log = git(repo, "log", "--no-merges", "--reverse", "--format=%h%x1f%s%x1f%an", f"{base}..{head}")
        commits = []
        for line in log.splitlines():
            sha, subject, author = (line.split("\x1f") + ["", ""])[:3]
            commits.append({"sha": sha, "subject": subject, "author": author})
    numstat = git(repo, "diff", "--numstat", "-M", "--no-color", *spec)
    name_status = git(repo, "diff", "--name-status", "-M", "--no-color", *spec)
    patch = git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", *spec)
    files = parse_numstat(numstat)
    status = parse_name_status(name_status)
    for f in files:
        f["status"] = status.get(f["path"], "M")
    flags = file_flags(files, status, large_lines) + scan_added_lines(patch)
    flags.sort(key=lambda f: (-SEVERITY[f["severity"]], f["rule"], f["path"] or ""))
    by_cat: dict[str, list[str]] = {}
    for f in files:
        by_cat.setdefault(f["category"], []).append(f["path"])
    return {
        "base": base_label,
        "head": "index" if staged else head,
        "commits": commits,
        "files": files,
        "by_category": by_cat,
        "totals": {
            "files": len(files),
            "added": sum(f["added"] for f in files),
            "deleted": sum(f["deleted"] for f in files),
        },
        "flags": flags,
    }


def to_markdown(s: dict) -> str:
    out = ["## Summary", "", "<!-- One or two sentences: what changes and why. -->", ""]
    if s["commits"]:
        out += ["Commits:", ""] + [f"- {c['subject']}" for c in s["commits"]] + [""]
    out += ["## Changes", ""]
    order = ["source", "tests", "migrations", "deps", "config", "ci", "docs"]
    for cat in order:
        paths = s["by_category"].get(cat)
        if not paths:
            continue
        shown = ", ".join(f"`{p}`" for p in paths[:8])
        more = f" and {len(paths) - 8} more" if len(paths) > 8 else ""
        out.append(f"- **{cat}**: {shown}{more}")
    t = s["totals"]
    out += ["", f"{t['files']} files, +{t['added']} / -{t['deleted']} lines.", ""]
    out += ["## How to test", "", "1. <!-- exact commands or steps -->", ""]
    risks = [f for f in s["flags"] if f["rule"] in ("migration.present", "ci.changed", "deps.lock_only")]
    out += ["## Risk and rollout", ""]
    if risks:
        out += [f"- {f['text']} (`{f['path']}`)" for f in risks]
    else:
        out.append("- <!-- low / medium / high, and why; rollback plan -->")
    out += [
        "",
        "## Checklist",
        "",
        "- [ ] Tests added or updated",
        "- [ ] Docs / changelog updated if behaviour changed",
        "- [ ] No debug output, focused tests or secrets",
        "",
    ]
    return "\n".join(out)


def to_text(s: dict) -> str:
    t = s["totals"]
    out = [
        f"{s['base']}...{s['head']}: {len(s['commits'])} commit(s), {t['files']} files, +{t['added']} -{t['deleted']}"
    ]
    for c in s["commits"]:
        out.append(f"  {c['sha']} {c['subject']}")
    out.append("")
    for cat, paths in sorted(s["by_category"].items()):
        out.append(f"{cat} ({len(paths)}): " + ", ".join(paths[:10]) + (" ..." if len(paths) > 10 else ""))
    out.append("")
    if s["flags"]:
        out.append("Review flags:")
        for f in s["flags"]:
            where = f["path"] or ""
            if f["line"]:
                where += f":{f['line']}"
            out.append(f"  {f['severity'].upper():6} {f['rule']:18} {where}  {f['text']}")
    else:
        out.append("Review flags: none")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".", help="repository path (default: current directory)")
    p.add_argument("--base", help="base branch (default: origin/HEAD, then main/master)")
    p.add_argument("--head", default="HEAD", help="head revision (default HEAD)")
    p.add_argument("--staged", action="store_true", help="summarise staged changes instead of a branch")
    p.add_argument("--large", type=int, default=400, help="changed-lines threshold for size.large (default 400)")
    p.add_argument("--markdown", action="store_true", help="print a PR description draft")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--fail-on", choices=list(SEVERITY), default="high", help="exit 1 at this severity (default high)")
    args = p.parse_args(argv)
    try:
        base = None if args.staged else (args.base or default_base(args.repo))
        s = summarize(args.repo, base, args.head, args.staged, args.large)
    except (GitError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(s, indent=2))
    elif args.markdown:
        print(to_markdown(s))
    else:
        print(to_text(s))
    threshold = SEVERITY[args.fail_on]
    return 1 if any(SEVERITY[f["severity"]] >= threshold for f in s["flags"]) else 0


if __name__ == "__main__":
    sys.exit(main())
