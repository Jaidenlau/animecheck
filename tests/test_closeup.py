"""Step 8: zoomed close-ups and the print stylesheet / Save-as-PDF button of the report."""

import hashlib
from pathlib import Path

import pytest
from PIL import Image

from animecheck.io.cut_folder import load_cut
from animecheck.report.closeup import (
    MAX_WINDOW, MIN_WINDOW, SCALE, build_closeup, crop_window, enlarge, other_drawing, swatches_for,
)
from animecheck.report.html import render_html, write_html
from animecheck.report.json_out import build_report
from animecheck.report.overlay import MAGENTA, render_drawing
from animecheck.schemas import Flag
from tests.fixtures.builder import SHIRT, SKIN, clean_line, clean_paint, write_cut

ALL_CODES = ["WRONG_COLOR", "MISSED_PAINT", "DUST", "LINE_GAP", "WRONG_LAYER", "FRAME_ORDER", "REGISTRATION", "FLICKER", "TRACE_LEFT"]
BBOX = (34, 15, 15, 34)


def make_flag(code: str, drawing: str = "0002", frames: list[int] | None = None, bbox=BBOX, **kw) -> Flag:
    return Flag(
        code=code, layer="A", drawing=drawing, frames=frames if frames is not None else [3, 4], bbox=bbox, confidence=0.9,
        severity="high", message_ja="日本語", message_en="English",
        expected=kw.get("expected", "shirt normal RGB(200, 40, 40)"), found=kw.get("found", "RGB(60, 200, 60) (ΔE 50.0)"),
    )


def build(tmp_path: Path, flags: list[Flag]):
    root = write_cut(
        tmp_path / "cut", line={"0001": clean_line(), "0002": clean_line()}, paint={"0001": clean_paint(), "0002": clean_paint()},
        timesheet="frame,A\n1,0001\n2,0001\n3,0002\n4,0002\n",
    )
    cut = load_cut(root)
    return cut, build_report(cut, flags, seconds=0.1, created="2026-11-13")


def tree_hash(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


# -- crop geometry ------------------------------------------------------------
@pytest.mark.parametrize("bbox", [(0, 0, 2, 2), (62, 62, 2, 2), (34, 15, 15, 34), (0, 0, 64, 64), (30, 0, 4, 64)])
def test_window_stays_inside_the_image_and_covers_the_box_when_it_fits(bbox) -> None:
    x0, y0, w, h = crop_window(bbox, (64, 64))
    assert 0 <= x0 and 0 <= y0 and x0 + w <= 64 and y0 + h <= 64
    bx, by, bw, bh = bbox
    assert x0 <= bx and bx + bw <= x0 + w and y0 <= by and by + bh <= y0 + h


def test_window_size_is_clamped_on_a_big_image() -> None:
    assert crop_window((500, 500, 2, 2), (1920, 1080))[2:] == (MIN_WINDOW, MIN_WINDOW)
    assert crop_window((500, 500, 900, 900), (1920, 1080))[2:] == (MAX_WINDOW, MAX_WINDOW)


# -- nearest-neighbour enlargement ----------------------------------------------
def test_enlarge_is_nearest_neighbour_4x_with_the_box_outlined_outside_the_problem() -> None:
    src = Image.new("RGB", (64, 64), (255, 255, 255))
    for x in range(64):  # a pattern that would blur under any smoothing: every pixel differs from its neighbours
        for y in range(64):
            src.putpixel((x, y), ((x * 4) % 256, (y * 4) % 256, ((x + y) * 3) % 256))
    bbox = (20, 24, 6, 5)
    out, (x0, y0, w, h), scale = enlarge(src, bbox)
    assert scale == SCALE and out.size == (w * SCALE, h * SCALE)
    palette = {src.getpixel((x, y)) for x in range(64) for y in range(64)} | {MAGENTA}
    assert {out.getpixel((x, y)) for x in range(out.width) for y in range(out.height)} <= palette  # no blended colours
    # every enlarged pixel is a SCALE x SCALE block of its source pixel, inside the box
    for sx, sy in ((20, 24), (25, 28), (22, 26)):
        ox, oy = (sx - x0) * SCALE, (sy - y0) * SCALE
        assert {out.getpixel((ox + i, oy + j)) for i in range(SCALE) for j in range(SCALE)} == {src.getpixel((sx, sy))}
    # the outline sits just outside the box edge, on every side
    left, top = (bbox[0] - x0) * SCALE, (bbox[1] - y0) * SCALE
    right, bottom = left + bbox[2] * SCALE, top + bbox[3] * SCALE
    assert out.getpixel((left - 2, top + 8)) == MAGENTA and out.getpixel((right + 1, top + 8)) == MAGENTA
    assert out.getpixel((left + 8, top - 2)) == MAGENTA and out.getpixel((left + 8, bottom + 1)) == MAGENTA


def test_flag_without_a_box_shows_the_whole_drawing_unoutlined() -> None:
    src = Image.new("RGB", (64, 64), (10, 20, 30))
    out, window, scale = enlarge(src, None)
    assert window == (0, 0, 64, 64) and scale == 4.0 and out.size == (256, 256)
    assert {out.getpixel((x, y)) for x in (0, 100, 255) for y in (0, 100, 255)} == {(10, 20, 30)}
    big, _, scale = enlarge(Image.new("RGB", (1920, 1080)), None)
    assert max(big.size) == 480 and scale < 1


# -- the expected side ------------------------------------------------------------
def test_wrong_color_shows_expected_and_found_swatches_named_from_the_palette(tmp_path: Path) -> None:
    flag = make_flag("WRONG_COLOR", found="RGB(255, 220, 190) (ΔE 0.0)")  # found colour happens to be skin
    cut, _ = build(tmp_path, [flag])
    sw = {s.role: s for s in swatches_for(cut, flag)}
    assert sw["expected"].rgb == SHIRT and (sw["expected"].name_ja, sw["expected"].name_en) == ("シャツ 通常", "shirt normal")
    assert sw["found"].rgb == SKIN and (sw["found"].name_ja, sw["found"].name_en) == ("肌 通常", "skin normal")
    off = {s.role: s for s in swatches_for(cut, make_flag("WRONG_COLOR"))}
    assert off["found"].name_en == "not a palette colour"  # RGB(60, 200, 60) is in no palette entry
    assert build_closeup(cut, flag, lambda la, d: render_drawing(cut, la, d)).expected_kind == "swatches"


def test_flicker_and_registration_compare_with_the_previous_drawing(tmp_path: Path) -> None:
    cut, _ = build(tmp_path, [])
    flag = make_flag("FLICKER", drawing="0002", frames=[3, 4])
    assert other_drawing(cut, flag) == ("0001", "previous")
    assert other_drawing(cut, make_flag("FLICKER", drawing="0001", frames=[1, 2])) == ("0002", "next")  # nothing before it
    for code in ("FLICKER", "REGISTRATION"):
        c = build_closeup(cut, make_flag(code), lambda la, d: render_drawing(cut, la, d))
        assert c.expected_kind == "previous" and c.expected_drawing == "0001" and c.expected is not None
        assert c.expected.size == c.found.size  # the same spot, same window


def test_other_flags_compare_with_the_line_layer(tmp_path: Path) -> None:
    cut, _ = build(tmp_path, [])
    for code in ("MISSED_PAINT", "DUST", "LINE_GAP", "WRONG_LAYER", "FRAME_ORDER", "TRACE_LEFT"):
        c = build_closeup(cut, make_flag(code), lambda la, d: render_drawing(cut, la, d))
        assert c.expected_kind == "line" and c.expected is not None
        line_px = c.expected.getpixel(((31 - c.window[0]) * SCALE + 2, (20 - c.window[1]) * SCALE + 2))
        assert line_px == (20, 15, 15)  # the divider of the line layer, enlarged


# -- files written, coordinates, originals --------------------------------------------
def test_crops_are_created_for_every_flag_type(tmp_path: Path) -> None:
    flags = [make_flag(code) for code in ALL_CODES]
    cut, report = build(tmp_path, flags)
    crops = tmp_path / "out" / "crops"
    html = render_html(cut, report, crops_dir=crops)
    files = sorted(p.name for p in crops.iterdir())
    for code in ALL_CODES:
        assert any(f"_{code}_A_0002_found.png" in n for n in files), code
    expected_files = [n for n in files if n.endswith("_expected.png")]
    assert len(expected_files) == len(ALL_CODES) - 1  # WRONG_COLOR has swatches instead of a second picture
    assert html.count('class="closeup"') == len(ALL_CODES)


def test_crop_files_match_the_flag_box(tmp_path: Path) -> None:
    flag = make_flag("DUST", bbox=(4, 4, 2, 2))
    cut, report = build(tmp_path, [flag])
    crops = tmp_path / "crops"
    render_html(cut, report, crops_dir=crops)
    found = Image.open(next(crops.glob("*_found.png"))).convert("RGB")
    x0, y0, w, h = crop_window(flag.bbox, (64, 64))
    assert found.size == (w * SCALE, h * SCALE)
    left, top = (4 - x0) * SCALE, (4 - y0) * SCALE
    assert found.getpixel((left - 2, top + 4)) == MAGENTA and found.getpixel((left + 2 * SCALE + 1, top + 4)) == MAGENTA
    assert found.getpixel((left + 4, top + 4)) == (255, 255, 255)  # the speck's own pixels are untouched, not covered


def test_originals_are_unchanged_and_crops_go_to_the_output_folder(tmp_path: Path) -> None:
    cut, report = build(tmp_path, [make_flag(c) for c in ALL_CODES])
    before = tree_hash(cut.root)
    out = tmp_path / "out" / "report.html"
    write_html(out, cut, report)
    assert tree_hash(cut.root) == before
    assert list((tmp_path / "out" / "report_crops").glob("*.png"))


def test_crops_folder_inside_the_cut_is_refused(tmp_path: Path) -> None:
    cut, report = build(tmp_path, [make_flag("DUST")])
    before = tree_hash(cut.root)
    with pytest.raises(ValueError):
        render_html(cut, report, crops_dir=cut.root / "crops")
    assert tree_hash(cut.root) == before


def test_closeups_are_embedded_so_the_single_file_report_still_works(tmp_path: Path) -> None:
    cut, report = build(tmp_path, [make_flag("DUST"), make_flag("WRONG_COLOR")])
    html = render_html(cut, report)  # no crops folder: nothing written anywhere
    assert html.count('class="zoom"') == 3  # DUST: problem + line layer; WRONG_COLOR: problem + swatches (no second picture)
    assert "image-rendering:pixelated" in html
    assert "シャツ 通常" in html and "shirt normal" in html and "RGB(200, 40, 40)" in html
    assert "http" not in html


def test_flag_without_a_box_gets_a_whole_drawing_closeup(tmp_path: Path) -> None:
    cut, report = build(tmp_path, [make_flag("FRAME_ORDER", bbox=None)])
    html = render_html(cut, report, crops_dir=tmp_path / "c")
    assert "動画全体（拡大なし）" in html and list((tmp_path / "c").glob("*_found.png"))


# -- print stylesheet and button ---------------------------------------------------------
def test_report_has_print_styles_and_the_save_as_pdf_button(tmp_path: Path) -> None:
    cut, report = build(tmp_path, [make_flag("DUST"), make_flag("WRONG_COLOR")])
    html = render_html(cut, report)
    assert "@media print" in html and "@page" in html and "size:A4" in html
    assert "break-inside:avoid" in html and "page-break-inside:avoid" in html  # one flag per block
    assert "print-color-adjust:exact" in html  # crops and boxes still print
    assert 'id="savepdf"' in html and "PDFで保存 / Save as PDF" in html and "window.print()" in html
    assert "beforeprint" in html  # every flag is opened for printing
    assert '<html lang="ja"' in html  # Japanese is the printed default
    assert "AnimeCheck cut_001" in html or f"AnimeCheck {report.cut_id}" in html  # page header: cut name
    assert "2026-11-13" in html and "2件" in html  # date and summary counts in the page header


def test_print_header_text_cannot_break_out_of_the_stylesheet(tmp_path: Path) -> None:
    cut, report = build(tmp_path, [make_flag("DUST")])
    report = report.model_copy(update={"cut_id": 'x"</style><script>alert(1)</script>'})
    html = render_html(cut, report)
    assert "<script>alert(1)" not in html


def test_a_box_bigger_than_the_window_is_outlined_inside_the_crop_edge() -> None:
    out, window, _ = enlarge(Image.new("RGB", (1920, 1080), (255, 255, 255)), (100, 100, 900, 900))
    assert window[2:] == (MAX_WINDOW, MAX_WINDOW)
    assert out.getpixel((2, 200)) == MAGENTA and out.getpixel((out.width - 3, 200)) == MAGENTA
