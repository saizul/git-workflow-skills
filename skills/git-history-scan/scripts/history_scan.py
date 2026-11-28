#!/usr/bin/env python3
"""Scan git history (git log -p) for committed secrets and sensitive files. Values are masked.

Reads `git log -p` output from a file or stdin, or runs git log itself on a repository
(all branches and tags by default). Only added lines are scanned, so each finding is the
commit that introduced the value. Detects cloud and SaaS tokens, private keys, JWTs,
credentials in URLs, password/secret assignments and sensitive file names (.env, id_rsa,
*.pem, *.p12, credentials.json ...). Secrets are reported by rule, commit, path and line
with a masked preview and a short fingerprint - never in full. Read-only, offline.

Exit codes: 0 = nothing found, 1 = findings, 2 = git/usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from fnmatch import fnmatch

RULES = [
    ("aws-access-key-id", "high", re.compile(r"\b((?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16})\b")),
    (
        "aws-secret-access-key",
        "high",
        re.compile(r"(?i)aws.{0,20}?(?:secret|sk).{0,20}?['\"=:\s]([A-Za-z0-9/+]{40})(?![A-Za-z0-9/+])"),
    ),
    ("github-token", "high", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,255})\b")),
    ("github-fine-grained-pat", "high", re.compile(r"\b(github_pat_[A-Za-z0-9_]{50,255})\b")),
    ("gitlab-token", "high", re.compile(r"\b(glpat-[A-Za-z0-9_-]{20,})\b")),
    ("slack-token", "high", re.compile(r"\b(xox[abposr]-[A-Za-z0-9-]{10,})\b")),
    (
        "slack-webhook",
        "medium",
        re.compile(r"(https://hooks\.slack\.com/services/T[A-Za-z0-9]+/B[A-Za-z0-9]+/[A-Za-z0-9]+)"),
    ),
    ("stripe-secret-key", "high", re.compile(r"\b((?:sk|rk)_live_[A-Za-z0-9]{20,})\b")),
    ("google-api-key", "high", re.compile(r"\b(AIza[0-9A-Za-z_-]{35})\b")),
    ("openai-api-key", "high", re.compile(r"\b(sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}T3BlbkFJ[A-Za-z0-9_-]{20,})\b")),
    ("anthropic-api-key", "high", re.compile(r"\b(sk-ant-[a-z0-9]+-[A-Za-z0-9_-]{40,})\b")),
    ("npm-token", "high", re.compile(r"\b(npm_[A-Za-z0-9]{36})\b")),
    ("pypi-token", "high", re.compile(r"\b(pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,})\b")),
    ("sendgrid-key", "high", re.compile(r"\b(SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43})\b")),
    ("twilio-key", "medium", re.compile(r"\b(SK[0-9a-fA-F]{32})\b")),
    (
        "private-key",
        "high",
        re.compile(r"(-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----)"),
    ),
    ("jwt", "medium", re.compile(r"\b(eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b")),
    ("url-credentials", "high", re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@'\"]+:([^/\s@'\"]{3,})@[^\s/'\"]+")),
    (
        "assigned-secret",
        "medium",
        re.compile(
            r"(?i)\b[\w.-]*(?:password|passwd|pwd|secret|api[_-]?key|apikey|access[_-]?token|auth[_-]?token|"
            r"client[_-]?secret|private[_-]?key)\b['\"]?\s*(?:[:=]|=>)\s*['\"]([^'\"\s]{8,})['\"]"
        ),
    ),
    (
        "env-assignment",
        "medium",
        re.compile(
            r"^(?:export\s+)?[A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN|API_KEY|PRIVATE_KEY)[A-Z0-9_]*\s*=\s*['\"]?([^'\"\s#]{8,})"
        ),
    ),
]
SENSITIVE_FILES = [
    (".env", "high"),
    (".env.*", "high"),
    ("*.env", "medium"),
    ("id_rsa", "high"),
    ("id_dsa", "high"),
    ("id_ecdsa", "high"),
    ("id_ed25519", "high"),
    ("*.pem", "medium"),
    ("*.key", "medium"),
    ("*.p12", "high"),
    ("*.pfx", "high"),
    ("*.jks", "medium"),
    ("*.keystore", "medium"),
    ("*.kdbx", "high"),
    ("credentials.json", "medium"),
    ("service-account*.json", "high"),
    ("*.tfstate", "high"),
    (".htpasswd", "high"),
    (".netrc", "high"),
    (".pgpass", "high"),
    (".npmrc", "low"),
    (".pypirc", "medium"),
    ("secrets.yml", "medium"),
    ("secrets.yaml", "medium"),
]
SAFE_FILE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".tmpl")
PLACEHOLDER_RE = re.compile(
    r"(?i)^(?:x+|\*+|\.+|-+|0+|1234.*|changeme.*|change_me.*|password\d*|secret\d*|example.*|sample.*|dummy.*|"
    r"fake.*|test.*|placeholder.*|your[_-].*|my[_-].*|redacted.*|none|null|undefined|todo.*|<.*>|\$\{.*|\{\{.*|%\(.*|"
    r"\$[A-Za-z_].*|process\.env.*|os\.environ.*|env\(.*|getenv.*)$"
)
SEVERITY = {"low": 1, "medium": 2, "high": 3}


def entropy(s: str) -> float:
    if not s:
        return 0.0
    counts = {c: s.count(c) for c in set(s)}
    return -sum(n / len(s) * math.log2(n / len(s)) for n in counts.values())


def mask(value: str) -> str:
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}{'*' * 6}{value[-2:]} ({len(value)} chars)"


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:12]


def is_placeholder(value: str) -> bool:
    return bool(PLACEHOLDER_RE.match(value)) or entropy(value) < 2.5


def sensitive_file(path: str) -> str | None:
    name = path.rsplit("/", 1)[-1]
    if name.endswith(SAFE_FILE_SUFFIXES):
        return None
    for pattern, severity in SENSITIVE_FILES:
        if fnmatch(name, pattern):
            return severity
    return None


def scan_line(text: str) -> list[tuple[str, str, str]]:
    hits = []
    for rule, severity, rx in RULES:
        for m in rx.finditer(text):
            value = m.group(1)
            if rule in ("assigned-secret", "env-assignment", "url-credentials") and is_placeholder(value):
                continue
            if rule == "jwt" and len(value) < 40:
                continue
            hits.append((rule, severity, value))
    # A specific token rule beats the generic assignment rule for the same value.
    specific = {v for r, _, v in hits if r not in ("assigned-secret", "env-assignment")}
    return [h for h in hits if h[0] not in ("assigned-secret", "env-assignment") or h[2] not in specific]


def parse_log(stream, allow: list[str] | None = None) -> list[dict]:
    """Parse `git log -p` text (default or our own format) and return raw findings."""
    allow = allow or []
    findings: list[dict] = []
    commit = author = date = None
    path = None
    new_file = False
    lineno = 0
    for raw in stream:
        line = raw.rstrip("\n")
        if line.startswith("commit ") and re.match(r"^commit [0-9a-f]{7,64}\b", line):
            commit = line.split()[1]
            author = date = None
            path = None
            continue
        if line.startswith("Author: ") and path is None:
            author = line[8:].strip()
            continue
        if line.startswith("Date: ") and path is None:
            date = line[6:].strip()
            continue
        if line.startswith("diff --git "):
            m = re.match(r"^diff --git a/(.*) b/(.*)$", line)
            path = m.group(2) if m else None
            new_file = False
            continue
        if line.startswith("new file mode"):
            new_file = True
            continue
        if line.startswith("+++ "):
            if line.startswith("+++ b/"):
                path = line[6:]
            elif line.startswith("+++ /dev/null"):
                path = None
            if path and new_file and not any(fnmatch(path, a) for a in allow):
                sev = sensitive_file(path)
                if sev:
                    findings.append(
                        {
                            "rule": "sensitive-file",
                            "severity": sev,
                            "commit": commit,
                            "author": author,
                            "date": date,
                            "path": path,
                            "line": None,
                            "preview": "file added",
                            "fingerprint": fingerprint(f"{path}@{commit}"),
                        }
                    )
            continue
        if line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) if m else 0
            continue
        if path is None or commit is None:
            continue
        if line.startswith("+"):
            text = line[1:]
            if "gitleaks:allow" in text or "pragma: allowlist secret" in text:
                lineno += 1
                continue
            if not any(fnmatch(path, a) for a in allow):
                for rule, severity, value in scan_line(text):
                    findings.append(
                        {
                            "rule": rule,
                            "severity": severity,
                            "commit": commit,
                            "author": author,
                            "date": date,
                            "path": path,
                            "line": lineno,
                            "preview": mask(value),
                            "fingerprint": fingerprint(value),
                        }
                    )
            lineno += 1
        elif line.startswith(" "):
            lineno += 1
    return findings


def dedupe(findings: list[dict]) -> list[dict]:
    """Keep the oldest introduction of each (rule, fingerprint); count the rest."""
    seen: dict[tuple, dict] = {}
    for f in reversed(findings):  # git log is newest first
        key = (f["rule"], f["fingerprint"])
        if key in seen:
            seen[key]["occurrences"] += 1
            if f["path"] not in seen[key]["paths"]:
                seen[key]["paths"].append(f["path"])
        else:
            seen[key] = {**f, "occurrences": 1, "paths": [f["path"]]}
    out = list(seen.values())
    out.sort(key=lambda f: (-SEVERITY[f["severity"]], f["rule"], f["path"]))
    return out


def run_git_log(repo: str, rev: list[str], since: str | None):
    cmd = [
        "git",
        "-C",
        repo,
        "log",
        "-p",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "-U0",
        "--format=commit %H%nAuthor: %an%nDate: %aI%n",
        "--full-history",
    ]
    if since:
        cmd.append(f"--since={since}")
    cmd += rev or ["--all"]
    errfile = tempfile.TemporaryFile()  # noqa: SIM115 - outlives this function, read after wait()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=errfile,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc, errfile


def still_in_head(repo: str, findings: list[dict]) -> None:
    try:
        r = subprocess.run(
            ["git", "-C", repo, "ls-files"], capture_output=True, text=True, check=True, encoding="utf-8"
        )
    except (subprocess.CalledProcessError, OSError):
        return
    tracked = set(r.stdout.splitlines())
    for f in findings:
        f["in_head"] = any(p in tracked for p in f["paths"])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".", help="repository to scan with git log (default: current directory)")
    p.add_argument("--input", help="read `git log -p` output from this file ('-' = stdin) instead of running git")
    p.add_argument("--rev", action="append", default=[], help="revision/range to scan (repeatable; default --all)")
    p.add_argument("--since", help="only commits after this date, e.g. 2025-01-01 or '6 months ago'")
    p.add_argument("--allow", action="append", default=[], help="path glob to ignore, e.g. 'tests/fixtures/*'")
    p.add_argument("--min-severity", choices=list(SEVERITY), default="low", help="report at or above (default low)")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)

    try:
        if args.input:
            if args.input == "-":
                raw = parse_log(sys.stdin, args.allow)
            else:
                with open(args.input, encoding="utf-8", errors="replace") as fh:
                    raw = parse_log(fh, args.allow)
        else:
            proc, errfile = run_git_log(args.repo, args.rev, args.since)
            raw = parse_log(proc.stdout, args.allow)
            if proc.wait() != 0:
                errfile.seek(0)
                err = errfile.read().decode("utf-8", "replace").strip()
                print(f"error: {err or 'git log failed'}", file=sys.stderr)
                return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    findings = [f for f in dedupe(raw) if SEVERITY[f["severity"]] >= SEVERITY[args.min_severity]]
    if not args.input:
        still_in_head(args.repo, findings)
    if args.json:
        print(json.dumps({"findings": findings, "count": len(findings)}, indent=2))
    else:
        for f in findings:
            where = f"{f['path']}:{f['line']}" if f["line"] else f["path"]
            head = " [still in HEAD]" if f.get("in_head") else ""
            more = f" (+{f['occurrences'] - 1} more)" if f["occurrences"] > 1 else ""
            sha = (f["commit"] or "")[:10]
            print(f"{f['severity'].upper():6} {f['rule']:24} {sha} {where}  {f['preview']}{more}{head}")
        print(
            f"\n{len(findings)} finding(s). Values are masked. Rotate real secrets first; "
            "then decide whether to rewrite history."
            if findings
            else "No secrets or sensitive files found in the scanned history."
        )
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
