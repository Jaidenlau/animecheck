"""palette-from-image: sampling flat swatches from a synthetic colour model image."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.adapters import palette_image as pimg
from animecheck.schemas import Palette
from animecheck.synthetic.generate import build_palette

SW, SH = 70, 40  # swatch size
STEP_X, STEP_Y, X0, Y0 = 110, 70, 40, 40


def rows_of(palette: Palette) -> list[list[tuple[int, int, int]]]:
    out = []
    for part in palette.parts:
        out.append([c for c in (part.normal, part.shadow, part.highlight) if c is not None])
    return out


def sheet(rows: list[list[tuple[int, int, int]]], *, transpose: bool = False, transparent: bool = False,
          frame: bool = True, size: tuple[int, int] = (SW, SH)) -> Image.Image:
    """A colour model sheet: swatches with a 1 px outline and a label each, inside a border frame."""
    w, h = (900, 520) if not transpose else (700, 700)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0) if transparent else (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    if frame:
        d.rectangle((10, 10, w - 11, h - 11), outline=(0, 0, 0, 255), width=2)
    for r, colours in enumerate(rows):
        for c, rgb in enumerate(colours):
            x, y = (X0 + c * STEP_X, Y0 + r * STEP_Y) if not transpose else (X0 + r * STEP_X, Y0 + c * STEP_Y)
            d.rectangle((x - 1, y - 1, x + size[0], y + size[1]), outline=(30, 30, 30, 255))
            d.rectangle((x, y, x + size[0] - 1, y + size[1] - 1), fill=(*rgb, 255))
            d.text((x + 2, y + size[1] + 4), f"{r}-{c}", fill=(0, 0, 0, 255))
    return img


@pytest.fixture
def model_rows() -> list[list[tuple[int, int, int]]]:
    return rows_of(build_palette())


@pytest.fixture
def png(tmp_path: Path, model_rows) -> Path:  # type: ignore[no-untyped-def]
    path = tmp_path / "model.png"
    sheet(model_rows).save(path)
    return path


ANSWERS = "Hero A\nskin\n肌\nhair\n髪\nshirt\nシャツ\nball\nボール\n\n"


def run_cli(args: list[str], answers: str = ""):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(app, ["palette-from-image", *args], input=answers)


# ---------------------------------------------------------------- finding swatches

def test_swatches_are_found_and_labels_outlines_and_frame_are_not(png: Path, model_rows) -> None:  # type: ignore[no-untyped-def]
    found = pimg.find_swatches(pimg.load_rgba(png))
    expected = [c for row in model_rows for c in row]
    assert len(found) == len(expected) == 9
    assert sorted(s.rgb for s in found) == sorted(expected)
    assert all(s.bbox[2:] == (SW, SH) and s.area == SW * SH for s in found)


def test_the_background_is_the_border_colour_not_always_white(tmp_path: Path, model_rows) -> None:  # type: ignore[no-untyped-def]
    img = sheet(model_rows, frame=False)
    grey = Image.new("RGBA", img.size, (90, 90, 90, 255))
    grey.alpha_composite(img.convert("RGBA").point(lambda v: v))  # opaque white sheet on grey
    arr = np.asarray(sheet(model_rows, frame=False)).copy()
    arr[(arr[..., :3] == 255).all(axis=2)] = (90, 90, 90, 255)
    found = pimg.find_swatches(arr)
    assert len(found) == 9 and (90, 90, 90) not in {s.rgb for s in found}


def test_transparent_background_works(model_rows) -> None:  # type: ignore[no-untyped-def]
    arr = np.asarray(sheet(model_rows, transparent=True, frame=False)).copy()
    assert len(pimg.find_swatches(arr)) == 9


def test_noisy_lossy_swatches_are_not_found(model_rows) -> None:  # type: ignore[no-untyped-def]
    arr = np.asarray(sheet(model_rows)).copy()
    rng = np.random.default_rng(0)
    arr[..., :3] = np.clip(arr[..., :3].astype(int) + rng.integers(-3, 4, arr[..., :3].shape), 0, 255).astype(np.uint8)
    assert pimg.find_swatches(arr) == []


def test_small_swatches_need_a_smaller_min_area(model_rows) -> None:  # type: ignore[no-untyped-def]
    arr = np.asarray(sheet(model_rows, size=(15, 15))).copy()
    assert pimg.find_swatches(arr) == []
    assert len(pimg.find_swatches(arr, min_area=100)) == 9


# ---------------------------------------------------------------- grouping

def test_rows_are_parts_read_left_to_right(png: Path, model_rows) -> None:  # type: ignore[no-untyped-def]
    parts = pimg.group_parts(pimg.find_swatches(pimg.load_rgba(png)))
    assert [[s.rgb for s in p] for p in parts] == model_rows
    assert [len(p) for p in parts] == [2, 3, 2, 2]


def test_columns_layout_reads_one_part_per_column(model_rows) -> None:  # type: ignore[no-untyped-def]
    found = pimg.find_swatches(np.asarray(sheet(model_rows, transpose=True)).copy())
    parts = pimg.group_parts(found, layout="columns")
    assert [[s.rgb for s in p] for p in parts] == model_rows
    with pytest.raises(pimg.PaletteImageError):
        pimg.group_parts(found, layout="diagonal")


@pytest.mark.parametrize(
    "text, expected",
    [("20,15,15", (20, 15, 15)), ("20 15 15", (20, 15, 15)), ("#140f0f", (20, 15, 15)), ("140F0F", (20, 15, 15)), (" 255, 0 ,0 ", (255, 0, 0))],
)
def test_colour_parsing(text: str, expected: tuple[int, int, int]) -> None:
    assert pimg.parse_color(text) == expected


@pytest.mark.parametrize("text", ["", "red", "256,0,0", "1,2", "#12345", "1,2,3,4"])
def test_bad_colours_are_refused(text: str) -> None:
    with pytest.raises(pimg.PaletteImageError):
        pimg.parse_color(text)


# ---------------------------------------------------------------- the command, end to end

def test_cli_round_trip_reproduces_the_colour_model_exactly(png: Path, tmp_path: Path) -> None:
    out = tmp_path / "palette.json"
    res = run_cli([str(png), "--out", str(out)], ANSWERS)
    assert res.exit_code == 0, res.output
    assert "Found 9 swatches in 4 rows" in res.output and "Wrote" in res.output
    written = Palette(**json.loads(out.read_text(encoding="utf-8")))
    want = build_palette()
    assert written.character == "Hero A"
    assert [(p.name, p.name_ja, p.normal, p.shadow, p.highlight) for p in written.parts] == [
        (p.name, p.name_ja, p.normal, p.shadow, p.highlight) for p in want.parts
    ]
    assert written.line_color == pimg.DEFAULT_LINE_COLOR == want.line_color
    assert written.trace_colors == want.trace_colors and written.tolerance_delta_e == want.tolerance_delta_e


def test_the_prompts_show_each_swatch_colour(png: Path, tmp_path: Path) -> None:
    res = run_cli([str(png), "--out", str(tmp_path / "p.json")], ANSWERS)
    assert "normal" in res.output and "RGB(255, 220, 190)" in res.output and "#ffdcbe" in res.output
    assert "highlight" in res.output and "RGB(90, 90, 120)" in res.output


def test_a_blank_name_skips_the_row(png: Path, tmp_path: Path) -> None:
    out = tmp_path / "p.json"
    res = run_cli([str(png), "--out", str(out)], "Hero A\nskin\n肌\n\nshirt\nシャツ\nball\nボール\n\n")  # hair row skipped
    assert res.exit_code == 0, res.output
    assert [p["name"] for p in json.loads(out.read_text(encoding="utf-8"))["parts"]] == ["skin", "shirt", "ball"]


def test_a_repeated_name_is_asked_again(png: Path, tmp_path: Path) -> None:
    out = tmp_path / "p.json"
    res = run_cli([str(png), "--out", str(out)], "Hero A\nskin\n肌\nSkin\nhair\n髪\nshirt\nシャツ\nball\nボール\n\n")
    assert res.exit_code == 0 and "already used" in res.output
    assert [p["name"] for p in json.loads(out.read_text(encoding="utf-8"))["parts"]] == ["skin", "hair", "shirt", "ball"]


def test_japanese_name_defaults_to_the_english_name(png: Path, tmp_path: Path) -> None:
    out = tmp_path / "p.json"
    run_cli([str(png), "--out", str(out), "--character", "X", "--line-color", "#000000"], "skin\n\nhair\n\nshirt\n\nball\n\n")
    parts = json.loads(out.read_text(encoding="utf-8"))["parts"]
    assert [(p["name"], p["name_ja"]) for p in parts] == [(n, n) for n in ("skin", "hair", "shirt", "ball")]
    assert json.loads(out.read_text(encoding="utf-8"))["line_color"] == [0, 0, 0]


def test_a_bad_line_colour_is_asked_again(png: Path, tmp_path: Path) -> None:
    out = tmp_path / "p.json"
    res = run_cli([str(png), "--out", str(out), "--character", "X"], "a\n\nb\n\nc\n\nd\n\nnot a colour\n10,20,30\n")
    assert res.exit_code == 0 and "not a colour" in res.output
    assert json.loads(out.read_text(encoding="utf-8"))["line_color"] == [10, 20, 30]


def test_it_will_not_overwrite_without_force(png: Path, tmp_path: Path) -> None:
    out = tmp_path / "palette.json"
    out.write_text("keep me", encoding="utf-8")
    res = run_cli([str(png), "--out", str(out)], ANSWERS)
    assert res.exit_code == 1 and "already exists" in res.output and out.read_text(encoding="utf-8") == "keep me"
    assert run_cli([str(png), "--out", str(out), "--force"], ANSWERS).exit_code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["character"] == "Hero A"


def test_columns_layout_through_the_command(tmp_path: Path, model_rows) -> None:  # type: ignore[no-untyped-def]
    path, out = tmp_path / "cols.png", tmp_path / "p.json"
    sheet(model_rows, transpose=True).save(path)
    res = run_cli([str(path), "--out", str(out), "--layout", "columns"], ANSWERS)
    assert res.exit_code == 0, res.output
    assert "Column 1:" in res.output
    assert Palette(**json.loads(out.read_text(encoding="utf-8"))).parts[1].highlight == (90, 90, 120)


def test_an_image_with_no_swatches_is_a_clear_error(tmp_path: Path) -> None:
    blank = tmp_path / "blank.png"
    Image.new("RGB", (200, 200), (255, 255, 255)).save(blank)
    res = run_cli([str(blank), "--out", str(tmp_path / "p.json")])
    assert res.exit_code == 1 and "No flat colour swatches" in res.output and not (tmp_path / "p.json").exists()


def test_more_than_three_swatches_in_a_part_is_refused_before_any_question(tmp_path: Path) -> None:
    path = tmp_path / "four.png"
    sheet([[(255, 0, 0), (0, 255, 0), (0, 0, 255), (200, 200, 0)]]).save(path)
    res = run_cli([str(path), "--out", str(tmp_path / "p.json")])
    assert res.exit_code == 1 and "at most 3" in res.output and "Character name" not in res.output


def test_a_file_that_is_not_an_image_is_a_clear_error(tmp_path: Path) -> None:
    bad = tmp_path / "notes.png"
    bad.write_text("not an image", encoding="utf-8")
    res = run_cli([str(bad), "--out", str(tmp_path / "p.json")])
    assert res.exit_code == 1 and "cannot read the image" in res.output
