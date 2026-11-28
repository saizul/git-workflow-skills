import json

from conftest import load_script, run_script

SKILL = "git-merge-conflicts"
SCRIPT = "conflict_report.py"
m = load_script(SKILL, SCRIPT)

M_START, M_BASE, M_MID, M_END = "<" * 7, "|" * 7, "=" * 7, ">" * 7


def test_scan_text_counts_hunks_and_diff3():
    text = "\n".join(
        ["a", f"{M_START} HEAD", "ours1", "ours2", f"{M_BASE} base", "b", M_MID, "theirs", f"{M_END} feature", "z"]
    )
    scan = m.scan_text(text)
    assert scan["problems"] == []
    (h,) = scan["hunks"]
    assert (h["ours"], h["base"], h["theirs"]) == (2, 1, 1)
    assert h["ours_label"] == "HEAD" and h["theirs_label"] == "feature"


def test_scan_text_malformed():
    assert m.scan_text(f"{M_START} HEAD\nx\n")["problems"]
    assert m.scan_text(f"x\n{M_END} y\n")["problems"]
    assert m.scan_text(f"{M_START}\na\n{M_END}\n")["problems"]  # end before separator
    # a lone ======= (Markdown/RST underline) is not a conflict
    assert m.scan_text("Title\n=======\ntext\n") == {"hunks": [], "problems": []}


def _conflict(repo, path="src/app.txt"):
    repo.commit("Base", {path: "line1\nshared\nline3\n", "package-lock.json": '{"v": 1}\n', "gone.txt": "g\n"})
    repo.git("checkout", "-q", "-b", "feature")
    repo.commit(
        "Feature edits",
        {path: "line1\nfeature version\nline3\n", "package-lock.json": '{"v": 2}\n', "gone.txt": "edited\n"},
    )
    repo.git("checkout", "-q", "main")
    repo.git("rm", "-q", "gone.txt")
    repo.commit("Main edits", {path: "line1\nmain version\nline3\n", "package-lock.json": '{"v": 3}\n'})


def test_merge_conflict_report(repo):
    _conflict(repo)
    repo.git("merge", "feature", check=False)
    r = m.report(str(repo.path))
    assert r["operation"]["operation"] == "merge"
    assert "current branch" in r["operation"]["ours"]
    files = {f["path"]: f for f in r["files"]}
    assert files["src/app.txt"]["type"] == "both modified" and files["src/app.txt"]["hunks"] == 1
    assert "npm install" in files["package-lock.json"]["advice"]
    assert files["gone.txt"]["type"] == "deleted by us"
    cli = run_script(SKILL, SCRIPT, "--repo", str(repo.path))
    assert cli.returncode == 1 and "Operation: merge" in cli.stdout


def test_rebase_swaps_ours_and_theirs(repo):
    _conflict(repo)
    repo.git("checkout", "-q", "feature")
    repo.git("rebase", "main", check=False)
    data = json.loads(run_script(SKILL, SCRIPT, "--repo", str(repo.path), "--json").stdout)
    op = data["operation"]
    assert op["operation"] == "rebase"
    assert "rebasing onto" in op["ours"] and "your commit" in op["theirs"]
    assert op["abort"] == "git rebase --abort"
    assert {f["path"] for f in data["files"]} >= {"src/app.txt", "package-lock.json"}


def test_cherry_pick_and_diff3_style(repo):
    repo.git("config", "merge.conflictStyle", "diff3")
    _conflict(repo)
    sha = repo.git("rev-parse", "feature")
    repo.git("cherry-pick", sha, check=False)
    r = m.report(str(repo.path))
    assert r["operation"]["operation"] == "cherry-pick"
    assert r["conflict_style"] == "diff3"
    app = next(f for f in r["files"] if f["path"] == "src/app.txt")
    assert app["diff3"] is True


def test_binary_conflict(repo):
    repo.commit("Add logo", {"logo.bin": b"\x00\x01base"})
    repo.git("checkout", "-q", "-b", "b")
    repo.commit("Logo b", {"logo.bin": b"\x00\x02bbbb"})
    repo.git("checkout", "-q", "main")
    repo.commit("Logo main", {"logo.bin": b"\x00\x03mmmm"})
    repo.git("merge", "b", check=False)
    (f,) = m.report(str(repo.path))["files"]
    assert f["binary"] and "--ours" in f["advice"]


def test_no_conflicts(repo):
    r = run_script(SKILL, SCRIPT, "--repo", str(repo.path))
    assert r.returncode == 0 and "No unmerged paths" in r.stdout


def test_check_mode_files_and_staged(repo, tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text(f"x = 1\n{M_START} HEAD\ny = 2\n{M_MID}\ny = 3\n{M_END} other\n")
    good = tmp_path / "good.md"
    good.write_text("Heading\n=======\n")
    stray = tmp_path / "stray.txt"
    stray.write_text(f"ok\n{M_END} leftover\n")
    r = run_script(SKILL, SCRIPT, "--check", str(bad), str(good), str(stray), "--json")
    data = json.loads(r.stdout)
    assert r.returncode == 1
    assert {f["path"] for f in data["files_with_markers"]} == {str(bad), str(stray)}
    assert run_script(SKILL, SCRIPT, "--check", str(good)).returncode == 0

    repo.write("staged.txt", f"{M_START} HEAD\na\n{M_MID}\nb\n{M_END} x\n")
    repo.git("add", "staged.txt")
    r = run_script(SKILL, SCRIPT, "--check", "--repo", str(repo.path))
    assert r.returncode == 1 and "staged.txt" in r.stdout


def test_not_a_repo(tmp_path):
    assert run_script(SKILL, SCRIPT, "--repo", str(tmp_path / "nope")).returncode == 2
