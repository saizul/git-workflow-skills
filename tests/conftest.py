"""Shared helpers: import skill scripts by path and build throwaway git repositories."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

HAS_GIT = shutil.which("git") is not None
requires_git = pytest.mark.skipif(not HAS_GIT, reason="git is not installed")

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test User",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test User",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_TERMINAL_PROMPT": "0",
    "LC_ALL": "C",
}


@pytest.fixture(autouse=True)
def isolated_git_env(monkeypatch):
    """Keep the developer's global git config (signing, hooks, aliases) out of the tests."""
    for key, value in GIT_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("GIT_DIR", raising=False)
    monkeypatch.delenv("GIT_WORK_TREE", raising=False)


def load_script(skill: str, filename: str):
    path = SKILLS / skill / "scripts" / filename
    name = f"skill_{skill.replace('-', '_')}_{path.stem}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run_script(skill: str, filename: str, *args: str, stdin: str | None = None, cwd: Path | None = None):
    path = SKILLS / skill / "scripts" / filename
    return subprocess.run(
        [sys.executable, str(path), *args],
        capture_output=True,
        text=True,
        input=stdin,
        timeout=60,
        check=False,
        cwd=cwd,
    )


class Repo:
    """A small git repository in a temp folder with helpers for building history."""

    def __init__(self, path: Path):
        self.path = path
        self._tick = 0

    def git(self, *args: str, env: dict | None = None, check: bool = True) -> str:
        full_env = dict(os.environ)
        if env:
            full_env.update(env)
        r = subprocess.run(
            ["git", "-C", str(self.path), *args],
            capture_output=True,
            text=True,
            check=False,
            env=full_env,
        )
        if check and r.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {r.stderr}")
        return r.stdout.strip()

    def write(self, rel: str, content: str | bytes) -> Path:
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content)
        return p

    def commit(self, message: str, files: dict | None = None, date: str | None = None) -> str:
        for rel, content in (files or {}).items():
            self.write(rel, content)
        self.git("add", "-A")
        self._tick += 1
        when = date or f"2026-01-01T00:{self._tick // 60:02d}:{self._tick % 60:02d}+00:00"
        self.git(
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            message,
            env={"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when},
        )
        return self.git("rev-parse", "HEAD")


def init_repo(path: Path, branch: str = "main") -> Repo:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", branch, str(path)], check=True, capture_output=True)
    repo = Repo(path)
    repo.git("config", "commit.gpgsign", "false")
    repo.git("config", "core.autocrlf", "false")
    return repo


@pytest.fixture
def repo(tmp_path) -> Repo:
    if not HAS_GIT:
        pytest.skip("git is not installed")
    r = init_repo(tmp_path / "work")
    r.commit("Initial commit", {"README.md": "# demo\n"})
    return r


@pytest.fixture
def remote_pair(tmp_path):
    """A bare 'origin' plus a clone with main pushed; returns (work_repo, origin_path)."""
    if not HAS_GIT:
        pytest.skip("git is not installed")
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True, capture_output=True)
    work = init_repo(tmp_path / "work")
    work.commit("Initial commit", {"README.md": "# demo\n"})
    work.git("remote", "add", "origin", str(origin))
    work.git("push", "-q", "-u", "origin", "main")
    work.git("remote", "set-head", "origin", "main")
    return work, origin
