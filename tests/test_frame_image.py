"""The screenshot converter, on images drawn here (no real screenshots are ever used or committed)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image
from skimage.color import deltaE_ciede2000, rgb2lab
from typer.testing import CliRunner

from animecheck.checks.runner import run_all
from animecheck.cli import app
from animecheck.io.adapters import frame_image as fi
from animecheck.io.cut_folder import load_cut, read_rgba

SKIN, SHIRT, BG = (255, 220, 190), (200, 40, 40), (240, 240, 235)


def screenshot(path: Path, noise: float = 0.0, seed: int = 1, size: tuple[int, int] = (320, 240)) -> Path:
    """A little 'frame': a light background, a skin disc, a shirt block, a 3 px outline, a 2 px strand and a 1 px hair line."""
    w, h = size
    img = np.full((h, w, 3), BG, np.uint8)
    cv2.circle(img, (110, 90), 55, SKIN, -1)
    cv2.rectangle(img, (170, 120), (290, 220), SHIRT, -1)
    cv2.circle(img, (110, 90), 55, (25, 20, 20), 3)  # a 3 px outline (on a 320 px frame 'thin' means under 5 px)
    cv2.line(img, (30, 200), (150, 160), (25, 20, 20), 2)  # a 2 px strand
    cv2.line(img, (200, 30), (300, 60), (25, 20, 20), 1)  # a 1 px hair line
    cv2.rectangle(img, (20, 20), (60, 60), (10, 10, 10), -1)  # a big black patch: area, not line
    if noise:
        img = np.clip(img + np.random.default_rng(seed).normal(0, noise, img.shape), 0, 255).astype(np.uint8)
    Image.fromarray(img).save(path)
    return path


# ---------------------------------------------------------------- lines

def test_thin_lines_are_kept_and_the_inside_of_a_big_dark_patch_is_not() -> None:
    img = np.full((240, 320, 3), BG, np.uint8)
    cv2.line(img, (30, 200), (150, 160), (25, 20, 20), 2)
    cv2.line(img, (200, 30), (300, 60), (25, 20, 20), 1)
    cv2.rectangle(img, (20, 20), (80, 80), (10, 10, 10), -1)
    lines = fi.extract_lines(img, fi.FrameParams())
    assert lines[180, 90] or lines[181, 90] or lines[179, 90], "the 2 px strand was lost"
    assert lines[45, 250] or lines[44, 250] or lines[46, 250], "the 1 px hair line was lost"
    assert not lines[50, 50], "the inside of a big dark area is paint, not line"
    assert lines[20:80, 20:80].sum() < 0.05 * 60 * 60, "the edge band of a big dark area must not become a thick line"


def test_flat_background_and_specks_make_no_line() -> None:
    img = np.full((120, 160, 3), BG, np.uint8)
    assert not fi.extract_lines(img, fi.FrameParams()).any()
    img[50, 50] = (0, 0, 0)  # a lone dark pixel is noise
    assert not fi.extract_lines(img, fi.FrameParams()).any()


# ---------------------------------------------------------------- paint

def test_paint_is_flat_even_from_a_noisy_image_and_pixels_under_lines_take_the_region_beside_them(tmp_path: Path) -> None:
    rgb = np.asarray(Image.open(screenshot(tmp_path / "f.png", noise=4.0)).convert("RGB"))
    p = fi.FrameParams()
    lines = fi.extract_lines(rgb, p)
    labels, colours = fi.flatten_paint(rgb, lines, p)
    assert len(colours) <= p.colors and len(np.unique(labels)) == len(colours)
    painted = colours[labels]
    assert len({tuple(c) for c in painted.reshape(-1, 3)}) == len(colours), "regions must be flat: one colour per region, no blending"
    assert abs(painted[90, 110].astype(int) - SKIN).max() <= 12 and abs(painted[170, 230].astype(int) - SHIRT).max() <= 12
    on_outline = painted[90 - 55, 110]  # the top of the outline: under the line the paint is the region beside it
    assert not (on_outline.astype(int) < 60).all(), "paint under a line must not be the line's own dark colour"


def test_fill_under_lines_uses_the_nearest_free_pixel() -> None:
    labels = np.array([[0, 0, 1, 1, 1], [0, 0, 1, 1, 1], [0, 0, 1, 1, 1]], np.uint8)
    lines = np.zeros((3, 5), bool)
    lines[:, 2] = True  # a vertical line between the two regions, labelled 1 by the quantiser
    labels[:, 2] = 1
    out = fi._fill_under_lines(labels, lines)
    assert out[:, 0].tolist() == [0, 0, 0] and out[:, 4].tolist() == [1, 1, 1]
    assert set(out[:, 2].tolist()) <= {0, 1}
    big = np.zeros((9, 9), np.uint8)
    big[:, 5:] = 1
    mask = np.zeros((9, 9), bool)
    mask[4, 1] = True  # a single line pixel deep in region 0
    assert fi._fill_under_lines(big, mask)[4, 1] == 0


def test_near_identical_colours_are_merged_into_one_part(tmp_path: Path) -> None:
    img = np.full((120, 160, 3), (200, 40, 40), np.uint8)
    img[:, 80:] = (203, 41, 40)  # a difference nobody could see
    Image.fromarray(img).save(tmp_path / "f.png")
    cut = load_cut(fi.frame_to_cut(tmp_path / "f.png", tmp_path / "cut_f"))
    assert len(cut.palette.parts) == 1


def test_palette_parts_are_distinguishable_from_each_other(tmp_path: Path) -> None:
    cut = load_cut(fi.frame_to_cut(screenshot(tmp_path / "f.png", noise=3.0), tmp_path / "cut_f"))
    rgbs = [np.array([p.normal], float).reshape(1, 1, 3) / 255 for p in cut.palette.parts]
    for i in range(len(rgbs)):
        for j in range(i + 1, len(rgbs)):
            assert float(deltaE_ciede2000(rgb2lab(rgbs[i]), rgb2lab(rgbs[j]))[0, 0]) >= 5.0


# ---------------------------------------------------------------- the cut folder

def test_a_valid_one_drawing_cut_is_written_and_the_source_is_untouched(tmp_path: Path) -> None:
    src = screenshot(tmp_path / "scene 01 (final).png", noise=2.0)
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    out = fi.frame_to_cut(src, tmp_path / "out")
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    cut = load_cut(out)
    assert (cut.meta.width, cut.meta.height) == (320, 240) and cut.meta.layers == ["A"] and cut.meta.shadow_on_paint_layer
    assert cut.timesheet.frames == [1] and cut.drawings_on_disk("line", "A") == ["0001"] and cut.drawings_on_disk("paint", "A") == ["0001"]
    paint = read_rgba(cut.path_for("paint", "A", "0001"))  # type: ignore[arg-type]
    assert (paint[..., 3] == 255).all(), "a screenshot has no transparent cel: the whole frame is painted"
    colours = {tuple(int(v) for v in c) for c in np.unique(paint.reshape(-1, 4), axis=0)[:, :3]}
    assert colours == {p.normal for p in cut.palette.parts}, "every painted colour is a palette colour, and the other way round"
    line = read_rgba(cut.path_for("line", "A", "0001"))  # type: ignore[arg-type]
    assert set(np.unique(line[..., 3]).tolist()) <= {0, 255} and (line[..., 3] > 0).any(), "binary line art with something in it"
    assert tuple(line[line[..., 3] > 0][0, :3]) == cut.palette.line_color


def test_the_converted_cut_runs_through_every_check(tmp_path: Path) -> None:
    report = run_all(load_cut(fi.frame_to_cut(screenshot(tmp_path / "f.png"), tmp_path / "cut_f")))
    assert report.frame_count == 1 and report.drawing_count == 1


def test_it_refuses_to_overwrite_and_reports_unusable_images(tmp_path: Path) -> None:
    src = screenshot(tmp_path / "f.png")
    out = fi.frame_to_cut(src, tmp_path / "out")
    with pytest.raises(FileExistsError):
        fi.frame_to_cut(src, out)
    Image.fromarray(np.zeros((10, 10, 3), np.uint8)).save(tmp_path / "tiny.png")
    with pytest.raises(ValueError, match="takes images from"):
        fi.frame_to_cut(tmp_path / "tiny.png", tmp_path / "t")
    (tmp_path / "broken.png").write_bytes(b"not a png")
    with pytest.raises(ValueError, match="cannot read"):
        fi.frame_to_cut(tmp_path / "broken.png", tmp_path / "b")
    with pytest.raises(ValueError, match="not a file"):
        fi.frame_to_cut(tmp_path / "nope.png", tmp_path / "n")


def test_transparency_is_flattened_onto_white(tmp_path: Path) -> None:
    rgba = np.zeros((100, 100, 4), np.uint8)
    rgba[30:70, 30:70] = (200, 40, 40, 255)
    Image.fromarray(rgba, "RGBA").save(tmp_path / "t.png")
    rgb = fi.load_image(tmp_path / "t.png")
    assert tuple(rgb[5, 5]) == (255, 255, 255) and tuple(rgb[50, 50]) == (200, 40, 40)


def test_the_conversion_is_repeatable(tmp_path: Path) -> None:
    src = screenshot(tmp_path / "f.png", noise=3.0)
    a, b = fi.frame_to_cut(src, tmp_path / "a"), fi.frame_to_cut(src, tmp_path / "b")
    for name in ("paint/A_0001.png", "line/A_0001.png", "palette.json"):
        assert (a / name).read_bytes() == (b / name).read_bytes(), name


# ---------------------------------------------------------------- a folder of screenshots and the command

def test_a_folder_of_screenshots_becomes_one_cut_each_and_failures_do_not_stop_it(tmp_path: Path) -> None:
    shots = tmp_path / "shots"
    shots.mkdir()
    screenshot(shots / "Episode 1 - 0042.png")
    screenshot(shots / "b.png", seed=2).rename(shots / "b.PNG")
    Image.open(shots / "b.PNG").convert("RGB").save(shots / "c.jpg")
    (shots / "notes.txt").write_text("not an image", encoding="utf-8")
    (shots / "broken.png").write_bytes(b"x")
    (shots / ".hidden.png").write_bytes(b"x")
    made, failed = fi.frames_to_cuts(shots, tmp_path / "cuts")
    assert sorted(p.name for p in made) == ["cut_Episode_1_-_0042", "cut_b", "cut_c"]
    assert list(failed) == ["broken.png"]
    assert all((p / "cut.json").is_file() for p in made)


def test_from_frame_command_single_image_and_folder(tmp_path: Path) -> None:
    src = screenshot(tmp_path / "f.png")
    one = CliRunner().invoke(app, ["from-frame", str(src), "--out", str(tmp_path / "cut_f")])
    assert one.exit_code == 0 and load_cut(tmp_path / "cut_f").meta.cut_id == "f"
    folder = tmp_path / "shots"
    folder.mkdir()
    screenshot(folder / "a.png")
    many = CliRunner().invoke(app, ["from-frame", "--frames", str(folder), "--out", str(tmp_path / "cuts")])
    assert many.exit_code == 0 and "1 cuts written" in many.output and (tmp_path / "cuts" / "cut_a" / "cut.json").is_file()
    assert (tmp_path / "cuts" / "cut_a").name.startswith("cut_"), "the eval looks for cut_* folders"


def test_from_frame_command_errors(tmp_path: Path) -> None:
    src = screenshot(tmp_path / "f.png")
    assert CliRunner().invoke(app, ["from-frame", "--out", str(tmp_path / "o")]).exit_code == 2  # neither
    assert CliRunner().invoke(app, ["from-frame", str(src), "--frames", str(tmp_path), "--out", str(tmp_path / "o")]).exit_code == 2  # both
    assert CliRunner().invoke(app, ["from-frame", str(src)]).exit_code == 2  # no --out
    assert CliRunner().invoke(app, ["from-frame", "--frames", str(tmp_path / "nope"), "--out", str(tmp_path / "o")]).exit_code == 1
    bad = CliRunner().invoke(app, ["from-frame", str(tmp_path / "missing.png"), "--out", str(tmp_path / "o2")])
    assert bad.exit_code == 1 and "not a file" in bad.output
    empty = tmp_path / "empty"
    empty.mkdir()
    assert CliRunner().invoke(app, ["from-frame", "--frames", str(empty), "--out", str(tmp_path / "o3")]).exit_code == 1


def test_realframes_is_git_ignored() -> None:
    root = Path(__file__).parent.parent
    assert "/realframes/" in (root / ".gitignore").read_text(encoding="utf-8").splitlines()
