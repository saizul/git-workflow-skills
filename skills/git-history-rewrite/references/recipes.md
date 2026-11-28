# History rewrite and undo recipes

Always: pre-flight, backup branch, confirm, verify with `git diff <backup> HEAD`.

## reset vs revert vs restore

| Command | Moves branch? | Touches working tree? | Safe on pushed commits? |
| --- | --- | --- | --- |
| `git reset --soft <c>` | yes | no; changes stay staged | no (rewrites) |
| `git reset --mixed <c>` (default) | yes | no; changes stay unstaged | no |
| `git reset --hard <c>` | yes | **discards** uncommitted changes | no |
| `git revert <c>` | adds a new commit | applies inverse patch | **yes** |
| `git restore <file>` | no | **discards** edits to the file | n/a |
| `git restore --staged <file>` | no | unstages only | n/a |

## Amend

```bash
git add forgotten.py && git commit --amend --no-edit
git commit --amend -m "Better subject"         # message only
git commit --amend --reset-author --no-edit    # after fixing user.email
```

## Fixup and autosquash

```bash
git log --oneline origin/main..HEAD             # find the target commit
git add -p && git commit --fixup=abc1234         # creates "fixup! <subject>"
git commit --fixup=amend:abc1234                 # also replace its message (git 2.32+)
GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash origin/main
git config rebase.autoSquash true                # make it the default (ask: changes config)
```

## Squash the whole branch into one commit

```bash
base=$(git merge-base origin/main HEAD)
git reset --soft "$base"
git commit -F /tmp/msg.txt
```

## Interactive rebase without an editor

Write the todo yourself (oldest first), show it, then feed it to git:

```text
pick 1a2b3c4 Add export endpoint
fixup 5d6e7f8 Fix typo in export
pick 9a8b7c6 Add CSV writer
exec npm test
drop 0f1e2d3 Debug logging
```

```bash
GIT_SEQUENCE_EDITOR="cp /tmp/todo.txt" git rebase -i origin/main
```

Todo verbs: `pick`, `reword`, `edit`, `squash` (merge messages), `fixup` (drop message;
`fixup -C` keeps this one's), `exec`, `drop`, `break`, `label`/`reset`/`merge`
(with `--rebase-merges`). For `reword` without an editor, use `pick` followed by
`exec git commit --amend -m "New message"`.

## Split a commit

```bash
GIT_SEQUENCE_EDITOR="sed -i.bak 's/^pick abc1234/edit abc1234/'" git rebase -i abc1234~1
git reset HEAD~1                    # un-commit, keep changes
git add src/a.py && git commit -m "Extract parser"
git add src/b.py && git commit -m "Use parser in importer"
git rebase --continue
```

(`sed -i.bak` works with both GNU and BSD sed.)

## Rebase onto main / move commits

```bash
git fetch origin && git rebase origin/main
git rebase --onto origin/main old-base feature   # move feature off a branch it was cut from
git rebase --rebase-merges origin/main           # keep merge commits
git rebase --update-refs origin/main             # stacked branches move too (git 2.38+)
git config rerere.enabled true                   # remember conflict resolutions (ask first)
```

During a rebase "ours" is the branch you are rebasing onto and "theirs" is your commit.

## Undo

| Situation | Fix |
| --- | --- |
| Last commit was wrong, not pushed | `git reset --soft HEAD~1` |
| Bad rebase, already finished | `reflog_report.py` -> `git reset --hard <sha before rebase (start)>`; or `git reset --hard ORIG_HEAD` right after |
| Rebase in progress, want out | `git rebase --abort` |
| `git reset --hard` too far | reflog entry before `reset: moving to` |
| Amended the wrong commit | reflog entry before `commit (amend)` |
| Deleted a branch | `git branch name <sha>` (sha from the delete message or reflog) |
| Dropped a stash | `git fsck --no-reflogs --unreachable` (`reflog_report.py --dangling`) then `git stash apply <sha>` |
| Pushed a bad commit to main | `git revert <sha>` and push; never force-push main |
| Merged the wrong branch, not pushed | `git reset --hard ORIG_HEAD` |
| Merged the wrong branch, pushed | `git revert -m 1 <merge-sha>` |

Uncommitted changes that were never staged are not in the reflog or the object store:
`reset --hard` and `restore` cannot be undone for them. Staged-but-uncommitted content
can sometimes be found as unreachable blobs (`git fsck --lost-found` writes them to
`.git/lost-found/`; it creates files, so ask first).

## Force push safely

```bash
git push --force-with-lease                     # refuses if the remote moved since your fetch
git push --force-with-lease --force-if-includes # also refuses if you never integrated the remote tip
```

Tell collaborators to `git fetch && git reset --hard origin/<branch>` (after saving their
own work) or `git pull --rebase`.
