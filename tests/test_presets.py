"""Difficulty presets of the synthetic generator (hard art that is still clean by construction)."""

from __future__ import annotations

import csv
import itertools
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
from skimage.color import deltaE_ciede2000, rgb2lab

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import load_cut, read_rgba
from animecheck.synthetic import generate as gen
from animecheck.synthetic.generate import GenerateParams, generate_cut

ALL = ["hair_strands", "finger_slits", "thin_lines", "thick_lines", "line_mix", "close_colors", "mixed_holds", "overlap_abc", "hard"]
SIZE = dict(width=640, height=360, drawings=6)


def make(tmp_path: Path, *presets: str, seed: int = 4, **kw) -> Path:  # type: ignore[no-untyped-def]
    return generate_cut(tmp_path / "cut", GenerateParams(seed=seed, presets=list(presets), **{**SIZE, **kw}))


def de(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return float(deltaE_ciede2000(rgb2lab(np.array([[a]]) / 255.0), rgb2lab(np.array([[b]]) / 255.0))[0, 0])


def test_unknown_preset_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown preset"):
        GenerateParams(presets=["easy"])


def test_plain_is_the_same_as_no_preset(tmp_path: Path) -> None:
    a = generate_cut(tmp_path / "a", GenerateParams(seed=1, **SIZE))
    b = generate_cut(tmp_path / "b", GenerateParams(seed=1, presets=["plain"], **SIZE))
    for p in sorted(a.rglob("*.png")):
        assert p.read_bytes() == (b / p.relative_to(a)).read_bytes()


@pytest.mark.parametrize("preset", ALL)
def test_every_preset_makes_a_valid_clean_cut_with_flat_palette_paint(preset: str, tmp_path: Path) -> None:
    root = make(tmp_path, preset)
    cut = load_cut(root)
    colours = {c for part in cut.palette.parts for c in (part.normal, part.shadow, part.highlight) if c is not None}
    for layer in cut.meta.layers:
        for d in cut.drawings_on_disk("paint", layer):
            px = read_rgba(cut.path_for("paint", layer, d))  # type: ignore[arg-type]
            solid = px[px[..., 3] > 0]
            assert (solid[:, 3] == 255).all()
            assert {tuple(int(v) for v in c[:3]) for c in np.unique(solid, axis=0)} <= colours
    assert (root / "truth.json").read_text(encoding="utf-8").count("code") == 0


@pytest.mark.parametrize("preset", ALL)
def test_a_clean_hard_cut_produces_zero_flags(preset: str, tmp_path: Path) -> None:
    """The most important test in the project, on every preset: no flag at or above the display threshold (SPEC 5).

    Flags below it (the 0.5 'background opening or missed paint' question, the 0.4 gap with correct paint) are allowed on
    clean art. Never weaken this: fix the check.
    """
    cut = load_cut(make(tmp_path, preset))
    shown = [f for f in run_all(cut).flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert shown == [], [(f.code, f.layer, f.drawing, f.bbox, round(f.confidence, 2)) for f in shown]


def hold_runs(rows: list[dict[str, str]], layer: str) -> list[int]:
    return [sum(1 for _ in g) for _, g in itertools.groupby(r[layer] for r in rows)]


def test_mixed_holds_use_1s_2s_and_3s_and_every_layer_covers_every_frame(tmp_path: Path) -> None:
    root = make(tmp_path, "mixed_holds", seed=5, drawings=12, width=160, height=90)
    rows = list(csv.DictReader((root / "timesheet.csv").open(encoding="utf-8")))
    for layer in ("A", "B"):
        assert all(r[layer] for r in rows), f"layer {layer} has an empty cell"
        runs = hold_runs(rows, layer)
        assert set(runs[:-1]) <= {1, 2, 3}, runs  # the last hold may be cut short by the end of the cut
    assert {1, 2, 3} <= set(hold_runs(rows, "A")), hold_runs(rows, "A")


def test_three_overlapping_layers(tmp_path: Path) -> None:
    cut = load_cut(make(tmp_path, "overlap_abc"))
    assert cut.meta.layers == ["A", "B", "C"] and cut.timesheet.layers == ["A", "B", "C"]
    box = {}
    for layer in "ABC":
        alpha = read_rgba(cut.path_for("paint", layer, cut.drawings_on_disk("paint", layer)[0]))[..., 3] > 0  # type: ignore[arg-type]
        ys, xs = np.nonzero(alpha)
        box[layer] = (xs.min(), ys.min(), xs.max(), ys.max())

    def overlap(a, b) -> bool:  # type: ignore[no-untyped-def]
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    assert overlap(box["C"], box["A"]) and overlap(box["C"], box["B"])


def test_close_colours_are_three_delta_e_apart(tmp_path: Path) -> None:
    pal = load_cut(make(tmp_path, "close_colors")).palette
    by = {p.name: p for p in pal.parts}
    assert 2.9 <= de(by["shirt"].normal, by["collar"].normal) <= 3.1
    assert 2.9 <= de(by["shirt"].shadow, by["collar"].shadow) <= 3.1  # type: ignore[arg-type]
    assert pal.tolerance_delta_e < 3.0, "the two colours must be tellable apart at the palette tolerance"


def line_alpha(root: Path, layer: str = "A") -> np.ndarray:
    return read_rgba(sorted((root / "line").glob(f"{layer}_*.png"))[0])[..., 3]


def solid_core(alpha: np.ndarray) -> int:
    """Pixels of the line whose eight neighbours are all line too: none exist in a 1 px line."""
    import cv2

    return int(cv2.erode((alpha > 128).astype(np.uint8), np.ones((3, 3), np.uint8)).sum())


def test_thin_lines_are_one_pixel_and_thick_lines_six(tmp_path: Path) -> None:
    thin = line_alpha(make(tmp_path, "thin_lines"))
    assert set(np.unique(thin).tolist()) == {0, 255} and solid_core(thin) == 0
    other = tmp_path / "t"
    other.mkdir()
    thick = line_alpha(generate_cut(other / "c", GenerateParams(seed=4, presets=["thick_lines"], **SIZE)))
    assert solid_core(thick) > 0
    import cv2

    assert cv2.erode((thick > 128).astype(np.uint8), np.ones((5, 5), np.uint8)).sum() > 0  # a 6 px line holds a 5x5 block


def test_line_mix_has_both_widths(tmp_path: Path) -> None:
    alpha = line_alpha(make(tmp_path, "line_mix")) > 128
    thickness = []
    for row in alpha:
        edges = np.diff(np.concatenate([[0], row.astype(int), [0]]))
        thickness += (np.nonzero(edges == -1)[0] - np.nonzero(edges == 1)[0]).tolist()
    assert min(thickness) == 1 and max(thickness) >= 6


def test_open_tips_erase_only_the_line_around_the_tip() -> None:
    alpha = np.full((40, 40), 255, np.uint8)
    gen._open_tips(alpha, [np.zeros_like(alpha)], [(20.0, 20.0)], 5)  # nothing is under the tip: the disc goes bare
    assert alpha[20, 20] == 0 and alpha[20, 24] == 0 and alpha[20, 27] == 255 and alpha[0, 0] == 255


def test_fingers_leave_slits_of_the_asked_width() -> None:
    img = Image.new("L", (120, 120), 0)
    gen._fingers(ImageDraw.Draw(img), (60.0, 20.0), (0.0, 1.0), 1.0, 3, (2, 5, 8))
    row = np.asarray(img)[70] > 0  # across all four fingers (the shorter ones end near y = 108), below the palm
    edges = np.diff(np.concatenate([[1], row.astype(int), [1]]))
    gaps = (np.nonzero(edges == 1)[0] - np.nonzero(edges == -1)[0]).tolist()
    inner = [g for g in gaps if 0 < g < 20]
    assert inner == [2, 5, 8] or sorted(inner) == [2, 5, 8], gaps
