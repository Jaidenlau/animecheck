"""The PaintBucket-Character adapter, on a tiny made-up character (no real frame is in this repository)."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.adapters import pbc
from animecheck.io.cut_folder import load_cut

BOOK = """skin: [[255 253 240],[255 233 220],[235 213 200],null]
hair: [[249 245 246],[239 172 189],[227 165 181],[197 127 146]]
eye: [null,[26 35 66],null,null]
background: [null,[255 255 255],null,null]
"""
SKIN, SKIN_SHADOW = (255, 233, 220), (235, 213, 200)
INK, DARK = (0, 0, 0), (59, 59, 59)


def make_character(root: Path, frames: int = 10) -> Path:
    char = root / "Tiny"
    (char / "gt").mkdir(parents=True)
    (char / "line").mkdir()
    (char / "colorbook.yml").write_text(BOOK, encoding="utf-8")
    for i in range(frames):
        gt = np.zeros((24, 24, 4), np.uint8)
        gt[4:20, 4:20] = (*SKIN, 255)
        gt[12:20, 4:20] = (*SKIN_SHADOW, 255)
        gt[4, 4:20] = (*INK, 255)       # the ink is baked into gt
        gt[10, 8:12] = (*DARK, 255)     # a dark colour that is not in the colour book
        ln = np.zeros((24, 24, 4), np.uint8)
        ln[4, 4:20] = (*INK, 255)       # black ink
        ln[12, 4:20] = (0, 0, 255, 255)  # a blue region guide line
        Image.fromarray(gt, "RGBA").save(char / "gt" / f"{i:04d}.png")
        Image.fromarray(ln, "RGBA").save(char / "line" / f"{i:04d}.png")
    return char


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def test_colorbook_is_read_without_yaml_with_null_slots() -> None:
    book = dict(pbc.parse_colorbook(BOOK))
    assert book["skin"] == [(255, 253, 240), (255, 233, 220), (235, 213, 200), None]
    assert book["eye"] == [None, (26, 35, 66), None, None]
    assert book["hair"][3] == (197, 127, 146)


def test_palette_has_parts_shadows_a_second_shadow_and_the_dark_line_colours() -> None:
    pal = pbc.palette_from_colorbook(pbc.parse_colorbook(BOOK), [DARK], character="Tiny")
    parts = {p.name: p for p in pal.parts}
    assert parts["skin"].normal == SKIN and parts["skin"].shadow == SKIN_SHADOW and parts["skin"].highlight == (255, 253, 240)
    assert parts["hair (shadow 2)"].normal == (197, 127, 146) and parts["eye"].shadow is None
    assert parts["line colour 1"].normal == DARK and pal.line_color == (0, 0, 0)
    assert set(pal.trace_colors) == {"red", "blue", "green"}


def test_a_character_becomes_clips_as_loadable_cuts(tmp_path: Path) -> None:
    char = make_character(tmp_path / "src")
    res = pbc.convert_character(char, tmp_path / "cuts", frames_per_cut=4, starts=[0, 5])
    assert res.cuts == ["Tiny_0000", "Tiny_0005"] and res.frames == 8 and res.size == (24, 24)
    cut = load_cut(tmp_path / "cuts" / "Tiny_0005")
    assert len(cut.timesheet.frames) == 4 and cut.meta.shadow_on_paint_layer and cut.meta.layers == ["A"]
    line = np.array(Image.open(tmp_path / "cuts" / "Tiny_0000" / "line" / "A_0001.png"))
    assert (line[4, 4:20, 3] == 255).all() and (line[..., 3] > 0).sum() == 16  # only the black ink: the blue guide line is gone
    paint = np.array(Image.open(tmp_path / "cuts" / "Tiny_0000" / "paint" / "A_0001.png"))
    assert tuple(paint[8, 8]) == (*SKIN, 255) and paint[0, 0, 3] == 0  # gt as it is, transparent background kept
    pal = json.loads((tmp_path / "cuts" / "Tiny_0000" / "palette.json").read_text(encoding="utf-8"))
    assert any(p["normal"] == list(DARK) for p in pal["parts"])  # the dark line colour that is not in the book


def test_the_source_is_never_modified_and_an_existing_cut_is_never_overwritten(tmp_path: Path) -> None:
    char = make_character(tmp_path / "src")
    before = tree(char)
    pbc.convert_character(char, tmp_path / "cuts", frames_per_cut=4, starts=[0])
    assert tree(char) == before
    with pytest.raises(FileExistsError):
        pbc.convert_character(char, tmp_path / "cuts", frames_per_cut=4, starts=[0])


def test_bad_folders_are_refused_clearly(tmp_path: Path) -> None:
    with pytest.raises(pbc.PbcError, match="not a PaintBucket-Character folder"):
        pbc.convert_character(tmp_path, tmp_path / "out")
    char = make_character(tmp_path / "src", frames=3)
    with pytest.raises(pbc.PbcError, match="fewer than 8"):
        pbc.convert_character(char, tmp_path / "out", frames_per_cut=8)


def test_cli_from_pbc(tmp_path: Path) -> None:
    char = make_character(tmp_path / "src")
    res = CliRunner().invoke(app, ["from-pbc", str(char), "--out", str(tmp_path / "cuts"), "--frames", "5", "--max-cuts", "1"])
    assert res.exit_code == 0 and "Wrote 1 cuts (5 frames, 24x24)" in res.output
    assert CliRunner().invoke(app, ["from-pbc", str(tmp_path), "--out", str(tmp_path / "x")]).exit_code == 1
