from pathlib import Path

from animecheck.checks.trace_lines import TraceLinesCheck
from animecheck.io.cut_folder import load_cut

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def run(name: str):
    return TraceLinesCheck().run(load_cut(CUTS / name))


def test_clean_cut_has_zero_flags() -> None:
    assert run("clean") == []


def test_red_trace_segment_is_flagged() -> None:
    (flag,) = run("trace_red")
    assert flag.code == "TRACE_LEFT"
    assert (flag.layer, flag.drawing, flag.frames) == ("A", "0001", [1])
    assert (flag.confidence, flag.severity) == (0.9, "medium")
    assert flag.bbox == (18, 20, 8, 3)
    assert "red" in flag.message_en and "色トレス" in flag.message_ja


def test_blue_trace_segment_is_flagged() -> None:
    (flag,) = run("trace_blue")
    assert "blue" in flag.message_en


def test_colour_within_delta_e_10_of_a_trace_colour_is_flagged() -> None:
    assert len(run("trace_near_red")) == 1


def test_segment_of_15_px_or_less_is_ignored() -> None:
    assert run("trace_short") == []


def test_dark_line_colours_are_not_trace_colours() -> None:
    assert run("trace_dark_brown") == []
