#!/usr/bin/env python3
"""Audit a CODEOWNERS file against the files in the repository.

Finds the file GitHub uses (.github/CODEOWNERS, then CODEOWNERS, then docs/CODEOWNERS),
checks syntax (owner format, unsupported ! negation and [ ] ranges, rules without owners),
matches every tracked file with GitHub's last-match-wins rule, and reports: rules that
match nothing, rules that never win because later rules shadow them, duplicate patterns,
unowned files, coverage per top-level directory (monorepo view), owner load, and unknown
owners when --owners lists the valid handles. GitLab [Section] headers are recognised.
Read-only, offline: it does not check that users or teams exist on the platform.

Exit codes: 0 = clean, 1 = findings at or above --fail-on, 2 = usage error / no CODEOWNERS.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

LOCATIONS = [".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"]
OWNER_RE = re.compile(r"^(@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:/[A-Za-z0-9._-]+)*|[^@\s]+@[^@\s]+\.[^@\s]+)$")
SEVERITY = {"info": 0, "warning": 1, "error": 2}
MAX_BYTES = 3 * 1024 * 1024


def pattern_to_regex(pattern: str) -> re.Pattern:
    """Translate a CODEOWNERS pattern (gitignore-like, GitHub rules) to a regex on file paths."""
    p = pattern.replace("\\#", "#").replace("\\ ", " ")
    anchored = p.startswith("/") or "/" in p.rstrip("/")
    dir_only = p.endswith("/")
    p = p.strip("/")
    direct_children = p.endswith("/*") and not p.endswith("/**/*")
    out = ""
    i = 0
    while i < len(p):
        if p.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif p.startswith("/**", i) and i + 3 == len(p):
            out += "/.*"
            i += 3
        elif p.startswith("**", i):
            out += ".*"
            i += 2
        elif p[i] == "*":
            out += "[^/]*"
            i += 1
        elif p[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(p[i])
            i += 1
    prefix = "^" if anchored else "^(?:.*/)?"
    if p in {"*", "**"}:
        return re.compile(r"^.*$")
    if dir_only:
        suffix = "/.*$"
    elif direct_children:
        suffix = "$"
    else:
        suffix = "(?:/.*)?$"
    return re.compile(prefix + out + suffix)


def parse(text: str) -> tuple[list[dict], list[dict]]:
    rules, findings = [], []
    section_defaults: list[str] = []
    section = None
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\^?\[([^\]]+)\](?:\[\d+\])?\s*(.*)$", line)
        if m:
            section = m.group(1)
            section_defaults = [o for o in m.group(2).split() if not o.startswith("#")]
            continue
        # split off trailing comment (an unescaped ' #')
        line = re.split(r"\s+#", line, maxsplit=1)[0]
        parts = re.split(r"(?<!\\)\s+", line)
        pattern, owners = parts[0], parts[1:]
        if not owners and section_defaults:
            owners = list(section_defaults)
        rule = {"line": n, "pattern": pattern, "owners": owners, "section": section, "matched": 0, "won": 0}
        if pattern.startswith("!"):
            findings.append(
                _f("error", "syntax.negation", n, f"'{pattern}': ! negation is not supported, rule ignored")
            )
            continue
        if "[" in pattern and "]" in pattern:
            findings.append(
                _f("error", "syntax.range", n, f"'{pattern}': [ ] character ranges are not supported, rule ignored")
            )
            continue
        if not owners:
            findings.append(
                _f("info", "rule.no_owners", n, f"'{pattern}' has no owners: matching files become unowned")
            )
        for o in owners:
            if not OWNER_RE.match(o):
                findings.append(_f("error", "owner.invalid", n, f"'{o}' is not @user, @org/team or an email"))
        try:
            rule["regex"] = pattern_to_regex(pattern)
        except re.error as exc:  # pragma: no cover - defensive
            findings.append(_f("error", "syntax.pattern", n, f"'{pattern}': {exc}"))
            continue
        rules.append(rule)
    return rules, findings


def _f(severity: str, rule: str, line: int | None, message: str) -> dict:
    return {"severity": severity, "rule": rule, "line": line, "message": message}


def list_files(root: str) -> list[str]:
    try:
        r = subprocess.run(
            ["git", "-C", root, "ls-files", "-z"],
            capture_output=True,
            check=True,
        )
        files = [f for f in r.stdout.decode("utf-8", "replace").split("\x00") if f]
        if files:
            return files
    except (subprocess.CalledProcessError, OSError):
        pass
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", ".venv", "__pycache__")]
        for name in filenames:
            out.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))
    return sorted(out)


def audit(text: str, files: list[str], known_owners: set[str] | None = None, depth: int = 1) -> dict:
    rules, findings = parse(text)
    owner_of: dict[str, list[str] | None] = {}
    for path in files:
        winner = None
        for rule in rules:
            if rule["regex"].match(path):
                rule["matched"] += 1
                winner = rule
        if winner:
            winner["won"] += 1
            owner_of[path] = winner["owners"] or None
        else:
            owner_of[path] = None

    seen: dict[tuple, int] = {}
    for rule in rules:
        key = (rule["section"], rule["pattern"].strip("/") if rule["pattern"].startswith("/") else rule["pattern"])
        if key in seen:
            findings.append(
                _f(
                    "warning",
                    "rule.duplicate",
                    rule["line"],
                    f"'{rule['pattern']}' repeats line {seen[key]}; only the last one can win",
                )
            )
        seen[key] = rule["line"]
        if rule["matched"] == 0:
            findings.append(_f("warning", "rule.no_match", rule["line"], f"'{rule['pattern']}' matches no file"))
        elif rule["won"] == 0 and rule["section"] is None:
            findings.append(
                _f(
                    "warning",
                    "rule.shadowed",
                    rule["line"],
                    f"'{rule['pattern']}' matches {rule['matched']} file(s) but later rules override all of them",
                )
            )
        if known_owners is not None:
            for o in rule["owners"]:
                if o.lower() not in known_owners and OWNER_RE.match(o):
                    findings.append(_f("error", "owner.unknown", rule["line"], f"'{o}' is not in the --owners list"))

    unowned = sorted(p for p, o in owner_of.items() if not o)
    has_catch_all = any(r["pattern"] in ("*", "/*", "**", "/**") for r in rules)
    if unowned:
        sev = "warning" if not has_catch_all else "info"
        sample = ", ".join(unowned[:5]) + (" ..." if len(unowned) > 5 else "")
        findings.append(_f(sev, "coverage.unowned", None, f"{len(unowned)} file(s) have no owner: {sample}"))

    dirs: dict[str, dict] = {}
    for path, owners in owner_of.items():
        parts = path.split("/")
        key = "/".join(parts[:depth]) if len(parts) > depth else "(root files)"
        d = dirs.setdefault(key, {"files": 0, "owned": 0, "owners": {}})
        d["files"] += 1
        if owners:
            d["owned"] += 1
            for o in owners:
                d["owners"][o] = d["owners"].get(o, 0) + 1
    by_dir = [
        {
            "dir": k,
            "files": v["files"],
            "owned": v["owned"],
            "coverage": round(100 * v["owned"] / v["files"], 1) if v["files"] else 100.0,
            "owners": sorted(v["owners"], key=lambda o: -v["owners"][o]),
        }
        for k, v in sorted(dirs.items())
    ]
    load: dict[str, int] = {}
    for owners in owner_of.values():
        for o in owners or []:
            load[o] = load.get(o, 0) + 1
    findings.sort(key=lambda f: (-SEVERITY[f["severity"]], f["line"] or 0))
    total = len(files)
    return {
        "files": total,
        "owned": total - len(unowned),
        "coverage": round(100 * (total - len(unowned)) / total, 1) if total else 100.0,
        "rules": [{k: r[k] for k in ("line", "pattern", "owners", "section", "matched", "won")} for r in rules],
        "by_dir": by_dir,
        "owner_load": dict(sorted(load.items(), key=lambda kv: -kv[1])),
        "unowned": unowned,
        "findings": findings,
    }


def find_codeowners(root: str) -> str | None:
    for loc in LOCATIONS:
        path = os.path.join(root, loc)
        if os.path.isfile(path):
            return path
    return None


def explain(text: str, path: str) -> list[dict]:
    rules, _ = parse(text)
    return [
        {"line": r["line"], "pattern": r["pattern"], "owners": r["owners"]} for r in rules if r["regex"].match(path)
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".", help="repository root (default: current directory)")
    p.add_argument("--file", help="CODEOWNERS path (default: .github/CODEOWNERS, CODEOWNERS, docs/CODEOWNERS)")
    p.add_argument("--owners", help="file with valid owners, one per line (@user, @org/team, email)")
    p.add_argument("--depth", type=int, default=1, help="directory depth for the coverage table (default 1)")
    p.add_argument("--who", metavar="PATH", help="explain which rules match PATH and who owns it")
    p.add_argument("--fail-on", choices=list(SEVERITY), default="warning", help="exit 1 at this severity")
    p.add_argument("--json", action="store_true", help="print JSON")
    args = p.parse_args(argv)
    path = args.file or find_codeowners(args.repo)
    if not path or not os.path.isfile(path):
        print("error: no CODEOWNERS found (.github/CODEOWNERS, CODEOWNERS, docs/CODEOWNERS)", file=sys.stderr)
        return 2
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    if args.who:
        matches = explain(text, args.who.strip("/"))
        if args.json:
            print(
                json.dumps({"path": args.who, "matches": matches, "owners": matches[-1]["owners"] if matches else []})
            )
        else:
            for mt in matches:
                print(f"  line {mt['line']:>4}: {mt['pattern']}  {' '.join(mt['owners']) or '(no owners)'}")
            print(f"Owner: {' '.join(matches[-1]['owners']) if matches and matches[-1]['owners'] else '(none)'}")
        return 0
    known = None
    if args.owners:
        with open(args.owners, encoding="utf-8") as fh:
            known = {ln.strip().lower() for ln in fh if ln.strip() and not ln.startswith("#")}
    result = audit(text, list_files(args.repo), known, args.depth)
    result["codeowners"] = os.path.relpath(path, args.repo)
    others = [loc for loc in LOCATIONS if os.path.isfile(os.path.join(args.repo, loc))]
    if len(others) > 1:
        result["findings"].insert(
            0,
            _f("warning", "file.multiple", None, f"several CODEOWNERS files {others}; GitHub uses only {others[0]}"),
        )
    if os.path.getsize(path) > MAX_BYTES:
        result["findings"].insert(0, _f("error", "file.too_large", None, "over 3 MB: GitHub ignores this file"))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"{result['codeowners']}: {len(result['rules'])} rules, {result['files']} files, "
            f"{result['coverage']}% owned"
        )
        print("\nCoverage by directory:")
        for d in result["by_dir"]:
            owners = ", ".join(d["owners"][:3]) + (" ..." if len(d["owners"]) > 3 else "")
            print(f"  {d['dir']:30} {d['owned']:>5}/{d['files']:<5} {d['coverage']:>5}%  {owners}")
        if result["owner_load"]:
            print("\nFiles per owner:")
            for o, n in list(result["owner_load"].items())[:10]:
                print(f"  {o:30} {n}")
        print("\nFindings:" if result["findings"] else "\nFindings: none")
        for f in result["findings"]:
            where = f"line {f['line']}: " if f["line"] else ""
            print(f"  {f['severity'].upper():7} {f['rule']:18} {where}{f['message']}")
    threshold = SEVERITY[args.fail_on]
    return 1 if any(SEVERITY[f["severity"]] >= threshold for f in result["findings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
