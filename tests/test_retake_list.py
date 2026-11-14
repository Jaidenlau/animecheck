"""Step 29: the retake list (リテイク表) as .xlsx (standard library only), print view and CSV, in Japanese, English and Chinese."""

from __future__ import annotations

import csv
import io
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.cli import app as cli_app
from animecheck.i18n import CODE_LABELS_ZH, LANGS, LIST_TEXT, PLAIN, SEVERITY, code_label
from animecheck.io.cut_folder import load_cut
from animecheck.retake_list import Row, cells, cut_rows, export_all, render_html, video_rows, write_csv, write_xlsx
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors
from animecheck.video.runner import check_video
from tests.test_video_checks import _scene, pan, write

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
CJK = re.compile(r"[぀-ヿ㐀-鿿]")


@pytest.fixture(scope="module")
def broken(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("rl")
    clean = generate_cut(root / "cut_001", GenerateParams(seed=1, width=640, height=360, drawings=6))
    inject_errors(clean, root / "cut_001_broken", n_errors=8, seed=7)
    return root / "cut_001_broken"


@pytest.fixture(scope="module")
def rows(broken: Path) -> list[Row]:
    cut = load_cut(broken)
    return cut_rows(cut, run_all(cut))


def _sheet_cells(path: Path) -> list[list[str]]:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    out = []
    for row in root.find("m:sheetData", NS):
        out.append(["".join(t.text or "" for t in c.iter("{%s}t" % NS["m"])) for c in row])
    return out


def test_every_code_has_plain_wording_and_a_label_in_all_three_languages() -> None:
    codes = list(config.CODES) + list(config.VIDEO_CODES)
    assert LANGS == ("ja", "en", "zh")
    for lang in LANGS:
        for code in codes:
            assert PLAIN[lang][code]["what"] and PLAIN[lang][code]["todo"], (lang, code)
            assert code_label(code, lang)
        assert set(SEVERITY[lang]) == {"high", "medium", "low"} and len(LIST_TEXT[lang]["cols"]) == 12  # type: ignore[arg-type]
    assert set(CODE_LABELS_ZH) >= set(codes)
    assert all(CJK.search(PLAIN["zh"][c]["what"]) and not re.search(r"[぀-ヿ]", PLAIN["zh"][c]["what"]) for c in codes), "Chinese text, not Japanese kana"
    assert PLAIN["ja"]["WRONG_COLOR"]["what"].startswith("塗った色") and LIST_TEXT["zh"]["title"] == "重拍表" and LIST_TEXT["ja"]["title"] == "リテイク表"


def test_a_row_per_problem_with_cut_frame_timecode_check_description_and_closeup(rows: list[Row]) -> None:
    assert rows and [r.no for r in rows] == list(range(1, len(rows) + 1))
    r = rows[0]
    assert r.source == "cut_001_broken" and r.timecode and r.frame and r.image and r.image.startswith(b"\x89PNG")
    assert all(x.confidence >= config.REPORT_MIN_CONFIDENCE for x in rows)
    sev = [{"high": 2, "medium": 1, "low": 0}[x.severity] for x in rows]
    assert sev == sorted(sev, reverse=True), "worst first"
    ja, en, zh = cells(r, "ja"), cells(r, "en"), cells(r, "zh")
    assert ja[5] == config.CODE_LABELS["ja"][r.code] and en[5] == config.CODE_LABELS["en"][r.code] and zh[5] == CODE_LABELS_ZH[r.code]
    assert ja[6].startswith(PLAIN["ja"][r.code]["what"]) and zh[6] == PLAIN["zh"][r.code]["what"] and en[6].startswith(PLAIN["en"][r.code]["what"])
    assert ja[7] == PLAIN["ja"][r.code]["todo"] and zh[9] == SEVERITY["zh"][r.severity]


@pytest.mark.parametrize("lang", LANGS)
def test_xlsx_is_a_valid_zip_of_well_formed_xml_with_the_rows_and_the_pictures(rows: list[Row], tmp_path: Path, lang: str) -> None:
    p = tmp_path / f"r_{lang}.xlsx"
    assert write_xlsx(rows, p, lang) == len(rows)
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None and z.namelist()[0] == "[Content_Types].xml"
        for name in z.namelist():
            if name.endswith((".xml", ".rels")):
                ET.fromstring(z.read(name))  # well-formed
        media = [n for n in z.namelist() if n.startswith("xl/media/")]
        assert len(media) == sum(1 for r in rows if r.image)
        assert all(z.read(n).startswith(b"\x89PNG") for n in media)
        drawing = z.read("xl/drawings/drawing1.xml").decode("utf-8")
        assert drawing.count("<xdr:pic>") == len(media) and drawing.count("r:embed=") == len(media)
        rels = z.read("xl/drawings/_rels/drawing1.xml.rels").decode("utf-8")
        assert all(f"image{k}.png" in rels for k in range(1, len(media) + 1))
    table = _sheet_cells(p)
    assert table[0] == list(LIST_TEXT[lang]["cols"]) and len(table) == 1 + len(rows)
    assert table[1][5] == code_label(rows[0].code, lang) and table[1][8].endswith("%")
    assert "openpyxl" not in sys.modules, "standard library only"


def test_xlsx_with_no_problems_says_so_and_has_no_drawing(tmp_path: Path) -> None:
    p = tmp_path / "empty.xlsx"
    write_xlsx([], p, "zh")
    with zipfile.ZipFile(p) as z:
        assert "xl/drawings/drawing1.xml" not in z.namelist()
    assert _sheet_cells(p)[1][0] == LIST_TEXT["zh"]["none"]


def test_text_with_control_characters_or_markup_cannot_break_the_files(tmp_path: Path) -> None:
    nasty = Row(no=1, source="a<b>&\x07c", where="A_0001", frame=3, timecode="00:00:00:02", code="DUST", severity="low", confidence=0.7, detail_ja="x", detail_en="<script>", image=None)
    write_xlsx([nasty], tmp_path / "n.xlsx", "en")
    assert "a<b>&c" in _sheet_cells(tmp_path / "n.xlsx")[1][1]
    page = render_html([nasty], "en")
    assert "<script>" not in page and "&lt;script&gt;" in page and "a&lt;b&gt;&amp;" in page


@pytest.mark.parametrize("lang,tag", [("ja", "ja"), ("en", "en"), ("zh", "zh-CN")])
def test_print_view_is_an_a4_landscape_page_with_a_print_button_and_the_pictures_inside(rows: list[Row], lang: str, tag: str) -> None:
    page = render_html(rows, lang)
    assert f'lang="{tag}"' in page and "@page{size:A4 landscape" in page and "window.print()" in page
    assert str(LIST_TEXT[lang]["title"]) in page and str(LIST_TEXT[lang]["print"]) in page
    assert page.count("data:image/png;base64,") == sum(1 for r in rows if r.image)
    assert "http://" not in page and "https://" not in page


def test_csv_has_a_bom_the_translated_header_and_no_picture_column_content(rows: list[Row], tmp_path: Path) -> None:
    write_csv(rows, tmp_path / "r.csv", "zh")
    raw = (tmp_path / "r.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    table = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert table[0] == list(LIST_TEXT["zh"]["cols"]) and len(table) == 1 + len(rows) and all(r[10] == "" for r in table[1:])


def test_video_report_rows_use_the_crop_as_the_closeup(tmp_path: Path) -> None:
    frames = pan(_scene(1), 40)
    frames[15] = np.zeros_like(frames[15])
    report = check_video(write(tmp_path / "c.mp4", frames), tmp_path / "out")
    vr = video_rows(report, tmp_path / "out")
    assert [r.code for r in vr] == ["BLANK_FRAME"] and vr[0].timecode == "00:00:00:15" and vr[0].image and vr[0].where.startswith("ショット1")
    assert cells(vr[0], "zh")[2] == "镜头1" and cells(vr[0], "en")[2] == "shot 1" and cells(vr[0], "ja")[2] == "ショット1"
    assert video_rows(report, None)[0].image is None


def test_export_all_writes_the_formats_asked_for_and_refuses_an_unknown_one(rows: list[Row], tmp_path: Path) -> None:
    out = export_all(rows, tmp_path / "x" / "list_ja", "ja", ("xlsx", "html", "csv"))
    assert [p.suffix for p in out] == [".xlsx", ".html", ".csv"] and all(p.is_file() for p in out)
    with pytest.raises(ValueError):
        export_all(rows, tmp_path / "bad", "ja", ("docx",))


def test_the_command_writes_every_language_for_a_cut_and_for_a_video_report_and_refuses_a_bad_folder(broken: Path, tmp_path: Path) -> None:
    r = CliRunner()
    res = r.invoke(cli_app, ["export-retake-list", str(broken), "--out", str(tmp_path / "list"), "--lang", "all", "--format", "xlsx,html,csv"])
    assert res.exit_code == 0, res.output
    for lg in LANGS:
        for ext in ("xlsx", "html", "csv"):
            assert (tmp_path / f"list_{lg}.{ext}").is_file()
    frames = pan(_scene(1), 40)
    frames[15] = np.zeros_like(frames[15])
    check_video(write(tmp_path / "v.mp4", frames), tmp_path / "vrep")
    res = r.invoke(cli_app, ["export-retake-list", str(tmp_path / "vrep"), "--out", str(tmp_path / "vlist"), "--lang", "zh"])
    assert res.exit_code == 0 and (tmp_path / "vlist_zh.xlsx").is_file() and "1 rows" in res.output
    assert r.invoke(cli_app, ["export-retake-list", str(tmp_path / "nothing")]).exit_code == 1
    assert r.invoke(cli_app, ["export-retake-list", str(broken), "--lang", "fr"]).exit_code == 1


def test_pdf_needs_a_local_browser_and_says_so_otherwise(rows: list[Row], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from animecheck import retake_list as rl

    monkeypatch.setattr(rl, "find_browser", lambda: None)
    with pytest.raises(ValueError, match="Chrome.*Edge"):
        export_all(rows, tmp_path / "p", "ja", ("pdf",))
    assert not (tmp_path / "p.pdf").exists() and not (tmp_path / "p.html").exists()


@pytest.mark.skipif(__import__("animecheck.retake_list", fromlist=["x"]).find_browser() is None, reason="no Chrome or Edge on this computer")
def test_pdf_is_printed_from_the_print_view_by_a_local_browser(rows: list[Row], tmp_path: Path) -> None:
    out = export_all(rows, tmp_path / "p", "zh", ("pdf",))
    assert [p.suffix for p in out] == [".pdf"] and out[0].read_bytes().startswith(b"%PDF") and not (tmp_path / "p.html").exists()


def test_a_video_flags_general_sentence_is_not_repeated_in_the_description() -> None:
    row = Row(no=1, source="c.mp4", where="x", frame=5, timecode="00:00:00:05", code="COLOR_POP", severity="medium", confidence=0.8,
              detail_ja="領域の色が1〜2コマだけ変わっています（前後と約35ΔE違い）", detail_en="A region changes colour for one or two frames (about 35 ΔE from both neighbours)", image=None)
    ja, en = cells(row, "ja")[6], cells(row, "en")[6]
    assert ja == "画面の一部の色が、1〜2コマだけ変わっています。（前後と約35ΔE違い）" and ja.count("変わっています") == 1
    assert en == "The colour of part of the picture changes for one or two frames. (about 35 ΔE from both neighbours)"
    assert cells(row, "zh")[6] == PLAIN["zh"]["COLOR_POP"]["what"]
