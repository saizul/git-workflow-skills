# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-11-28

### Added

- `git-commit-message`: `commit_msg_lint.py` for single messages, commit-msg hook input
  and ranges (subject length, imperative mood, blank line, body wrap, vague and WIP
  subjects, leftover fixup!/squash!, optional Conventional Commits and Signed-off-by) and
  a style guide.
- `git-pr-description`: `pr_diff_summary.py` (commits, files by area, review flags for
  debug statements, focused/skipped tests, conflict markers, masked secrets, lockfile-only
  changes, missing tests, oversized diffs; `--markdown` PR draft) and a PR template.
- `git-branch-cleanup`: `branch_report.py` dry-run report of merged, patch-merged,
  gone-upstream and stale branches (local and remote) with archive-first delete commands.
- `git-history-rewrite`: `rewrite_preflight.py` (pushed commits, protected branch, dirty
  tree, merges, operations in progress, backup command) and `reflog_report.py` (restore
  points before rebase/reset/amend/merge/pull, unreachable commits); recipes for amend,
  fixup/autosquash, squash, split, non-interactive rebase and undo.
- `git-merge-conflicts`: `conflict_report.py` (operation, ours/theirs meaning, conflict
  types, hunks, diff3, lockfile and binary advice, `--check` for leftover markers) and a
  resolution guide.
- `git-history-scan`: `history_scan.py` (secrets and sensitive files across all refs from
  `git log -p`, masked) and `large_blobs.py` (largest blobs in history, in HEAD or not);
  cleanup guide for rotation, git filter-repo, BFG and Git LFS.
- `git-codeowners-audit`: `codeowners_audit.py` (syntax, owners, last-match-wins coverage
  per directory, dead/shadowed/duplicate rules, unowned files, `--who`) and a syntax guide.
- `git-hooks-setup`: `hooks_doctor.py` (active hooks dir, ignored hooks, managers) and
  POSIX `pre-commit`, `commit-msg`, `pre-push` hooks plus a `.pre-commit-config.yaml` example.
- Claude Code plugin marketplace manifest, `tools/validate_skills.py`, CI and release workflows.

[Unreleased]: https://github.com/saizul/git-workflow-skills/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/saizul/git-workflow-skills/releases/tag/v0.1.0
