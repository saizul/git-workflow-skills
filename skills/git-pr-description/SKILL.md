---
name: git-pr-description
description: Draft a pull request title and description from the real branch diff and run a self-review checklist before asking for review. A read-only script compares base...HEAD (what the PR will show), lists commits, groups changed files by area (source, tests, docs, CI, dependencies, migrations, config) and flags debug statements (console.log, debugger, breakpoint), focused or skipped tests (it.only, fdescribe), leftover conflict markers, new TODOs, possible secrets (masked), lockfile changes without a manifest, source without tests and oversized diffs; --markdown prints a PR body draft. Use when the user asks to write a PR or merge request description, "open a PR", summarise what a branch changes, prepare a branch for review, or self-review before pushing.
license: MIT
compatibility: Python 3.8+ standard library and git. Read-only; does not push, call GitHub/GitLab APIs or open PRs.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Git PR description and self-review

Describe what the diff does, for a reviewer who has not seen the work. Facts come from
the script and the diff; intent comes from the user. Nothing is pushed or opened without
a yes.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Write the PR description", "open a PR for this branch", "summarise my changes"
- Before requesting review: "anything I forgot?", "is this ready?"
- Filling a repository's pull request template from a branch

## When not to use

- Reviewing someone else's PR in depth (bugs, design): do a code review; this skill is for the author's own branch
- Commit messages: `git-commit-message`
- Release notes across many PRs: use a release-notes or changelog tool

## Workflow

1. **Find base and head.** Usually `origin/main...HEAD`. Refresh first (read-only for the
   working tree): `git fetch origin`. Ask if the PR targets another branch (`release/*`,
   `develop`). Check for a template:
   `ls .github/pull_request_template.md .github/PULL_REQUEST_TEMPLATE/ docs/pull_request_template.md 2>/dev/null`.
2. **Run the summary.**
   ```bash
   python3 scripts/pr_diff_summary.py                       # auto base: origin/HEAD, main, master
   python3 scripts/pr_diff_summary.py --base origin/develop
   python3 scripts/pr_diff_summary.py --markdown > /tmp/pr.md
   python3 scripts/pr_diff_summary.py --staged              # before committing
   python3 scripts/pr_diff_summary.py --json --fail-on medium
   ```
   Exit 1 = a flag at or above `--fail-on` (default `high`), 2 = git error or no base.
3. **Fix blockers before writing anything.** `high` flags (conflict markers, focused
   tests, possible secrets) go to the user first. For a possible secret: the value is
   masked; ask the user to check it, rotate it if real, and remove it from the branch
   (if already pushed, see `git-history-scan`). Remove debug statements unless intended.
4. **Read the diff for intent.** `git diff origin/main...HEAD -- <key files>`. Look for the
   behaviour change, public API or schema changes, config/env changes, and anything a
   deploy needs (migrations, feature flags, new secrets). Ask the user for the why and the
   ticket link if the commits do not say.
5. **Write the PR** using the template if the repo has one, otherwise the structure in
   [references/pr-template.md](references/pr-template.md):
   - Title: like a good commit subject, imperative, under ~70 chars; follow the repo's
     convention (`feat(api): ...`, `[ABC-12] ...`).
   - Summary (what and why), Changes (grouped by area, not file by file), How to test
     (exact commands), Risk and rollout (migrations, flags, rollback), screenshots for UI.
   - Mention what is intentionally out of scope and any follow-up.
6. **Self-review checklist** (report each as done / not done / n/a):
   tests added or updated; docs and changelog; no debug output; no secrets or `.env`;
   migrations reversible; breaking changes called out; diff under ~400 lines or split
   suggested; commit history clean (`fixup!` squashed, see `git-history-rewrite`).
7. **Hand over.** Show the title and body. Offer the command, run only after a yes:
   `gh pr create --base main --title "..." --body-file /tmp/pr.md` (or `--draft`), or
   `glab mr create`. Pushing the branch first (`git push -u origin HEAD`) also needs a yes.

## Output

```
Title: Lock account after 5 failed logins

Summary
Repeated password guessing was not throttled. Accounts now lock for 15 minutes after
5 failed attempts; admins can unlock from the user page. Closes #311.

Changes
- auth: failed-attempt counter and lockout check (src/auth/login.ts, src/auth/lockout.ts)
- db: migration adds users.failed_logins, users.locked_until
- tests: lockout and unlock cases

How to test
1. npm test -- auth
2. Log in 5 times with a wrong password; the 6th attempt shows "Account locked".

Risk and rollout
- Migration is additive; rollback = revert, columns can stay.

Self-review: 1 flag fixed (console.log in login.ts); tests yes; docs n/a.
```
