---
name: git-commit-message
description: Write clear git commit messages from the staged diff and lint existing ones with a deterministic script - subject length (50 soft / 72 hard), imperative mood ("Add" not "Added"), blank line after the subject, body wrapped at 72, vague subjects ("fix", "update", "wip"), leftover fixup!/squash! commits, optional Conventional Commits format and Signed-off-by trailers. Lints one message, a commit-msg hook input or a whole range such as origin/main..HEAD. Use when the user asks to write, improve or reword a commit message, says "commit this", wants to check commit messages before pushing or opening a PR, or wants a commit-msg hook.
license: MIT
compatibility: Python 3.8+ standard library and git. Read-only; never commits or rewrites history on its own.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Git commit message

Write the message from what the diff actually does, then check it with the linter. The
agent never commits, amends or rewords without the user's go-ahead.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "Write a commit message for this", "commit my changes", "is this message OK?"
- Rewording the last commit or cleaning up messages on a feature branch before a PR
- Checking that every commit on a branch follows the team's format
- Setting up a commit-msg check (the hook itself: `git-hooks-setup`)

## When not to use

- Generating release notes or changelogs and bumping versions from Conventional Commits: use a release tool or a release-focused skill
- Squashing, splitting or reordering commits: `git-history-rewrite` (this skill only writes the text)
- PR titles and descriptions: `git-pr-description`

## Workflow

1. **Read what is staged, not what the user remembers.**
   ```bash
   git status --short
   git diff --cached --stat
   git diff --cached
   ```
   If nothing is staged, show `git status --short` and ask what to stage; do not run
   `git add -A` on your own (it can pick up `.env` files, build output and unrelated work).
   If the staged diff mixes unrelated changes (a bug fix plus a rename plus formatting),
   suggest splitting with `git restore --staged <file>` or `git add -p` before writing.
2. **Find the house style.** Look at recent history and config:
   ```bash
   git log --format=%s -20
   ls .commitlintrc* commitlint.config.* .czrc 2>/dev/null; git config commit.template
   ```
   Conventional Commits (`feat(api): ...`) in the log or a commitlint config means use it.
   Ticket prefixes (`ABC-123: ...`) or `Signed-off-by` trailers in the log mean keep them.
3. **Write the message** (rules and examples in [references/style-guide.md](references/style-guide.md)):
   - Subject: imperative, says what changes, 50 chars or fewer if possible, never over 72,
     no trailing period. "Fix race in token refresh", not "Fixed bug".
   - Blank line, then a body when the why is not obvious: the problem, why this approach,
     side effects, follow-ups. Wrap at 72. Skip the body for trivial changes.
   - Trailers last: `Fixes #123`, `Refs: ABC-42`, co-author trailers only for real people
     the user names, `Signed-off-by:` only via `git commit -s`.
   - Breaking change: `feat!: ...` plus a `BREAKING CHANGE:` footer in Conventional
     Commits, otherwise say it in the first body line.
4. **Lint before committing.**
   ```bash
   python3 scripts/commit_msg_lint.py --message "$(cat msg.txt)"
   python3 scripts/commit_msg_lint.py msg.txt --conventional
   python3 scripts/commit_msg_lint.py --range origin/main..HEAD          # whole branch
   python3 scripts/commit_msg_lint.py --range origin/main..HEAD --json --strict
   ```
   Exit 1 = errors (with `--strict`, warnings too), 2 = bad input or git error.
   Fix every `error`; fix warnings unless the user's convention says otherwise.
5. **Show the message and the exact command; commit only after a yes.**
   ```bash
   git commit -F msg.txt            # write the message to a temp file first
   git commit --amend -F msg.txt    # reword the last commit (only if not pushed, or the user accepts a force push)
   ```
   For older commits, hand over to `git-history-rewrite` (reword via interactive rebase).
6. **Hook (optional).** To run the linter on every commit, see `git-hooks-setup`, or:
   `python3 /path/to/commit_msg_lint.py "$1"` inside `.git/hooks/commit-msg`.

## Output

```
Proposed commit message:

  Fix token refresh race when two requests expire together

  Both requests saw an expired token and called /oauth/token in
  parallel; the second refresh invalidated the first token. Serialise
  refreshes behind a lock and reuse the in-flight promise.

  Fixes #482

Lint: OK (subject 52 chars). Commit with:  git commit -F /tmp/msg.txt
```

For a range: one line per commit with findings, then "N commits checked, M with findings"
and which commits to reword.
