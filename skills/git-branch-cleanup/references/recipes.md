# Branch cleanup recipes

## Inspect

```bash
git branch -vv                                   # upstream and [gone] markers
git branch --merged main                         # merged into main
git branch --no-merged main                      # not merged
git for-each-ref --sort=-committerdate refs/heads \
  --format='%(committerdate:short) %(refname:short) %(upstream:track)'
git log --oneline feature/x --not main           # commits only on feature/x
git cherry -v main feature/x                     # '-' = patch already in main
git worktree list                                # branches checked out elsewhere
```

## Why squash-merged branches look unmerged

A squash merge creates one new commit on main with a different sha, so git cannot see
that `feature/x` is merged: `git branch -d` refuses and `git cherry` shows `+` for each
commit (the combined patch differs from each single commit). Signals that it was merged:

- `git branch -vv` shows `[origin/feature/x: gone]` (the platform deleted the branch after merge)
- `gh pr list --head feature/x --state merged` (GitHub CLI) or `glab mr list --source-branch feature/x --merged`
- `git diff main...feature/x` contains only changes that are already on main

Then `git branch -D feature/x` is fine, ideally after `git tag archive/feature/x feature/x`.

## Delete

```bash
git branch -d name                 # merged only
git branch -D name                 # force; prints "Deleted branch name (was abc1234)."
git push origin --delete name      # remote branch
git fetch --prune                  # drop remote-tracking refs for deleted remote branches
git config --global fetch.prune true   # prune on every fetch (changes global config: ask first)
```

## Restore a deleted branch

```bash
git branch name abc1234                       # sha from the delete message
git branch name archive/name                  # from the archive tag
git reflog | grep -i 'checkout: moving from name'   # find the last sha you had checked out
```

Remote branches deleted by mistake: anyone with the branch locally (or a remote-tracking
ref that was not pruned) can push it back: `git push origin abc1234:refs/heads/name`.

## Archive instead of delete

```bash
git tag archive/spike/graphql spike/graphql
git branch -D spike/graphql
git push origin archive/spike/graphql   # optional, keeps it for the team
git tag -l 'archive/*'
```

## Bulk deletion one-liners (show the list before running)

```bash
# merged into main, excluding protected names
git branch --merged main --format='%(refname:short)' | grep -vE '^(main|master|develop)$'
# gone upstream
git for-each-ref --format='%(refname:short) %(upstream:track)' refs/heads | awk '$2=="[gone]"{print $1}'
```

Pipe into `xargs git branch -d` only after the user has seen and approved the list.
