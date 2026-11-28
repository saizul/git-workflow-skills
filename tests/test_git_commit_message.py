import json

import pytest

from conftest import load_script, requires_git, run_script

SKILL = "git-commit-message"
SCRIPT = "commit_msg_lint.py"
m = load_script(SKILL, SCRIPT)


def rules(msg, **kw):
    return {f["rule"] for f in m.lint_message(msg, **kw)}


def test_good_message_has_no_findings():
    msg = "Fix token refresh race\n\nTwo requests refreshed at once; serialise them.\n\nFixes #12\n"
    assert m.lint_message(msg) == []


@pytest.mark.parametrize(
    ("msg", "rule"),
    [
        ("", "subject.empty"),
        ("# only a comment\n", "subject.empty"),
        ("Add " + "x" * 80, "subject.too_long"),
        ("Add a fairly long subject line that passes fifty chars", "subject.long"),
        ("Add login page.", "subject.period"),
        ("Added login page", "subject.imperative"),
        ("fixes login page", "subject.imperative"),
        ("fix", "subject.vague"),
        ("Update", "subject.vague"),
        ("WIP login page", "subject.wip"),
        ("Add login page\nbody right away", "body.blank_line"),
        ("Add login page\n\n" + "word " * 20, "body.line_length"),
    ],
)
def test_rules(msg, rule):
    assert rule in rules(msg)


def test_conventional_mode():
    assert rules("feat(api): add pagination to list endpoint", conventional=True) == set()
    assert "conventional.format" in rules("Add pagination", conventional=True)
    assert "conventional.type" in rules("feature: add pagination", conventional=True)
    assert "subject.imperative" in rules("feat: added pagination", conventional=True)
    assert rules("feat!: drop v1 endpoints entirely", conventional=True) == set()


def test_conventional_prefix_is_recognised_without_mode():
    # the description after the prefix is what gets the imperative check
    assert "subject.imperative" in rules("fix(auth): fixed redirect loop")


def test_comments_and_scissors_are_ignored():
    msg = (
        "Add export button\n\n# Please enter the commit message\n"
        "# ------------------------ >8 ------------------------\n"
        "diff --git a/x b/x\n" + "+" + "y" * 200 + "\n"
    )
    assert m.lint_message(msg) == []


def test_urls_code_and_trailers_skip_wrap_check():
    long_url = "https://example.com/" + "a" * 80
    msg = (
        "Add export button\n\nSee " + long_url + "\n\n    " + "code " * 30 + "\n\n"
        "Reviewed-by: Some Very Long Reviewer Name With Many Words <reviewer@example.com>\n"
    )
    assert "body.line_length" not in rules(msg)


def test_generated_and_autosquash_subjects():
    assert m.lint_message("Merge branch 'main' into feature") == []
    assert m.lint_message('Revert "Add export"\n\nThis reverts commit abc.') == []
    assert rules("fixup! Add export button") == {"subject.autosquash"}


def test_signoff():
    assert "trailer.signoff" in rules("Add export button", require_signoff=True)
    ok = "Add export button\n\nSigned-off-by: Test User <test@example.com>"
    assert "trailer.signoff" not in rules(ok, require_signoff=True)


def test_cli_file_and_stdin(tmp_path):
    f = tmp_path / "COMMIT_EDITMSG"
    f.write_text("Add login page\n")
    assert run_script(SKILL, SCRIPT, str(f)).returncode == 0
    r = run_script(SKILL, SCRIPT, "-", stdin="Added stuff.\nbody\n")
    assert r.returncode == 1
    assert "body.blank_line" in r.stdout
    r = run_script(SKILL, SCRIPT, "--message", "Added login page", "--strict", "--json")
    data = json.loads(r.stdout)
    assert r.returncode == 1 and data["ok"] is False
    assert run_script(SKILL, SCRIPT, str(tmp_path / "missing")).returncode == 2


@requires_git
def test_range_mode(repo):
    base = repo.git("rev-parse", "HEAD")
    repo.commit("Add parser for CSV import", {"a.txt": "1"})
    repo.commit("fixed stuff.", {"b.txt": "2"})
    repo.commit("fixup! Add parser for CSV import", {"a.txt": "3"})
    r = run_script(SKILL, SCRIPT, "--range", f"{base}..HEAD", "--repo", str(repo.path), "--json")
    data = json.loads(r.stdout)
    assert len(data["commits"]) == 3
    by_subject = {c["subject"]: {f["rule"] for f in c["findings"]} for c in data["commits"]}
    assert by_subject["Add parser for CSV import"] == set()
    assert {"subject.imperative", "subject.period"} <= by_subject["fixed stuff."]
    assert by_subject["fixup! Add parser for CSV import"] == {"subject.autosquash"}
    assert r.returncode == 0  # only warnings
    r = run_script(SKILL, SCRIPT, "--range", f"{base}..HEAD", "--repo", str(repo.path), "--strict")
    assert r.returncode == 1


@requires_git
def test_range_bad_revision(repo):
    r = run_script(SKILL, SCRIPT, "--range", "nope..HEAD", "--repo", str(repo.path))
    assert r.returncode == 2
