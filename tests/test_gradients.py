"""Gradients (グラデーション) and airbrush (ブラシ): tolerated when smooth, still caught when hard-edged."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from animecheck import config
from animecheck.checks import dust as dust_mod
from animecheck.checks.dust import DustCheck
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.checks.palette import PaletteCheck
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import load_cut
from animecheck.schemas import Palette
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures import builder as b

SHOWN = config.REPORT_MIN_CONFIDENCE


def shown(flags):  # type: ignore[no-untyped-def]
    return [f for f in flags if f.confidence >= SHOWN]


def ramp(box: tuple[int, int, int, int], a: tuple[int, int, int], c: tuple[int, int, int], img: np.ndarray, axis: int = 1) -> np.ndarray:
    x0, y0, x1, y1 = box
    n = (x1 - x0 + 1) if axis == 1 else (y1 - y0 + 1)
    for i in range(n):
        t = i / (n - 1)
        rgb = tuple(int(round(p + t * (q - p))) for p, q in zip(a, c))
        if axis == 1:
            img[y0 : y1 + 1, x0 + i] = (*rgb, 255)
        else:
            img[y0 + i, x0 : x1 + 1] = (*rgb, 255)
    return img


def hand_cut(tmp_path: Path, *, declared: bool, tweak=None, line=None) -> Path:  # type: ignore[no-untyped-def]
    paint = b.clean_paint()
    ramp(b.LEFT, b.SKIN, b.SKIN_SHADOW, paint)  # horizontal gradient across the skin cell
    if tweak:
        tweak(paint)
    cut = b.write_cut(tmp_path / "cut", paint={"0001": paint}, line={"0001": line if line is not None else b.clean_line()})
    pal = json.loads((cut / "palette.json").read_text(encoding="utf-8"))
    if declared:
        pal["gradients"] = [["skin", "skin_shadow"]]
    (cut / "palette.json").write_text(json.dumps(pal), encoding="utf-8")
    return cut


# ---------------------------------------------------------------- palette.json

def test_palette_gradients_are_validated() -> None:
    base = json.loads(json.dumps(b.PALETTE))
    assert Palette(**base).gradients == []  # optional, default none
    ok = Palette(**{**base, "gradients": [["skin", "skin_shadow"], ["hair", "hair_highlight"]]})
    assert ok.gradients == [("skin", "skin_shadow"), ("hair", "hair_highlight")]
    with pytest.raises(ValidationError, match="unknown colour 'skin_glow'"):
        Palette(**{**base, "gradients": [["skin", "skin_glow"]]})
    with pytest.raises(ValidationError):
        Palette(**{**base, "gradients": [["skin"]]})


# ---------------------------------------------------------------- hand-made 64x64 cuts

@pytest.mark.parametrize("declared", [True, False])
def test_a_smooth_ramp_between_two_palette_colours_is_not_a_wrong_colour(tmp_path: Path, declared: bool) -> None:
    cut = load_cut(hand_cut(tmp_path, declared=declared))
    assert len(np.unique(np.asarray(Image.open(cut.path_for("paint", "A", "0001")).convert("RGB")).reshape(-1, 3), axis=0)) > 6  # really a ramp
    assert PaletteCheck().run(cut) == []


def test_the_ramp_tolerance_is_what_clears_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cut = load_cut(hand_cut(tmp_path, declared=True))
    monkeypatch.setattr(config, "PALETTE_RAMP_SMOOTH_SHARE", 2.0)  # impossible: no band counts as smooth
    monkeypatch.setattr(config, "PALETTE_EDGE_BAND_MAX_PX", 0)  # and no 1 px band counts as a soft edge either
    assert shown(PaletteCheck().run(cut))  # without the tolerance the bands are flagged, so the test above means something


@pytest.mark.parametrize("declared", [True, False])
def test_a_hard_edged_wrong_flat_colour_inside_a_gradient_is_still_caught(tmp_path: Path, declared: bool) -> None:
    cut = load_cut(hand_cut(tmp_path, declared=declared, tweak=lambda p: b.fill(p, (20, 25, 27, 38), (30, 200, 60))))
    flags = shown(PaletteCheck().run(cut))
    assert len(flags) == 1, flags  # the patch, and none of the gradient bands around it
    x, y, w, h = flags[0].bbox
    assert (x, y) == (20, 25) and flags[0].code == "WRONG_COLOR" and flags[0].confidence >= 0.9


@pytest.mark.parametrize("declared", [True, False])
def test_a_slightly_off_flat_colour_next_to_a_gradient_is_still_caught(tmp_path: Path, declared: bool) -> None:
    off = (170, 125, 105)  # ~ΔE 10 from the nearest palette colour and off every blend
    cut = load_cut(hand_cut(tmp_path, declared=declared, tweak=lambda p: b.fill(p, (24, 20, 30, 44), off)))
    flags = shown(PaletteCheck().run(cut))
    assert any(f.bbox[0] == 24 for f in flags), flags


def test_a_ramp_to_a_colour_outside_the_palette_is_still_caught(tmp_path: Path) -> None:
    """A smooth blend of skin into a green that is no palette colour is a wrong colour, declared pairs or not."""
    def tweak(p: np.ndarray) -> None:
        ramp(b.LEFT, b.SKIN, (40, 200, 60), p)

    flags = shown(PaletteCheck().run(load_cut(hand_cut(Path(tmp_path), declared=True, tweak=tweak))))
    assert flags and all(f.code == "WRONG_COLOR" for f in flags)


def test_a_hard_dust_speck_on_top_of_a_gradient_is_still_caught(tmp_path: Path) -> None:
    line = b.clean_line()
    b.fill(line, (21, 30, 23, 32), b.LINE)  # a 3 px hard-edged speck over the gradient, 7+ px from every line
    cut = load_cut(hand_cut(tmp_path, declared=True, line=line))
    flags = shown(DustCheck().run(cut))
    assert [f.code for f in flags] == ["DUST"] and flags[0].bbox[:2] == (21, 30)
    assert shown(PaletteCheck().run(cut)) == []  # and the gradient under it is still not a wrong colour


def test_a_missing_paint_pocket_inside_a_gradient_is_still_caught(tmp_path: Path) -> None:
    line = b.hole_line()
    paint = b.blank()
    b.fill(paint, (15, 15, 48, 48), b.SKIN)
    ramp((15, 15, 48, 48), b.SKIN, b.SKIN_SHADOW, paint)
    b.erase(paint, (25, 25, 34, 34))  # the ring's inside is unpainted
    cut = load_cut(b.write_cut(tmp_path / "cut", line={"0001": line}, paint={"0001": paint}))
    flags = shown(MissedPaintCheck().run(cut))
    assert [f.code for f in flags] == ["MISSED_PAINT"] and flags[0].bbox[0] <= 25 <= flags[0].bbox[0] + flags[0].bbox[2]


# ---------------------------------------------------------------- soft marks are not dust

def soft_blob(size: int = 40, sigma: float = 3.0, peak: int = 255) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size]
    return np.rint(peak * np.exp(-((xx - size / 2) ** 2 + (yy - size / 2) ** 2) / (2 * sigma**2))).astype(np.uint8)


def hard_disc(size: int = 40, r: float = 4.0) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size]
    return np.where((xx - size / 2) ** 2 + (yy - size / 2) ** 2 <= r * r, 255, 0).astype(np.uint8)


@pytest.mark.parametrize("kind,expected", [("soft", True), ("hard", False)])
def test_soft_versus_hard_marks(kind: str, expected: bool) -> None:
    import cv2

    alpha = soft_blob() if kind == "soft" else hard_disc()
    n, _, stats, _ = cv2.connectedComponentsWithStats((alpha > config.DUST_PAINT_ALPHA_MIN).astype(np.uint8), connectivity=8)
    assert n == 2
    assert dust_mod._is_soft(alpha, stats[1]) is expected


def test_a_soft_airbrush_spot_on_the_paint_layer_is_not_dust_but_a_hard_one_is(tmp_path: Path) -> None:
    def spot(arr: np.ndarray, alpha: np.ndarray) -> None:
        n = alpha.shape[0]
        arr[:n, :n, :3] = b.SKIN  # in the corner of the 12 px margin, outside the outline
        arr[:n, :n, 3] = alpha

    soft_paint, hard_paint = b.clean_paint(), b.clean_paint()
    spot(soft_paint, soft_blob(8, 1.6))
    spot(hard_paint, hard_disc(8, 2.5))
    soft_cut = load_cut(b.write_cut(tmp_path / "soft", paint={"0001": soft_paint}))
    hard_cut = load_cut(b.write_cut(tmp_path / "hard", paint={"0001": hard_paint}))
    assert shown(DustCheck().run(soft_cut)) == []
    assert [f.code for f in shown(DustCheck().run(hard_cut))] == ["DUST"]


# ---------------------------------------------------------------- the synthetic generator

def gen(tmp_path: Path, name: str, **kw):  # type: ignore[no-untyped-def]
    return generate_cut(tmp_path / name, GenerateParams(seed=5, width=640, height=360, drawings=4, presets=kw.pop("presets", ["gradients"]), **kw))


def test_default_generation_is_unchanged_by_the_new_option(tmp_path: Path) -> None:
    plain = gen(tmp_path, "plain", presets=[])
    assert "gradients" not in json.loads((plain / "palette.json").read_text(encoding="utf-8"))
    colours = np.unique(np.asarray(Image.open(plain / "paint" / "A_0001.png").convert("RGBA")).reshape(-1, 4), axis=0)
    assert len(colours) <= 6  # flat paint only: transparent plus a handful of palette colours
    with pytest.raises(ValueError):
        GenerateParams(presets=["gradient"])


@pytest.mark.parametrize("declare", [True, False])
def test_a_clean_cut_with_gradients_and_airbrush_has_no_flags(tmp_path: Path, declare: bool) -> None:
    out = gen(tmp_path, "grad", declare_gradients=declare)
    pal = json.loads((out / "palette.json").read_text(encoding="utf-8"))
    assert ("gradients" in pal) is declare
    colours = np.unique(np.asarray(Image.open(out / "paint" / "A_0001.png").convert("RGBA")).reshape(-1, 4), axis=0)
    assert len(colours) > 40  # real blends, not flat paint
    cut = load_cut(out)
    flags = run_all(cut).flags
    assert shown(flags) == [], [(f.code, f.layer, f.drawing, f.bbox, f.confidence) for f in shown(flags)]


@pytest.mark.parametrize("which,patch", [("wrong", True), ("dust", True), ("missed", True)])
def test_errors_on_a_generated_gradient_cut_are_still_found(tmp_path: Path, which: str, patch: bool) -> None:
    out = gen(tmp_path, "grad")
    paint = np.asarray(Image.open(out / "paint" / "A_0001.png").convert("RGBA")).copy()
    line = np.asarray(Image.open(out / "line" / "A_0001.png").convert("RGBA")).copy()
    shirt = np.argwhere((paint[..., 0] > 120) & (paint[..., 1] < 50) & (paint[..., 3] == 255))
    cy, cx = (int(v) for v in np.median(shirt, axis=0))
    head = np.argwhere((paint[..., 0] > 200) & (paint[..., 1] > 150) & (paint[..., 3] == 255))
    hy, hx = (int(v) for v in np.median(head, axis=0))
    if which == "wrong":
        assert (paint[cy - 6 : cy + 7, cx - 6 : cx + 7, 3] == 255).all()
        paint[cy - 6 : cy + 7, cx - 6 : cx + 7] = (30, 200, 60, 255)
        Image.fromarray(paint, "RGBA").save(out / "paint" / "A_0001.png")
        flags = [f for f in shown(PaletteCheck().run(load_cut(out))) if f.drawing == "0001"]
        assert len(flags) == 1 and flags[0].bbox[0] <= cx <= flags[0].bbox[0] + flags[0].bbox[2]
    elif which == "dust":
        line[cy - 2 : cy + 3, cx - 2 : cx + 3] = (*b.LINE, 255)
        Image.fromarray(line, "RGBA").save(out / "line" / "A_0001.png")
        flags = [f for f in shown(DustCheck().run(load_cut(out))) if f.drawing == "0001"]
        assert len(flags) == 1 and flags[0].code == "DUST"
    else:
        # the head is enclosed by its outline; clear a block of its paint
        assert (paint[hy - 8 : hy + 9, hx - 8 : hx + 9, 3] == 255).all()
        paint[hy - 8 : hy + 9, hx - 8 : hx + 9] = 0
        Image.fromarray(paint, "RGBA").save(out / "paint" / "A_0001.png")
        flags = [f for f in shown(MissedPaintCheck().run(load_cut(out))) if f.drawing == "0001"]
        assert flags and flags[0].code == "MISSED_PAINT"


def test_a_hard_edged_shadow_coloured_patch_in_a_paint_gradient_is_still_a_wrong_layer(tmp_path: Path) -> None:
    from animecheck.checks.wrong_layer import WrongLayerCheck

    out = gen(tmp_path, "grad")
    paint = np.asarray(Image.open(out / "paint" / "A_0001.png").convert("RGBA")).copy()
    shirt = np.argwhere((paint[..., 0] > 120) & (paint[..., 1] < 50) & (paint[..., 3] == 255))
    cy, cx = (int(v) for v in np.median(shirt, axis=0))
    paint[cy - 6 : cy + 7, cx - 6 : cx + 7] = (140, 20, 20, 255)  # the shirt's shadow colour, flat, on the paint layer
    Image.fromarray(paint, "RGBA").save(out / "paint" / "A_0001.png")
    flags = [f for f in shown(WrongLayerCheck().run(load_cut(out))) if f.drawing == "0001"]
    assert len(flags) == 1 and flags[0].code == "WRONG_LAYER" and flags[0].bbox[0] <= cx <= flags[0].bbox[0] + flags[0].bbox[2]
