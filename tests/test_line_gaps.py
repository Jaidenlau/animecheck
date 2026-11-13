from pathlib import Path

import cv2
import numpy as np
import pytest

from animecheck import config
from animecheck.checks.line_gaps import LineGapCheck, _End, detect_gaps, gap_confidence, paint_consequence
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


def run_leaking(name: str, tmp_path: Path):  # type: ignore[no-untyped-def]
    """The fixture with the leak a real gap causes: skin painted over the boundary around the middle of the gap."""
    import shutil

    from PIL import Image

    root = tmp_path / name
    shutil.copytree(CUTS / name, root)
    cut = load_cut(root)
    (box, _, _) = detect_gaps(np.asarray(Image.open(root / "line" / "A_0001.png").convert("RGBA")))[0]
    paint = np.asarray(Image.open(root / "paint" / "A_0001.png").convert("RGBA")).copy()
    cv2.circle(paint, (box[0] + box[2] // 2, box[1] + box[3] // 2), 4, (255, 220, 190, 255), -1)
    Image.fromarray(paint, "RGBA").save(root / "paint" / "A_0001.png")
    return LineGapCheck().run(load_cut(root))


@pytest.mark.parametrize("name", ["gap_left_8", "gap_left_10"])
def test_gaps_up_to_ten_px_are_flagged_with_straight_line_confidence(name: str, tmp_path: Path) -> None:
    (flag,) = run_leaking(name, tmp_path)
    assert flag.confidence == config.LINE_GAP_CONSEQUENCE_CONFIDENCE == 0.9
    x, y, w, h = flag.bbox
    assert x <= 13 <= x + w and y <= 28 and y + h >= 33  # around the broken stretch of the left line


def test_gap_wider_than_ten_px_is_not_flagged() -> None:
    assert run("gap_left_14") == []


def test_a_straight_blunt_gap_with_correct_paint_scores_075() -> None:
    (flag,) = run("gap_left_8")  # one line cut cleanly in two, full width to both ends
    assert flag.confidence == config.LINE_GAP_BLUNT_CONFIDENCE == 0.75


def test_strokes_facing_across_a_slit_with_correct_paint_are_only_a_low_confidence_question() -> None:
    (flag,) = run("strokes_facing")
    assert flag.confidence == config.LINE_GAP_NO_CONSEQUENCE_CONFIDENCE < config.REPORT_MIN_CONFIDENCE


def test_opened_corner_is_caught_by_the_endpoint_pair_even_at_45_degrees() -> None:
    (flag,) = run("gap_corner")  # found by the endpoint pair; its paint is correct on both sides, so only a low-confidence question
    assert flag.confidence == config.LINE_GAP_NO_CONSEQUENCE_CONFIDENCE


def test_a_lone_divider_end_next_to_the_outline_is_not_flagged() -> None:
    """SPEC 7.4: only a break whose two ends point at each other. A single end near another line may be an open end
    (a hair strand stopping near the body line); on the 50-cut evalset the lone-end rule found 0 injected gaps and
    raised 12 false alarms on clean hair art, so it was removed."""
    assert run("gap_divider") == []

def _line_image(strokes: list[tuple[int, int, int, int]], h: int = 80, w: int = 50) -> np.ndarray:
    """A hand-made line layer: black 3 px strokes given as (x0, y0, x1, y1), alpha 255."""
    img = np.zeros((h, w, 4), np.uint8)
    for x0, y0, x1, y1 in strokes:
        cv2.line(img, (x0, y0), (x1, y1), (0, 0, 0, 255), 3)
    return img


def test_hand_made_break_in_one_line_is_flagged() -> None:
    line = _line_image([(25, 5, 25, 30), (25, 37, 25, 70)])  # one vertical line with a gap of 7 px
    (box, conf, _gap), = detect_gaps(line)
    assert conf == 0.8 and box[1] <= 31 and box[1] + box[3] >= 36


def test_two_edges_ending_side_by_side_are_an_open_tip_not_a_gap() -> None:
    """The same break, but the upper line is the two edges of a tapering tip: both end together, pointing the same way."""
    line = _line_image([(21, 5, 21, 30), (29, 5, 29, 30), (25, 37, 25, 70)])
    assert detect_gaps(line) == []


SKIN = (255, 220, 190, 255)


def _paint_left_skin(width: int = 30) -> np.ndarray:
    """Skin left of x = ``width``, transparent right of it: a vertical boundary that a line along x = 30 would sit on."""
    paint = np.zeros((60, 60, 4), np.uint8)
    paint[:, :width] = SKIN
    return paint


def test_correct_paint_on_both_sides_of_a_gap_is_no_consequence() -> None:
    assert not paint_consequence(_paint_left_skin(), (30, 20), (30, 30))


def test_paint_that_ran_across_the_gap_is_a_consequence() -> None:
    paint = _paint_left_skin()
    cv2.circle(paint, (30, 25), 4, SKIN, -1)  # skin leaked over the boundary around the middle of the gap
    assert paint_consequence(paint, (30, 20), (30, 30))


def test_a_leak_into_a_hair_thin_sliver_is_not_read_as_a_consequence() -> None:
    paint = np.zeros((60, 60, 4), np.uint8)
    paint[:, 27:31] = SKIN  # a 4 px strand of paint: nothing wide enough to leak across
    cv2.circle(paint, (30, 25), 4, SKIN, -1)
    assert not paint_consequence(paint, (30, 20), (30, 30))


def test_an_unpainted_hole_at_the_gap_is_a_consequence() -> None:
    paint = np.zeros((60, 60, 4), np.uint8)
    paint[:] = SKIN
    cv2.circle(paint, (30, 25), 3, (0, 0, 0, 0), -1)  # painted all round, but not at the gap
    assert paint_consequence(paint, (30, 20), (30, 30))


def test_two_outlines_facing_across_a_background_slit_are_not_a_leak() -> None:
    paint = np.zeros((60, 60, 4), np.uint8)
    paint[:] = SKIN
    paint[:, 28:31] = 0  # a 3 px slit of background between two fingers, running down the page
    assert not paint_consequence(paint, (20, 30), (38, 30))  # ends on either side of it, facing across it


def _ends(taper_a: float | None, taper_b: float | None, offset: int = 0) -> tuple[_End, _End]:
    """Two ends 8 px apart on a vertical line, pointing at each other; ``offset`` slides the lower one sideways."""
    return (_End(20, 10, (0.0, -1.0), 50, taper=taper_a), _End(20 + offset, 18, (0.0, 1.0), 50, taper=taper_b))


def test_blunt_collinear_ends_score_075_without_a_paint_consequence() -> None:
    assert gap_confidence(*_ends(1.0, 0.95), consequence=False) == 0.75


def test_a_paint_consequence_scores_09_whatever_the_ends() -> None:
    assert gap_confidence(*_ends(0.3, 0.3), consequence=True) == 0.9


def test_a_tapering_end_stays_low() -> None:
    assert gap_confidence(*_ends(1.0, 0.5), consequence=False) == 0.4
    assert gap_confidence(*_ends(0.5, 0.5), consequence=False) == 0.4


def test_blunt_ends_side_by_side_instead_of_in_line_stay_low() -> None:
    assert gap_confidence(*_ends(1.0, 1.0, offset=3), consequence=False) == 0.4


def test_an_end_of_unknown_width_stays_low() -> None:
    assert gap_confidence(*_ends(None, 1.0), consequence=False) == 0.4


@pytest.mark.parametrize("seed", [pytest.param(s, marks=pytest.mark.xfail(strict=True, reason="KNOWN_LIMITS.md: open strand tip on resized art")) for s in (1, 6)])
def test_resized_hair_strands_open_tip_is_not_a_line_gap(tmp_path, seed: int) -> None:  # type: ignore[no-untyped-def]
    from animecheck import config
    from animecheck.checks.runner import run_all
    from animecheck.io.cut_folder import load_cut
    from animecheck.synthetic.generate import GenerateParams, generate_cut

    out = generate_cut(tmp_path / "c", GenerateParams(seed=seed, width=1280, height=720, drawings=4, presets=["resized", "close_colors", "hair_strands"]))
    flags = [f for f in run_all(load_cut(out)).flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert flags == [], [(f.code, f.drawing, f.bbox, f.confidence) for f in flags]
