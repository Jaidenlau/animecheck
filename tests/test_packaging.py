"""The CI and packaging files: what triggers them (cheap CI: Windows and Linux on pushes to main, macOS only by hand) and that the build command is what we expect."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_ci_runs_windows_and_linux_on_push_to_main_and_macos_only_by_hand() -> None:
    ci = _text(".github/workflows/ci.yml")
    assert "branches: [main]" in ci and "workflow_dispatch" in ci
    assert "os: [ubuntu-latest, windows-latest]" in ci
    mac = ci.split("test-macos:")[1]
    assert "github.event_name == 'workflow_dispatch'" in mac and "inputs.macos" in mac
    assert "macos" not in ci.split("test-macos:")[0].split("matrix:")[1].split("steps:")[0]


def test_the_app_build_is_manual_and_pyinstaller_is_not_a_project_dependency() -> None:
    b = _text(".github/workflows/build.yml")
    assert "workflow_dispatch" in b and "push:" not in b and "if: inputs.mac" in b
    assert "pyinstaller" in b.lower() and "pyinstaller" not in _text("pyproject.toml").lower()
    assert "Passato-windows.zip" in b and "Passato-mac.zip" in b


def test_the_build_command_and_the_entry_point() -> None:
    spec = importlib.util.spec_from_file_location("build_pyinstaller", ROOT / "scripts" / "build_pyinstaller.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    cmd = mod.command()
    assert "PyInstaller" in cmd and "--onedir" in cmd and "Passato" in cmd and cmd[-1].endswith("passato_app.py")
    assert (ROOT / "scripts" / "passato_app.py").is_file()
    assert "studio" in _text("scripts/passato_app.py")


def test_the_windows_build_writes_a_sha256_file_and_a_fresh_machine_tests_the_unzipped_app() -> None:
    b = _text(".github/workflows/build.yml")
    assert "Passato-windows.zip.sha256" in b and "Get-FileHash" in b and "SHA256" in b
    win_test = b.split("windows-clean-test:")[1].split("  mac:")[0]
    assert "needs: windows" in win_test and "runs-on: windows-latest" in win_test and "ci_windows_smoke.ps1" in win_test
    assert "download-artifact" in win_test and "setup-python" not in win_test, "the clean machine has no Python set up"
    assert '".[web,psd]"' in b, "PSD deliveries must work in the packaged app"


def test_the_clean_pc_script_checks_what_the_pilot_needs() -> None:
    ps = _text("scripts/ci_windows_smoke.ps1")
    for needle in ("Expand-Archive", "Get-FileHash", "cut_flagged", "cut_pass", "retake_list_ja.xlsx", "retake_list_ja.html", "report.json", "Traceback", "-PsdSample", "Python"):
        assert needle in ps, needle
    assert "(@('cut_flagged', 9), @('cut_pass', 0))" in ps.replace("\n", " ").replace("  ", " ")


def test_the_packaged_app_collects_psd_tools() -> None:
    spec = importlib.util.spec_from_file_location("build_pyinstaller", ROOT / "scripts" / "build_pyinstaller.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    assert "psd_tools" in mod.command()


def test_a_console_that_cannot_show_japanese_does_not_stop_a_run(tmp_path: Path) -> None:
    """Windows consoles on a western code page, and output redirected to a file, cannot encode 合格: the command must still finish."""
    import os
    import subprocess
    import sys

    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    code = "from animecheck.cli import app; app()"
    res = subprocess.run([sys.executable, "-c", code, "run", str(ROOT / "demo" / "cut_pass"), "--out", str(tmp_path / "out")], env=env, capture_output=True, timeout=300)
    assert res.returncode == 0, res.stderr.decode("utf-8", "replace")[-600:]
    assert b"Traceback" not in res.stderr and (tmp_path / "out" / "retake_list_ja.html").is_file()


def test_the_workflow_files_have_one_of_each_top_level_key() -> None:
    """A duplicated block (jobs:, permissions:, on:) makes GitHub refuse the whole file, and nothing else notices until someone runs it."""
    for rel in (".github/workflows/build.yml", ".github/workflows/ci.yml"):
        top = [ln.split(":")[0] for ln in _text(rel).splitlines() if ln and not ln[0].isspace() and not ln.startswith("#") and ":" in ln]
        assert len(top) == len(set(top)), (rel, top)
        assert {"name", "on", "jobs"} <= set(top)
    b = _text(".github/workflows/build.yml")
    assert [ln.strip() for ln in b.splitlines() if ln.startswith("  ") and not ln.startswith("   ") and ln.strip().endswith(":") and ln.strip() in ("windows:", "windows-clean-test:", "mac:")] == ["windows:", "windows-clean-test:", "mac:"]
