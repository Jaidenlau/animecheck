"""Step 22: false alarms found on real cels, each pinned with tiny shapes drawn by hand (no real pixel in the repository).

(1) DUST: a mark that turns up near the same place on other drawings is part of the design (a button, a fleck of shading that moves
with the figure); a mark much longer than wide is a short piece of line. Injected dust is compact and on one drawing.
(2) MISSED_PAINT: a PARTLY unpainted cell edged mostly by outline is an opening that leaks past a missing piece of outline (a gap
between hair tails and a shoulder), not a hole in paint; a wholly unpainted cell and a hole inside paint are still flagged.
(3) REGISTRATION: its pixel limits are for 1080 p and scale with taller frames."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from animecheck import config
from animecheck.checks.dust import DustCheck
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.checks.registration import RegistrationCheck
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import LINE, PALETTE, SKIN, fill, write_png


def cut_of(root: Path, w: int, h: int, drawings: list[tuple[np.ndarray, np.ndarray | None]]) -> Path:
    for i, (line, paint) in enumerate(drawings, start=1):
        write_png(root / "line" / f"A_{i:04d}.png", line)
        if paint is not None:
            write_png(root / "paint" / f"A_{i:04d}.png", paint)
    (root / "timesheet.csv").write_text("frame,A\n" + "".join(f"{i},{i:04d}\n" for i in range(1, len(drawings) + 1)), encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "c", "width": w, "height": h, "fps": 24, "layers": ["A"]}), encoding="utf-8")
    return root


def blank(w: int, h: int) -> np.ndarray:
    return np.zeros((h, w, 4), np.uint8)


def shown(flags) -> list:  # type: ignore[no-untyped-def]
    return [f for f in flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]


# -- (1) DUST -------------------------------------------------------------------------------------------------

def test_a_speck_that_recurs_near_the_same_place_on_other_drawings_is_design_not_dust(tmp_path: Path) -> None:
    w, h = 1280, 720
    drawings = []
    for i in range(4):
        line = blank(w, h)
        fill(line, (600 + 3 * i, 300 + 2 * i, 606 + 3 * i, 306 + 2 * i), LINE)  # a 6 px mark that moves a little with the figure
        drawings.append((line, None))
    assert shown(DustCheck().run(load_cut(cut_of(tmp_path / "moving", w, h, drawings)))) == []
    lone = [(blank(w, h), None) for _ in range(4)]
    fill(lone[1][0], (600, 300, 606, 306), LINE)  # the same mark on ONE drawing only is dust
    flags = shown(DustCheck().run(load_cut(cut_of(tmp_path / "lone", w, h, lone))))
    assert [f.drawing for f in flags] == ["0002"]


def test_a_long_thin_mark_is_a_piece_of_line_and_a_compact_one_is_a_speck(tmp_path: Path) -> None:
    w, h = 1280, 720
    line = blank(w, h)
    fill(line, (200, 200, 203, 212), LINE)  # 3 x 12
    fill(line, (800, 400, 806, 406), LINE)  # 6 x 6
    flags = shown(DustCheck().run(load_cut(cut_of(tmp_path / "c", w, h, [(line, None)]))))
    assert [f.bbox[:2] for f in flags] == [(800, 400)]


# -- (2) MISSED_PAINT -----------------------------------------------------------------------------------------

def cell(w: int, h: int, painted_right: int) -> tuple[np.ndarray, np.ndarray]:
    """A 60 x 60 outlined cell; the right ``painted_right`` columns are painted, the rest is left bare."""
    line, paint = blank(w, h), blank(w, h)
    x0, y0, x1, y1 = 400, 300, 460, 360
    fill(line, (x0 - 2, y0 - 2, x1 + 2, y0), LINE)
    fill(line, (x0 - 2, y1, x1 + 2, y1 + 2), LINE)
    fill(line, (x0 - 2, y0, x0, y1), LINE)
    fill(line, (x1, y0, x1 + 2, y1), LINE)
    if painted_right:
        fill(paint, (x1 - painted_right, y0, x1, y1), SKIN)
    return line, paint


def test_a_partly_unpainted_cell_edged_mostly_by_outline_is_an_opening_not_a_hole(tmp_path: Path) -> None:
    w, h = 1280, 720
    flags = MissedPaintCheck().run(load_cut(cut_of(tmp_path / "c", w, h, [cell(w, h, 18)])))
    assert flags and shown(flags) == [], "line on three sides and paint on the fourth: an opening, below the display threshold"
    assert all(f.confidence == config.MISSED_POCKET_CONFIDENCE for f in flags)


def test_a_cell_left_wholly_unpainted_and_a_hole_inside_paint_are_still_flagged(tmp_path: Path) -> None:
    w, h = 1280, 720
    whole = MissedPaintCheck().run(load_cut(cut_of(tmp_path / "whole", w, h, [cell(w, h, 0)])))
    assert shown(whole) and whole[0].confidence >= 0.7
    line, paint = cell(w, h, 60)  # fully painted ...
    paint[320:340, 420:440] = 0  # ... with a 20 x 20 hole inside the paint
    hole = MissedPaintCheck().run(load_cut(cut_of(tmp_path / "hole", w, h, [(line, paint)])))
    assert shown(hole) and hole[0].confidence >= 0.7


# -- (3) REGISTRATION -----------------------------------------------------------------------------------------

def test_registration_limits_scale_with_frame_height_above_1080p() -> None:
    assert config.REG_REFERENCE_HEIGHT_PX == 1080
    res = [None, None, np.array([0.0, 0.0]), np.array([-2.0, 0.0]), np.array([4.0, 0.0]), np.array([-2.0, 0.0]), np.array([0.0, 0.0]), None, None]
    xs = [float(i) for i in range(len(res))]
    assert RegistrationCheck._blips(res, xs, 3.0), "a 4 px blip is a shift at 1080 p"
    assert RegistrationCheck._blips(res, xs, 6.0) == [], "and not at 2160 p, where the limit is twice as big"
