# PR description template and review flags

## Template (when the repository has none)

```markdown
## Summary

What changes and why, in two or three sentences. Link the issue: Closes #123.

## Changes

- **area**: what changed (key files)
- **area**: ...

## How to test

1. Exact command or steps
2. Expected result

## Risk and rollout

- Risk: low / medium / high, and why
- Deploy notes: migrations, feature flags, new environment variables or secrets
- Rollback: revert, flag off, down migration

## Screenshots

(UI changes only: before / after)

## Out of scope / follow-ups

- ...
```

## Titles

| Weak | Better |
| --- | --- |
| `Feature/login` | `Lock account after 5 failed logins` |
| `Fixes` | `Fix double charge when payment webhook retries` |
| `Update deps` | `Bump next from 14.2 to 15.1` |
| `WIP` | Open as a draft PR with a real title |

## Size guidance

- Up to ~400 changed lines (excluding lockfiles and generated files) is reviewable in one
  sitting. Larger: split by layer (schema first, then backend, then UI) or by
  refactor-then-feature, or stack PRs.
- A pure rename/move PR separate from behaviour changes makes both easier to review.

## Review flags (pr_diff_summary.py)

| Rule | Severity | What to do |
| --- | --- | --- |
| `conflict.marker` | high | `<<<<<<<` / `>>>>>>>` added: finish the merge (see `git-merge-conflicts`) |
| `test.focused` | high | `it.only`, `describe.only`, `fit`, `fdescribe`: the rest of the suite is skipped in CI |
| `secret.possible` | high | value masked; confirm, rotate if real, remove from the branch |
| `debug.statement` | medium | `console.log`, `debugger;`, `breakpoint()`, `pdb.set_trace()`, `binding.pry`, `var_dump`/`dd` |
| `size.large` | medium | over `--large` changed lines: consider splitting |
| `test.skipped` | low | new `.skip` / `xit` / `@pytest.mark.skip`: say why in the PR |
| `tests.missing` | low | source changed, no tests changed: add tests or explain |
| `deps.lock_only` | low | lockfile changed without its manifest: often an accidental upgrade |
| `todo.added` | info | new TODO/FIXME: link a follow-up issue |
| `migration.present` | info | describe rollout and rollback |
| `ci.changed` | info | check `permissions:`, secrets and `pull_request_target` usage |
| `binary.added` | info | large binaries belong in Git LFS or a release asset |

## Categories

Files are grouped by the first matching rule: migrations, tests, ci, docs, deps
(manifests and lockfiles), config (YAML/TOML/JSON/Dockerfile/Makefile), then source.
