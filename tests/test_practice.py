"""Practice pack: export plain PNGs, take edited PNGs back as a new cut (animecheck/practice.py)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.cut_folder import load_cut
from animecheck.practice import PracticeError, edit_path, export_edit_pngs, import_edits
from animecheck.synthetic.generate import GenerateParams, generate_cut


@pytest.fixture()
def cut(tmp_path: Path) -> Path:
    folder = generate_cut(tmp_path / "cut", GenerateParams(seed=3, width=320, height=180, drawings=4))
    export_edit_pngs(folder)
    return folder


def _draw(path: Path, box: tuple[int, int, int, int], rgb: tuple[int, int, int]) -> None:
    arr = np.array(Image.open(path).convert("RGB"))
    x0, y0, x1, y1 = box
    arr[y0:y1, x0:x1] = rgb
    Image.fromarray(arr).save(path)


def _px(folder: Path, plane: str, drawing: str, x: int, y: int) -> tuple[int, ...]:
    with Image.open(folder / plane / f"A_{drawing}.png") as im:
        return im.convert("RGBA").getpixel((x, y))


def test_export_writes_one_plain_png_per_frame(cut: Path) -> None:
    frames = load_cut(cut).timesheet.frames
    assert [edit_path(cut, n).is_file() for n in frames] == [True] * len(frames)
    assert Image.open(edit_path(cut, 1)).size == (320, 180)


def test_nothing_drawn_means_nothing_imported(cut: Path) -> None:
    with pytest.raises(PracticeError, match="no edits"):
        import_edits(cut)
    assert not (cut.parent / "cut_edited").exists()


def test_each_kind_of_mark_lands_on_the_right_layer_and_the_original_is_untouched(cut: Path) -> None:
    before = {p.name: p.read_bytes() for p in (cut / "paint").glob("*.png")}
    _draw(edit_path(cut, 1), (10, 10, 22, 22), (255, 0, 0))  # red: a trace line
    _draw(edit_path(cut, 1), (40, 10, 52, 22), (15, 15, 15))  # dark: a line
    _draw(edit_path(cut, 1), (70, 10, 82, 22), (30, 200, 60))  # green is a trace colour too
    _draw(edit_path(cut, 1), (100, 10, 112, 22), (250, 20, 200))  # any other colour: paint
    res = import_edits(cut)
    out = Path(res.out)
    assert out.name == "cut_edited" and res.frames_edited == [1] and res.marks == 4
    assert _px(out, "line", "0001", 15, 15) == (255, 0, 0, 255)
    assert _px(out, "line", "0001", 45, 15)[3] == 255 and _px(out, "line", "0001", 45, 15)[:3] == tuple(load_cut(cut).palette.line_color)
    assert _px(out, "line", "0001", 75, 15) == (30, 200, 60, 255)
    assert _px(out, "paint", "0001", 105, 15) == (250, 20, 200, 255) and _px(out, "line", "0001", 105, 15)[3] == 0
    assert before == {p.name: p.read_bytes() for p in (cut / "paint").glob("*.png")}, "the original cut is never written"
    assert load_cut(out).meta.cut_id == load_cut(cut).meta.cut_id and not (out / "edit").exists()


def test_white_ink_erases_line_and_paint(cut: Path) -> None:
    cx, cy = next((x, y) for y in range(60, 140) for x in range(100, 260) if _px(cut, "paint", "0001", x, y)[3] == 255)
    _draw(edit_path(cut, 1), (cx - 3, cy - 3, cx + 4, cy + 4), (255, 255, 255))
    out = Path(import_edits(cut).out)
    assert _px(out, "paint", "0001", cx, cy)[3] == 0


def test_a_soft_edged_dot_is_one_mark_of_its_ink_colour(cut: Path) -> None:
    arr = np.array(Image.open(edit_path(cut, 2)).convert("RGB"))
    yy, xx = np.mgrid[0:180, 0:320]
    a = np.clip(1.6 - np.hypot(xx - 40, yy - 30) / 5.0, 0, 1)[..., None]  # a dot with a feathered rim
    arr = np.rint(arr * (1 - a) + np.array([0, 0, 255]) * a).astype(np.uint8)
    Image.fromarray(arr).save(edit_path(cut, 2))
    res = import_edits(cut)
    assert res.marks == 1 and res.trace_px > 0 and res.paint_px == 0, "no ring of pink paint around a blue trace dot"


def test_a_resized_png_is_refused_and_the_cli_says_what_to_do(cut: Path, tmp_path: Path) -> None:
    Image.open(edit_path(cut, 1)).resize((100, 60)).save(edit_path(cut, 1))
    with pytest.raises(PracticeError, match="must stay 320x180"):
        import_edits(cut)
    res = CliRunner().invoke(app, ["practice-import", str(cut)])
    assert res.exit_code == 1 and "must stay" in res.output


def test_cli_imports_and_names_the_new_folder(cut: Path) -> None:
    _draw(edit_path(cut, 1), (10, 10, 20, 20), (255, 0, 0))
    res = CliRunner().invoke(app, ["practice-import", str(cut)])
    assert res.exit_code == 0 and "cut_edited" in res.output and "animecheck check" in res.output
