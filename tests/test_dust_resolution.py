"""DUST at the resolutions anime is really worked in (540p, 720p, 1080p): a small painted detail is not dust, a hard speck still is.

Before the fix, a clean cut made with the gradients and aa_lines presets raised 8 DUST flags at 0.85 at 960x540 and at 1280x720: the
hair highlight (a hard-edged painted region of 136 px at 1080p, 73 at 720p, 34 at 540p) fell under the fixed 100 px paint-layer
speck limit. The limit now shrinks with the frame height (config.DUST_REFERENCE_HEIGHT_PX)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.dust import DustCheck, size_scale
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures import builder as b

SIZES = [(960, 540), (1280, 720), (1920, 1080)]
SHOWN = config.REPORT_MIN_CONFIDENCE


def gen(tmp_path: Path, w: int, h: int, presets: list[str], name: str = "c", drawings: int = 2) -> Path:
    return generate_cut(tmp_path / name, GenerateParams(seed=1, width=w, height=h, drawings=drawings, presets=presets))


def shown(flags):  # type: ignore[no-untyped-def]
    return [f for f in flags if f.confidence >= SHOWN]


def pixels(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGBA")).copy()


def save(arr: np.ndarray, path: Path) -> None:
    Image.fromarray(arr, "RGBA").save(path)


def test_size_scale_follows_the_frame_height_but_never_grows_or_shrinks_test_images() -> None:
    assert size_scale(1080) == 1.0 and size_scale(1440) == 1.0 and size_scale(2160) == 1.0  # never above the 1080p limits
    assert size_scale(720) == pytest.approx(2 / 3) and size_scale(540) == 0.5
    assert size_scale(539) == 1.0 and size_scale(360) == 1.0 and size_scale(64) == 1.0  # not a working resolution: unchanged


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("presets", [["gradients", "aa_lines"], ["resized"], ["aa_lines"], ["gradients"], []], ids="+".join)
def test_clean_cuts_have_no_dust_flags_at_any_working_resolution(tmp_path: Path, w: int, h: int, presets: list[str]) -> None:
    cut = load_cut(gen(tmp_path, w, h, presets))
    assert DustCheck().run(cut) == []


@pytest.mark.parametrize("w,h", [(960, 540), (1280, 720)])
def test_the_whole_clean_cut_passes_at_540p_and_720p(tmp_path: Path, w: int, h: int) -> None:
    """Every check, with the presets that raised the false alarms: zero flags at or above the display threshold."""
    report = run_all(load_cut(gen(tmp_path, w, h, ["gradients", "aa_lines", "resized"], drawings=3)))
    assert shown(report.flags) == []


def _far_from_lines(line: np.ndarray, mask: np.ndarray, radius: int = 12) -> np.ndarray:
    """Pixels of ``mask`` whose whole (2 radius + 1) square is inside it and at least ``radius`` px from any line pixel."""
    dist = cv2.distanceTransform((line[..., 3] <= 127).astype(np.uint8), cv2.DIST_L2, 3)
    inside = cv2.erode(mask.astype(np.uint8), np.ones((2 * radius + 1,) * 2, np.uint8)).astype(bool)
    return np.argwhere(inside & (dist > radius))


def _flat_and_gradient_spots(cut_dir: Path, gradient: bool) -> tuple[int, int]:
    """A spot well inside the paint, away from line art: on flat paint, or on a blended (gradient) pixel."""
    paint, line = pixels(cut_dir / "paint" / "A_0001.png"), pixels(cut_dir / "line" / "A_0001.png")
    palette = {tuple(c) for p in load_cut(cut_dir).palette.parts for c in (p.normal, p.shadow, p.highlight) if c}
    rgb = paint[..., :3].astype(int)
    flat = np.zeros(paint.shape[:2], bool)
    for c in palette:
        flat |= (np.abs(rgb - np.array(c)).max(axis=2) == 0)
    opaque = paint[..., 3] == 255
    want = opaque & ~flat if gradient else opaque & flat
    spots = _far_from_lines(line, want, radius=8)
    assert len(spots), "no such spot on this cut"
    y, x = spots[len(spots) // 2]
    return int(y), int(x)


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("gradient", [False, True], ids=["flat paint", "on a gradient"])
def test_a_hard_speck_on_the_line_layer_is_still_dust_at_every_resolution(tmp_path: Path, w: int, h: int, gradient: bool) -> None:
    out = gen(tmp_path, w, h, ["gradients", "aa_lines"] if gradient else [])
    cy, cx = _flat_and_gradient_spots(out, gradient)
    line = pixels(out / "line" / "A_0001.png")
    line[cy - 2 : cy + 3, cx - 2 : cx + 3] = (*b.LINE, 255)  # a hard 5 px speck over the paint
    save(line, out / "line" / "A_0001.png")
    flags = [f for f in shown(DustCheck().run(load_cut(out))) if f.drawing == "0001"]
    assert len(flags) == 1 and flags[0].code == "DUST" and flags[0].confidence == config.DUST_LINE_CONFIDENCE
    x, y, fw, fh = flags[0].bbox
    assert x <= cx <= x + fw and y <= cy <= y + fh


@pytest.mark.parametrize("w,h", SIZES)
def test_a_hard_speck_on_the_paint_layer_is_still_dust_at_every_resolution(tmp_path: Path, w: int, h: int) -> None:
    out = gen(tmp_path, w, h, ["gradients", "aa_lines"])
    paint = pixels(out / "paint" / "A_0001.png")
    assert (paint[20:30, 20:30, 3] == 0).all()  # the empty margin, far from any line
    paint[22:26, 22:26] = (200, 40, 40, 255)  # 4 x 4 px: below the 540p paint limit (25 px) too
    save(paint, out / "paint" / "A_0001.png")
    flags = [f for f in shown(DustCheck().run(load_cut(out))) if f.drawing == "0001"]
    assert len(flags) == 1 and flags[0].confidence == config.DUST_PAINT_CONFIDENCE and flags[0].bbox[:2] == (22, 22)


@pytest.mark.parametrize("w,h,side,flagged", [(960, 540, 6, False), (1280, 720, 6, True), (1280, 720, 8, False), (1920, 1080, 8, True), (1920, 1080, 9, True)])
def test_the_paint_limit_scales_with_the_frame_height(tmp_path: Path, w: int, h: int, side: int, flagged: bool) -> None:
    """A square mark in the empty margin: 6 x 6 (36 px) is dust at 720p and 1080p but a painted detail at 540p (limit 25 px);
    8 x 8 (64 px) is dust at 1080p (limit 100) but not at 720p (limit 44)."""
    out = gen(tmp_path, w, h, ["gradients", "aa_lines"])
    paint = pixels(out / "paint" / "A_0001.png")
    paint[22 : 22 + side, 22 : 22 + side] = (200, 40, 40, 255)
    save(paint, out / "paint" / "A_0001.png")
    found = [f for f in shown(DustCheck().run(load_cut(out))) if f.drawing == "0001" and f.bbox[:2] == (22, 22)]
    assert bool(found) == flagged


def test_the_line_layer_limits_do_not_change_with_resolution(tmp_path: Path) -> None:
    """A 9 x 9 line-layer speck (81 px, under the 1080p limit of 100) is dust at 540p too: line limits stay at the 1080p values."""
    out = gen(tmp_path, 960, 540, [])
    line = pixels(out / "line" / "A_0001.png")
    assert (line[20:35, 20:35, 3] == 0).all()
    line[24:33, 24:33] = (*b.LINE, 255)
    save(line, out / "line" / "A_0001.png")
    assert [f for f in shown(DustCheck().run(load_cut(out))) if f.drawing == "0001" and f.bbox[:2] == (24, 24)]
