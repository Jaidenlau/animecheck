"""The ``production`` preset: anime-level synthetic cels (two shadow levels, highlight layer, coloured lines, many named colours)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import PRESETS, GenerateParams, generate_cut


@pytest.fixture(scope="module")
def cut_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("prod") / "cut", GenerateParams(seed=2, width=960, height=540, presets=["production"], frames=24, characters=2, cut_id="prod"))


def test_the_preset_exists_and_a_cut_has_every_plane(cut_dir: Path) -> None:
    assert "production" in PRESETS
    for plane in ("line", "paint", "shadow", "shadow2", "highlight"):
        assert (cut_dir / plane).is_dir() and list((cut_dir / plane).glob("A_*.png")), plane
    cut = load_cut(cut_dir)
    assert cut.meta.layers == ["A", "B"] and len(cut.timesheet.frames) == 24 and not cut.meta.shadow_on_paint_layer


def test_the_colour_model_has_many_named_parts_with_two_shadow_levels_and_a_highlight(cut_dir: Path) -> None:
    pal = load_cut(cut_dir).palette
    assert 50 <= len(pal.parts) <= 100 and len({p.name for p in pal.parts}) == len(pal.parts)
    assert all(p.shadow and p.shadow2 and p.highlight and p.name_ja for p in pal.parts)
    assert all(sum(p.shadow2) < sum(p.shadow) < sum(p.normal) for p in pal.parts if p.name.endswith(("hair_back", "skirt", "blazer"))), "影2 is deeper than 影1"


def test_the_motion_is_real_and_each_layer_has_its_own_holds(cut_dir: Path) -> None:
    cut = load_cut(cut_dir)
    col = {la: [cut.timesheet.rows[n][la] for n in cut.timesheet.frames] for la in cut.meta.layers}
    assert all(len(set(v)) >= 6 for v in col.values()), "several drawings per layer"
    assert col["A"] != col["B"], "layers are timed independently"
    a = np.array(Image.open(cut_dir / "paint" / "A_0001.png"))
    b = np.array(Image.open(cut_dir / "paint" / "A_0007.png"))
    assert (np.abs(a.astype(int) - b.astype(int)).max(axis=2) > 30).sum() > 800, "the drawings differ: the figure really moves"


def test_shadow_two_lies_inside_shadow_one_and_highlights_use_palette_highlight_colours(cut_dir: Path) -> None:
    cut = load_cut(cut_dir)
    s1 = np.array(Image.open(cut_dir / "shadow" / "A_0003.png"))[..., 3] > 128
    s2 = np.array(Image.open(cut_dir / "shadow2" / "A_0003.png"))[..., 3] > 128
    assert s1.sum() > 2000 and s2.sum() > 500 and (s2 & ~s1).sum() / s2.sum() < 0.05
    hl = np.array(Image.open(cut_dir / "highlight" / "A_0003.png"))
    solid = hl[hl[..., 3] == 255][:, :3]
    colours = {tuple(int(c) for c in x) for x in np.unique(solid, axis=0)}
    allowed = {tuple(p.highlight) for p in cut.palette.parts if p.highlight}
    assert len(colours) >= 4 and len(colours & allowed) / len(colours) > 0.9


def test_the_lines_are_coloured_not_one_black(cut_dir: Path) -> None:
    line = np.array(Image.open(cut_dir / "line" / "A_0003.png"))
    solid = line[line[..., 3] > 128][:, :3]
    assert len({tuple(int(c) for c in x) for x in np.unique(solid // 8, axis=0)}) >= 6, "outline, hair, skin and cloth lines differ"


def test_a_clean_production_cut_has_zero_flags_at_or_above_the_display_threshold(cut_dir: Path) -> None:
    report = run_all(load_cut(cut_dir))
    assert [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE] == [], "never weaken this"


def test_the_same_seed_gives_the_same_bytes(tmp_path: Path) -> None:
    def digest(root: Path) -> str:
        h = hashlib.sha256()
        for p in sorted(root.rglob("*")):
            if p.is_file():
                h.update(p.name.encode() + p.read_bytes())
        return h.hexdigest()

    params = GenerateParams(seed=4, width=640, height=360, presets=["production"], frames=16, characters=1, cut_id="x")
    assert digest(generate_cut(tmp_path / "a", params)) == digest(generate_cut(tmp_path / "b", params))
