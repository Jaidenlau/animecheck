"""7.20 OFF_MODEL (作画崩れ): hand-made 240x240 figures (the pixel limits are for 1080 lines and do not scale down), then a production cut."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.off_model import OffModelCheck
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures.builder import PALETTE

N = 240
INK = (20, 15, 15, 255)
SKIN = (255, 220, 190, 255)
SHIRT = (200, 40, 40, 255)


def figure(head_w: int = 60, dx: int = 0, ink_arm: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """A body with a head: line art and paint. ``head_w`` is the head's width (60 is the model); ``dx`` moves the whole figure."""
    line = np.zeros((N, N, 4), np.uint8)
    paint = np.zeros((N, N, 4), np.uint8)
    line[120:224, 60:64] = INK  # body outline
    line[120:224, 176:180] = INK
    line[120:124, 60:180] = INK
    line[220:224, 60:180] = INK
    line[160:164, 60:180] = INK  # a belt line, and a pocket
    line[170:200, 100:104] = INK
    paint[124:220, 64:176] = SHIRT
    x0, x1 = 120 - head_w // 2, 120 + head_w // 2
    line[50:120, x0 : x0 + 4] = INK  # head outline
    line[50:120, x1 - 4 : x1] = INK
    line[50:54, x0:x1] = INK
    line[116:120, x0:x1] = INK
    paint[54:116, x0 + 4 : x1 - 4] = SKIN
    if ink_arm:
        line[130:134, 20:60] = INK
    if dx:
        line, paint = np.roll(line, dx, axis=1), np.roll(paint, dx, axis=1)
    return line, paint


def make(tmp: Path, figs: list[tuple[np.ndarray, np.ndarray]], sheet: str | None = None) -> Path:
    root = tmp / "c"
    for i, (line, paint) in enumerate(figs):
        n = f"{i + 1:04d}"
        for kind, arr in (("line", line), ("paint", paint)):
            (root / kind).mkdir(parents=True, exist_ok=True)
            Image.fromarray(arr, "RGBA").save(root / kind / f"A_{n}.png")
    (root / "timesheet.csv").write_text(sheet or "frame,A\n" + "".join(f"{i + 1},{i + 1:04d}\n" for i in range(len(figs))), encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "t", "width": N, "height": N, "fps": 24, "layers": ["A"], "shadow_on_paint_layer": True}), encoding="utf-8")
    return root


def run(root: Path):  # type: ignore[no-untyped-def]
    return OffModelCheck().run(load_cut(root))


def steady(n: int = 7) -> list[tuple[np.ndarray, np.ndarray]]:
    return [figure() for _ in range(n)]


def test_registered_and_a_steady_pose_has_no_flags(tmp_path: Path) -> None:
    assert OffModelCheck in ALL_CHECKS
    assert run(make(tmp_path, steady())) == []


def test_a_head_that_collapses_in_one_drawing_of_a_held_pose_is_flagged_strongly(tmp_path: Path) -> None:
    figs = steady()
    figs[3] = figure(head_w=20)
    flags = run(make(tmp_path, figs))
    assert flags and {f.drawing for f in flags} == {"0004"} and all(f.code == "OFF_MODEL" and f.frames == [4] for f in flags)
    assert {(f.confidence, f.severity) for f in flags} == {(config.OFF_STRONG_CONFIDENCE, "medium")}
    x, y, w, h = flags[0].bbox
    assert 80 <= x and x + w <= 160 and 50 <= y and y + h <= 120  # at the head
    assert "作画崩れ" in flags[0].message_ja and "off-model" in flags[0].message_en


def test_with_only_one_drawing_on_a_side_the_confidence_stays_low(tmp_path: Path) -> None:
    figs = steady(5)
    figs[1] = figure(head_w=20)
    flags = run(make(tmp_path, figs))
    assert flags and {f.drawing for f in flags} == {"0002"}
    assert {f.confidence for f in flags} == {config.OFF_CONFIDENCE} and config.OFF_CONFIDENCE < config.REPORT_MIN_CONFIDENCE
    assert {f.severity for f in flags} == {"low"}


def test_a_head_that_swells_is_flagged_as_extra(tmp_path: Path) -> None:
    figs = steady()
    figs[3] = figure(head_w=110)
    flags = run(make(tmp_path, figs))
    assert flags and {f.drawing for f in flags} == {"0004"} and any("do not have" in f.message_en for f in flags)


def test_a_small_change_is_below_the_minimum_area(tmp_path: Path) -> None:
    figs = steady()
    figs[3] = figure(head_w=52)  # a 4 px side move on a 60 px head: well inside the tolerance
    assert run(make(tmp_path, figs)) == []


def test_a_head_that_changes_steadily_is_not_flagged(tmp_path: Path) -> None:
    assert run(make(tmp_path, [figure(head_w=w) for w in (60, 50, 40, 30, 20, 10, 4)])) == []


def test_neighbours_that_disagree_are_not_judged(tmp_path: Path) -> None:
    figs = steady()
    figs[2] = figure(head_w=40)
    figs[3] = figure(head_w=20)  # n differs from both, but p and q differ from each other
    figs[4] = figure(head_w=60)
    assert [f for f in run(make(tmp_path, figs)) if f.drawing == "0004"] == []


def test_two_odd_drawings_in_a_row_are_not_flagged(tmp_path: Path) -> None:
    figs = steady(8)
    figs[3] = figs[4] = figure(head_w=20)
    assert run(make(tmp_path, figs)) == []


def test_a_figure_that_moves_is_not_judged(tmp_path: Path) -> None:
    figs = [figure(dx=12 * i) for i in range(7)]
    figs[3] = figure(head_w=20, dx=36)
    assert run(make(tmp_path, figs)) == []


def test_a_redrawn_figure_is_not_judged(tmp_path: Path) -> None:
    """The line art of the odd drawing is mostly different (an extra long arm stroke and a new head): the rest does not match."""
    figs = steady()
    line, paint = figure(head_w=20)
    line[180:184, 4:236] = INK  # a long new stroke across the frame: much of n's line is not on its neighbours'
    line[200:204, 4:236] = INK
    figs[3] = (line, paint)
    assert run(make(tmp_path, figs)) == []


def test_a_paint_only_change_with_the_line_unchanged_is_not_off_model(tmp_path: Path) -> None:
    figs = steady()
    line, paint = figure()
    paint[54:116, 104:136] = 0  # the face paint vanishes; the line art is the same
    figs[3] = (line, paint)
    assert run(make(tmp_path, figs)) == []


def test_the_first_and_last_drawings_are_not_judged(tmp_path: Path) -> None:
    figs = steady()
    figs[0] = figure(head_w=20)
    figs[-1] = figure(head_w=20)
    assert run(make(tmp_path, figs)) == []


def test_holds_are_collapsed_so_a_held_odd_drawing_is_judged_once(tmp_path: Path) -> None:
    figs = steady(5)
    figs[2] = figure(head_w=20)
    sheet = "frame,A\n1,0001\n2,0002\n3,0003\n4,0003\n5,0004\n6,0005\n"
    flags = run(make(tmp_path, figs, sheet))
    assert flags and {f.drawing for f in flags} == {"0003"} and flags[0].frames == [3, 4]


def test_a_production_cut_has_no_off_model_flag_at_0_6(tmp_path: Path) -> None:
    """The required clean-cut test on anime-like synthetic art (a walk cycle with hair and skirt lag, blinks and talking)."""
    for seed in (1, 2, 3):
        clean = generate_cut(tmp_path / f"p{seed}", GenerateParams(seed=seed, width=960, height=540, presets=["production"], frames=24))
        shown = [f for f in run_all(load_cut(clean)).flags if f.code == "OFF_MODEL" and f.confidence >= config.REPORT_MIN_CONFIDENCE]
        assert shown == [], (seed, shown)


def test_a_squeezed_head_in_a_production_cut_is_found_only_in_the_low_list_and_the_originals_are_untouched(tmp_path: Path) -> None:
    from animecheck.synthetic.inject_offmodel import inject_off_model

    clean = generate_cut(tmp_path / "clean", GenerateParams(seed=1, width=960, height=540, presets=["production"], frames=24))
    cut = load_cut(clean)
    seq = OffModelCheck._sequence(cut, "A")
    target = seq[len(seq) // 2]
    before = {p: p.read_bytes() for p in clean.rglob("*.png")}
    box = inject_off_model(clean, tmp_path / "broken", "A", target)
    assert {p: p.read_bytes() for p in clean.rglob("*.png")} == before
    flags = [f for f in OffModelCheck().run(load_cut(tmp_path / "broken")) if f.drawing == target]
    assert flags and all(f.confidence == config.OFF_CONFIDENCE < config.REPORT_MIN_CONFIDENCE for f in flags)
    x, y, w, h = flags[0].bbox
    assert x < box[0] + box[2] and box[0] < x + w and y < box[1] + box[3] and box[1] < y + h  # at the squeezed head


def test_the_report_renders_for_an_off_model_flag(tmp_path: Path) -> None:
    from animecheck.report.html import write_html

    figs = steady()
    figs[3] = figure(head_w=20)
    cut = load_cut(make(tmp_path, figs))
    report = run_all(cut)
    assert any(f.code == "OFF_MODEL" for f in report.flags)
    assert "作画崩れ" in write_html(tmp_path / "r.html", cut, report).read_text(encoding="utf-8")
