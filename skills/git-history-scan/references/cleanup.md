# Cleaning secrets and large files out of history

## 0. Before anything

1. Rotate every real secret. History cleanup is damage control, not a fix.
2. Tell the team: rewriting changes every commit sha after the first affected commit.
   Ask everyone to push their work first; open PRs will need to be recreated or rebased.
3. Work in a fresh mirror so the user's working copy stays untouched:
   ```bash
   git clone --mirror git@github.com:OWNER/REPO.git repo-clean.git
   cd repo-clean.git
   ```
4. Keep a backup of the mirror: `cp -a repo-clean.git repo-backup.git`.

## 1. git filter-repo (recommended)

Install separately (`pip install git-filter-repo`, `brew install git-filter-repo`, or your
distribution package). It refuses to run on a non-fresh clone unless `--force`.

```bash
# remove files or folders everywhere
git filter-repo --invert-paths --path .env --path data/dump.sql
git filter-repo --invert-paths --path-glob '*.pem'

# replace secret strings everywhere (expressions.txt, one per line):
#   literal-secret-value==>REMOVED
#   regex:password\s*=\s*\S+==>password=REMOVED
git filter-repo --replace-text expressions.txt

# drop all blobs bigger than 50 MB
git filter-repo --strip-blobs-bigger-than 50M
```

Keep `expressions.txt` out of the repository and delete it afterwards: it contains the
secrets.

filter-repo removes the `origin` remote as a safety measure. Re-add it, then push:

```bash
git remote add origin git@github.com:OWNER/REPO.git
git push --force --mirror origin      # or: git push --force --all && git push --force --tags
```

## 2. BFG Repo-Cleaner (alternative, needs Java)

```bash
java -jar bfg.jar --delete-files .env repo-clean.git
java -jar bfg.jar --replace-text expressions.txt repo-clean.git
java -jar bfg.jar --strip-blobs-bigger-than 50M repo-clean.git
cd repo-clean.git && git reflog expire --expire=now --all && git gc --prune=now --aggressive
```

BFG does not touch the latest commit by default ("protected HEAD"): remove the file from
HEAD in a normal commit first.

## 3. Large files you still need: Git LFS

```bash
git lfs install
git lfs migrate info --everything --top=10            # what would move
git lfs migrate import --everything --include="*.psd,*.mp4,data/**"
git push --force --all && git push --force --tags
```

For new files only (no rewrite): `git lfs track "*.psd"`, commit `.gitattributes`.

## 4. After the force push

- Everyone: re-clone (safest), or `git fetch && git reset --hard origin/<branch>` per branch
  after saving local work. Old clones re-introduce the data if merged and pushed.
- GitHub: cached views of old commits and PR refs (`refs/pull/*`) can still show the data.
  Removing those needs GitHub Support (see GitHub docs "Removing sensitive data from a
  repository"). Forks keep their own copies.
- GitLab: run housekeeping after the push; see GitLab docs on reducing repository size.
- CI caches, artifacts and logs may contain the secret: purge them.
- Re-scan: `history_scan.py --repo repo-clean.git` and `large_blobs.py --repo repo-clean.git`.

## 5. Prevent it next time

- `.gitignore`: `.env`, `.env.*`, `!.env.example`, `*.pem`, `*.p12`, `*.tfstate*`
- pre-commit hook that blocks sensitive files and large files (`git-hooks-setup`)
- Secret scanning in CI (gitleaks, trufflehog) and the platform's push protection

## Rules of the scanner (history_scan.py)

| Rule | Severity | Example shape |
| --- | --- | --- |
| `aws-access-key-id` | high | `AKIA` + 16 uppercase/digits |
| `aws-secret-access-key` | high | 40-char key near "aws" and "secret" |
| `github-token`, `github-fine-grained-pat`, `gitlab-token` | high | `ghp_...`, `github_pat_...`, `glpat-...` |
| `slack-token`, `slack-webhook` | high / medium | `xoxb-...`, `hooks.slack.com/services/...` |
| `stripe-secret-key` | high | `sk_live_...`, `rk_live_...` |
| `google-api-key` | high | `AIza` + 35 chars |
| `openai-api-key`, `anthropic-api-key` | high | provider key prefixes |
| `npm-token`, `pypi-token`, `sendgrid-key`, `twilio-key` | high / medium | provider prefixes |
| `private-key` | high | `-----BEGIN ... PRIVATE KEY-----` |
| `jwt` | medium | three base64url parts starting `eyJ` |
| `url-credentials` | high | `scheme://user:password@host` |
| `assigned-secret` | medium | `password = "..."`, `api_key: '...'` (placeholders and low-entropy values skipped) |
| `env-assignment` | medium | `DB_PASSWORD=...` lines |
| `sensitive-file` | low-high | `.env`, `id_rsa`, `*.pem`, `*.p12`, `*.kdbx`, `*.tfstate`, `.netrc` ... added (`.example`/`.sample` skipped) |

Lines containing `gitleaks:allow` or `pragma: allowlist secret` are skipped. The scanner
is a fast first pass, not a replacement for a maintained secret scanner.
