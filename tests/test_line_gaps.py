from pathlib import Path

import pytest

from animecheck.checks.line_gaps import LineGapCheck
from animecheck.io.cut_folder import load_cut

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def run(name: str):
    return LineGapCheck().run(load_cut(CUTS / name))


# Zero flags on clean fixtures is mandatory: any fixture without a broken line must be silent.
CLEAN = ["clean", "clean_with_shadow", "within_tolerance", "wrong_color", "missed_full", "missed_blob",
         "minor_hole", "island_in_cell", "dust_paint", "shadow_colour_on_paint", "open_strand", "strand_alone"]


@pytest.mark.parametrize("name", CLEAN)
def test_clean_fixtures_have_zero_flags(name: str) -> None:
    assert run(name) == []


def test_example_cut_has_zero_flags() -> None:
    assert LineGapCheck().run(load_cut(Path(__file__).parent.parent / "examples" / "cut_001")) == []


def test_three_px_gap_in_a_line_is_flagged_once() -> None:
    (flag,) = run("gap_top_3")
    assert flag.code == "LINE_GAP"
    assert (flag.layer, flag.drawing, flag.frames) == ("A", "0001", [1])
    assert flag.severity == "medium"
    x, y, w, h = flag.bbox
    assert x <= 20 and x + w >= 23 and y <= 12 and y + h >= 14  # covers the gap
    assert "線" in flag.message_ja and "broken" in flag.message_en.lower()


@pytest.mark.parametrize("name", ["gap_left_8", "gap_left_10"])
def test_gaps_up_to_ten_px_are_flagged_with_straight_line_confidence(name: str) -> None:
    (flag,) = run(name)
    assert flag.confidence == 0.8
    x, y, w, h = flag.bbox
    assert x <= 13 <= x + w and y <= 28 and y + h >= 33  # around the broken stretch of the left line


def test_gap_wider_than_ten_px_is_not_flagged() -> None:
    assert run("gap_left_14") == []


def test_strokes_that_face_each_other_are_a_gap() -> None:
    (flag,) = run("strokes_facing")
    assert flag.confidence == 0.8


def test_opened_corner_is_caught_by_the_endpoint_pair_even_at_45_degrees() -> None:
    (flag,) = run("gap_corner")
    assert flag.confidence == 0.8


def test_divider_that_stops_short_of_the_outline_is_caught_by_the_closing_test() -> None:
    (flag,) = run("gap_divider")  # only one stroke end: no partner to pair with
    assert flag.confidence == 0.7
    x, y, w, h = flag.bbox
    assert x <= 32 <= x + w and y <= 47 <= y + h
