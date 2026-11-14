import importlib
import pkgutil
from pathlib import Path

import animecheck.checks as checks_pkg
from animecheck.checks.base import Check
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.io.cut_folder import load_cut
from animecheck.schemas import Report

CUTS = Path(__file__).parent / "fixtures" / "cuts"
CLEAN = ["clean", "clean_with_shadow", "within_tolerance", "small_region",
         "shadow_on_paint", "small_blob", "mark_near_line", "island_in_cell", "open_strand", "strand_alone"]


def test_every_check_class_is_registered() -> None:
    for m in pkgutil.iter_modules(checks_pkg.__path__):
        importlib.import_module(f"animecheck.checks.{m.name}")
    found = {c for c in Check.__subclasses__()}
    assert found == set(ALL_CHECKS)


def test_run_all_returns_a_report_with_cut_facts() -> None:
    report = run_all(load_cut(CUTS / "clean"))
    assert isinstance(report, Report)
    assert (report.cut_id, report.frame_count, report.drawing_count) == ("clean", 1, 1)
    assert report.seconds >= 0 and report.created[:2] == "20" and report.flags == []


def test_clean_fixtures_produce_zero_flags_through_every_check() -> None:
    for name in CLEAN:
        assert run_all(load_cut(CUTS / name)).flags == [], name


def test_broken_fixtures_are_caught_by_the_right_check() -> None:
    expect = {"wrong_color": "WRONG_COLOR", "missed_full": "MISSED_PAINT", "dust_line": "DUST", "dust_paint": "DUST",
              "shadow_colour_on_paint": "WRONG_LAYER", "trace_red": "TRACE_LEFT",
              "gap_top_3": "LINE_GAP", "gap_left_8": "LINE_GAP",
              "semi_transparent": "SEMI_TRANSPARENT", "minor_hole": "ALPHA_HOLE"}  # clean for the palette check (test_palette), a mistake for the Step 24 check; minor_hole is below MISSED_PAINT's blob size and is the pinhole ALPHA_HOLE reports
    for name, code in expect.items():
        assert {f.code for f in run_all(load_cut(CUTS / name)).flags} == {code}, name


def test_flags_from_different_checks_are_combined(tmp_path: Path) -> None:
    from tests.fixtures.builder import RIGHT, clean_line, clean_paint, fill, write_cut

    ln, pt = clean_line(), clean_paint()
    fill(ln, (4, 4, 5, 5), (20, 15, 15))  # dust
    fill(pt, RIGHT, (60, 200, 60))  # off-palette colour
    report = run_all(load_cut(write_cut(tmp_path / "c", line={"0001": ln}, paint={"0001": pt})))
    assert sorted(f.code for f in report.flags) == ["DUST", "WRONG_COLOR"]
