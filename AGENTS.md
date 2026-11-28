# AGENTS.md

Guidance for Codex CLI and other coding agents that use or work on this repository.

## Using the skills

The skills live in `skills/<name>/SKILL.md` and follow the Agent Skills format. Codex
discovers them when they are copied to `~/.agents/skills/` or `.agents/skills/` (see
README "Install"). If you are reading this file inside the repository instead:

1. Pick the skill whose `description` matches the user's request:

   | Request is about | Skill |
   | --- | --- |
   | writing, rewording or checking commit messages | `git-commit-message` |
   | PR / MR title and description, self-review before review | `git-pr-description` |
   | deleting merged, gone or stale branches | `git-branch-cleanup` |
   | squash, fixup, reword, rebase, undo, reflog, lost commits, reset vs revert | `git-history-rewrite` |
   | merge / rebase / cherry-pick conflicts, ours vs theirs | `git-merge-conflicts` |
   | secrets or big files anywhere in history, filter-repo, LFS | `git-history-scan` |
   | CODEOWNERS, who owns a path, reviewer requests | `git-codeowners-audit` |
   | git hooks, pre-commit, husky, lefthook, hooks not running | `git-hooks-setup` |

2. Read that `SKILL.md` completely and follow its Workflow section in order.
3. Paths such as `scripts/x.py`, `references/y.md` and `assets/z` are relative to the
   skill folder. `${CLAUDE_SKILL_DIR}` in the text means that folder; Codex does not expand it.
4. Read files in `references/` only when a workflow step points to them.
5. Interactive commands (`git rebase -i`, `git add -p`, editors) do not work in an agent
   shell. Use the non-interactive forms the skills show (`GIT_SEQUENCE_EDITOR`, `-F file`,
   `-m`), or ask the user to run the interactive step.

## Safety rules (apply to every skill)

- The scripts are read-only. Commands that change state - `commit`, `commit --amend`,
  `rebase`, `reset`, `restore`, `checkout -- <file>`, `branch -d/-D`, `push` (any kind),
  `push --delete`, `stash drop`, `clean`, `filter-repo`, `config` - are shown to the user
  first and run only after an explicit yes.
- Before any history rewrite, run the pre-flight check and create a backup branch.
- Never force-push shared or protected branches; on the user's own branch use
  `--force-with-lease`, never plain `--force`.
- Never run `git add -A` / `git add .` without showing what will be staged.
- Never print, paste or commit secrets. The scanners mask values; keep it that way.
  A secret found in history must be rotated; deleting it from git is not enough.
- Uncommitted work is not in the reflog: check `git status` before `reset --hard`,
  `checkout -- .`, `restore` or `clean`.

## Working on this repository

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python tools/validate_skills.py   # frontmatter, sections, links, marketplace listing
ruff check . && ruff format --check .
pytest
```

- Scripts: Python 3.8+ standard library only, `#!/usr/bin/env python3`, `argparse` with
  `--help`, `--repo` and `--json` where it applies, exit 0/1/2 (ok / findings / error).
- Scripts call git with `subprocess` argument lists (never `shell=True`) and only use
  read commands.
- Scripts must stay standalone (one file each, no shared module) so a single skill folder
  can be copied on its own.
- Every script needs tests in `tests/test_<skill_with_underscores>.py`. Tests build
  throwaway repositories with the `repo` and `remote_pair` fixtures in `tests/conftest.py`
  (global git config is isolated) and are skipped when git is not installed.
- Fake secrets in tests are assembled from pieces so secret scanners do not match the source.
- Keep each `SKILL.md` under 400 lines; move detail to `references/`.
- A new skill must be added to `.claude-plugin/marketplace.json` (`plugins[0].skills`), the
  README table, the table above, the bug report dropdown and `CHANGELOG.md`. The validator
  enforces the manifest.
