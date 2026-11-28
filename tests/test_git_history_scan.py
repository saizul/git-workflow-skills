import json

import pytest

from conftest import load_script, run_script

SKILL = "git-history-scan"
SCAN = "history_scan.py"
BLOBS = "large_blobs.py"
scan = load_script(SKILL, SCAN)
blobs = load_script(SKILL, BLOBS)

# Fake secrets, assembled at runtime so secret scanners do not match this source file.
AWS = "AKIA" + "J7QX" * 4
GH = "gh" + "p_" + "aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5"
STRIPE = "sk" + "_live_" + "4eC39HqLyjWDarjtT1zdp7dc"
PRIV = "-----BEGIN " + "RSA PRIVATE KEY-----"
PASSWORD = "Zq8" + "vN2" + "rT6" + "wP4"


@pytest.mark.parametrize(
    ("line", "rule"),
    [
        (f"key = '{AWS}'", "aws-access-key-id"),
        (f"token: {GH}", "github-token"),
        (f"STRIPE={STRIPE}", "stripe-secret-key"),
        (PRIV, "private-key"),
        (f'db_password = "{PASSWORD}"', "assigned-secret"),
        (f"DB_PASSWORD={PASSWORD}", "env-assignment"),
        (f"postgres://admin:{PASSWORD}@db.example.com/app", "url-credentials"),
    ],
)
def test_scan_line_rules(line, rule):
    assert rule in {r for r, _, _ in scan.scan_line(line)}


@pytest.mark.parametrize(
    "line",
    [
        'password = "changeme"',
        'api_key = "your-api-key-here"',
        'password = "${DB_PASSWORD}"',
        "DB_PASSWORD=$DB_PASSWORD",
        'secret = "xxxxxxxxxxxx"',
        "postgres://user:password@localhost/db",
        'token = os.environ["TOKEN"]',
    ],
)
def test_placeholders_are_ignored(line):
    assert scan.scan_line(line) == []


def test_specific_rule_wins_over_generic():
    rules = [r for r, _, _ in scan.scan_line(f'api_key = "{STRIPE}"')]
    assert rules == ["stripe-secret-key"]


def test_mask_never_reveals_value():
    masked = scan.mask(STRIPE)
    assert STRIPE not in masked and masked.startswith("sk_l") and "chars" in masked
    assert scan.mask("short") == "*****"


def test_sensitive_files():
    assert scan.sensitive_file(".env") == "high"
    assert scan.sensitive_file("config/.env.production") == "high"
    assert scan.sensitive_file("keys/id_rsa") == "high"
    assert scan.sensitive_file(".env.example") is None
    assert scan.sensitive_file("src/app.py") is None


def test_parse_default_git_log_format():
    log = "\n".join(
        [
            "commit 1111111111111111111111111111111111111111",
            "Author: Dev <dev@example.com>",
            "Date:   Mon Jan 5 10:00:00 2026 +0000",
            "",
            "    Add config with password = 'notscanned-in-message'",
            "",
            "diff --git a/.env b/.env",
            "new file mode 100644",
            "index 0000000..e69de29",
            "--- /dev/null",
            "+++ b/.env",
            "@@ -0,0 +1,2 @@",
            f"+DB_PASSWORD={PASSWORD}",
            "+DEBUG=true",
            "diff --git a/app.py b/app.py",
            "--- a/app.py",
            "+++ b/app.py",
            "@@ -10,2 +10,3 @@ def x():",
            " context",
            f"+KEY = '{AWS}'  # gitleaks:allow",
            f"+OTHER = '{GH}'",
            f"-OLD = '{STRIPE}'",
        ]
    )
    found = scan.parse_log(log.splitlines(True))
    got = {(f["rule"], f["path"], f["line"]) for f in found}
    assert ("sensitive-file", ".env", None) in got
    assert ("env-assignment", ".env", 1) in got
    assert ("github-token", "app.py", 12) in got
    assert not any(f["rule"] == "aws-access-key-id" for f in found)  # allow comment
    assert not any(f["rule"] == "stripe-secret-key" for f in found)  # removed lines are not scanned
    assert all(f["commit"].startswith("1111") for f in found)


def test_history_scan_on_repo(repo):
    repo.commit("Add settings", {"config/settings.py": f"AWS_KEY = '{AWS}'\n"})
    repo.commit("Add env", {".env": f"API_TOKEN={PASSWORD}\n"})
    repo.commit("Remove env", {})
    repo.git("rm", "-q", ".env")
    repo.commit("Really remove env")
    repo.git("checkout", "-q", "-b", "side")
    repo.commit("Side branch key", {"deploy/key.pem": PRIV + "\nabc\n"})
    repo.git("checkout", "-q", "main")
    repo.commit("Copy settings", {"config/copy.py": f"AWS_KEY = '{AWS}'\n"})

    r = run_script(SKILL, SCAN, "--repo", str(repo.path), "--json")
    assert r.returncode == 1, r.stderr
    data = json.loads(r.stdout)
    assert AWS not in r.stdout and PASSWORD not in r.stdout
    by_rule = {}
    for f in data["findings"]:
        by_rule.setdefault(f["rule"], []).append(f)
    aws = by_rule["aws-access-key-id"]
    assert len(aws) == 1 and aws[0]["occurrences"] == 2
    assert aws[0]["path"] == "config/settings.py" and aws[0]["in_head"] is True
    env = [f for f in by_rule["sensitive-file"] if f["path"] == ".env"]
    assert env and env[0]["in_head"] is False
    assert any(f["path"] == "deploy/key.pem" for f in by_rule["private-key"])  # other branches are scanned

    r = run_script(SKILL, SCAN, "--repo", str(repo.path), "--rev", "main", "--allow", "config/*", "--json")
    data = json.loads(r.stdout)
    assert not any(f["rule"] == "aws-access-key-id" for f in data["findings"])
    assert not any(f["path"] == "deploy/key.pem" for f in data["findings"])


def test_history_scan_clean_repo_and_stdin(repo):
    r = run_script(SKILL, SCAN, "--repo", str(repo.path))
    assert r.returncode == 0 and "No secrets" in r.stdout
    log = repo.git("log", "-p", "--all")
    assert run_script(SKILL, SCAN, "--input", "-", stdin=log).returncode == 0


def test_history_scan_errors(tmp_path):
    assert run_script(SKILL, SCAN, "--repo", str(tmp_path / "nope")).returncode == 2
    assert run_script(SKILL, SCAN, "--input", str(tmp_path / "missing.txt")).returncode == 2


def test_parse_batch_check():
    text = "blob aaa 10 a.txt\nblob aaa 10 copy/a.txt\ntree bbb 50 dir\ncommit ccc 200\nblob ddd 5\n"
    parsed = {b["sha"]: b for b in blobs.parse_batch_check(text)}
    assert parsed["aaa"]["paths"] == ["a.txt", "copy/a.txt"]
    assert "bbb" not in parsed and parsed["ddd"]["paths"] == []


def test_large_blobs_on_repo(repo):
    repo.commit("Add dump", {"data/dump.bin": b"\x00" * (2 * 1024 * 1024 + 10)})
    repo.git("rm", "-q", "data/dump.bin")
    repo.commit("Drop dump")
    repo.commit("Add video", {"media/demo.bin": b"\x01" * (1024 * 1024 + 5)})
    r = run_script(SKILL, BLOBS, "--repo", str(repo.path), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    large = {b["paths"][0]: b for b in data["large"]}
    assert large["data/dump.bin"]["in_head"] is False
    assert large["media/demo.bin"]["in_head"] is True
    assert data["large"][0]["paths"] == ["data/dump.bin"]  # biggest first
    assert run_script(SKILL, BLOBS, "--repo", str(repo.path), "--fail-mb", "2").returncode == 1
    assert run_script(SKILL, BLOBS, "--repo", str(repo.path), "--fail-mb", "5").returncode == 0
    text = run_script(SKILL, BLOBS, "--repo", str(repo.path), "--min-mb", "0.5").stdout
    assert "deleted, history only" in text and "2.0 MB" in text


def test_large_blobs_input_and_errors(tmp_path):
    f = tmp_path / "batch.txt"
    f.write_text(f"blob abc {3 * 1024 * 1024} big.iso\nblob def 10 small.txt\n")
    data = json.loads(run_script(SKILL, BLOBS, "--input", str(f), "--json").stdout)
    assert [b["paths"] for b in data["large"]] == [["big.iso"]]
    assert run_script(SKILL, BLOBS, "--repo", str(tmp_path / "nope")).returncode == 2
