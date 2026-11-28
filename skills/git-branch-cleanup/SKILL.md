---
name: git-branch-cleanup
description: Clean up local and remote git branches safely with a dry-run report - branches fully merged into main, branches whose commits were rebased or cherry-picked in (patch-merged), branches whose upstream is gone after a squash merge, and stale unmerged branches older than N days, with ahead/behind counts. Protects main/master/develop/release/*, the current branch and other worktrees, and prints the exact git branch -d / -D and git push --delete commands with archive tags instead of deleting anything. Use when the user has too many branches, asks to delete merged or old branches, prune "gone" branches, tidy git branch output, or clean up remote branches.
license: MIT
compatibility: Python 3.8+ standard library and git 2.20+. Read-only report; deletion commands are printed for the user to approve.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Git branch cleanup

Report first, delete later, and only what the user approves. Unmerged work is archived
with a tag before any forced delete so it can be restored.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Delete my merged branches", "clean up old branches", "git branch shows 80 branches"
- `git branch -vv` shows `[origin/x: gone]` after PRs were merged and deleted on GitHub/GitLab
- Tidying remote branches on a shared repository (needs team agreement)

## When not to use

- Recovering a branch that was already deleted: `git-history-rewrite` (reflog section)
- Branch protection rules and merge settings on GitHub/GitLab: repository settings, not git
- Deleting tags or rewriting history

## Workflow

1. **Refresh remote-tracking refs** so "gone" and merged status are current. This only
   updates `refs/remotes`, not your branches; mention it and run it:
   `git fetch --prune` (all remotes: `git fetch --all --prune`).
2. **Run the report (dry run).**
   ```bash
   python3 scripts/branch_report.py                         # base: main/master/trunk/develop
   python3 scripts/branch_report.py --base develop --stale-days 60
   python3 scripts/branch_report.py --protect 'demo/*' --json
   python3 scripts/branch_report.py --remote                # also origin/* branches
   ```
   Exit 2 = not a repository or base not found. `--fail-if-any` exits 1 when there are
   candidates (for scripts).
3. **Explain each group** to the user:
   - `merged`: every commit is in the base. `git branch -d` is safe (git refuses otherwise).
   - `patch-merged`: commits were rebased or cherry-picked into the base; `-d` refuses,
     `-D` is fine after a quick look.
   - `gone`: the remote branch was deleted, usually after a squash merge. The commits are
     not in the base as-is, so check the PR was merged: `git log --oneline <branch> --not <base>`
     and, with GitHub CLI, `gh pr list --head <branch> --state merged`.
   - `stale`: unmerged and old. Ask; never delete in bulk.
   - `keep`, `current`, `worktree`, `protected`: not touched.
4. **Ask which to delete.** Show the suggested commands from the report. Default proposal:
   all `merged`, and `patch-merged`/`gone` only after the check above.
5. **Delete after a yes**, archiving anything unmerged first:
   ```bash
   git branch -d feature/a feature/b
   git tag archive/feature/old feature/old && git branch -D feature/old
   ```
   Remote branches affect everyone: `git push origin --delete feature/a` only after the
   user confirms the team agrees. Never delete protected branches or tags.
6. **Verify and tell the user how to undo.**
   `git branch -vv`; a deleted branch can be restored with `git branch <name> <sha>`
   (the sha is printed by `git branch -D` and is in the report) or from `archive/<name>`.
   More recipes: [references/recipes.md](references/recipes.md).

## Output

```
Base: main (dry run - nothing was deleted)

merged        feature/login         12d  +0/-31  fully merged into main
patch-merged  fix/typo              40d  +1/-50  all 1 commit(s) already in main as patches
gone          feature/export         5d  +4/-2   upstream origin/feature/export deleted
stale         spike/graphql        210d  +9/-400 last commit 210 days ago
keep          feature/billing        2d  +3/-0   active

Proposed (waiting for your OK):
  git branch -d feature/login
  git tag archive/fix/typo fix/typo && git branch -D fix/typo
Ask: feature/export was squash-merged in PR #88? spike/graphql: keep or archive?
```
