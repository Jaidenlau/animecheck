"""Batch mode: a report per cut, a summary worst first, and a broken cut never stops the run."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck.batch import CutRow, run_batch, worst_first
from animecheck.cli import app

CUTS = Path(__file__).parent / "fixtures" / "cuts"


@pytest.fixture()
def episode(tmp_path: Path) -> Path:
    ep = tmp_path / "ep01"
    ep.mkdir()
    shutil.copytree(CUTS / "clean", ep / "c001")
    shutil.copytree(CUTS / "wrong_color", ep / "c002")  # one high-severity flag
    shutil.copytree(CUTS / "dust_line", ep / "c003")  # a medium one
    (ep / "c004").mkdir()  # not a cut at all: no cut.json
    broken = ep / "c005"
    shutil.copytree(CUTS / "clean", broken)
    (broken / "palette.json").write_text("{not json", encoding="utf-8")  # a cut whose files are corrupt
    return ep


@pytest.mark.parametrize("jobs", [1, 2])
def test_every_cut_gets_a_report_and_a_failing_cut_does_not_stop_the_run(episode: Path, tmp_path: Path, jobs: int) -> None:
    out = tmp_path / "reports"
    rows = run_batch(episode, out, jobs=jobs)
    assert sorted(r.cut for r in rows) == ["c001", "c002", "c003", "c004", "c005"]
    failed = {r.cut: r.error for r in rows if r.error}
    assert set(failed) == {"c004", "c005"} and all(failed.values())
    for name in ("c001", "c002", "c003"):
        assert (out / f"{name}.html").is_file() and json.loads((out / f"{name}.json").read_text(encoding="utf-8"))["flags"] is not None
    assert not (out / "c004.html").exists()


def test_summary_is_sorted_worst_first_with_failures_on_top(episode: Path, tmp_path: Path) -> None:
    rows = run_batch(episode, tmp_path / "r", jobs=1)
    names = [r.cut for r in rows]
    assert set(names[:2]) == {"c004", "c005"}  # could not be checked: look at these first
    assert names[2:] == ["c002", "c003", "c001"]  # high before medium before clean
    page = (tmp_path / "r" / "index.html").read_text(encoding="utf-8")
    assert page.index("c002") < page.index("c003") < page.index("c001")
    assert 'href="c002.html"' in page and "failed" in page
    summary = json.loads((tmp_path / "r" / "summary.json").read_text(encoding="utf-8"))
    assert [r["cut"] for r in summary] == names


def test_counts_are_those_of_the_displayed_flags(episode: Path, tmp_path: Path) -> None:
    rows = {r.cut: r for r in run_batch(episode, tmp_path / "r", jobs=1)}
    assert (rows["c001"].high, rows["c001"].medium, rows["c001"].low) == (0, 0, 0)
    assert rows["c002"].high >= 1 and rows["c003"].medium >= 1


def test_error_text_in_the_page_is_escaped(tmp_path: Path) -> None:
    from animecheck.batch import render_summary

    page = render_summary("ep", [CutRow(cut="<b>x</b>", error="bad <script>alert(1)</script>")])
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_worst_first_orders_by_high_then_medium_then_low() -> None:
    rows = [CutRow(cut="a", high=1, medium=0), CutRow(cut="b", high=1, medium=5), CutRow(cut="c", high=0, medium=9), CutRow(cut="d", high=1, medium=5, low=2)]
    assert [r.cut for r in worst_first(rows)] == ["d", "b", "a", "c"]


def test_batch_command_runs_and_reports_the_summary(episode: Path, tmp_path: Path) -> None:
    res = CliRunner().invoke(app, ["batch", str(episode), "--out", str(tmp_path / "o"), "--jobs", "1"])
    assert res.exit_code == 0, res.output
    assert "5 cuts, 2 failed" in res.output and (tmp_path / "o" / "index.html").is_file()
    assert CliRunner().invoke(app, ["batch", str(tmp_path / "nope"), "--out", str(tmp_path / "o2")]).exit_code == 1
