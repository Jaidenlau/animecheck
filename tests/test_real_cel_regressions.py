"""Step 13: false alarms found on real-looking cels (OpenToonz sample, PaintBucket-Character), each pinned with a tiny shape drawn by
hand here. No pixel of any real cel is in this repository.

The causes: (1) DUST on fragments of thin broken lines and 1-3 px aliasing marks near line art, (2) LINE_GAP read a leak where line
colour was baked into the paint layer, or where a decorative stroke sits near a colour edge, (3) MISSED_PAINT on an opening that is
the same on the neighbouring drawings (a gap between arm and body)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from animecheck import config
from animecheck.checks.dust import DustCheck, line_margin
from animecheck.checks.line_gaps import paint_consequence
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import LINE, SKIN, clean_line, clean_paint, fill, hole_line, hole_paint, write_cut, write_png
from tests.fixtures.builder import PALETTE


def big_cut(root: Path, w: int, h: int, line: np.ndarray, paint: np.ndarray | None = None) -> Path:
    write_png(root / "line" / "A_0001.png", line)
    if paint is not None:
        write_png(root / "paint" / "A_0001.png", paint)
    (root / "timesheet.csv").write_text("frame,A\n1,0001\n", encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "c", "width": w, "height": h, "fps": 24, "layers": ["A"]}), encoding="utf-8")
    return root


def frame_with_long_line(w: int, h: int) -> np.ndarray:
    img = np.zeros((h, w, 4), np.uint8)
    fill(img, (w // 2 - 1, 100, w // 2 + 1, h - 100), LINE)  # a long vertical stroke: real line art
    return img


# -- (1) DUST ---------------------------------------------------------------------------------------------

def test_the_line_margin_is_12_px_at_1080p_and_scales_down_to_540p() -> None:
    assert line_margin(1080) == 12.0 and line_margin(2160) == 12.0
    assert line_margin(720) == pytest.approx(8.0) and line_margin(540) == pytest.approx(6.0)
    assert line_margin(64) == 6.0  # test images keep the earlier margin


def test_a_fragment_near_a_long_line_is_line_work_not_dust_at_1080p(tmp_path: Path) -> None:
    w, h = 1920, 1080
    line = frame_with_long_line(w, h)
    cx = w // 2
    fill(line, (cx + 2 + 9, 300, cx + 2 + 11, 302), LINE)   # 9 px off the stroke: a broken-line fragment (3 x 3)
    fill(line, (cx + 2 + 22, 500, cx + 2 + 24, 502), LINE)  # 22 px off: a stray speck
    flags = DustCheck().run(load_cut(big_cut(tmp_path / "c", w, h, line)))
    assert [f.bbox[:2] for f in flags] == [(cx + 24, 500)]


def test_the_same_fragment_distances_scale_at_540p(tmp_path: Path) -> None:
    w, h = 960, 540
    line = frame_with_long_line(w, h)
    cx = w // 2
    fill(line, (cx + 2 + 4, 200, cx + 2 + 6, 202), LINE)    # 4 px off: inside the 6 px margin
    fill(line, (cx + 2 + 10, 300, cx + 2 + 12, 302), LINE)  # 10 px off: outside it
    flags = DustCheck().run(load_cut(big_cut(tmp_path / "c", w, h, line)))
    assert [f.bbox[:2] for f in flags] == [(cx + 12, 300)]


@pytest.mark.parametrize("side,flagged", [(1, False), (2, True), (3, True)])
def test_a_mark_under_2_x_2_px_is_aliasing_not_dust(tmp_path: Path, side: int, flagged: bool) -> None:
    w, h = 1920, 1080
    line = np.zeros((h, w, 4), np.uint8)
    fill(line, (200, 200, 200 + side - 1, 200 + side - 1), LINE)  # alone in an empty frame
    flags = DustCheck().run(load_cut(big_cut(tmp_path / "c", w, h, line)))
    assert bool(flags) is flagged


# -- (2) LINE_GAP -----------------------------------------------------------------------------------------

def gap_paint(h: int = 40, w: int = 40) -> np.ndarray:
    return np.dstack([np.full((h, w), c, np.uint8) for c in (*SKIN, 255)])


A, B = (13.0, 19.0), (27.0, 19.0)  # the two stroke ends; the gap is between them


def test_line_colour_baked_into_the_paint_is_not_a_second_paint_value() -> None:
    paint = gap_paint()
    paint[18:21, :14] = (*LINE, 255)  # a flattened export: the strokes' colour sits in the paint layer under each stroke
    paint[18:21, 27:] = (*LINE, 255)
    paint[23, 13] = paint[23, 27] = (60, 60, 200, 255)  # the two sides differ right at the stroke ends (so the line does separate paints)...
    assert paint_consequence(paint, A, B) is True  # ...and the baked line counts as a second paint value in the ring: read as a leak
    assert paint_consequence(paint, A, B, LINE) is False  # told the line colour, it ignores those pixels: no second paint value, no leak


def test_a_real_leak_is_still_a_leak_with_the_line_colour_known() -> None:
    paint = gap_paint()
    paint[19:, :] = (*SKIN[::-1], 255)  # below the line a different paint
    paint[19:23, 16:25] = (*SKIN, 255)  # the top paint ran across the gap into the lower region
    assert paint_consequence(paint, A, B, LINE, True) is True
    assert paint_consequence(paint, A, B, LINE) is True


def test_a_decorative_stroke_inside_one_region_near_a_colour_edge_is_not_a_leak() -> None:
    paint = gap_paint(h=60, w=40)
    paint[29:, :] = (60, 60, 200, 255)  # another region starts 10 px below the stroke
    assert paint_consequence(paint, A, B, LINE) is True  # without the separation test (a gap sealed between two areas) it reads as a leak
    assert paint_consequence(paint, A, B, LINE, True) is False  # a pair of facing ends with the same paint on both sides: nothing leaked


# -- (3) MISSED_PAINT -------------------------------------------------------------------------------------

def three_drawings(tmp_path: Path, holes: tuple[bool, bool, bool]) -> Path:
    line = {f"000{i}": hole_line() for i in (1, 2, 3)}
    paint = {f"000{i}": (hole_paint() if hole else clean_paint()) for i, hole in zip((1, 2, 3), holes)}
    for n, hole in zip(("0001", "0002", "0003"), holes):
        if not hole:
            line[n] = clean_line()
    return write_cut(tmp_path / "c", line=line, paint=paint)


def shown(flags):  # type: ignore[no-untyped-def]
    return [f for f in flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]


def test_a_lone_unpainted_hole_is_still_flagged(tmp_path: Path) -> None:
    flags = MissedPaintCheck().run(load_cut(three_drawings(tmp_path, (True, False, False))))
    assert [(f.drawing, f.confidence) for f in shown(flags)] == [("0001", 0.95)]


def test_an_opening_found_on_every_drawing_is_how_the_cel_is_drawn(tmp_path: Path) -> None:
    flags = MissedPaintCheck().run(load_cut(three_drawings(tmp_path, (True, True, True))))
    assert len(flags) == 3 and shown(flags) == []  # still reported, below the display threshold
    assert all(f.confidence <= config.MISSED_POCKET_CONFIDENCE and f.severity == "low" for f in flags)


def test_two_drawings_are_not_enough_to_call_it_the_design(tmp_path: Path) -> None:
    flags = MissedPaintCheck().run(load_cut(three_drawings(tmp_path, (True, True, False))))
    assert len(shown(flags)) == 2  # the rule needs the pocket on at least two OTHER drawings
