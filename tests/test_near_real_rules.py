"""Step 36: what a clean near-real cel has that a mistake does not (SPEC 7.2 to 7.4), each rule on tiny hand-made shapes.

The measurements behind the rules (30 clean PaintBucket-Character cuts, and the same cuts with injected mistakes) are in KNOWN_LIMITS.md; no pixel of a real cel is here."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from animecheck import config
from animecheck.checks.dust import DustCheck, _has_counterpart, _touches_edge
from animecheck.checks.line_gaps import LineGapCheck
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.io.cut_folder import load_cut
from animecheck.schemas import Flag
from tests.fixtures.builder import LINE, PALETTE, SHIRT, SKIN, fill, write_png


def write_drawings(root: Path, w: int, h: int, lines: dict[str, np.ndarray], paints: dict[str, np.ndarray] | None = None) -> Path:
    for d, arr in lines.items():
        write_png(root / "line" / f"A_{d}.png", arr)
    for d, arr in (paints or {}).items():
        write_png(root / "paint" / f"A_{d}.png", arr)
    (root / "timesheet.csv").write_text("frame,A\n" + "".join(f"{i},{d}\n" for i, d in enumerate(sorted(lines), 1)), encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "c", "width": w, "height": h, "fps": 24, "layers": ["A"]}), encoding="utf-8")
    return root


def empty(w: int, h: int) -> np.ndarray:
    return np.zeros((h, w, 4), np.uint8)


def stroke_frame(w: int, h: int, dx: int = 0, dy: int = 0) -> np.ndarray:
    """A long vertical stroke and a long horizontal one (so the figure's move can be estimated), moved by (dx, dy)."""
    img = empty(w, h)
    fill(img, (w // 2 - 1 + dx, 100 + dy, w // 2 + 1 + dx, h - 100 + dy), LINE)
    fill(img, (200 + dx, h // 2 - 1 + dy, w - 200 + dx, h // 2 + 1 + dy), LINE)
    return img


# ---------------------------------------------------------------------------------------------------------------- DUST
def test_a_speck_on_the_frames_edge_is_the_end_of_something_leaving_the_picture(tmp_path: Path) -> None:
    w, h = 1920, 1080
    line = empty(w, h)
    fill(line, (200, 200, 202, 202), LINE)  # a speck in the middle of nowhere
    fill(line, (0, 700, 2, 702), LINE)  # the same speck on the left edge
    fill(line, (600, 0, 602, 2), LINE)  # ...and on the top edge
    flags = {f.bbox[:2]: f for f in DustCheck().run(load_cut(write_drawings(tmp_path / "c", w, h, {"0001": line})))}
    assert flags[(200, 200)].confidence == 0.9
    assert flags[(0, 700)].confidence <= config.DUST_PERSISTENT_CONFIDENCE < config.REPORT_MIN_CONFIDENCE
    assert flags[(600, 0)].confidence <= config.DUST_PERSISTENT_CONFIDENCE
    assert _touches_edge((0, 5, 3, 3), 100, 100) and _touches_edge((97, 5, 3, 3), 100, 100) and not _touches_edge((1, 1, 3, 3), 100, 100)


def test_a_speck_that_a_neighbouring_drawing_has_too_after_the_figure_moved_is_part_of_the_art(tmp_path: Path) -> None:
    w, h = 1920, 1080
    a, b = stroke_frame(w, h), stroke_frame(w, h, dx=14, dy=6)
    fill(a, (600, 300, 602, 302), LINE)  # a mark far from the strokes on the first drawing...
    fill(b, (614, 306, 616, 308), LINE)  # ...and where it would be after the figure's own move (14, 6) on the second
    cut = load_cut(write_drawings(tmp_path / "c", w, h, {"0001": a, "0002": b}))
    assert _has_counterpart(cut, "A", "0001", (600, 300, 3, 3), ["0001", "0002"], {}) is True
    assert _has_counterpart(cut, "A", "0001", (900, 300, 3, 3), ["0001", "0002"], {}) is False, "nothing of the second drawing is there"
    shown = [f for f in DustCheck().run(cut) if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert shown == [], "both marks are the same mark"


def test_a_speck_that_no_neighbour_has_is_still_dust(tmp_path: Path) -> None:
    w, h = 1920, 1080
    a, b = stroke_frame(w, h), stroke_frame(w, h, dx=14, dy=6)
    fill(a, (600, 300, 602, 302), LINE)  # only on the first drawing
    cut = load_cut(write_drawings(tmp_path / "c", w, h, {"0001": a, "0002": b}))
    shown = [f for f in DustCheck().run(cut) if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert [(f.drawing, f.bbox[:2]) for f in shown] == [("0001", (600, 300))] and shown[0].confidence == 0.9


# ---------------------------------------------------------------------------------------------------------------- MISSED_PAINT
def cell_cut(root: Path, around: tuple[tuple[int, int, int], tuple[int, int, int]]) -> Path:
    """A 300 x 300 frame with a closed outline (a 3 px square, 120 px inside) that is not painted at all, the paint around it left half ``around[0]``, right half ``around[1]``."""
    w = h = 300
    line = empty(w, h)
    fill(line, (90, 90, 209, 92), LINE), fill(line, (90, 207, 209, 209), LINE), fill(line, (90, 90, 92, 209), LINE), fill(line, (207, 90, 209, 209), LINE)
    paint = empty(w, h)
    fill(paint, (0, 0, 149, 299), around[0])
    fill(paint, (150, 0, 299, 299), around[1])
    paint[93:207, 93:207] = 0  # the cell inside the outline is left unpainted
    return write_drawings(root, w, h, {"0001": line}, {"0001": paint})


def shown(cut: Path) -> list[Flag]:
    return [f for f in MissedPaintCheck().run(load_cut(cut)) if f.confidence >= config.REPORT_MIN_CONFIDENCE]


def test_a_whole_cell_between_outlines_that_touches_two_parts_is_the_background_showing(tmp_path: Path) -> None:
    flags = MissedPaintCheck().run(load_cut(cell_cut(tmp_path / "c", (SKIN, SHIRT))))
    assert flags and all(f.confidence == config.MISSED_POCKET_CONFIDENCE < config.REPORT_MIN_CONFIDENCE for f in flags)


def test_the_same_whole_cell_inside_one_part_is_a_missed_fill(tmp_path: Path) -> None:
    assert [f.confidence for f in shown(cell_cut(tmp_path / "c", (SKIN, SKIN)))] == [config.MISSED_FULL_CONFIDENCE]


def test_a_hole_in_paint_far_from_any_outline_is_still_a_missed_fill(tmp_path: Path) -> None:
    w = h = 300
    line = empty(w, h)
    fill(line, (10, 10, 289, 12), LINE), fill(line, (10, 287, 289, 289), LINE), fill(line, (10, 10, 12, 289), LINE), fill(line, (287, 10, 289, 289), LINE)
    paint = empty(w, h)
    fill(paint, (13, 13, 286, 286), SKIN)
    paint[120:180, 100:200] = 0  # a hole in one flat paint, nowhere near the outline: little of its edge is line
    (flag,) = shown(write_drawings(tmp_path / "c", w, h, {"0001": line}, {"0001": paint}))
    assert flag.confidence == config.MISSED_FULL_CONFIDENCE


# ---------------------------------------------------------------------------------------------------------------- LINE_GAP
def gap_flag(drawing: str, bbox: tuple[int, int, int, int], conf: float = 0.9, layer: str = "A") -> Flag:
    return Flag(code="LINE_GAP", layer=layer, drawing=drawing, frames=[1], bbox=bbox, confidence=conf, severity="medium", message_ja="x", message_en="x", expected="e", found="f")


def test_a_break_on_the_edge_and_the_same_break_on_the_next_drawing_are_how_the_cel_is_drawn(tmp_path: Path) -> None:
    w, h = 1920, 1080
    cut = load_cut(write_drawings(tmp_path / "c", w, h, {"0001": empty(w, h), "0002": empty(w, h), "0003": empty(w, h)}))
    edge, kept = gap_flag("0001", (0, 300, 6, 4)), gap_flag("0001", (800, 800, 6, 5))
    twin_a, twin_b = gap_flag("0001", (1000, 200, 7, 4)), gap_flag("0002", (1010, 205, 7, 4))  # within 2% of the height (22 px) on neighbouring drawings
    far_a, far_b = gap_flag("0001", (1500, 200, 7, 4)), gap_flag("0002", (1500, 400, 7, 4))
    skip_a, skip_b = gap_flag("0001", (300, 700, 7, 4)), gap_flag("0003", (302, 702, 7, 4))  # the same place, but two drawings apart: not the neighbour
    low = gap_flag("0001", (50, 900, 6, 5), conf=0.4)
    flags = [edge, kept, twin_a, twin_b, far_a, far_b, skip_a, skip_b, low]
    LineGapCheck._in_the_art(cut, flags)
    art = config.LINE_GAP_ART_CONFIDENCE
    assert [f.confidence for f in (edge, twin_a, twin_b)] == [art] * 3
    assert [f.confidence for f in (kept, far_a, far_b, skip_a, skip_b)] == [0.9] * 5, "a lone break, one far from any other, or one only two drawings away stays"
    assert low.confidence == 0.4 and art < config.REPORT_MIN_CONFIDENCE


def test_a_break_of_two_pixels_or_less_is_aliasing_wherever_its_box_is(tmp_path: Path) -> None:
    w, h = 1920, 1080
    for gap, shown in ((1, False), (2, False), (6, True)):
        line = empty(w, h)
        fill(line, (600, 540, 900, 542), LINE)
        fill(line, (901 + gap, 540, 1200, 542), LINE)
        flags = [f for f in LineGapCheck().run(load_cut(write_drawings(tmp_path / f"c{gap}", w, h, {"0001": line}))) if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        assert bool(flags) is shown, gap


def test_a_real_gap_in_the_middle_of_one_drawing_is_still_shown(tmp_path: Path) -> None:
    w, h = 1920, 1080
    line = empty(w, h)
    fill(line, (600, 540, 900, 542), LINE)
    fill(line, (909, 540, 1200, 542), LINE)  # two strokes with a 8 px break, on one drawing
    flags = [f for f in LineGapCheck().run(load_cut(write_drawings(tmp_path / "c", w, h, {"0001": line}))) if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert len(flags) == 1 and flags[0].bbox[0] >= 890
