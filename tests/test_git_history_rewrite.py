import json

from conftest import load_script, run_script

SKILL = "git-history-rewrite"
PRE = "rewrite_preflight.py"
REFLOG = "reflog_report.py"
pre = load_script(SKILL, PRE)
ref = load_script(SKILL, REFLOG)


def levels(result):
    return [p["level"] for p in result["problems"]]


def test_local_only_branch_is_ok(remote_pair):
    work, _ = remote_pair
    work.git("checkout", "-q", "-b", "feature/x")
    work.commit("Add thing", {"a.txt": "1"})
    work.commit("fixup! Add thing", {"a.txt": "2"})
    r = pre.preflight(str(work.path), "origin/main")
    assert r["verdict"] == "ok", r["problems"]
    assert len(r["commits"]) == 2 and not any(c["pushed"] for c in r["commits"])
    assert any("autosquash" in p["text"] for p in r["problems"])
    assert r["backup_command"].startswith("git branch backup/feature-x-")


def test_pushed_commits_need_caution(remote_pair):
    work, _ = remote_pair
    work.git("checkout", "-q", "-b", "feature/y")
    work.commit("Add one", {"a.txt": "1"})
    work.git("push", "-q", "-u", "origin", "feature/y")
    work.commit("Add two", {"b.txt": "2"})
    r = pre.preflight(str(work.path), "origin/main")
    assert r["verdict"] == "caution"
    pushed = {c["subject"]: c["pushed"] for c in r["commits"]}
    assert pushed == {"Add one": True, "Add two": False}
    assert r["upstream"] == "origin/feature/y" and r["ahead"] == 1 and r["behind"] == 0
    # default base is the upstream: only the unpushed commit is in range
    r = pre.preflight(str(work.path))
    assert [c["subject"] for c in r["commits"]] == ["Add two"] and r["verdict"] == "ok"


def test_stop_conditions(remote_pair):
    work, _ = remote_pair
    r = pre.preflight(str(work.path), "origin/main")
    assert "stop" in levels(r) and any("protected" in p["text"] for p in r["problems"])
    work.git("checkout", "-q", "-b", "feature/z")
    work.write("README.md", "changed\n")
    r = pre.preflight(str(work.path), "origin/main")
    assert r["verdict"] == "stop" and r["modified"] == 1


def test_in_progress_merge_is_detected(repo):
    repo.git("checkout", "-q", "-b", "other")
    repo.commit("Other change", {"f.txt": "other\n"})
    repo.git("checkout", "-q", "main")
    repo.commit("Main change", {"f.txt": "main\n"})
    repo.git("checkout", "-q", "-b", "feature/m")
    repo.git("merge", "other", check=False)
    r = pre.preflight(str(repo.path), "main")
    assert r["verdict"] == "stop"
    assert [o["operation"] for o in r["in_progress"]] == ["merge"]


def test_merge_commits_in_range(repo):
    repo.git("checkout", "-q", "-b", "feature/merge")
    repo.git("checkout", "-q", "-b", "side")
    repo.commit("Side work", {"s.txt": "s"})
    repo.git("checkout", "-q", "feature/merge")
    repo.commit("Feature work", {"f.txt": "f"})
    repo.git("merge", "-q", "--no-ff", "-m", "Merge side", "side")
    r = pre.preflight(str(repo.path), "main")
    assert any(c["merge"] for c in r["commits"])
    assert r["verdict"] == "caution"


def test_preflight_cli(repo):
    repo.git("checkout", "-q", "-b", "feature/cli")
    repo.commit("Add file", {"x.txt": "x"})
    r = run_script(SKILL, PRE, "--repo", str(repo.path), "--base", "main")
    assert r.returncode == 0 and "Verdict: OK" in r.stdout
    r = run_script(SKILL, PRE, "--repo", str(repo.path), "--base", "nope", "--json")
    assert r.returncode == 2
    repo.git("checkout", "-q", "--detach")
    data = json.loads(run_script(SKILL, PRE, "--repo", str(repo.path), "--base", "main", "--json").stdout)
    assert data["branch"] is None and data["verdict"] == "caution"


def test_reflog_restore_points_after_rebase_reset_amend(repo):
    repo.git("checkout", "-q", "-b", "feature/r")
    repo.commit("Feature one", {"a.txt": "1"})
    before_rebase = repo.commit("Feature two", {"b.txt": "2"})
    repo.git("checkout", "-q", "main")
    repo.commit("Main moves", {"m.txt": "m"})
    repo.git("checkout", "-q", "feature/r")
    repo.git("rebase", "-q", "main")
    after_rebase = repo.git("rev-parse", "HEAD")
    repo.git("reset", "-q", "--hard", "HEAD~1")
    repo.git("commit", "-q", "--amend", "-m", "Feature one, amended")

    r = run_script(SKILL, REFLOG, "--repo", str(repo.path), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    ops = [p["operation"] for p in data["restore_points"]]
    assert ops[:2] == ["amend", "reset"]
    assert "rebase" in ops
    by_op = {p["operation"]: p for p in data["restore_points"]}
    assert before_rebase.startswith(by_op["rebase"]["restore_sha"])
    assert after_rebase.startswith(by_op["reset"]["restore_sha"])
    assert by_op["rebase"]["command"].startswith("git reset --hard ")
    text = run_script(SKILL, REFLOG, "--repo", str(repo.path), "--grep", "rebase").stdout
    assert "Restore points" in text and "rebase" in text


def test_operation_parsing():
    assert ref.operation_of("rebase (start): checkout main") == "rebase"
    assert ref.operation_of("rebase -i (start): checkout main") == "rebase"
    assert ref.operation_of("rebase (pick): Feature one") is None
    assert ref.operation_of("pull --rebase (start): checkout abc") == "pull"
    assert ref.operation_of("pull --rebase (pick): x") is None
    assert ref.operation_of("pull: Fast-forward") == "pull"
    assert ref.operation_of("checkout: moving from a to b") is None
    assert ref.operation_of("merge feature: Merge made by the 'ort' strategy.") == "merge"


def test_dangling_commits(repo):
    repo.git("checkout", "-q", "-b", "throwaway")
    lost = repo.commit("Lost work", {"lost.txt": "l"})
    repo.git("checkout", "-q", "main")
    repo.git("branch", "-q", "-D", "throwaway")
    repo.git("reflog", "expire", "--expire=now", "--all")
    data = json.loads(run_script(SKILL, REFLOG, "--repo", str(repo.path), "--dangling", "--json").stdout)
    assert any(lost.startswith(d["sha"]) for d in data["dangling"])


def test_reflog_errors(tmp_path):
    assert run_script(SKILL, REFLOG, "--repo", str(tmp_path / "nope")).returncode == 2
