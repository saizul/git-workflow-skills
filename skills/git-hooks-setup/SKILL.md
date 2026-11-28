---
name: git-hooks-setup
description: Set up, share and debug git hooks. A read-only doctor script shows which hooks actually run (core.hooksPath vs .git/hooks) and why others are silently skipped - not executable, misspelled names like pre_commit, missing shebang, CRLF line endings, hooksPath pointing nowhere - and detects pre-commit, husky, lefthook or a committed .githooks/ folder that is configured but not installed or conflicting. Ships dependency-free POSIX hooks (pre-commit blocks conflict markers, .env and key files, likely secrets and large files; commit-msg checks subject length and optional Conventional Commits; pre-push refuses direct pushes to main and fixup!/WIP commits) plus a pre-commit framework config. Use when the user wants commit or push checks, asks to install or share hooks with the team, says a hook "does not run", or sees "hook was ignored because it's not set as executable".
license: MIT
compatibility: Python 3.8+ standard library and git 2.9+ for the doctor; hooks are POSIX sh (Linux, macOS, Git for Windows). Installing hooks changes local git config and is done only after the user agrees.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Git hooks setup

Diagnose before installing, pick one hook mechanism per repository, and keep hooks fast
and bypassable (`--no-verify`) so they help instead of getting deleted.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Add a pre-commit hook", "block commits with secrets / conflict markers / big files"
- "Share hooks with the team", "set up husky / pre-commit / lefthook"
- "My hook doesn't run", `hint: The '.git/hooks/pre-commit' hook was ignored because it's not set as executable.`

## When not to use

- Server-side enforcement (branch protection, push rules, required checks): platform settings and CI; hooks are local and skippable
- Full CI pipelines: hooks should stay under a few seconds; heavy tests belong in CI

## Workflow

1. **Diagnose (read-only).**
   ```bash
   python3 scripts/hooks_doctor.py
   python3 scripts/hooks_doctor.py --json --fail-on error
   ```
   Exit 1 = findings at or above `--fail-on` (default `warning`), 2 = not a repository.
   Fix what the doctor reports first: `chmod +x <hook>`, rename misspelled hooks,
   convert CRLF (`sed -i.bak 's/\r$//' <hook>`), or install the configured manager.
2. **Choose one mechanism** (comparison in [references/hook-managers.md](references/hook-managers.md)):
   - Repo already uses pre-commit, husky or lefthook: add checks there, do not mix.
   - Python or polyglot repo, wants many ready-made checks: pre-commit framework, start
     from `assets/pre-commit-config.yaml`.
   - JavaScript repo with npm scripts: husky (or lefthook).
   - No dependencies wanted: the POSIX hooks in `assets/hooks/` committed to `.githooks/`.
3. **Install after a yes.** Show what changes (files and the config line). Committed
   folder, shared by the team:
   ```bash
   mkdir -p .githooks
   cp assets/hooks/pre-commit assets/hooks/commit-msg assets/hooks/pre-push .githooks/
   chmod +x .githooks/*
   git config core.hooksPath .githooks      # local config; each clone runs this once
   ```
   Only this clone: `cp assets/hooks/pre-commit .git/hooks/ && chmod +x .git/hooks/pre-commit`.
   pre-commit framework: `cp assets/pre-commit-config.yaml .pre-commit-config.yaml`,
   `pre-commit install --hook-type pre-commit --hook-type commit-msg`, `pre-commit autoupdate`.
   Note: `core.hooksPath` disables `.git/hooks` and pre-commit refuses to install while it is set.
4. **Tune with git config** (documented at the top of each hook):
   `git config hooks.maxFileKb 10240`, `git config hooks.conventionalCommits true`,
   `git config hooks.protectedBranches "main release"`, `git config hooks.subjectMax 72`.
5. **Verify** each hook fires: run the doctor again, then try a harmless failure:
   ```bash
   printf '<<<<<<< HEAD\n' > /tmp/hooktest.txt && cp /tmp/hooktest.txt ./hooktest.txt
   git add hooktest.txt && git commit -m "Test hook"    # expect: blocked
   git restore --staged hooktest.txt && rm hooktest.txt
   ```
   Or call a hook directly: `.githooks/commit-msg /tmp/msg.txt`.
6. **Tell the team** in the README or CONTRIBUTING: the one-time setup command, how to
   bypass (`--no-verify`) and that CI runs the same checks (hooks are not enforcement).

## Output

```
Active hooks directory: /repo/.git/hooks (default .git/hooks)
  pre-commit   #!/bin/sh   NOT EXECUTABLE
  precommit    #!/bin/sh
Managers: pre-commit (.pre-commit-config.yaml, off)

Findings:
  ERROR   hook.not_executable     pre-commit is not executable; git skips it (chmod +x)
  WARNING hook.unknown_name       'precommit' is not a git hook name and never runs; rename to 'pre-commit'
  WARNING manager.not_installed   .pre-commit-config.yaml exists but its hooks are not installed

Plan (waiting for your OK): pre-commit install; delete .git/hooks/precommit.
```
