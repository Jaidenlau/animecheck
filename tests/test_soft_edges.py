"""Smoothed edges: anti-aliased line art (aa_lines) and resized cels (resized). The 1 to 3 px blend band between a line and its
paint, or between two paints, is not an error; a hard-edged error on such a cut still is."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks import missed_paint as mp
from animecheck.checks.dust import DustCheck
from animecheck.checks.flicker import FlickerCheck
from animecheck.checks.line_gaps import LineGapCheck
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.checks.palette import PaletteCheck
from animecheck.checks.runner import run_all
from animecheck.eval.score import _hits, load_truth
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, expand_presets, generate_cut
from animecheck.synthetic.inject import CODES, inject_errors
from tests.fixtures import builder as b

SHOWN = config.REPORT_MIN_CONFIDENCE
SOFT = ("aa_lines", "resized")


def shown(flags):  # type: ignore[no-untyped-def]
    return [f for f in flags if f.confidence >= SHOWN]


def gen(tmp_path: Path, name: str, preset: str, seed: int = 5, drawings: int = 4):  # type: ignore[no-untyped-def]
    return generate_cut(tmp_path / name, GenerateParams(seed=seed, width=960, height=540, drawings=drawings, presets=[preset] if preset else []))


def pixels(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGBA")).copy()


def save(arr: np.ndarray, path: Path) -> None:
    Image.fromarray(arr, "RGBA").save(path)


# ---------------------------------------------------------------- the generator

def test_new_presets_are_opt_in_and_existing_art_is_unchanged(tmp_path: Path) -> None:
    assert expand_presets(["hard"]).isdisjoint({"aa_lines", "resized", "gradients"})
    # decoded-pixel hashes of small cuts made before aa_lines and resized existed
    pinned = {"": "192cb7eac3a48b3a", "hard": "32d09e4f5c42ca85", "thin_lines": "5447a6bec8f75d34", "gradients": "9cbed369db26acf8"}
    for preset, want in pinned.items():
        out = generate_cut(tmp_path / f"c_{preset or 'plain'}", GenerateParams(seed=3, width=320, height=180, drawings=3, presets=[preset] if preset else []))
        h = hashlib.sha256()
        for p in sorted(out.rglob("*")):
            if p.is_file():
                h.update(p.relative_to(out).as_posix().encode())
                h.update(np.asarray(Image.open(p)).tobytes() if p.suffix == ".png" else p.read_bytes().replace(b"\r\n", b"\n"))  # a text file is written with the platform's line ending
        assert h.hexdigest()[:16] == want, preset


def test_aa_lines_and_resized_really_have_soft_edges(tmp_path: Path) -> None:
    levels = {}
    for preset in ("", "aa_lines", "resized"):
        out = gen(tmp_path, f"c_{preset or 'plain'}", preset, drawings=2)
        line, paint = pixels(out / "line" / "A_0001.png"), pixels(out / "paint" / "A_0001.png")
        levels[preset] = (len(np.unique(line[..., 3])), len(np.unique(paint.reshape(-1, 4), axis=0)))
    assert levels[""][0] <= 4 and levels[""][1] <= 6  # plain: a 1 px fringe, flat paint
    assert levels["aa_lines"][0] > levels[""][0] and levels["aa_lines"][1] > levels[""][1]  # wider ramp, line colour blended into paint
    assert levels["resized"][0] > 50 and levels["resized"][1] > 200  # every edge smeared
    with pytest.raises(ValueError):
        GenerateParams(presets=["aa_line"])


# ---------------------------------------------------------------- clean cuts stay clean

@pytest.mark.parametrize("preset", ["aa_lines", "resized", "gradients"])
@pytest.mark.parametrize("seed", [1, 2])
def test_a_clean_cut_has_no_flags(tmp_path: Path, preset: str, seed: int) -> None:
    out = gen(tmp_path, "c", preset, seed=seed)
    flags = run_all(load_cut(out)).flags
    assert shown(flags) == [], [(f.code, f.drawing, f.bbox, f.confidence) for f in shown(flags)]


@pytest.mark.parametrize("preset", ["aa_lines", "resized"])
def test_a_clean_cut_with_thin_and_mixed_lines_has_no_flags(tmp_path: Path, preset: str) -> None:
    """The 1 px lines of thin_lines and the inner 1 px lines of line_mix are where a resize leaves a thin blend band between two paints."""
    for other in ("thin_lines", "line_mix"):
        out = generate_cut(tmp_path / other, GenerateParams(seed=2, width=960, height=540, drawings=4, presets=[preset, other]))
        flags = run_all(load_cut(out)).flags
        assert shown(flags) == [], (other, [(f.code, f.drawing, f.bbox) for f in shown(flags)])


# ---------------------------------------------------------------- the blend band, hand-made

def band_cut(tmp_path: Path, mid: list[tuple[int, int, int]], wrong: tuple[int, int, int, int] | None = None):  # type: ignore[no-untyped-def]
    """Skin and shirt side by side inside an outline, with no divider line, and ``mid`` colours (one pixel column each) between."""
    line = b.clean_line()
    line[15:49, 31:34] = 0  # no divider: the two paints meet
    paint = b.blank()
    left_end = 32 - 1
    b.fill(paint, (15, 15, left_end, 48), b.SKIN)
    for i, rgb in enumerate(mid):
        b.fill(paint, (32 + i, 15, 32 + i, 48), rgb)
    b.fill(paint, (32 + len(mid), 15, 48, 48), b.SHIRT)
    if wrong:
        b.fill(paint, wrong, (90, 200, 90))
    return load_cut(b.write_cut(tmp_path / "cut", line={"0001": line}, paint={"0001": paint}))


def blend(t: float) -> tuple[int, int, int]:
    return tuple(int(round(a + t * (c - a))) for a, c in zip(b.SKIN, b.SHIRT))  # type: ignore[return-value]


@pytest.mark.parametrize("mid", [[blend(0.5)], [blend(1 / 3), blend(2 / 3)], [blend(0.25), blend(0.5), blend(0.75)]])
def test_a_one_to_three_pixel_blend_band_between_two_paints_is_not_a_wrong_colour(tmp_path: Path, mid: list[tuple[int, int, int]]) -> None:
    cut = band_cut(tmp_path, mid)
    assert shown(PaletteCheck().run(cut)) == []
    assert FlickerCheck().run(cut) == []


def test_without_the_tolerance_the_blend_band_is_flagged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cut = band_cut(tmp_path, [blend(0.5)])
    monkeypatch.setattr(config, "PALETTE_EDGE_BAND_MAX_PX", 0)
    assert shown(PaletteCheck().run(cut))  # so the test above means something


def test_a_wide_flat_region_of_the_blend_colour_is_still_a_wrong_colour(tmp_path: Path) -> None:
    cut = band_cut(tmp_path, [blend(0.5)] * 6)  # six pixels wide: a flat region, not a soft edge
    flags = shown(PaletteCheck().run(cut))
    assert len(flags) == 1 and flags[0].bbox[2] == 6


def test_a_hard_wrong_flat_colour_next_to_a_blend_band_is_still_caught(tmp_path: Path) -> None:
    cut = band_cut(tmp_path, [blend(0.5)], wrong=(20, 20, 26, 44))
    flags = shown(PaletteCheck().run(cut))
    assert len(flags) == 1 and flags[0].bbox[0] == 20 and flags[0].confidence >= 0.9


# ---------------------------------------------------------------- an unpainted sliver between soft line edges

def soft_blob(width: int, height: int = 20) -> mp.Blob:
    mask = np.zeros((40, 40), bool)
    mask[10 : 10 + height, 20 : 20 + width] = True
    return mp.Blob(mask, (20, 10, width, height), int(mask.sum()), True, 0.95)


def line_around(alpha_ramp: tuple[int, ...]) -> np.ndarray:
    """A line layer whose alpha falls off from solid by the given steps on both sides of the 20 px column at x 20."""
    line = np.zeros((40, 40, 4), np.uint8)
    line[..., :3] = b.LINE
    for i, a in enumerate(alpha_ramp):
        line[:, 19 - i, 3] = a
        line[:, 20 + 4 + i, 3] = a
    return line


def test_soft_slivers_are_told_from_plain_ones() -> None:
    thin = soft_blob(4)
    assert mp._is_soft_sliver(thin, line_around((226, 153, 70)))  # a ramp: soft edge
    assert not mp._is_soft_sliver(thin, line_around((255, 128, 0)))  # plain art: one 128 fringe pixel
    assert not mp._is_soft_sliver(soft_blob(12), line_around((226, 153, 70)))  # too wide to be a closed-up gap between strokes


def test_a_wide_unpainted_hole_between_soft_lines_is_still_missed_paint(tmp_path: Path) -> None:
    line, paint = b.hole_line(), b.blank()
    b.fill(paint, (15, 15, 48, 48), b.SKIN)
    b.erase(paint, (25, 25, 34, 34))  # a 10 px hole in the paint, enclosed by the ring
    for i, a in enumerate((226, 153, 70)):  # soften the ring's inner edge into a ramp
        for sl in ((slice(25, 35), 24 - i), (slice(25, 35), 35 + i), (24 - i, slice(25, 35)), (35 + i, slice(25, 35))):
            line[sl[0], sl[1], 3] = np.maximum(line[sl[0], sl[1], 3], a)
    flags = shown(MissedPaintCheck().run(load_cut(b.write_cut(tmp_path / "cut", line={"0001": line}, paint={"0001": paint}))))
    assert [f.code for f in flags] == ["MISSED_PAINT"]


# ---------------------------------------------------------------- a soft line is not a line gap

def test_a_faint_line_that_runs_between_two_ends_is_not_a_gap_but_a_clear_gap_is(tmp_path: Path) -> None:
    from animecheck.checks import line_gaps as lg

    def line_with(middle_alpha: int) -> np.ndarray:
        img = np.zeros((40, 80, 4), np.uint8)
        img[..., :3] = b.LINE
        img[18:22, 5:32, 3] = 255  # a stroke
        img[18:22, 38:75, 3] = 255  # its other half, 6 px further on
        img[18:22, 32:38, 3] = middle_alpha  # what lies between
        return img

    assert lg.detect_gaps(line_with(0))  # a clear break: found
    assert lg.detect_gaps(line_with(100)) == []  # faint line all the way across: only soft there


# ---------------------------------------------------------------- errors are still caught on soft cuts

@pytest.mark.parametrize("preset", SOFT)
def test_a_wrong_flat_colour_a_missed_pocket_and_a_hard_speck_are_still_caught(tmp_path: Path, preset: str) -> None:
    out = gen(tmp_path, "c", preset)
    paint, line = pixels(out / "paint" / "A_0001.png"), pixels(out / "line" / "A_0001.png")
    shirt = np.argwhere((np.abs(paint[..., 0].astype(int) - 200) < 4) & (np.abs(paint[..., 1].astype(int) - 40) < 4) & (paint[..., 3] == 255))
    cy, cx = (int(v) for v in np.median(shirt, axis=0))
    head = np.argwhere((np.abs(paint[..., 0].astype(int) - 255) < 2) & (np.abs(paint[..., 1].astype(int) - 220) < 2) & (paint[..., 3] == 255))
    hy, hx = (int(v) for v in np.median(head, axis=0))
    assert (paint[cy - 7 : cy + 8, cx - 7 : cx + 8, 3] == 255).all() and (paint[hy - 7 : hy + 8, hx - 7 : hx + 8, 3] == 255).all()

    wrong = paint.copy()
    wrong[cy - 6 : cy + 7, cx - 6 : cx + 7] = (30, 200, 60, 255)
    save(wrong, out / "paint" / "A_0001.png")
    flags = [f for f in shown(PaletteCheck().run(load_cut(out))) if f.drawing == "0001"]
    assert len(flags) == 1 and flags[0].bbox[0] <= cx <= flags[0].bbox[0] + flags[0].bbox[2]

    missed = paint.copy()
    missed[hy - 7 : hy + 8, hx - 7 : hx + 8] = 0
    save(missed, out / "paint" / "A_0001.png")
    flags = [f for f in shown(MissedPaintCheck().run(load_cut(out))) if f.drawing == "0001"]
    assert flags and flags[0].code == "MISSED_PAINT"

    save(paint, out / "paint" / "A_0001.png")
    dusty = line.copy()
    dusty[cy - 2 : cy + 3, cx - 2 : cx + 3] = (*b.LINE, 255)  # a hard 5 px speck on the line layer, over the paint
    save(dusty, out / "line" / "A_0001.png")
    flags = [f for f in shown(DustCheck().run(load_cut(out))) if f.drawing == "0001"]
    assert len(flags) == 1 and flags[0].code == "DUST"


@pytest.mark.parametrize("preset", SOFT)
def test_real_line_gaps_are_still_caught(tmp_path: Path, preset: str) -> None:
    """Injected gaps of 3 to 10 px on soft art: found about as often as on plain art (the check is best effort: see SPEC 7.4)."""
    found = total = 0
    for seed in (1, 2, 3):
        clean = gen(tmp_path, f"c{seed}", preset, seed=seed, drawings=6)
        inject_errors(clean, tmp_path / f"b{seed}", n_errors=5, seed=seed + 6, skip=[c for c in CODES if c != "LINE_GAP"])
        truth = load_truth(tmp_path / f"b{seed}" / "truth.json")
        flags = shown(LineGapCheck().run(load_cut(tmp_path / f"b{seed}")))
        total += len(truth.errors)
        found += sum(any(_hits(f, e) for f in flags) for e in truth.errors)
        assert not [f for f in flags if not any(_hits(f, e) for e in truth.errors)]  # and nothing else is flagged
    assert total >= 12 and found >= 3, (found, total)
