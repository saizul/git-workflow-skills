---
name: git-history-rewrite
description: Rewrite and repair local git history safely - amend, fixup commits with rebase --autosquash, squash, reword, reorder, split, drop, rebase onto main, undo a bad rebase/reset/amend/merge with the reflog, recover lost commits and deleted branches, and choose between reset, revert and restore. A pre-flight script checks the branch before any rewrite (pushed commits, protected branch, uncommitted changes, merge commits, rebase already in progress) and prints a backup command; a reflog script finds the exact restore point. Runs interactive rebases non-interactively (GIT_SEQUENCE_EDITOR) so an agent can do them. Use when the user asks to squash, fixup, reword or clean up commits, rebase a branch, "undo my last commit", "I messed up a rebase", "get back a lost commit", force push, or asks reset vs revert.
license: MIT
compatibility: Python 3.8+ standard library and git 2.26+. Scripts are read-only; every rewrite is shown and confirmed first.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Git history rewrite and undo

Every rewrite starts with a pre-flight check and a backup ref, and is confirmed by the
user. Shared branches get `git revert`, not rewrites.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Squash my commits", "fix up the commit from yesterday", "reword that message"
- "Rebase my branch on main", "clean up history before the PR"
- "Undo my last commit", "I ran reset --hard", "my rebase went wrong", "I lost a commit"
- "Should I reset or revert?", "is force push OK here?"

## When not to use

- Removing secrets or large files from all history (filter-repo): `git-history-scan`
- Resolving conflicts that stop a rebase or merge: `git-merge-conflicts` (then come back)
- Writing the new commit messages: `git-commit-message`

## Workflow

1. **Pre-flight.** Pick the base: the upstream for "only my local commits", `origin/main`
   for "rebase onto main / squash the whole branch". Fetch first: `git fetch origin`.
   ```bash
   python3 scripts/rewrite_preflight.py                    # base = upstream, else origin/HEAD/main
   python3 scripts/rewrite_preflight.py --base origin/main
   python3 scripts/rewrite_preflight.py --json
   ```
   Exit 0 = ok, 1 = caution/stop, 2 = git error. Act on the verdict:
   - `stop`: a merge/rebase/cherry-pick is in progress, uncommitted changes, or a
     protected branch. Resolve that first; on `main`/`master` use `git revert` instead.
   - `caution`: commits are already pushed. Rewriting is OK only on the user's own branch
     and needs `git push --force-with-lease`; ask, and warn collaborators. Merge commits
     in range need `--rebase-merges` or a plain rebase onto main.
   - `ok`: commits are local only.
2. **Back up.** Run the backup command the script prints (a branch, cheap and local):
   `git branch backup/feature-x-20261128-101500 <sha>`. Tell the user it exists.
3. **Choose the operation** (commands in [references/recipes.md](references/recipes.md)):
   | Goal | Command |
   | --- | --- |
   | change last commit (message or content) | `git commit --amend` (`--no-edit` keeps message) |
   | fold a fix into an earlier commit | `git commit --fixup=<sha>` then autosquash rebase |
   | squash the whole branch into one | `git reset --soft $(git merge-base origin/main HEAD)` + commit |
   | reword / reorder / drop / squash several | interactive rebase with a prepared todo |
   | update branch with main | `git rebase origin/main` (or merge if the team prefers) |
   | undo last commit, keep changes | `git reset --soft HEAD~1` |
   | undo a pushed commit on a shared branch | `git revert <sha>` |
   | discard local changes to a file | `git restore <file>` (destroys edits: confirm) |
4. **Run rebases non-interactively.** Agents cannot drive the editor that `-i` opens:
   ```bash
   GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash origin/main          # apply fixup!/squash!
   git rebase -i --exec 'npm test' origin/main                          # needs editor: use the todo method
   ```
   For custom plans write the todo, show it to the user, then:
   `GIT_SEQUENCE_EDITOR="cp /tmp/todo.txt" git rebase -i origin/main`
   (`reword` also opens an editor: prefer `pick` + `git commit --amend -m` via `exec`, or
   `GIT_EDITOR` set to a script that writes the prepared message.)
5. **If the rebase stops** on a conflict: show `git status`, resolve with
   `git-merge-conflicts`, then `git rebase --continue`. To give up: `git rebase --abort`
   (returns exactly to the starting point).
6. **Verify.** Compare with the backup; the trees must match when only history changed:
   ```bash
   git diff backup/feature-x-20261128-101500 HEAD --stat    # empty for squash/reword/reorder
   git log --oneline origin/main..HEAD
   ```
   Run the tests if commits were dropped, split or reordered.
7. **Push only after a yes**, and never plain `--force`:
   `git push --force-with-lease` (add `--force-if-includes` on git 2.30+).
8. **Undo anything** with the reflog:
   ```bash
   python3 scripts/reflog_report.py                 # restore points before each rebase/reset/amend/merge
   python3 scripts/reflog_report.py --grep rebase --limit 100
   python3 scripts/reflog_report.py --dangling      # lost commits not in any reflog (dropped stashes)
   ```
   Then, after confirming uncommitted work is safe: `git reset --hard <restore_sha>`,
   or non-destructively `git branch rescue <restore_sha>`.

## Output

```
Pre-flight (base origin/main): 5 commits, 2 pushed, no merges, clean tree -> CAUTION
Backup: git branch backup/feature-export-20261128-101500 3f2a9c1e0b7d

Plan (waiting for your OK):
  1. GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash origin/main   (folds 2 fixup! commits)
  2. git diff backup/feature-export-20261128-101500 HEAD --stat       (expect no output)
  3. git push --force-with-lease                                     (rewrites 2 pushed commits)

Undo: git reset --hard backup/feature-export-20261128-101500
```
