import json

import pytest

from conftest import FIXTURES, load_script, requires_git, run_script

SKILL = "git-codeowners-audit"
SCRIPT = "codeowners_audit.py"
m = load_script(SKILL, SCRIPT)
MONO = FIXTURES / "monorepo"


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("*", "a/b/c.txt", True),
        ("*.js", "src/deep/app.js", True),
        ("*.js", "src/app.jsx", False),
        ("/build/logs/", "build/logs/x.log", True),
        ("/build/logs/", "sub/build/logs/x.log", False),
        ("docs/*", "docs/getting-started.md", True),
        ("docs/*", "docs/build-app/troubleshooting.md", False),
        ("docs", "x/docs/a.md", True),
        ("apps/", "apps/web/index.ts", True),
        ("apps/", "nested/apps/x.ts", True),
        ("/apps/web", "apps/web/src/a.ts", True),
        ("apps/web", "other/apps/web/a.ts", False),
        ("apps/**/package.json", "apps/web/package.json", True),
        ("apps/**/package.json", "apps/package.json", True),
        ("**/migrations/", "services/db/migrations/001.sql", True),
        ("/scripts/deploy.sh", "scripts/deploy.sh", True),
        ("/scripts/deploy.sh", "scripts/deploy.sh.bak", False),
        ("README.md", "packages/ui/README.md", True),
        ("file?.txt", "file1.txt", True),
    ],
)
def test_pattern_matching(pattern, path, expected):
    assert bool(m.pattern_to_regex(pattern).match(path)) is expected


def test_parse_syntax_errors():
    text = "# comment\n*  @acme/maintainers\n!secret.txt @a\n*.[ch] @a\n/docs/ payments-team\n/gen/\n"
    rules, findings = m.parse(text)
    got = {(f["rule"], f["line"]) for f in findings}
    assert ("syntax.negation", 3) in got
    assert ("syntax.range", 4) in got
    assert ("owner.invalid", 5) in got
    assert ("rule.no_owners", 6) in got
    assert [r["pattern"] for r in rules] == ["*", "/docs/", "/gen/"]


def test_inline_comments_and_emails():
    rules, findings = m.parse("/api/ @acme/api dev@example.com # api team\n")
    assert findings == [] and rules[0]["owners"] == ["@acme/api", "dev@example.com"]


def test_gitlab_sections():
    text = "[Backend] @acme/backend\n/services/\n^[Docs]\n/docs/ @acme/writers\n"
    rules, findings = m.parse(text)
    assert findings == []
    assert rules[0]["owners"] == ["@acme/backend"] and rules[0]["section"] == "Backend"


def test_audit_fixture_monorepo():
    files = m.list_files(str(MONO))
    text = (MONO / ".github" / "CODEOWNERS").read_text()
    r = m.audit(text, files, depth=2)
    rules = {(f["rule"], f["line"]) for f in r["findings"]}
    lines = text.splitlines()
    ui_line = next(i for i, ln in enumerate(lines, 1) if ln.startswith("/packages/ui/"))
    legacy_line = next(i for i, ln in enumerate(lines, 1) if ln.startswith("/legacy/"))
    dup_line = max(i for i, ln in enumerate(lines, 1) if ln.startswith("*.sql"))
    assert ("rule.shadowed", ui_line) in rules
    assert ("rule.no_match", legacy_line) in rules
    assert ("rule.duplicate", dup_line) in rules
    assert any(f["rule"] == "coverage.unowned" for f in r["findings"])
    assert "tools/release.sh" in r["unowned"]
    dirs = {d["dir"]: d for d in r["by_dir"]}
    assert dirs["services/billing"]["coverage"] == 100.0
    assert r["owner_load"]["@acme/platform"] >= 2


def test_cli_fixture_and_who():
    r = run_script(SKILL, SCRIPT, "--repo", str(MONO), "--json")
    assert r.returncode == 1
    data = json.loads(r.stdout)
    assert data["codeowners"] == ".github/CODEOWNERS"
    r = run_script(SKILL, SCRIPT, "--repo", str(MONO), "--who", "services/billing/schema.sql", "--json")
    data = json.loads(r.stdout)
    assert data["owners"] == ["@acme/dba"]
    assert [mt["pattern"] for mt in data["matches"]] == ["*.sql", "/services/billing/", "*.sql"]
    r = run_script(SKILL, SCRIPT, "--repo", str(MONO), "--fail-on", "error")
    assert r.returncode == 0 and "Coverage by directory" in r.stdout


def test_known_owners(tmp_path):
    owners = tmp_path / "owners.txt"
    owners.write_text("@acme/web\n")
    root = tmp_path / "r"
    (root / "apps").mkdir(parents=True)
    (root / "apps" / "a.ts").write_text("x")
    (root / "CODEOWNERS").write_text("* @acme/web @acme/ghost\n")
    r = run_script(SKILL, SCRIPT, "--repo", str(root), "--owners", str(owners), "--json")
    data = json.loads(r.stdout)
    assert any(f["rule"] == "owner.unknown" and "@acme/ghost" in f["message"] for f in data["findings"])
    assert data["coverage"] == 100.0


def test_multiple_files_and_missing(tmp_path):
    root = tmp_path / "r"
    (root / ".github").mkdir(parents=True)
    (root / ".github" / "CODEOWNERS").write_text("* @a\n")
    (root / "CODEOWNERS").write_text("* @b\n")
    data = json.loads(run_script(SKILL, SCRIPT, "--repo", str(root), "--json").stdout)
    assert data["findings"][0]["rule"] == "file.multiple"
    assert run_script(SKILL, SCRIPT, "--repo", str(tmp_path / "empty")).returncode == 2


@requires_git
def test_uses_git_tracked_files_only(repo):
    repo.write(".gitignore", "build/\n")
    repo.write("build/out.js", "x")
    repo.commit("Add code", {"src/app.py": "x", ".github/CODEOWNERS": "/src/ @acme/core\n"})
    data = json.loads(run_script(SKILL, SCRIPT, "--repo", str(repo.path), "--json").stdout)
    assert "build/out.js" not in data["unowned"]
    assert "README.md" in data["unowned"]
