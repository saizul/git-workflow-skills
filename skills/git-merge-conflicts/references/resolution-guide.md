# Conflict resolution guide

## Reading markers

```text
<<<<<<< HEAD                 start: "ours" side follows
const total = sum(items);
||||||| 1a2b3c4              base (only with diff3 / zdiff3): the common ancestor
const total = items.length;
=======                      separator: "theirs" side follows
const total = sum(items) * TAX;
>>>>>>> feature/tax          end, with the other side's label
```

With the base visible the job is easy: ours changed `items.length` to `sum(items)`,
theirs added `* TAX`; the resolution is `sum(items) * TAX`. Turn it on with
`git config merge.conflictStyle zdiff3` (git 2.35+; `diff3` on older versions) or per file
`git checkout --conflict=zdiff3 <file>`.

## Ours and theirs by operation

| Operation | ours (stage 2, `--ours`) | theirs (stage 3, `--theirs`) |
| --- | --- | --- |
| `git merge X` | current branch | X |
| `git rebase main` | main (plus your commits already replayed) | your commit being applied |
| `git cherry-pick C` | current branch | C |
| `git revert C` | current branch | inverse of C |
| `git stash pop` / `apply` | working tree / HEAD | the stash |

## Index stages

| Stage | Content | Show it |
| --- | --- | --- |
| 1 | common base | `git show :1:path` |
| 2 | ours | `git show :2:path` |
| 3 | theirs | `git show :3:path` |

`git ls-files -u` lists them. Missing stages tell the conflict type: no stage 1 = both
added; no stage 2 = deleted by us; no stage 3 = deleted by them.

## Whole-file choices

```bash
git checkout --ours -- path      # keep our version
git checkout --theirs -- path    # keep their version
git add path
git checkout -m -- path          # undo your edits and recreate the conflict markers
```

## Lockfiles and generated files

Never hand-merge lockfiles. Take the base branch's version, then let the tool re-resolve
with your manifest changes:

| File | Regenerate with |
| --- | --- |
| `package-lock.json` | `npm install` |
| `yarn.lock` | `yarn install` |
| `pnpm-lock.yaml` | `pnpm install` |
| `poetry.lock` | `poetry lock --no-update` (Poetry 1.x) / `poetry lock` (2.x) |
| `uv.lock` | `uv lock` |
| `Cargo.lock` | `cargo generate-lockfile` or `cargo build` |
| `composer.lock` | `composer update --lock` |
| `Gemfile.lock` | `bundle install` |
| `go.sum` | `go mod tidy` |

Resolve the manifest (`package.json`, `pyproject.toml`) by hand first. Generated code,
minified bundles and snapshots: pick a side, then rebuild or update snapshots.

## Moves, renames and deletes

- Renamed on one side, edited on the other: git usually follows the rename. If it
  reports `CONFLICT (rename/delete)`, put the edits into the new path, then `git rm` the old one.
- `CONFLICT (modify/delete)`: ask why the file was deleted. If the deletion wins, check
  whether the edits need to move somewhere else first.

## Big or repeated conflicts

- Many commits conflicting during a rebase: consider `git rebase --abort` and a merge
  instead, or squash your branch first (fewer replays).
- The same conflict on every rebase: enable `rerere` (`git config rerere.enabled true`).
- Long-lived branch: merge main into it more often, or split the work.

## Abort and restart

| In progress | Abort |
| --- | --- |
| merge | `git merge --abort` |
| rebase | `git rebase --abort` |
| cherry-pick | `git cherry-pick --abort` |
| revert | `git revert --abort` |
| stash pop | `git checkout -- . ` / `git restore .` discards the applied stash (the stash entry is kept on conflict) |

After a merge was committed by mistake: `git reset --hard ORIG_HEAD` if not pushed,
otherwise `git revert -m 1 <merge-sha>` (see `git-history-rewrite`).

## Final checks

```bash
python3 scripts/conflict_report.py --check $(git diff --name-only --cached)
git diff --check
git diff --cached          # review the full resolution before continuing
```
