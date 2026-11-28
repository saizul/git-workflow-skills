import json
from datetime import datetime, timezone

import pytest

from conftest import load_script, run_script

SKILL = "git-branch-cleanup"
SCRIPT = "branch_report.py"
m = load_script(SKILL, SCRIPT)
NOW = datetime(2026, 1, 10, tzinfo=timezone.utc).timestamp()


@pytest.fixture
def branchy(remote_pair, tmp_path):
    work, origin = remote_pair
    g = work.git
    # merged
    g("checkout", "-q", "-b", "feature/merged")
    work.commit("Add merged feature", {"merged.txt": "1"})
    g("checkout", "-q", "main")
    g("merge", "-q", "--no-ff", "-m", "Merge feature/merged", "feature/merged")
    # patch-merged (cherry-picked into main)
    g("checkout", "-q", "-b", "feature/picked", "HEAD~0")
    sha = work.commit("Add picked change", {"picked.txt": "p"})
    g("checkout", "-q", "main")
    work.write("other.txt", "o")
    work.commit("Unrelated main work")
    g("cherry-pick", sha)
    # gone upstream
    g("checkout", "-q", "-b", "feature/gone")
    work.commit("Add gone feature", {"gone.txt": "g"})
    g("push", "-q", "-u", "origin", "feature/gone")
    g("push", "-q", "origin", "--delete", "feature/gone")
    g("fetch", "-q", "--prune")
    # stale
    g("checkout", "-q", "main")
    g("checkout", "-q", "-b", "spike/old")
    work.commit("Old experiment", {"old.txt": "x"}, date="2020-01-01T00:00:00+00:00")
    # active
    g("checkout", "-q", "main")
    g("checkout", "-q", "-b", "feature/active")
    work.commit("Active work", {"active.txt": "a"})
    # protected and worktree
    g("checkout", "-q", "main")
    g("branch", "release/1.0")
    g("branch", "feature/wt")
    g("worktree", "add", "-q", str(tmp_path / "wt"), "feature/wt")
    g("push", "-q", "origin", "main", "feature/merged:feature/merged")
    g("checkout", "-q", "feature/active")
    return work


def statuses(rows):
    return {r["name"]: r["status"] for r in rows}


def test_classification(branchy):
    repo = str(branchy.path)
    rows = m.classify(repo, "main", m.list_refs(repo, "refs/heads"), m.DEFAULT_PROTECT, 90, NOW, False)
    s = statuses(rows)
    assert s["feature/merged"] == "merged"
    assert s["feature/picked"] == "patch-merged"
    assert s["feature/gone"] == "gone"
    assert s["spike/old"] == "stale"
    assert s["feature/active"] == "current"
    assert s["main"] == "protected"
    assert s["release/1.0"] == "protected"
    assert s["feature/wt"] == "worktree"
    gone = next(r for r in rows if r["name"] == "feature/gone")
    assert gone["gone"] and gone["upstream"] == "origin/feature/gone" and gone["ahead"] == 1


def test_commands_never_force_delete_without_archive(branchy):
    repo = str(branchy.path)
    rows = m.classify(repo, "main", m.list_refs(repo, "refs/heads"), m.DEFAULT_PROTECT, 90, NOW, False)
    cmds = m.commands(rows, [])
    assert "git branch -d feature/merged" in cmds
    assert cmds[0].startswith("git fetch --prune")
    forced = [c for c in cmds if "-D" in c]
    assert forced and all(c.startswith("# git tag archive/") for c in forced)
    assert not any("main" in c.split() for c in cmds if c.startswith("git branch"))


def test_cli_dry_run_does_not_delete(branchy):
    before = branchy.git("branch", "--format=%(refname:short)")
    r = run_script(SKILL, SCRIPT, "--repo", str(branchy.path), "--json", "--remote")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["base"] == "main"
    remote = statuses(data["remote"])
    assert remote["origin/feature/merged"] == "merged"
    assert remote["origin/main"] == "protected"
    assert any(c == "git push origin --delete feature/merged" for c in data["commands"])
    assert branchy.git("branch", "--format=%(refname:short)") == before
    r = run_script(SKILL, SCRIPT, "--repo", str(branchy.path), "--fail-if-any")
    assert r.returncode == 1 and "dry run" in r.stdout


def test_extra_protect_and_stale_days(branchy):
    repo = str(branchy.path)
    rows = m.classify(repo, "main", m.list_refs(repo, "refs/heads"), [*m.DEFAULT_PROTECT, "spike/*"], 90, NOW, False)
    assert statuses(rows)["spike/old"] == "protected"
    rows = m.classify(repo, "main", m.list_refs(repo, "refs/heads"), m.DEFAULT_PROTECT, 100000, NOW, False)
    assert statuses(rows)["spike/old"] == "keep"


def test_errors(tmp_path, repo):
    assert run_script(SKILL, SCRIPT, "--repo", str(tmp_path / "nope")).returncode == 2
    r = run_script(SKILL, SCRIPT, "--repo", str(repo.path), "--base", "missing")
    assert r.returncode == 2 and "base branch not found" in r.stderr


def test_clean_repo_has_nothing_to_do(repo):
    r = run_script(SKILL, SCRIPT, "--repo", str(repo.path))
    assert r.returncode == 0 and "Nothing to clean up" in r.stdout
