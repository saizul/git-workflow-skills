# Hook mechanisms compared

| | Plain `.git/hooks` | Committed `.githooks/` + `core.hooksPath` | pre-commit | husky | lefthook |
| --- | --- | --- | --- | --- | --- |
| Shared with the team | no | yes (one-time `git config`) | yes (`pre-commit install`) | yes (npm `prepare`) | yes (`lefthook install`) |
| Dependencies | none | none | Python | Node.js | single binary (npm, brew, go, pip) |
| Ready-made checks | no | no | large ecosystem | no (run npm scripts) | no (run commands) |
| Runs only on staged files | you write it | you write it | yes | via lint-staged | yes (`{staged_files}`) |
| Uses `core.hooksPath` | no | yes | no (refuses if set) | yes (`.husky/_`) | no |

Rules of thumb:

- One mechanism per repository. Two managers overwrite each other's hook files.
- Hooks are a convenience: anyone can skip them with `--no-verify`, and they do not run
  for commits made in web UIs. Put the same checks in CI.
- Keep `pre-commit` under ~5 seconds: check only staged files, skip full test suites.

## Which hook for what

| Hook | Runs | Good for | Bypass |
| --- | --- | --- | --- |
| `pre-commit` | before the message editor | formatting, lint on staged files, secrets, conflict markers, big files | `--no-verify` |
| `prepare-commit-msg` | before the editor opens | prefilling a ticket id from the branch name | - |
| `commit-msg` | after the message is written | message format | `--no-verify` |
| `post-checkout`, `post-merge` | after checkout / merge | `npm install` reminders when lockfiles changed | - |
| `pre-push` | before objects are sent | protecting main, running quick tests | `--no-verify` |
| `pre-rebase` | before rebase | refusing to rebase published branches | - |

## Common reasons a hook does not run

| Symptom | Cause | Fix |
| --- | --- | --- |
| `hint: ... hook was ignored because it's not set as executable` | missing `+x` | `chmod +x .git/hooks/pre-commit`; in git: `git update-index --chmod=+x .githooks/pre-commit` |
| nothing happens | file named `pre-commit.sh`, `pre_commit`, `precommit` | rename to the exact hook name |
| nothing happens | `core.hooksPath` set (husky, another tool), hook is in `.git/hooks` | move it to the hooksPath folder or unset (`git config --unset core.hooksPath`) |
| `/bin/sh^M: bad interpreter` | CRLF line endings (edited on Windows) | convert to LF; add `.gitattributes`: `.githooks/* text eol=lf` |
| works in terminal, not in IDE | IDE has a different PATH (nvm, pyenv) | use absolute paths or source the version manager in the hook |
| pre-commit says "Cowardly refusing to install hooks with core.hooksPath set" | hooksPath set | `git config --unset-all core.hooksPath`, then `pre-commit install` |

## The bundled POSIX hooks

`assets/hooks/pre-commit`

- `git diff --cached --check` conflict markers
- staged `.env`, `.env.*`, SSH private keys, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.kdbx`,
  `*.tfstate`, `.netrc`, `.pgpass`, `.htpasswd` (files ending `.example`/`.sample`/`.template`/`.dist` are allowed)
- staged files over `hooks.maxFileKb` (default 5120 KB)
- added lines matching common token formats (AWS, GitHub, GitLab, Slack, Stripe, Google,
  private keys); values are never printed; lines with `gitleaks:allow` are skipped

`assets/hooks/commit-msg`

- empty message, subject over `hooks.subjectMax` (72), non-empty second line
- `hooks.conventionalCommits=true`: `type(scope)!: description`
- skips `Merge`, `Revert "`, `fixup!`, `squash!`, `amend!`

`assets/hooks/pre-push`

- refuses pushes to `hooks.protectedBranches` (default `main master`) unless
  `hooks.allowProtectedPush=true`
- refuses pushing commits whose subject starts with `fixup!`, `squash!`, `amend!` or `WIP`

## husky (v9) quick setup

```bash
npm install --save-dev husky
npx husky init                       # creates .husky/pre-commit and the prepare script
echo "npx lint-staged" > .husky/pre-commit
```

## lefthook quick setup

```yaml
# lefthook.yml
pre-commit:
  parallel: true
  commands:
    lint:
      glob: "*.{js,ts}"
      run: npx eslint {staged_files}
commit-msg:
  commands:
    lint-msg:
      run: python3 tools/commit_msg_lint.py {1}
```

Then `lefthook install`.
