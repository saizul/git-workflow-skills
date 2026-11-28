---
name: git-history-scan
description: Find secrets and large files anywhere in git history, including deleted files and other branches, and plan the cleanup. A stdlib scanner reads git log -p (all refs) and reports the commit that introduced each AWS/GitHub/GitLab/Slack/Stripe/Google/OpenAI/npm/PyPI token, private key, JWT, URL with password, password or secret assignment and sensitive file (.env, id_rsa, *.pem, *.p12, credentials.json, tfstate) with masked values only; a second script lists the biggest blobs ever committed and whether they are still in HEAD. Then: rotate first, and only if needed rewrite history with git filter-repo or move files to Git LFS, with the force-push coordination steps. Use when the user committed a secret or .env file, asks "did we ever commit a password/key", wants a pre-open-sourcing audit, has a slow or huge clone, hits GitHub's 100 MB limit, or asks how to remove a file from all history.
license: MIT
compatibility: Python 3.8+ standard library and git. Scans are read-only and offline. Rewriting needs git-filter-repo (installed separately) and explicit user approval.
metadata:
  author: Saizul Amin
  version: "0.1.0"
---

# Git history scan: secrets and large files

Scanning is read-only. Rotation comes before any history rewrite, and a rewrite of a
shared repository is a team decision that the user makes, not the agent.

Paths below are relative to this skill's folder (in Claude Code: `${CLAUDE_SKILL_DIR}`).

## When to use

- "I committed my .env / an API key", "did we ever push a password?"
- Before making a private repository public, or handing it to a client
- Clone is slow or huge; push rejected: `File ... exceeds GitHub's file size limit of 100.00 MB`
- "Remove this file from all history"

## When not to use

- Checking only the current diff before a PR: `git-pr-description` (flags secrets in the branch diff)
- Blocking secrets on every commit: `git-hooks-setup` (pre-commit asset), plus a dedicated scanner in CI
- Rewriting ordinary commits (squash, reword): `git-history-rewrite`

## Workflow

1. **Scan for secrets (read-only, all branches and tags).**
   ```bash
   python3 scripts/history_scan.py                       # whole history, --all refs
   python3 scripts/history_scan.py --rev origin/main --since "1 year ago"
   python3 scripts/history_scan.py --allow 'tests/fixtures/*' --min-severity medium --json
   git log -p --all | python3 scripts/history_scan.py --input -   # from saved git log -p output
   ```
   Exit 1 = findings, 2 = git error. Values are always masked; do not unmask or print
   them, and do not open the files to show the value. For each finding report rule,
   commit, path, line, whether it is still in HEAD, and how many commits repeat it.
2. **Triage with the user.** False positives (test fixtures, documented example keys):
   rerun with `--allow`, or tag the line with a `gitleaks:allow` comment. For each real
   secret ask: is it still valid? who can see the repository (forks, CI logs, mirrors)?
3. **Rotate first, always.** Revoke or rotate every real secret at its provider (AWS IAM,
   GitHub settings, Stripe dashboard ...) and update where it is used. Removing it from
   git does not un-leak it: clones, forks, caches and CI logs keep it. If the repository
   is or was public, assume it is compromised and check the provider's access logs.
4. **Remove from the current tree** (normal commit, safe): delete or replace the value
   with an environment variable, add the file to `.gitignore`, commit. Use `git rm
   --cached .env` to stop tracking a file but keep it locally.
5. **Scan for large files.**
   ```bash
   python3 scripts/large_blobs.py                 # blobs >= 1 MB across all history
   python3 scripts/large_blobs.py --min-mb 10 --top 10 --json
   python3 scripts/large_blobs.py --fail-mb 50    # CI gate
   ```
   "deleted, history only" blobs bloat every clone but are not in HEAD; "in HEAD" files
   are candidates for Git LFS.
6. **Decide whether to rewrite history.** Recommend it only when: the repo will become
   public, a secret cannot be rotated, or size must shrink. It changes every later commit
   sha, needs a force push of all branches and tags, breaks open PRs and every clone.
   Present the plan from [references/cleanup.md](references/cleanup.md) (git filter-repo,
   BFG alternative, `git lfs migrate`, coordination checklist, GitHub cached views) and
   wait for an explicit yes. Work on a fresh mirror clone, never the user's only copy.
7. **Verify** by re-running both scripts on the rewritten mirror, then hand the user the
   push commands; do not force-push shared remotes yourself unless told to.

## Output

```
Secrets: 3 findings (values masked)
  HIGH  aws-access-key-id  9f3c2a1b7e  config/settings.py:14  AKIA******Q7 (20 chars)  [still in HEAD]
  HIGH  sensitive-file     4a1d0c9e2f  .env  file added (+2 more)
  MED   url-credentials    77ab01c3de  deploy/backup.sh:3  hu******r2 (11 chars)
Large files: 2 blobs >= 10 MB (deleted, history only): data/dump.sql 312 MB, demo.mp4 48 MB

Do now: rotate the AWS key and the backup DB password; untrack .env (git rm --cached .env).
Decide: rewrite history to drop .env, data/dump.sql and demo.mp4? Plan: references/cleanup.md
(fresh mirror, git filter-repo, force-push all refs, everyone re-clones).
```
