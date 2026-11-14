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


# ---------------------------------------------------------------- memory: estimate, admission, budget

def test_the_estimate_is_above_every_measured_peak_and_grows_with_the_frame() -> None:
    from animecheck.batch import estimate_peak_mb

    measured = [(1280, 720, 10, 262), (1280, 720, 43, 396), (1920, 1080, 10, 451), (1920, 1080, 51, 752),
                (2560, 1440, 10, 552), (2560, 1440, 43, 581), (3840, 2160, 10, 1189), (3840, 2160, 48, 1207)]  # MB, one cut per process
    for w, h, n, peak in measured:
        assert estimate_peak_mb(w, h, n) >= peak, (w, h, n)
    assert estimate_peak_mb(3840, 2160, 10) > estimate_peak_mb(1920, 1080, 10) > estimate_peak_mb(1280, 720, 10)
    assert estimate_peak_mb(1920, 1080, 50) > estimate_peak_mb(1920, 1080, 10)


def test_admission_keeps_the_running_estimates_inside_the_budget() -> None:
    from animecheck.batch import admit

    assert admit([], 99_999, 1000), "a cut bigger than the whole budget still runs, alone"
    assert admit([400], 500, 1000) and admit([400, 400], 200, 1000)
    assert not admit([400, 400], 300, 1000) and not admit([900], 200, 1000)
    # four 2.2 GB cuts on a 4.8 GB budget (60% of 8 GB): never more than two at once
    running: list[float] = []
    for _ in range(4):
        if admit(running, 2200, 4800):
            running.append(2200)
    assert running == [2200, 2200]


def test_the_default_budget_is_a_share_of_the_machine_and_falls_back_when_ram_is_unknown(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import os

    from animecheck import batch

    assert batch.default_memory_mb() > 256
    monkeypatch.setattr(os, "sysconf", lambda name: (_ for _ in ()).throw(ValueError(name)), raising=False)
    assert batch.default_memory_mb() == batch.FALLBACK_MEMORY_MB
    pages = {"SC_PAGE_SIZE": 16384, "SC_PHYS_PAGES": 8 * 1024 * 1024 * 1024 // 16384}
    monkeypatch.setattr(os, "sysconf", lambda name: pages[name], raising=False)
    assert abs(batch.default_memory_mb() - 0.6 * 8192) < 1  # 60% of an 8 GB machine


def test_a_cut_folder_is_estimated_from_its_files_and_an_unreadable_one_gets_a_guess(episode: Path, tmp_path: Path) -> None:
    from animecheck.batch import estimate_folder_mb

    assert estimate_folder_mb(episode / "c001") > 250
    assert estimate_folder_mb(episode / "c004") == 600.0  # no cut.json


def test_a_tiny_memory_budget_still_finishes_every_cut(episode: Path, tmp_path: Path) -> None:
    rows = run_batch(episode, tmp_path / "r", jobs=3, memory_mb=1.0)  # nothing ever fits beside another: one at a time
    assert sorted(r.cut for r in rows) == ["c001", "c002", "c003", "c004", "c005"]
    assert {r.cut for r in rows if r.error} == {"c004", "c005"}


def test_the_batch_command_takes_a_memory_option(episode: Path, tmp_path: Path) -> None:
    res = CliRunner().invoke(app, ["batch", str(episode), "--out", str(tmp_path / "o"), "--jobs", "2", "--memory-gb", "8"])
    assert res.exit_code == 0, res.output
    assert "5 cuts, 2 failed" in res.output
