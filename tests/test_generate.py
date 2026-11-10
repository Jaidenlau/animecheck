"""Generator tests (SPEC.md Section 5). Small frames keep them fast."""

from __future__ import annotations

import hashlib
from pathlib import Path

import cv2
import numpy as np
import pytest
from skimage.color import deltaE_ciede2000, rgb2lab
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.cut_folder import load_cut, read_rgba
from animecheck.synthetic.generate import GenerateParams, build_palette, generate_cut
from animecheck.synthetic.truth import load_truth

SMALL = dict(width=640, height=360, drawings=6)


@pytest.fixture(scope="module")
def cut_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("gen") / "cut_001", GenerateParams(seed=1, **SMALL))


def _all_pngs(root: Path, kind: str) -> list[Path]:
    return sorted((root / kind).glob("*.png"))


def test_structure_and_timesheet(cut_dir: Path) -> None:
    cut = load_cut(cut_dir)
    assert cut.meta.layers == ["A", "B"]
    assert (cut.meta.width, cut.meta.height) == (640, 360)
    assert cut.timesheet.frames == list(range(1, 13))
    assert cut.timesheet.drawings("A") == [f"{i:04d}" for i in range(1, 7)]
    assert cut.timesheet.drawings("B") == [f"{i:04d}" for i in range(1, 5)]
    # A held on 2s, B held on 3s
    assert cut.timesheet.rows[2]["A"] == "0001" and cut.timesheet.rows[3]["A"] == "0002"
    assert cut.timesheet.rows[3]["B"] == "0001" and cut.timesheet.rows[4]["B"] == "0002"
    for kind in ("line", "paint", "shadow"):
        for layer in ("A", "B"):
            assert cut.drawings_on_disk(kind, layer) == cut.timesheet.drawings(layer)


def test_truth_is_empty(cut_dir: Path) -> None:
    truth = load_truth(cut_dir / "truth.json")
    assert truth.errors == []


def test_full_size_defaults_match_spec() -> None:
    p = GenerateParams()
    assert (p.width, p.height, p.drawings, p.line_width) == (1920, 1080, 12, 3)


def test_paint_is_flat_exact_palette(cut_dir: Path) -> None:
    normals = {tuple(p.normal) for p in build_palette().parts}
    for path in _all_pngs(cut_dir, "paint"):
        a = read_rgba(path)
        assert set(np.unique(a[..., 3])) <= {0, 255}, "paint must have no anti-aliasing"
        opaque = a[a[..., 3] == 255][:, :3]
        assert {tuple(int(v) for v in c) for c in np.unique(opaque, axis=0)} <= normals


def test_shadow_is_flat_exact_shadow_palette(cut_dir: Path) -> None:
    shadows = {tuple(p.shadow) for p in build_palette().parts}
    total = 0
    for path in _all_pngs(cut_dir, "shadow"):
        a = read_rgba(path)
        assert set(np.unique(a[..., 3])) <= {0, 255}
        opaque = a[a[..., 3] == 255][:, :3]
        total += len(opaque)
        assert {tuple(int(v) for v in c) for c in np.unique(opaque, axis=0)} <= shadows
    assert total > 0


def test_lines_are_anti_aliased_and_one_colour(cut_dir: Path) -> None:
    line_rgb = np.array(build_palette().line_color)
    for path in _all_pngs(cut_dir, "line"):
        a = read_rgba(path)
        assert (a[..., :3] == line_rgb).all()
        alpha = a[..., 3]
        assert ((alpha > 0) & (alpha < 255)).any(), "expected anti-aliased edges"
        assert (alpha == 255).any()


def test_palette_colours_are_distinguishable() -> None:
    cols = []
    for p in build_palette().parts:
        cols += [p.normal, p.shadow] + ([p.highlight] if p.highlight else [])
    lab = rgb2lab(np.array([cols], np.float64) / 255.0)[0]
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            de = float(deltaE_ciede2000(lab[i][None, None], lab[j][None, None])[0, 0])
            assert de > 6.0, f"{cols[i]} vs {cols[j]} dE {de:.1f}"


def test_every_painted_pixel_is_enclosed_by_lines(cut_dir: Path) -> None:
    for path in _all_pngs(cut_dir, "paint"):
        line = read_rgba(cut_dir / "line" / path.name)[..., 3] > 128
        paint = read_rgba(path)[..., 3] == 255
        n, cc = cv2.connectedComponents((~line).astype(np.uint8), connectivity=4)
        border = set(np.unique(np.concatenate([cc[0], cc[-1], cc[:, 0], cc[:, -1]])).tolist()) - {0}
        outside = np.isin(cc, list(border))
        assert not (paint & outside).any(), f"{path.name}: paint reachable from outside the lines"


def test_clean_cut_has_no_missed_paint_under_the_current_7_2_rule(cut_dir: Path) -> None:
    """SPEC 7.2: zero flags on a clean cut. The generator's narrow slits must stay (real figures have
    them); 7.2 handles them, the geometry is not changed to dodge the check."""
    from animecheck.checks.missed_paint import MissedPaintCheck

    assert MissedPaintCheck().run(load_cut(cut_dir)) == []


@pytest.fixture(scope="module")
def full_cut(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("full") / "cut_001", GenerateParams(seed=1))


def test_full_size_cut_keeps_its_narrow_slits_and_still_has_no_missed_paint(full_cut: Path) -> None:
    from animecheck.checks import _regions as rg
    from animecheck.checks.missed_paint import MissedPaintCheck

    cut = load_cut(full_cut)
    slit_drawings = 0
    for layer, d in rg.iter_drawings(cut, "line"):
        line = read_rgba(cut.path_for("line", layer, d))  # type: ignore[arg-type]
        strict = rg.enclosed_areas(line, close_px=0)
        closed = rg.enclosed_areas(line)
        only = np.isin(closed.labels, closed.ids) & ~np.isin(strict.labels, strict.ids)
        slit_drawings += bool(only.any())
    assert slit_drawings >= 1, "the generator no longer produces enclosed-only-by-closing slits"
    assert MissedPaintCheck().run(cut) == []


def test_no_stray_specks_on_clean_cut(cut_dir: Path) -> None:
    for kind in ("line", "paint"):
        for path in _all_pngs(cut_dir, kind):
            a = read_rgba(path)[..., 3] > (0 if kind == "line" else 254)
            n, _, stats, _ = cv2.connectedComponentsWithStats(a.astype(np.uint8), connectivity=8)
            areas = stats[1:, cv2.CC_STAT_AREA]
            assert (areas >= 40).all(), f"{path.name}: tiny component of {areas.min()} px"


def test_character_moves_between_drawings(cut_dir: Path) -> None:
    for layer, count in (("A", 6), ("B", 4)):
        arrays = [read_rgba(cut_dir / "line" / f"{layer}_{i:04d}.png") for i in range(1, count + 1)]
        for a, b in zip(arrays, arrays[1:]):
            assert not np.array_equal(a, b)


def _digest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def test_deterministic_per_seed(tmp_path: Path, cut_dir: Path) -> None:
    same = generate_cut(tmp_path / "same", GenerateParams(seed=1, **SMALL))
    other = generate_cut(tmp_path / "other", GenerateParams(seed=2, **SMALL))
    assert _digest(same) == _digest(cut_dir)
    assert _digest(other) != _digest(cut_dir)


def test_shadows_can_live_on_the_paint_layer(tmp_path: Path) -> None:
    out = generate_cut(tmp_path / "cut_x", GenerateParams(seed=3, shadow_layer=False, **SMALL))
    cut = load_cut(out)
    assert cut.meta.shadow_on_paint_layer is True
    assert not (out / "shadow").exists()
    shadows = {tuple(p.shadow) for p in cut.palette.parts}
    found = set()
    for path in _all_pngs(out, "paint"):
        a = read_rgba(path)
        found |= {tuple(int(v) for v in c) for c in np.unique(a[a[..., 3] == 255][:, :3], axis=0)}
    assert found & shadows


def test_refuses_to_overwrite(cut_dir: Path) -> None:
    with pytest.raises(FileExistsError):
        generate_cut(cut_dir, GenerateParams(seed=1, **SMALL))


def test_cli_generate(tmp_path: Path) -> None:
    out = tmp_path / "cut_042"
    res = CliRunner().invoke(app, ["generate", "--out", str(out), "--seed", "5", "--width", "320", "--height", "180", "--drawings", "4"])
    assert res.exit_code == 0, res.output
    assert load_cut(out).meta.cut_id == "042"
    again = CliRunner().invoke(app, ["generate", "--out", str(out)])
    assert again.exit_code == 1
