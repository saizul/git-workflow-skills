---
name: git-merge-conflicts
description: Resolve git merge, rebase, cherry-pick and stash conflicts step by step. A read-only script detects the operation in progress, explains what "ours" and "theirs" mean for it (they swap during a rebase), lists every unmerged file with its conflict type (both modified, both added, deleted by us/them), counts hunks, spots lockfiles to regenerate and binaries to pick whole, and catches malformed or leftover conflict markers; --check works as a pre-commit or CI guard. Covers diff3/zdiff3, rerere, checkout --ours/--theirs, and when to abort. Use when the user hits "CONFLICT (content)", "Automatic merge failed", "could not apply" during a rebase, has conflict markers in files, asks how to resolve or undo a merge, or asks which side is ours.
license: MIT
compatibility: Python 3.8+ standard library and git 2.23+. Read-only; the agent edits files and runs git add/continue only after the user agrees.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Git merge conflict resolution

Understand both sides before editing. Never resolve by blindly taking one side of a
source file, and never `--continue` until markers are gone and the code builds.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- `CONFLICT (content): Merge conflict in ...`, `Automatic merge failed; fix conflicts`
- `error: could not apply abc123...` while rebasing or cherry-picking
- `git stash pop` reported conflicts
- Files contain `<<<<<<<` / `=======` / `>>>>>>>`; "which one is ours?"

## When not to use

- Planning the rebase itself, undoing a finished merge: `git-history-rewrite`
- Conflicts in generated files you can rebuild (lockfiles, build output): regenerate instead of hand-merging (step 4 covers it)

## Workflow

1. **See the state.**
   ```bash
   git status
   python3 scripts/conflict_report.py            # operation, ours/theirs, files, hunks
   python3 scripts/conflict_report.py --json
   ```
   Exit 1 = unmerged files exist, 0 = none, 2 = not a repository. Tell the user which
   operation is running and what ours/theirs mean (during a **rebase** "ours" is the
   branch you are rebasing onto and "theirs" is your own commit).
2. **Decide: resolve or abort.** If the conflict is huge or the merge was a mistake, the
   abort command from the report returns to the exact starting point. Offer it.
3. **Get context for each file** before editing:
   ```bash
   git diff                                  # combined conflict view
   git log --oneline --left-right HEAD...MERGE_HEAD -- <file>     # merge: commits on each side
   git show :1:<file> > /tmp/base; git show :2:<file> > /tmp/ours; git show :3:<file> > /tmp/theirs
   git checkout --conflict=zdiff3 <file>     # re-create markers with the common base shown
   ```
   (During a rebase use `git log --oneline REBASE_HEAD -1` for the commit being applied.)
4. **Resolve by type** (details in [references/resolution-guide.md](references/resolution-guide.md)):
   - Both modified source: keep the intent of both sides, edit the hunk, remove markers.
   - Lockfiles: take one side (`git checkout --theirs -- package-lock.json`), then
     regenerate with the command the report prints, and `git add` the result.
   - Binaries and generated files: `git checkout --ours|--theirs -- <file>` (rebuild
     generated output afterwards).
   - Deleted by us/them: ask whether the file should exist; `git add` or `git rm`.
   - Both added: usually merge the two versions by hand or rename one.
   Show the user each non-trivial resolution (the hunk before and after) and ask when the
   right answer depends on intent.
5. **Verify before marking resolved.**
   ```bash
   python3 scripts/conflict_report.py --check path/to/file ...   # no markers left
   git diff --check                                             # whitespace and markers
   ```
   Run the build and the tests touching the files. Then `git add <file>` per file.
6. **Continue** with the command from the report (`git rebase --continue`,
   `git merge --continue`, `git cherry-pick --continue`). A rebase may stop again on the
   next commit: repeat from step 1.
7. **Prevent repeats (optional, ask first):** `git config rerere.enabled true` records
   resolutions; `git config merge.conflictStyle zdiff3` shows the base in markers. Add
   `conflict_report.py --check` to a pre-commit hook (`git-hooks-setup`).

## Output

```
Operation: rebase (onto 4be2c1d9a0f1)
  ours   = the branch you are rebasing onto (upstream)
  theirs = your commit being replayed
Files:
  both modified    src/cart/total.ts    2 hunks  -> resolved: kept discount rounding (main) + tax line (yours)
  both modified    package-lock.json    -> took main's version, ran npm install
  deleted by them  src/legacy/price.ts  -> asked: upstream removed it; your commit edited it

Checks: no markers left, git diff --check clean, npm test passes.
Next (with your OK): git add src/cart/total.ts package-lock.json && git rebase --continue
```
