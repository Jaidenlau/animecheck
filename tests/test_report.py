import io
import json
from pathlib import Path

from PIL import Image

from animecheck.io.cut_folder import load_cut
from animecheck.report.html import render_html, write_html
from animecheck.report.json_out import build_report, report_to_json
from animecheck.report.overlay import MAGENTA, draw_box, render_drawing, thumbnail
from animecheck.schemas import Flag, Report
from tests.fixtures.builder import LINE, SHIRT, SKIN, clean_line, clean_paint, write_cut


def flag(code: str, drawing: str, conf: float, sev: str, frames: list[int], bbox=(34, 15, 15, 34), **kw) -> Flag:
    return Flag(code=code, layer="A", drawing=drawing, frames=frames, bbox=bbox, confidence=conf, severity=sev,
                message_ja=kw.get("ja", "日本語メッセージ"), message_en=kw.get("en", "English message"),
                expected=kw.get("expected", "RGB(200, 40, 40)"), found=kw.get("found", "RGB(60, 200, 60)"))


FLAGS = [
    flag("DUST", "0002", 0.9, "medium", [3, 4], bbox=(4, 4, 2, 2)),
    flag("MISSED_PAINT", "0001", 0.75, "low", [1, 2]),
    flag("WRONG_COLOR", "0002", 0.95, "high", [3, 4]),
    flag("FLICKER", "0001", 0.5, "low", [1, 2]),  # below 0.6: low-confidence section
]


def cut_and_report(tmp_path: Path, flags=FLAGS):
    root = write_cut(tmp_path / "c", line={"0001": clean_line(), "0002": clean_line()},
                     paint={"0001": clean_paint(), "0002": clean_paint()},
                     timesheet="frame,A\n1,0001\n2,0001\n3,0002\n4,0002\n")
    cut = load_cut(root)
    return cut, build_report(cut, flags, seconds=0.42, created="2026-11-11")


# -- overlay ----------------------------------------------------------------
def test_render_drawing_composites_paint_under_line_on_white(tmp_path: Path) -> None:
    cut, _ = cut_and_report(tmp_path)
    img = render_drawing(cut, "A", "0001")
    assert img.size == (64, 64) and img.mode == "RGB"
    assert img.getpixel((2, 2)) == (255, 255, 255)
    assert img.getpixel((20, 20)) == SKIN
    assert img.getpixel((40, 20)) == SHIRT
    assert img.getpixel((13, 13)) == LINE


def test_draw_box_circles_the_problem_without_covering_it() -> None:
    base = Image.new("RGB", (64, 64), (255, 255, 255))
    out = draw_box(base, (20, 20, 10, 10))
    assert out.getpixel((18, 25)) == MAGENTA  # left edge, 2 px outside the bbox
    assert out.getpixel((25, 25)) == (255, 255, 255)  # inside untouched
    assert base.getpixel((18, 25)) == (255, 255, 255)  # original image not modified


def test_thumbnail_shrinks_and_scales_the_box_with_it() -> None:
    big = Image.new("RGB", (400, 200), (255, 255, 255))
    out = thumbnail(big, (200, 100, 20, 20), max_side=100)
    assert out.size == (100, 50)
    # bbox scales to (50, 25, 5, 5); box edge sits just outside it
    assert any(out.getpixel((x, 27)) == MAGENTA for x in range(44, 50))


# -- html -------------------------------------------------------------------
def test_report_is_japanese_by_default_with_appendix_b_labels(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    html = render_html(cut, report)
    assert '<html lang="ja"' in html
    for word in ("色違い", "ゴミ", "塗り残し", "ちらつき", "要リテイク", "要修正", "確認推奨", "確実", "おそらく"):
        assert word in html, word
    assert "検査のみ、描画はしません。" in html
    assert "AnimeCheck checks, it never draws." in html
    assert "Wrong colour" in html  # English text is present too, for the toggle


def test_report_summary_counts_and_rough_fix_time(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    html = render_html(cut, report)
    # 3 reported flags (the 0.5 one is separate): 1 high + 1 medium + 1 low = 5 + 2 + 1 minutes
    assert "3 problems found: 1 high, 1 medium, 1 low." in html
    assert "8 minutes" in html
    assert "3件の問題が見つかりました" in html and "8分" in html


def test_flags_sorted_by_severity_then_frame_with_low_confidence_collapsed(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    html = render_html(cut, report)
    main, _, low = html.partition('<details class="low" id="low-confidence">')
    assert low, "low-confidence section missing or already open"
    assert main.index("色違い") < main.index("ゴミ") < main.index("塗り残し")
    assert "ちらつき" not in main
    assert "ちらつき" in low


def test_every_flag_has_a_thumbnail_and_a_full_size_box_in_the_right_place(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    html = render_html(cut, report)
    assert html.count('<img class="thumb"') == 4
    assert "data:image/png;base64," in html
    # bbox (34, 15, 15, 34) on 64x64
    assert "left:53.125%" in html and "top:23.438%" in html
    assert "width:23.438%" in html and "height:53.125%" in html


def test_full_size_image_is_embedded_once_per_drawing(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    html = render_html(cut, report)
    assert html.count(".full-A-0002{") == 1 and html.count(".full-A-0001{") == 1


def test_report_works_offline(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    assert "http" not in render_html(cut, report)


def test_header_shows_cut_facts(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    html = render_html(cut, report)
    assert "2026-11-11" in html and "0.4" in html and report.version in html
    assert report.frame_count == 4 and report.drawing_count == 2


def test_no_flags_says_so_and_does_not_break(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path, flags=[])
    html = render_html(cut, report)
    assert "問題は見つかりませんでした" in html and "No problems found." in html


def test_flag_without_bbox_renders_without_a_box(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path, flags=[flag("FRAME_ORDER", "0002", 1.0, "high", [3, 4], bbox=None)])
    html = render_html(cut, report)
    assert "番号違い" in html and "left:" not in html


def test_write_html_creates_the_file(tmp_path: Path) -> None:
    cut, report = cut_and_report(tmp_path)
    out = tmp_path / "out" / "report.html"
    write_html(out, cut, report)
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")


# -- json -------------------------------------------------------------------
def test_report_json_round_trips(tmp_path: Path) -> None:
    _, report = cut_and_report(tmp_path)
    text = report_to_json(report)
    assert json.loads(text)["cut_id"] == "c"
    assert Report.model_validate_json(text) == report
