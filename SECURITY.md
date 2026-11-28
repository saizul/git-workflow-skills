# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | yes |

## What counts as a vulnerability

These skills are run by AI agents on real repositories, so unsafe guidance is treated
like a code vulnerability:

- A script that prints a secret value found in a diff or in history instead of a masked
  preview
- A script that changes repository state (commits, refs, config, index, working tree),
  writes outside a directory it was given, or makes network calls
- Command injection: crafted branch names, file names, commit messages or CODEOWNERS
  content that make a script or hook execute something
- A `SKILL.md` workflow that tells the agent to rewrite history, delete branches,
  force-push, run destructive commands or change git config without asking the user first
- A bundled hook that can be bypassed by crafted input in a way its documentation says it blocks

A check that misses a problem (false negative) is a normal bug: please open an issue.

## Reporting

Please **do not** open a public issue. Use
[GitHub private vulnerability reporting](https://github.com/saizul/git-workflow-skills/security/advisories/new)
with the affected skill, version, impact and steps to reproduce. Remove real secrets,
private repository names and personal data from examples.

You will get an answer within 5 working days. Fixes are released as soon as possible and
credited in the changelog unless you prefer otherwise.

Vulnerabilities in git itself should go to the Git project (see git-scm.com), not here.
