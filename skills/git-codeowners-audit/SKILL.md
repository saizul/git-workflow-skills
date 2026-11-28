---
name: git-codeowners-audit
description: Audit and fix a CODEOWNERS file, especially in monorepos. A read-only script finds the file GitHub actually uses (.github/, root, docs/), checks syntax (invalid owners, unsupported ! negation and [ ] ranges, rules without owners), matches every tracked file with last-match-wins semantics, and reports rules that match nothing, rules shadowed by later rules, duplicate patterns, unowned files, coverage per directory or package, files per owner, and owners missing from a known list; --who explains who owns a given path. Use when the user asks who owns a file, why a PR did not request the right reviewers, wants to write, clean up or review CODEOWNERS, check ownership coverage of a monorepo, or prepare required code-owner reviews.
license: MIT
compatibility: Python 3.8+ standard library; git optional (falls back to walking the folder). Offline - does not verify that users or teams exist on GitHub/GitLab.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# CODEOWNERS audit

Measure first (coverage, dead and shadowed rules), then propose a reordered, simpler file.
The user reviews the diff; branch protection settings are theirs to change.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Who owns `services/billing`?", "why wasn't the payments team requested on my PR?"
- Writing a first CODEOWNERS, or cleaning one up after a reorg or monorepo move
- Turning on "Require review from Code Owners" and checking nothing is left unowned

## When not to use

- Managing teams, permissions or branch protection on GitHub/GitLab: platform settings (the agent can describe them; it does not change them)
- Contributor onboarding docs or governance files in general

## Workflow

1. **Locate the file.** GitHub uses the first of `.github/CODEOWNERS`, `CODEOWNERS`,
   `docs/CODEOWNERS` on the PR's base branch. GitLab also reads those three and supports
   `[Section]` headers. The script picks the same file and warns if there are several.
2. **Run the audit.**
   ```bash
   python3 scripts/codeowners_audit.py                       # in the repository root
   python3 scripts/codeowners_audit.py --depth 2             # packages/apps level in a monorepo
   python3 scripts/codeowners_audit.py --owners owners.txt   # flag handles not in the list
   python3 scripts/codeowners_audit.py --who services/billing/api.py
   python3 scripts/codeowners_audit.py --json --fail-on error
   ```
   Exit 1 = findings at or above `--fail-on` (default `warning`), 2 = no CODEOWNERS.
   To get a valid-owner list, the user can export org members and teams (for example
   `gh api orgs/ORG/teams --paginate -q '.[].slug'`, prefixed with `@ORG/`); ask before
   calling any API.
3. **Explain the findings** (rules in [references/codeowners-syntax.md](references/codeowners-syntax.md)):
   - `owner.invalid` / `syntax.*` errors: GitHub skips those lines (and shows an error in
     the file view); fix first.
   - `rule.shadowed`: a later, broader rule (often a catch-all `*` placed at the bottom)
     overrides it. Order matters: general rules first, specific rules last.
   - `rule.no_match`: directory renamed or removed; update or delete the rule.
   - `coverage.unowned`: add a catch-all `* @org/default-team` at the top, or owners per
     directory. Required code-owner review cannot be satisfied for unowned paths.
4. **Propose the new file.** Keep the structure: catch-all first, then by top-level area
   (`/apps/web/`, `/services/billing/`), then cross-cutting rules last (`*.sql`,
   `/.github/workflows/`, `/infra/`). Prefer teams over individuals, anchor paths with
   `/`, add a comment per block. Show a diff and the before/after coverage numbers.
5. **Verify** with the script on the edited file (`--file path/to/new/CODEOWNERS`) and
   spot-check with `--who` for the paths the user cares about. The user commits it.

## Output

```
.github/CODEOWNERS: 14 rules, 2,310 files, 91.4% owned

Coverage by directory:
  apps          812/812  100%  @acme/web
  services      1102/1290 85.4% @acme/backend, @acme/payments
  tools           0/58     0%

Findings:
  ERROR   owner.invalid   line 9: 'payments-team' is not @user, @org/team or an email
  WARNING rule.shadowed   line 4: '/services/billing/' is overridden by '*' on line 14
  WARNING rule.no_match   line 11: '/legacy/' matches no file
  WARNING coverage.unowned 246 file(s) have no owner: tools/release.sh, ...

Proposed: move '*' to the top, fix line 9 to @acme/payments, drop /legacy/, add /tools/ @acme/devex
-> coverage 100%, 0 shadowed rules (diff below)
```
