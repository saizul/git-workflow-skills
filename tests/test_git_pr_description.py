import json

import pytest

from conftest import load_script, requires_git, run_script

SKILL = "git-pr-description"
SCRIPT = "pr_diff_summary.py"
m = load_script(SKILL, SCRIPT)

FAKE_AWS = "AKIA" + "Q7X2" * 4  # built from pieces so secret scanners do not match the source


@pytest.mark.parametrize(
    ("path", "category"),
    [
        ("src/app.py", "source"),
        ("tests/test_app.py", "tests"),
        ("pkg/thing_test.go", "tests"),
        ("web/src/Button.test.tsx", "tests"),
        ("README.md", "docs"),
        ("docs/guide/setup.txt", "docs"),
        (".github/workflows/ci.yml", "ci"),
        ("package-lock.json", "deps"),
        ("services/api/go.mod", "deps"),
        ("requirements-dev.txt", "deps"),
        ("db/migrate/20260101_add_users.rb", "migrations"),
        ("app/migrations/0002_auto.py", "migrations"),
        ("docker-compose.yml", "config"),
        ("Dockerfile", "config"),
    ],
)
def test_categorize(path, category):
    assert m.categorize(path) == category


def test_parse_numstat_renames_and_binary():
    text = "3\t1\tsrc/a.py\n-\t-\tlogo.png\n0\t0\tsrc/{old => new}/b.py\n2\t2\tx.py => y.py\n"
    files = m.parse_numstat(text)
    assert files[0]["added"] == 3 and files[0]["category"] == "source"
    assert files[1]["binary"] is True
    assert files[2]["path"] == "src/new/b.py" and files[2]["old_path"] == "src/old/b.py"
    assert files[3]["path"] == "y.py" and files[3]["old_path"] == "x.py"


def test_scan_added_lines():
    diff = "\n".join(
        [
            "diff --git a/src/app.js b/src/app.js",
            "+++ b/src/app.js",
            "@@ -1,0 +10,4 @@",
            "+console.log('here')",
            "+// TODO remove",
            "+it.only('works', () => {})",
            f"+const key = '{FAKE_AWS}'",
            "+++ b/src/app.py",
            "@@ -0,0 +1,2 @@",
            "+breakpoint()",
            '+password = "changeme-please"',
            "+++ b/README.md",
            "@@ -0,0 +1 @@",
            "+Use console.log( for debugging",
        ]
    )
    flags = m.scan_added_lines(diff)
    got = {(f["rule"], f["path"], f["line"]) for f in flags}
    assert ("debug.statement", "src/app.js", 10) in got
    assert ("todo.added", "src/app.js", 11) in got
    assert ("test.focused", "src/app.js", 12) in got
    assert ("secret.possible", "src/app.js", 13) in got
    assert ("debug.statement", "src/app.py", 1) in got
    # placeholder passwords and docs mentions are not flagged
    assert not any(f["rule"] == "secret.possible" and f["path"] == "src/app.py" for f in flags)
    assert not any(f["path"] == "README.md" and f["rule"] == "debug.statement" for f in flags)
    secret = next(f for f in flags if f["rule"] == "secret.possible")
    assert FAKE_AWS not in secret["text"] and "AKIA..." in secret["text"]


@requires_git
def test_branch_summary(repo):
    repo.git("checkout", "-q", "-b", "feature/login")
    repo.commit("Add login handler", {"src/login.js": "export function login() {\n  console.log('x')\n}\n"})
    repo.commit("Lock package versions", {"package-lock.json": '{"lockfileVersion": 3}\n'})
    repo.commit("Add users migration", {"db/migrations/001_users.sql": "create table users (id int);\n"})
    s = m.summarize(str(repo.path), "main", "HEAD", staged=False)
    assert [c["subject"] for c in s["commits"]] == ["Add login handler", "Lock package versions", "Add users migration"]
    assert set(s["by_category"]) == {"source", "deps", "migrations"}
    rules = {f["rule"] for f in s["flags"]}
    assert {"debug.statement", "tests.missing", "deps.lock_only", "migration.present"} <= rules
    md = m.to_markdown(s)
    assert "## How to test" in md and "- Add login handler" in md and "`src/login.js`" in md


@requires_git
def test_cli_auto_base_staged_and_exit_codes(remote_pair):
    work, _ = remote_pair
    work.git("checkout", "-q", "-b", "feature/x")
    work.commit("Add parser", {"src/p.py": "def p():\n    return 1\n", "tests/test_p.py": "def test_p():\n    pass\n"})
    r = run_script(SKILL, SCRIPT, "--repo", str(work.path), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["base"] == "origin/main"
    assert not any(f["rule"] == "tests.missing" for f in data["flags"])

    work.write("src/p.py", "def p():\n    return 1\n<<<<<<< HEAD\n")
    work.git("add", "src/p.py")
    r = run_script(SKILL, SCRIPT, "--repo", str(work.path), "--staged")
    assert r.returncode == 1 and "conflict.marker" in r.stdout
    r = run_script(SKILL, SCRIPT, "--repo", str(work.path), "--staged", "--markdown")
    assert "## Summary" in r.stdout


@requires_git
def test_large_diff_flag(repo):
    repo.git("checkout", "-q", "-b", "big")
    repo.commit("Add generated table", {"src/big.py": "x = 1\n" * 50})
    s = m.summarize(str(repo.path), "main", "HEAD", staged=False, large_lines=10)
    assert any(f["rule"] == "size.large" for f in s["flags"])


@requires_git
def test_bad_base_is_error(repo):
    r = run_script(SKILL, SCRIPT, "--repo", str(repo.path), "--base", "does-not-exist")
    assert r.returncode == 2 and "error" in r.stderr
