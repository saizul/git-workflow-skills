# Contributing to git-workflow-skills

Thank you for helping! New checks, new skills, fixes, edge cases from real repositories
and clearer docs are all welcome.

- [Ways to contribute](#ways-to-contribute)
- [Good first issues](#good-first-issues)
- [Development setup](#development-setup)
- [Repository layout](#repository-layout)
- [Write a new skill](#write-a-new-skill)
- [Quality bar](#quality-bar)
- [Pull request process](#pull-request-process)

## Ways to contribute

| Size | Idea |
| --- | --- |
| 10 minutes | Fix a typo, clarify a workflow step, add a recipe to a `references/` file |
| 30 minutes | Add a test for an edge case (a git version quirk, an unusual branch name) |
| 1-2 hours | Add a check or option to an existing script (see below) |
| Half a day | Write a new skill from the template |

Comment on an issue before you start so nobody else picks the same one.

## Good first issues

Each of these is self-contained and touches one script and its test file.

1. **git-commit-message: ticket prefix rule.** Add `--ticket-pattern REGEX` (e.g.
   `^[A-Z]+-\d+: `) that requires a ticket id in the subject, with tests.
2. **git-commit-message: more non-imperative verbs.** Extend `NON_IMPERATIVE` with verbs
   seen in real histories, plus a test that "Fixes #12" in the body is not flagged.
3. **git-pr-description: generated files.** Put `*.min.js`, `dist/`, `*.snap`, `*.pb.go`
   in a `generated` category and leave them out of the `size.large` count.
4. **git-pr-description: read the PR template.** With `--markdown`, if
   `.github/pull_request_template.md` exists, fill its headings instead of the default ones.
5. **git-branch-cleanup: squash-merge detection.** Detect squash-merged branches by
   comparing `git diff base...branch` with commits on base (without writing objects) and
   report them as `squash-merged`.
6. **git-history-rewrite: signed commits.** In the pre-flight, warn when the range has
   signed commits (`%G?`) because a rewrite drops the signatures unless re-signed.
7. **git-merge-conflicts: per-hunk preview.** Add `--show N` to print the first N lines of
   each side for every hunk (no file contents beyond the conflict).
8. **git-history-scan: custom rules file.** Accept `--rules rules.json` with extra
   `{"id", "severity", "regex"}` entries, validated at load time.
9. **git-codeowners-audit: owner suggestions.** For unowned directories, suggest owners
   from the most frequent commit authors (`git shortlog -sn -- <dir>`), clearly labelled
   as a suggestion.
10. **git-hooks-setup: prepare-commit-msg asset.** A POSIX hook that prefixes the
    message with a ticket id from the branch name (`feature/ABC-123-x` -> `ABC-123: `).
11. **git-hooks-setup: doctor checks `.gitattributes`.** Warn when hook files in a
    committed hooks folder have no `eol=lf` attribute.
12. **New skill: `git-bisect-assistant`** (see the roadmap in the README).

## Development setup

```bash
git clone https://github.com/saizul/git-workflow-skills.git
cd git-workflow-skills
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

python tools/validate_skills.py   # SKILL.md frontmatter, sections, links, marketplace listing
ruff check . && ruff format --check .
pytest
shellcheck -s sh skills/git-hooks-setup/assets/hooks/*   # if you changed a hook
```

Tests need `git` on the PATH (they are skipped otherwise). The test fixtures isolate your
global git config (`GIT_CONFIG_GLOBAL=/dev/null`), so signing or hook settings do not
interfere.

To try your changes in Claude Code, either copy a skill to `~/.claude/skills/` or add your
checkout as a local marketplace:

```bash
claude plugin marketplace add ./git-workflow-skills
claude plugin install git-workflow-skills@git-workflow-skills
```

For Codex, copy the skill folder to `~/.agents/skills/`.

## Repository layout

```
.claude-plugin/
  marketplace.json      marketplace + plugin entry listing every skill
  plugin.json           plugin manifest (name, version, author)
skills/<name>/
  SKILL.md              frontmatter + workflow (the part agents read)
  scripts/*.py          standalone helpers, Python 3.8+ stdlib only
  references/*.md       detail loaded on demand
  assets/               files users copy (hooks, configs)
templates/skill/        copy this to start a new skill
tests/
  conftest.py           Repo helper, repo / remote_pair fixtures, isolated git env
  test_<skill>.py       one test module per skill
  fixtures/             static inputs (e.g. a monorepo with a CODEOWNERS file)
tools/validate_skills.py
```

## Write a new skill

1. Open a "New skill proposal" issue first so we can agree on scope.
2. Copy the template:
   ```bash
   cp -r templates/skill skills/git-my-skill
   mv skills/git-my-skill/scripts/your_script.py skills/git-my-skill/scripts/my_check.py
   ```
3. Edit `SKILL.md`:
   - `name` equals the folder name: lowercase letters, digits, single hyphens, max 64 chars.
   - `description` (max 1024 chars) says **what** it does with concrete keywords and **when**
     to use it, starting the second part with "Use when ...". This text decides whether
     the agent picks the skill, so list the phrases and error messages users actually type
     (`CONFLICT (content)`, `[gone]`, "undo my last commit").
   - Required sections: `## When to use`, `## When not to use`, `## Workflow`, `## Output`.
   - Workflow steps are imperative and numbered, with exact commands, decision points and
     the point where the agent must ask before changing anything.
   - Keep it under 400 lines; move recipes and tables to `references/`.
4. Write the script: `argparse` with a useful `--help`, `--repo`, `--json`, exit codes
   0 (ok) / 1 (findings) / 2 (error). Only read-only git commands, via argument lists
   (no `shell=True`), no network, never print secret values.
5. Add `tests/test_git_my_skill.py`. Use the `repo` / `remote_pair` fixtures to build the
   history your script needs (merges, rebases, conflicts) and cover the CLI exit codes.
6. Add the skill to `.claude-plugin/marketplace.json` (`plugins[0].skills`), the README
   skills table, the table in `AGENTS.md`, the bug report dropdown and `CHANGELOG.md`
   under "Unreleased".
7. Run the validator, ruff and pytest.

## Quality bar

- **Safety first.** A skill must never tell the agent to rewrite history, delete refs,
  force-push, change git config or run destructive commands (`reset --hard`, `clean`,
  `checkout -- .`) without showing the command and getting confirmation. Rewrites start
  with a backup ref.
- **Grounded in real git.** Commands and flags must exist in the git versions named in
  `compatibility`; mention the minimum version for newer flags.
- **Non-interactive.** Agents cannot drive editors or `-i`/`-p` prompts; give the
  non-interactive form.
- **Deterministic where it matters.** If a step is "look through the history for X",
  write a script and test it instead of relying on the model reading `git log` output.
- **Low false positives.** If a check is often wrong, make it `info` or drop it, and
  document known false positives in the skill's references.
- **Fake secrets only.** Build test tokens from pieces in test code so secret scanners do
  not match the repository.

## Pull request process

1. Fork, create a branch, make focused commits.
2. Make sure CI passes locally (validator, ruff, pytest).
3. Fill in the pull request template.
4. A maintainer reviews within a few days. Small, focused pull requests are merged fastest.

By contributing you agree that your contributions are licensed under the MIT License.
