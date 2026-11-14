"""The git hooks in scripts/hooks, run in a throwaway repository: the pre-commit guard for private data, the pre-push test gate, the installer."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "scripts" / "hooks"


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check, env=env)


def load_installer():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("install_hooks", ROOT / "scripts" / "install_hooks.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    load_installer().install(r)
    return r


def stage(repo: Path, rel: str) -> None:
    f = repo / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x")
    git(repo, "add", "-f", rel)


@pytest.mark.parametrize("rel", [
    "realframes/a.png", "realframes_out/cuts/a/cut.json", "synthetic/evalset/x.png", "shots/frame.PSD", "a.tga", "deep/er/scan.tif", "scan.tiff", "clip.mp4",
    "tests/not_fixtures/a.tga", "tests/fixtures_extra/a.psd", "keys/licence_private.key", "licence_private_backup.txt", "deploy/server.pem", "a/b.KEY",
])
def test_private_data_cannot_be_committed(repo: Path, rel: str) -> None:
    stage(repo, rel)
    r = git(repo, "commit", "-q", "-m", "x", check=False)
    assert r.returncode != 0 and rel in r.stderr
    assert git(repo, "log", "--oneline", check=False).returncode != 0  # nothing was committed


@pytest.mark.parametrize("rel", ["tests/fixtures/cut.tga", "tests/fixtures/a/b.psd", "animecheck/x.py", "README.md", "tests/test_tga.py", "realframes_notes.txt", "licence.json", "animecheck/licence.py", "scripts/make_licence.py"])
def test_ordinary_files_and_fixtures_can_be_committed(repo: Path, rel: str) -> None:
    stage(repo, rel)
    assert git(repo, "commit", "-q", "-m", "x", check=False).returncode == 0


def test_removing_a_file_is_not_blocked(repo: Path) -> None:
    stage(repo, "README.md")
    git(repo, "commit", "-q", "-m", "one")
    stage(repo, "tests/fixtures/ok.tga")
    git(repo, "commit", "-q", "-m", "two")
    git(repo, "rm", "-q", "tests/fixtures/ok.tga")
    assert git(repo, "commit", "-q", "-m", "three", check=False).returncode == 0


def pytest_project(repo: Path, passing: bool) -> None:
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "test_x.py").write_text(f"def test_x():\n    assert {passing}\n")


@pytest.mark.skipif(sys.platform == "win32", reason="the git hooks are shell scripts")
@pytest.mark.parametrize("passing,blocked", [(True, False), (False, True)])
def test_pre_push_runs_pytest_and_blocks_on_failure(repo: Path, passing: bool, blocked: bool) -> None:
    pytest_project(repo, passing)
    (repo / "pkg" / "__pycache__").mkdir(parents=True)
    (repo / "pkg" / "__pycache__" / "stale.pyc").write_bytes(b"x")
    r = subprocess.run([str(repo / ".git" / "hooks" / "pre-push")], cwd=repo, capture_output=True, text=True,
                       env={**os.environ, "ANIMECHECK_PYTHON": sys.executable})
    assert (r.returncode != 0) is blocked, r.stdout + r.stderr
    assert not (repo / "pkg" / "__pycache__" / "stale.pyc").exists()  # the cache was cleared first
    if blocked:
        assert "Push blocked" in r.stderr


def test_the_installer_installs_executable_hooks_and_keeps_a_different_old_one(tmp_path: Path) -> None:
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q")
    old = r / ".git" / "hooks" / "pre-push"
    old.write_text("#!/bin/sh\nexit 0\n")
    written = load_installer().install(r)
    assert {p.name for p in written} == {"pre-commit", "pre-push"}
    assert all(os.access(p, os.X_OK) for p in written)
    assert (r / ".git" / "hooks" / "pre-push.bak").read_text() == "#!/bin/sh\nexit 0\n"
    assert b"\r" not in (r / ".git" / "hooks" / "pre-commit").read_bytes()


def test_the_installer_refuses_a_folder_that_is_not_a_clone(tmp_path: Path) -> None:
    assert load_installer().main(["install_hooks.py", str(tmp_path)]) == 1
