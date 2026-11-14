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
