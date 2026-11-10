from pathlib import Path

import numpy as np

from animecheck.checks.flicker import FlickerCheck
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import RIGHT, clean_line, clean_paint, fill, write_cut

HAIR = (40, 40, 60)


def make(tmp: Path, shirt_colours: list[tuple[int, int, int]], shift: bool = False, drift: int = 0) -> Path:
    """One drawing per entry; the shirt cell takes the given colour. Optionally the figure drifts 2 px,
    or moves ``drift`` px right more with every drawing."""
    line, paint = {}, {}
    for i, colour in enumerate(shirt_colours):
        ln, pt = clean_line(), clean_paint()
        fill(pt, RIGHT, colour)
        if shift and i:
            ln, pt = np.roll(ln, (1, 2), axis=(0, 1)), np.roll(pt, (1, 2), axis=(0, 1))
        if drift and i:
            ln, pt = np.roll(ln, i * drift, axis=1), np.roll(pt, i * drift, axis=1)
        n = f"{i + 1:04d}"
        line[n], paint[n] = ln, pt
    sheet = "frame,A\n" + "".join(f"{i + 1},{i + 1:04d}\n" for i in range(len(shirt_colours)))
    return write_cut(tmp / "c", line=line, paint=paint, timesheet=sheet)


def run(root: Path):
    return FlickerCheck().run(load_cut(root))


SHIRT = (200, 40, 40)


def test_steady_colours_have_zero_flags(tmp_path: Path) -> None:
    assert run(make(tmp_path, [SHIRT] * 4, shift=True)) == []


def test_one_drawing_flip_and_back_is_flicker_even_when_the_figure_drifts(tmp_path: Path) -> None:
    (flag,) = run(make(tmp_path, [SHIRT, HAIR, SHIRT], shift=True))
    assert flag.code == "FLICKER"
    assert (flag.layer, flag.drawing, flag.frames) == ("A", "0002", [2])
    assert (flag.confidence, flag.severity) == (0.85, "high")
    x, y, w, h = flag.bbox
    assert 34 <= x and x + w <= 52 and 15 <= y and y + h <= 52  # on the shifted shirt cell
    assert "shirt" in flag.message_en and "hair" in flag.message_en


def test_two_drawing_flip_and_back_flags_both_drawings(tmp_path: Path) -> None:
    flags = run(make(tmp_path, [SHIRT, HAIR, HAIR, SHIRT]))
    assert [(f.drawing, f.confidence) for f in flags] == [("0002", 0.85), ("0003", 0.85)]


def test_change_that_stays_is_low_confidence_050(tmp_path: Path) -> None:
    (flag,) = run(make(tmp_path, [SHIRT, SHIRT, HAIR, HAIR]))
    assert (flag.drawing, flag.confidence, flag.severity) == ("0003", 0.5, "low")
    assert "intentional" in flag.message_en


def test_long_detour_back_to_the_original_is_not_flagged(tmp_path: Path) -> None:
    assert run(make(tmp_path, [SHIRT, HAIR, HAIR, HAIR, SHIRT])) == []


def test_off_palette_colour_is_left_to_the_palette_check(tmp_path: Path) -> None:
    assert run(make(tmp_path, [SHIRT, (60, 200, 60), SHIRT])) == []


def test_flicker_is_found_when_the_figure_moves_by_more_than_half_a_region(tmp_path: Path) -> None:
    # 6 px per drawing on a 15 px wide cell: unaligned overlap is 0.43, below the 0.5 match threshold
    (flag,) = run(make(tmp_path, [SHIRT, HAIR, SHIRT], drift=6))
    assert (flag.drawing, flag.confidence, flag.severity) == ("0002", 0.85, "high")
    x, y, w, h = flag.bbox
    assert 40 <= x and x + w <= 64 and 15 <= y and y + h <= 52  # on the moved shirt cell


def test_unaligned_matching_would_have_missed_it(tmp_path: Path) -> None:
    from animecheck.checks import flicker

    root = make(tmp_path, [SHIRT, HAIR, SHIRT], drift=6)
    cut = load_cut(root)
    flicker_shift = flicker._figure_shift
    try:
        flicker._figure_shift = lambda *a, **k: (0, 0)  # type: ignore[assignment]
        assert run(root) == []  # the old behaviour: the part is simply not judged
    finally:
        flicker._figure_shift = flicker_shift
    assert len(FlickerCheck().run(cut)) == 1


def test_steady_colours_with_a_moving_figure_have_zero_flags(tmp_path: Path) -> None:
    assert run(make(tmp_path, [SHIRT] * 3, drift=6)) == []


def test_no_shift_estimate_falls_back_to_unaligned_matching(tmp_path: Path) -> None:
    from animecheck.checks.flicker import _figure_shift

    cut = load_cut(make(tmp_path, [SHIRT, HAIR, SHIRT]))
    assert _figure_shift(cut, "A", "0001", "0099") == (0, 0)  # a drawing with no line file
