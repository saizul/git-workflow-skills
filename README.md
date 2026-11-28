# git-workflow-skills

[![CI](https://github.com/saizul/git-workflow-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/saizul/git-workflow-skills/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/saizul/git-workflow-skills?sort=semver)](https://github.com/saizul/git-workflow-skills/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/saizul/git-workflow-skills?style=social)](https://github.com/saizul/git-workflow-skills/stargazers)

**Agent Skills that make Claude Code and Codex careful with your Git history: better commits and PRs, safe rebases with a reflog undo, clean branches, resolved conflicts, no leaked secrets.**

Eight skills for the Git work every developer does daily. Each one gives the agent a
step-by-step workflow with the exact commands, and a tested, standard-library-only Python
script that reads your repository instead of guessing - so "squash my commits" starts with
a pre-flight check and a backup branch, not a force push.

- **Read-only by default.** Scripts only run read commands (`git log`, `diff`, `for-each-ref`,
  `reflog`, `ls-files`). Anything that changes history, branches or config is shown first
  and run only after you say yes.
- **Undo built in.** Every rewrite gets a backup ref and a reflog restore point.
- **Never prints secrets.** History and diff scanners mask values; you see rule, commit, path and line.
- **Tested on real repositories.** 150+ tests build throwaway git repos (merges, rebases,
  cherry-picks, conflicts, squash-merged branches, hooks) on Python 3.11-3.13 in CI.

## Skills

| Skill | What it does | Try asking |
| --- | --- | --- |
| [git-commit-message](skills/git-commit-message/SKILL.md) | Writes the message from the staged diff; lints one message or a whole branch: subject length, imperative mood, blank line, body wrap, vague subjects, leftover `fixup!`, optional Conventional Commits and sign-off | "Write a commit message for what I staged" |
| [git-pr-description](skills/git-pr-description/SKILL.md) | PR title and body from `base...HEAD`: commits, files by area, how-to-test and risk sections; self-review flags for `console.log`, `it.only`, conflict markers, secrets, lockfile-only changes, missing tests, oversized diffs | "Open a PR for this branch with a good description" |
| [git-branch-cleanup](skills/git-branch-cleanup/SKILL.md) | Dry-run report of merged, patch-merged (rebased/cherry-picked), gone-upstream (squash-merged) and stale branches, local and remote, with archive-first delete commands | "Delete all my merged branches" |
| [git-history-rewrite](skills/git-history-rewrite/SKILL.md) | Amend, fixup/autosquash, squash, reword, split, rebase onto main without an editor; pre-flight (pushed commits, protected branch, dirty tree, merges) and reflog restore points to undo a bad rebase/reset/amend | "I messed up my rebase, get me back" |
| [git-merge-conflicts](skills/git-merge-conflicts/SKILL.md) | Detects merge/rebase/cherry-pick, explains ours vs theirs, lists conflict types and hunks, lockfile regeneration commands, binary picks; `--check` guard for leftover markers | "Help me resolve these rebase conflicts" |
| [git-history-scan](skills/git-history-scan/SKILL.md) | Scans `git log -p` across all refs for tokens, private keys, passwords and `.env`/key files (masked); lists the biggest blobs ever committed; rotate-first cleanup plan with filter-repo / LFS | "Did we ever commit an API key? We're open-sourcing this repo" |
| [git-codeowners-audit](skills/git-codeowners-audit/SKILL.md) | Checks CODEOWNERS syntax and owners, last-match-wins coverage per directory, dead and shadowed rules, duplicates, unowned files; `--who` explains ownership of a path | "Why didn't the payments team get requested on my PR?" |
| [git-hooks-setup](skills/git-hooks-setup/SKILL.md) | Doctor for hooks that silently don't run (not executable, misspelled, CRLF, hooksPath); POSIX pre-commit, commit-msg and pre-push hooks; pre-commit framework config | "Block commits that contain secrets or conflict markers" |

## Install

### Claude Code: plugin marketplace (recommended)

```text
/plugin marketplace add saizul/git-workflow-skills
/plugin install git-workflow-skills@git-workflow-skills
```

Or from your shell:

```bash
claude plugin marketplace add saizul/git-workflow-skills
claude plugin install git-workflow-skills@git-workflow-skills
```

Plugin skills are namespaced, e.g. `/git-workflow-skills:git-history-rewrite`. Claude also
picks them up automatically when your request matches a skill's description. Update later
with `/plugin marketplace update git-workflow-skills`.

### Claude Code: copy the skills

```bash
git clone https://github.com/saizul/git-workflow-skills.git
# all projects (personal skills)
mkdir -p ~/.claude/skills && cp -r git-workflow-skills/skills/* ~/.claude/skills/
# or just one project
mkdir -p .claude/skills && cp -r git-workflow-skills/skills/git-merge-conflicts .claude/skills/
```

Each release also has one zip per skill and an all-skills zip under
[Releases](https://github.com/saizul/git-workflow-skills/releases).

### Codex CLI

Codex reads skills from `~/.agents/skills` (all repositories) and `.agents/skills` in a
repository (from the current directory up to the repository root):

```bash
git clone https://github.com/saizul/git-workflow-skills.git
mkdir -p ~/.agents/skills && cp -r git-workflow-skills/skills/* ~/.agents/skills/
# or per repository
mkdir -p .agents/skills && cp -r git-workflow-skills/skills/git-branch-cleanup .agents/skills/
```

Codex also ships a `$skill-installer` skill that can install skills from a GitHub
repository; ask it to install from `saizul/git-workflow-skills`. Skill locations and the
installer are described in the [Codex skills documentation](https://developers.openai.com/codex/skills);
check it if your Codex version behaves differently. [AGENTS.md](AGENTS.md) explains how
Codex and other agents should use these skills.

### Any other agent

The skills follow the open [Agent Skills format](https://agentskills.io/specification):
a folder with `SKILL.md` (YAML frontmatter + instructions), `scripts/`, `references/` and
`assets/`. Point your agent at the folder, or run the scripts yourself; every script has `--help`.

## Usage examples

```text
> Squash the fixups on my branch and rebase it on main.
  (rewrite_preflight.py: 6 commits, 2 already pushed, clean tree -> CAUTION; creates
   backup/feature-x-..., runs GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash origin/main,
   checks `git diff backup HEAD` is empty, then asks before git push --force-with-lease.)

> I did git reset --hard and lost my last two commits.
  (reflog_report.py shows the restore point before "reset: moving to HEAD~2" and the
   exact git reset --hard <sha> to get back, after checking for uncommitted work.)

> Clean up my branches.
  (branch_report.py: 14 merged -> git branch -d ...; 3 gone upstream (squash-merged PRs)
   -> archive tag + -D after you confirm; 2 stale spikes -> asks.)

> We're about to make this repo public.
  (history_scan.py over all refs: an AWS key in a 2023 commit, a deleted .env, a 300 MB
   dump in history; rotate first, then a filter-repo plan on a mirror clone.)
```

Run the scripts directly too:

```bash
python3 skills/git-commit-message/scripts/commit_msg_lint.py --range origin/main..HEAD
python3 skills/git-pr-description/scripts/pr_diff_summary.py --markdown
python3 skills/git-branch-cleanup/scripts/branch_report.py --remote
python3 skills/git-history-rewrite/scripts/rewrite_preflight.py --base origin/main
python3 skills/git-history-rewrite/scripts/reflog_report.py --dangling
python3 skills/git-merge-conflicts/scripts/conflict_report.py
python3 skills/git-history-scan/scripts/history_scan.py --json
python3 skills/git-history-scan/scripts/large_blobs.py --min-mb 5
python3 skills/git-codeowners-audit/scripts/codeowners_audit.py --depth 2
python3 skills/git-hooks-setup/scripts/hooks_doctor.py
```

All scripts take `--repo PATH` (default: current directory), `--json`, and exit 0 (ok),
1 (findings) or 2 (error), so they also work in CI.

## How skills work

At startup the agent loads only each skill's `name` and `description` (about 100 tokens
each). When your request matches a description, it reads that skill's `SKILL.md`: the
workflow, decision points and safety rules. Longer material lives in `references/` and is
read only when a step needs it; `assets/` holds files to copy (hook scripts, configs).
Scripts run as normal commands, so their output is exact and repeatable.

```
skills/<skill-name>/
  SKILL.md          frontmatter (name, description) + workflow
  scripts/          standalone Python 3 helpers (stdlib only, --help, --json)
  references/       recipes, cheat sheets, syntax guides
  assets/           files to copy (git hooks, .pre-commit-config.yaml)
```

## FAQ

**Will the agent rewrite my history or delete branches on its own?**
No. The scripts are read-only, and every skill tells the agent to show the command and
wait for your yes before anything that changes history, deletes refs, force-pushes or
edits git config. Rewrites start with a backup branch.

**Does anything leave my machine?**
No. Scripts call only local `git` commands; no network, no telemetry. (`git fetch` is
suggested in some workflows and run only with your OK.)

**Is the secret scanner a replacement for gitleaks or trufflehog?**
No. It is a fast, dependency-free first pass the agent can run anywhere, with masked
output. Keep a maintained scanner and push protection in CI.

**GitHub or GitLab?**
Everything works with plain git. PR, CODEOWNERS and cleanup steps mention both `gh` and
`glab` where relevant; CODEOWNERS audit understands GitLab sections.

**Which git version?**
git 2.26+ recommended (2.38+ for `rebase --update-refs`). Scripts need Python 3.8+.

**Windows?**
The Python scripts work anywhere git does. The bundled hooks are POSIX `sh`, which Git for
Windows runs.

## Roadmap

Ideas for new skills (great first contributions; see [CONTRIBUTING.md](CONTRIBUTING.md)):

- `git-bisect-assistant` - automate `git bisect run` with a test command and summarise the culprit
- `git-worktree-workflow` - parallel branches with worktrees, cleanup of stale worktrees
- `git-stacked-prs` - stacked branches with `rebase --update-refs`, keeping a stack in sync
- `git-submodule-doctor` - detached submodules, out-of-date pins, converting to subtrees
- `git-lfs-migration` - plan and verify `git lfs migrate` with size before/after
- `git-blame-archaeology` - why a line exists: `blame -w -C`, `log -L`, pickaxe `-S`/`-G`
- `git-config-audit` - review global/local config: signing, autocrlf, pull.rebase, credential helpers
- `git-signed-commits` - set up SSH or GPG commit signing and verify history

## Contributing

Contributions are welcome: new checks, new skills, edge cases from real repositories,
fixes and better docs. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the skill template,
the quality bar and how to run the validator and tests:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python tools/validate_skills.py && ruff check . && ruff format --check . && pytest
```

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md) and report security issues
privately as described in [SECURITY.md](SECURITY.md).

Git is a trademark of Software Freedom Conservancy. This project is independent and not
affiliated with the Git project, GitHub or GitLab.

## License

[MIT](LICENSE) (c) Saizul Amin
