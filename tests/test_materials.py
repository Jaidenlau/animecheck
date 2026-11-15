"""7.21 hard materials: background animation and 3D CG layers are told from cels and not checked; textured cels and crowds are noticed."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config, materials
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import load_cut
from animecheck.report.html import write_html
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures.builder import PALETTE, clean_paint, fill

from animecheck.schemas import Palette

PAL = materials._palette_rgbs(Palette(**PALETTE))
W = H = 320


def shown(report):  # type: ignore[no-untyped-def]
    return [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]


def big_flat() -> np.ndarray:
    img = np.zeros((H, W, 4), np.uint8)
    img[40:280, 60:260] = (255, 220, 190, 255)
    img[120:280, 60:160] = (200, 40, 40, 255)
    return img


# ---- the measurements on hand-made pictures

def test_a_flat_cel_is_a_cel() -> None:
    m = materials.measure(big_flat(), PAL)
    assert m is not None and m.flat_share > 0.9 and m.palette_near == 1.0
    assert materials.kind_of(m) == "cel"


def test_a_full_frame_picture_outside_the_colour_model_is_a_background() -> None:
    rng = np.random.default_rng(1)
    img = np.dstack([rng.integers(0, 60, (H, W)), rng.integers(80, 200, (H, W)), rng.integers(100, 255, (H, W)), np.full((H, W), 255)]).astype(np.uint8)
    assert materials.kind_of(materials.measure(img, PAL)) == "background"


def test_a_flat_full_frame_card_outside_the_colour_model_is_also_a_background() -> None:
    img = np.zeros((H, W, 4), np.uint8)
    img[...] = (10, 120, 200, 255)
    assert materials.kind_of(materials.measure(img, PAL)) == "background"


def test_smooth_shaded_solids_are_cg() -> None:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx, dy = (xx - 160) / 90, (yy - 160) / 90
    rr = dx * dx + dy * dy
    lam = np.clip(-0.5 * dx - 0.6 * dy + 0.62 * np.sqrt(np.clip(1 - rr, 0, 1)), 0, 1)
    img = np.zeros((H, W, 4), np.uint8)
    inside = rr < 1
    img[inside, :3] = (np.array([60, 170, 140]) * (0.25 + 0.75 * lam[inside, None])).astype(np.uint8)
    img[inside, 3] = 255
    assert materials.kind_of(materials.measure(img, PAL)) == "cg"


def test_a_cel_painted_in_wrong_colours_is_still_a_cel_so_the_colour_check_sees_it() -> None:
    img = big_flat()
    img[img[..., 3] > 0, :3] = (10, 200, 10)  # every colour is outside the colour model, but flat
    assert materials.kind_of(materials.measure(img, PAL)) == "cel"


def test_grain_on_the_models_colours_is_textured_but_a_smooth_gradient_is_not() -> None:
    rng = np.random.default_rng(2)
    img = big_flat()
    on = img[..., 3] > 0
    img[..., :3] = np.where(on[..., None], np.clip(img[..., :3].astype(int) + rng.integers(-9, 10, (H, W, 1)), 0, 255), img[..., :3]).astype(np.uint8)
    assert materials.kind_of(materials.measure(img, PAL)) == "textured"
    ramp = big_flat()
    ramp[40:280, 60:260, 0] = np.linspace(200, 255, 200).astype(np.uint8)[None, :]
    assert materials.kind_of(materials.measure(ramp, PAL)) == "cel"


def test_many_small_separate_figures_are_a_crowd() -> None:
    line = np.zeros((H, W, 4), np.uint8)
    for r in range(4):
        for c in range(8):
            fill(line, (10 + c * 38, 10 + r * 70, 34 + c * 38, 60 + r * 70), (20, 15, 15))
            line[10 + r * 70 + 4 : 56 + r * 70, 10 + c * 38 + 4 : 30 + c * 38] = 0
    assert materials.crowd_size(line) >= config.CROWD_MIN_PIECES
    one = np.zeros((H, W, 4), np.uint8)
    fill(one, (60, 20, 260, 300), (20, 15, 15))
    one[24:296, 64:256] = 0
    assert materials.crowd_size(one) < config.CROWD_MIN_PIECES


def test_nearly_empty_drawings_are_not_judged() -> None:
    assert materials.measure(np.zeros((H, W, 4), np.uint8), PAL) is None and materials.kind_of(None) == "cel"


# ---- the presets

PRESET_SIZE = {"textured": (960, 540), "bg_animation": (960, 540), "crowd": (960, 540), "cg_mixed": (960, 540)}


@pytest.mark.parametrize("preset", ["textured", "bg_animation", "crowd", "cg_mixed"])
@pytest.mark.parametrize("seed", [1, 2])
def test_a_clean_cut_of_every_new_preset_has_no_flag_at_0_6(tmp_path: Path, preset: str, seed: int) -> None:
    w, h = PRESET_SIZE[preset]
    cut = load_cut(generate_cut(tmp_path / preset, GenerateParams(seed=seed, width=w, height=h, drawings=6, presets=[preset])))
    assert shown(run_all(cut)) == []


def test_the_background_and_cg_layers_are_detected_listed_and_not_checked(tmp_path: Path) -> None:
    both = generate_cut(tmp_path / "both", GenerateParams(seed=1, width=960, height=540, drawings=6, presets=["bg_animation", "cg_mixed"]))
    cut = load_cut(both)
    assert cut.materials == {"D": "background", "F": "cg"}
    assert {k: v.source for k, v in cut.skipped.items()} == {"D": "auto", "F": "auto"}
    report = run_all(cut)
    assert shown(report) == [] and {s.layer for s in report.skipped_layers} == {"D", "F"}
    assert "背景動画" in report.skipped_layers[0].reason_ja and "background" in report.skipped_layers[0].reason_en
    html = write_html(tmp_path / "r.html", cut, report).read_text(encoding="utf-8")
    assert "背景動画" in html and "3DCG" in html


def test_the_cel_layers_of_the_same_cut_are_still_checked(tmp_path: Path) -> None:
    root = generate_cut(tmp_path / "c", GenerateParams(seed=1, width=960, height=540, drawings=6, presets=["bg_animation"]))
    paint = root / "paint" / "A_0003.png"
    img = np.asarray(Image.open(paint).convert("RGBA")).copy()
    ys, xs = np.nonzero(img[..., 3] > 0)
    cy, cx = int(ys.mean()), int(xs.mean())
    img[cy - 10 : cy + 10, cx - 10 : cx + 10] = (10, 200, 10, 255)
    Image.fromarray(img, "RGBA").save(paint)
    flags = [f for f in run_all(load_cut(root)).flags if f.confidence >= 0.6]
    assert flags and {f.layer for f in flags} == {"A"} and "WRONG_COLOR" in {f.code for f in flags}


def test_detection_can_be_turned_off_and_the_layer_is_then_checked_as_a_cel(tmp_path: Path) -> None:
    root = generate_cut(tmp_path / "c", GenerateParams(seed=1, width=960, height=540, drawings=6, presets=["bg_animation"]))
    meta = json.loads((root / "cut.json").read_text())
    meta["detect_materials"] = False
    (root / "cut.json").write_text(json.dumps(meta))
    cut = load_cut(root)
    assert cut.materials == {} and cut.skipped == {}
    assert any(f.layer == "D" and f.code == "WRONG_COLOR" for f in run_all(cut).flags)


def test_a_missing_picture_of_a_background_layer_is_still_reported_but_a_missing_line_is_not(tmp_path: Path) -> None:
    root = generate_cut(tmp_path / "c", GenerateParams(seed=1, width=960, height=540, drawings=6, presets=["bg_animation"]))
    assert [f for f in run_all(load_cut(root)).flags if f.code == "FRAME_ORDER"] == []  # D has paint only, no line files
    (root / "paint" / "D_0002.png").unlink()
    flags = [f for f in run_all(load_cut(root)).flags if f.code == "FRAME_ORDER" and f.confidence >= 0.6]
    assert [(f.layer, f.drawing) for f in flags] == [("D", "0002")]


def test_textured_and_crowd_cuts_are_noticed_but_checked_as_cels(tmp_path: Path) -> None:
    t = load_cut(generate_cut(tmp_path / "t", GenerateParams(seed=1, width=960, height=540, drawings=6, presets=["textured"])))
    assert t.materials.get("A") == "textured" and t.skipped == {}
    c = load_cut(generate_cut(tmp_path / "c", GenerateParams(seed=1, width=960, height=540, drawings=6, presets=["crowd"])))
    assert c.materials.get("A") == "crowd" and c.skipped == {}


@pytest.mark.parametrize("preset", ["plain", "hard", "gradients", "aa_lines", "resized", "cel"])
def test_the_older_presets_are_all_plain_cels(tmp_path: Path, preset: str) -> None:
    cut = load_cut(generate_cut(tmp_path / preset, GenerateParams(seed=3, width=960, height=540, drawings=6, presets=[preset])))
    assert cut.materials == {} and cut.skipped == {}


def test_the_production_preset_is_a_plain_cel(tmp_path: Path) -> None:
    cut = load_cut(generate_cut(tmp_path / "p", GenerateParams(seed=3, width=960, height=540, presets=["production"], frames=16)))
    assert cut.materials == {} and cut.skipped == {}


def test_cut_json_without_the_option_is_written_as_before() -> None:
    from animecheck.schemas import CutMeta

    assert "detect_materials" not in json.loads(CutMeta(cut_id="1", width=4, height=4, fps=24, layers=["A"]).model_dump_json())
    assert json.loads(CutMeta(cut_id="1", width=4, height=4, fps=24, layers=["A"], detect_materials=False).model_dump_json())["detect_materials"] is False
