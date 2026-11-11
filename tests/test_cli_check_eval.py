"""CLI wiring for `check` and `eval` (the checks themselves are tested in their own files)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.synthetic.evalset import make_evalset

SMALL = dict(width=640, height=360, drawings=6)


@pytest.fixture(scope="module")
def evalset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("cli_eval") / "set"
    make_evalset(out, seeds=2, errors=8, **SMALL)
    return out


def test_check_writes_html_and_json_reports(evalset: Path, tmp_path: Path) -> None:
    out = tmp_path / "report.html"
    res = CliRunner().invoke(app, ["check", str(evalset / "cut_001_broken"), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "problems found" in res.output
    assert out.is_file() and "<html" in out.read_text(encoding="utf-8").lower()
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert data["cut_id"] == "001" and data["flags"]


def test_check_on_a_clean_cut_finds_nothing(evalset: Path, tmp_path: Path) -> None:
    res = CliRunner().invoke(app, ["check", str(evalset / "cut_001"), "--out", str(tmp_path / "r.html")])
    assert res.exit_code == 0, res.output
    assert res.output.startswith("0 problems found")


def test_check_rejects_a_non_cut_folder(tmp_path: Path) -> None:
    assert CliRunner().invoke(app, ["check", str(tmp_path), "--out", str(tmp_path / "r.html")]).exit_code == 1


def test_eval_prints_the_table_and_clean_cut_line(evalset: Path) -> None:
    res = CliRunner().invoke(app, ["eval", "--dir", str(evalset)])
    assert res.exit_code == 0, res.output
    assert "injected" in res.output and "precision" in res.output
    assert "FRAME_ORDER" in res.output
    assert "Clean cuts: 0 flags across 2 cuts" in res.output


def test_eval_without_broken_folders_fails(tmp_path: Path) -> None:
    assert CliRunner().invoke(app, ["eval", "--dir", str(tmp_path)]).exit_code == 1


def test_eval_gives_the_same_table_in_parallel_and_one_by_one(evalset: Path) -> None:
    serial = CliRunner().invoke(app, ["eval", "--dir", str(evalset), "--jobs", "1"])
    parallel = CliRunner().invoke(app, ["eval", "--dir", str(evalset), "--jobs", "2"])
    assert serial.exit_code == 0 and parallel.exit_code == 0, (serial.output, parallel.output)
    assert serial.output == parallel.output


def test_fix_writes_a_new_folder_and_leaves_the_original_alone(evalset: Path, tmp_path: Path) -> None:
    import hashlib

    def digest(root: Path) -> dict[str, str]:
        return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}

    src, out = evalset / "cut_001_broken", tmp_path / "fixed"
    before = digest(src)
    res = CliRunner().invoke(app, ["fix", str(src), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "fixes applied" in res.output and (out / "fixes.json").is_file()
    assert digest(src) == before
    assert CliRunner().invoke(app, ["fix", str(src), "--out", str(out)]).exit_code == 1  # will not overwrite
    assert CliRunner().invoke(app, ["fix", str(src), "--out", str(src / "inside")]).exit_code == 1
