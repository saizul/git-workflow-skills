# CODEOWNERS syntax and patterns

## Rules that matter

- One rule per line: `pattern owner1 owner2 ...`. `#` starts a comment.
- **Last matching rule wins** (GitHub). Put the catch-all first, specific rules after.
- Owners: `@username`, `@org/team-name`, or an email address of a user with access.
  Teams must be visible and have write access to the repository, or GitHub ignores them.
- A pattern with no owners means "no owners" for those paths (useful to un-own generated files).
- Patterns follow `.gitignore` rules except: no `!` negation, no `[ ]` character ranges,
  `\#` escapes a pattern starting with `#`.
- File size limit 3 MB; GitHub ignores larger files.
- The file on the PR's **base** branch is used.

## Pattern cheat sheet

| Pattern | Matches |
| --- | --- |
| `*` | everything |
| `*.js` | any `.js` file anywhere |
| `/build/logs/` | `build/logs/` at the root and everything below |
| `docs/*` | files directly in any `docs/` folder, not nested ones |
| `docs/` or `docs` | any `docs` directory anywhere, all contents |
| `/docs/` | only the root `docs/` directory |
| `apps/**/package.json` | `package.json` at any depth below `apps/` |
| `**/migrations/` | every `migrations` directory |
| `/scripts/deploy.sh` | exactly that file |

A pattern containing a `/` in the middle (like `apps/web`) is anchored to the root, the
same as `/apps/web`.

## Monorepo layout

```text
# Default owners for everything (keep first: later rules override it)
*                         @acme/maintainers

# Apps
/apps/web/                @acme/web
/apps/mobile/             @acme/mobile

# Services
/services/billing/        @acme/payments
/services/auth/           @acme/identity @acme/security

# Shared packages
/packages/ui/             @acme/design-system
/packages/                @acme/platform        # WRONG ORDER: overrides /packages/ui/ above

# Cross-cutting (last, so they win)
*.sql                     @acme/dba
/.github/workflows/       @acme/devex
/infra/                   @acme/sre
/CODEOWNERS               @acme/maintainers
```

The `/packages/` line above shadows `/packages/ui/`: the audit reports
`rule.shadowed` for line `/packages/ui/`. Fix by putting broader rules before narrower ones.

## GitLab differences

- Sections: `[Backend] @acme/backend` then rules below inherit those default owners;
  `^[Optional]` sections do not require approval; `[Section][2]` needs 2 approvals.
- In GitLab, each section is evaluated separately (one match per section), so shadowing
  across sections is not a problem; the audit reports shadowing only outside sections.
- GitLab also allows `@group/subgroup` and role owners (`@@developer`), which the audit
  accepts as `@...` handles.

## Enforcement

- GitHub: branch protection or rulesets > "Require review from Code Owners".
- GitLab: protected branch > "Code owner approval".
- Changes to CODEOWNERS itself should be owned (add a `/CODEOWNERS` or
  `/.github/CODEOWNERS` rule) so nobody can remove themselves silently.

## Audit rules (codeowners_audit.py)

| Rule | Severity | Meaning |
| --- | --- | --- |
| `syntax.negation`, `syntax.range` | error | unsupported pattern; line ignored by GitHub |
| `owner.invalid` | error | not `@user`, `@org/team` or an email |
| `owner.unknown` | error | not in the `--owners` list |
| `file.too_large` | error | over 3 MB |
| `file.multiple` | warning | several CODEOWNERS files; only the first location counts |
| `rule.no_match` | warning | matches no tracked file |
| `rule.shadowed` | warning | every matched file is overridden by a later rule |
| `rule.duplicate` | warning | same pattern twice |
| `coverage.unowned` | warning (info if there is a catch-all) | files with no owner |
| `rule.no_owners` | info | pattern explicitly without owners |
