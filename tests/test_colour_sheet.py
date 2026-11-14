"""Step 35: the 色指定表 importer (CSV and xlsx, standard library only), the mapping preview, the studio profile wizard's backend, the setup routes."""

from __future__ import annotations

import base64
import http.client
import io
import json
import socket
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from animecheck.io.adapters import colour_sheet as cs
from animecheck import studio_profile_io as pio
from animecheck.schemas import Palette

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from typer.testing import CliRunner  # noqa: E402

from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.setup_page import SETUP_PAGE  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "setup-token"

SHEET = [["キャラ", "ユイ"], [], ["部位", "基本色", "影1", "影2", "ハイライト", "レイヤー"], ["肌", "#f5cba7", "#e0a98a", "c08060", "255 240 230", "A"], ["後ろ髪", "62,38,56", "50,27,45", "", "220,173,212", "A"],
         ["制服", "R30 G40 B120", "20-28-90", "10,15,60", "", "B"], ["線", "20,15,15"], ["色トレス 赤", "255,0,0"], ["色トレス 青", "0,0,255"]]


def csv_bytes(rows: list[list[str]], delim: str = ",", enc: str = "utf-8-sig") -> bytes:
    import csv

    buf = io.StringIO()
    csv.writer(buf, delimiter=delim, lineterminator="\n").writerows(rows)  # a colour such as 62,38,56 is quoted, as a spreadsheet exports it
    return buf.getvalue().encode(enc)


def xlsx_bytes(sheets: dict[str, list[list[object]]]) -> bytes:
    """A minimal .xlsx written by hand (what Excel would write, reduced): shared strings for text, plain numbers."""
    strings: list[str] = []

    def idx(s: str) -> int:
        if s not in strings:
            strings.append(s)
        return strings.index(s)

    def colname(n: int) -> str:
        s = ""
        n += 1
        while n:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s

    parts = {}
    for i, (name, rows) in enumerate(sheets.items(), 1):
        body = ""
        for r, row in enumerate(rows, 1):
            cells = ""
            for c, v in enumerate(row):
                ref = f"{colname(c)}{r}"
                if v == "":
                    continue
                cells += f'<c r="{ref}" t="s"><v>{idx(v)}</v></c>' if isinstance(v, str) else f'<c r="{ref}"><v>{v}</v></c>'
            body += f'<row r="{r}">{cells}</row>'
        parts[f"xl/worksheets/sheet{i}.xml"] = f'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{body}</sheetData></worksheet>'
    wb = "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>{wb}</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", "<?xml version='1.0'?><Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>" + "".join(f"<Relationship Id='rId{i}' Target='worksheets/sheet{i}.xml'/>" for i in range(1, len(sheets) + 1)) + "</Relationships>")
        z.writestr("xl/sharedStrings.xml", '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        for name, xml in parts.items():
            z.writestr(name, xml)
    return buf.getvalue()


@pytest.mark.parametrize("text,want", [("#141010", (20, 16, 16)), ("141010", (20, 16, 16)), ("202020", (32, 32, 32)), ("#fa0", (255, 170, 0)), ("20,15,15", (20, 15, 15)), ("20 15 15", (20, 15, 15)), ("20-15-15", (20, 15, 15)),
                                         ("R255 G200 B180", (255, 200, 180)), ("R:1 G:2 B:3", (1, 2, 3)), ("rgb(1, 2, 3)", (1, 2, 3)), ("１２,３４,５６", (12, 34, 56)), (" #AABBCC ", (170, 187, 204))])
def test_colours_are_read_in_every_common_way(text: str, want: tuple[int, int, int]) -> None:
    assert cs.parse_colour(text) == want


@pytest.mark.parametrize("text", ["", "abc", "255", "255,255,256", "1,2", "1,2,3,4", "#12345", "red", "R300 G0 B0"])
def test_what_is_not_a_colour_is_none(text: str) -> None:
    assert cs.parse_colour(text) is None


@pytest.mark.parametrize("head,role,chan", [("影2", "shadow2", None), ("影", "shadow", None), ("影1", "shadow", None), ("Shadow 2", "shadow2", None), ("阴影2", "shadow2", None), ("ハイライト", "highlight", None), ("高光", "highlight", None),
                                            ("基本色", "normal", None), ("通常", "normal", None), ("部位名", "name", None), ("Part", "name", None), ("レイヤー", "layer", None), ("キャラクター", "character", None), ("基本R", "normal", 0), ("影G", "shadow", 1), ("ハイライトB", "highlight", 2)])
def test_headings_in_japanese_english_and_chinese_are_understood(head: str, role: str, chan: int | None) -> None:
    assert cs.classify(head) == (role, chan)


def test_a_heading_that_means_nothing_is_ignored() -> None:
    assert cs.classify("備考") is None and cs.classify("") is None and cs.classify("No.") is None


def test_csv_in_utf8_shift_jis_utf16_and_with_tabs_or_semicolons() -> None:
    for enc in ("utf-8-sig", "cp932", "utf-16"):
        assert cs.read_table("a.csv", csv_bytes(SHEET, enc=enc)).rows[3][:2] == ["肌", "#f5cba7"], enc
    assert cs.read_table("a.csv", csv_bytes(SHEET, delim="\t")).rows[2][:3] == ["部位", "基本色", "影1"]
    assert cs.read_table("a.csv", csv_bytes(SHEET, delim=";")).rows[2][:3] == ["部位", "基本色", "影1"]


def test_xlsx_is_read_with_zipfile_and_xml_numbers_stay_numbers_and_a_sheet_can_be_chosen() -> None:
    data = xlsx_bytes({"色指定": [["部位", "基本R", "基本G", "基本B"], ["肌", 245, 203, 167]], "メモ": [["x"]]})
    t = cs.read_table("c.xlsx", data)
    assert t.sheets == ["色指定", "メモ"] and t.sheet == "色指定" and t.rows == [["部位", "基本R", "基本G", "基本B"], ["肌", "245", "203", "167"]]
    assert cs.read_table("c.xlsx", data, "メモ").rows == [["x"]]
    assert cs.read_table("c.xlsx", data, "nothing").sheet == "色指定", "an unknown sheet name falls back to the first"


def test_files_that_are_not_sheets_are_refused_in_both_languages() -> None:
    for name, data in (("a.xls", b"x"), ("a.pdf", b"x"), ("a.xlsx", b"not a zip")):
        with pytest.raises(cs.SheetError) as e:
            cs.read_table(name, data)
        assert "/" in str(e.value)
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("xl/workbook.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><workbook/>')
    with pytest.raises(cs.SheetError):
        cs.read_table("a.xlsx", evil.getvalue())


def test_the_heading_row_and_the_columns_are_found_even_below_a_title() -> None:
    t = cs.read_table("a.csv", csv_bytes(SHEET))
    m = cs.detect(t)
    assert m.header_row == 2 and m.columns == {0: "name", 1: "normal", 2: "shadow", 3: "shadow2", 4: "highlight", 5: "layer"}
    split = cs.read_table("s.csv", csv_bytes([["部位", "基本R", "基本G", "基本B", "影R", "影G", "影B"], ["肌", "245", "203", "167", "224", "169", "138"]]))
    assert cs.detect(split).columns == {0: "name", 1: "normal.r", 2: "normal.g", 3: "normal.b", 4: "shadow.r", 5: "shadow.g", 6: "shadow.b"}


def test_the_palette_has_every_part_level_the_line_and_the_traces_and_it_loads_as_a_palette() -> None:
    t = cs.read_table("ユイ色指定.csv", csv_bytes(SHEET))
    b = cs.build(t, cs.detect(t), source_name="ユイ色指定.csv")
    assert b.palette is not None and b.used == 3 and b.skipped == 0 and not b.warnings
    p = b.palette
    assert p.character == "ユイ" and p.line_color == (20, 15, 15) and p.trace_colors["red"] == (255, 0, 0) and p.trace_colors["blue"] == (0, 0, 255) and p.trace_colors["green"] == (0, 255, 0)
    skin, hair, uni = p.parts
    assert skin.normal == (245, 203, 167) and skin.shadow == (224, 169, 138) and skin.shadow2 == (192, 128, 96) and skin.highlight == (255, 240, 230) and skin.name_ja == "ユイ・肌"
    assert hair.shadow2 is None and uni.normal == (30, 40, 120) and uni.shadow == (20, 28, 90)
    assert [x.name for x in p.parts] == ["a_part01", "a_part02", "b_part03"], "a letter in the layer column prefixes the id; a Japanese name gets a numbered id"
    assert Palette(**json.loads(p.model_dump_json())) == p


def test_what_cannot_be_read_is_said_never_guessed() -> None:
    rows = [["部位", "基本色", "影"], ["肌", "#f5cba7", "????"], ["", "1,2,3", ""], ["髪", "nope", "1,2,3"], ["目", "1,2,3", ""]]
    t = cs.read_table("a.csv", csv_bytes(rows))
    b = cs.build(t, cs.detect(t))
    text = "\n".join(b.warnings)
    assert b.used == 2 and b.skipped == 2 and b.palette is not None and b.palette.parts[0].shadow is None
    assert "????" in text and "3行目" in text and "「髪」" in text and "nope" in text and "デフォルト" not in text and "線の色" in text, text
    assert cs.build(t, cs.Mapping(header_row=0, columns={1: "normal"})).palette is None, "no name column: no palette, and a reason"
    assert cs.build(t, cs.Mapping(header_row=0, columns={0: "name"})).warnings


def test_a_palette_written_out_as_a_sheet_comes_back_the_same() -> None:
    pal = Palette(**json.loads((ROOT / "demo" / "cut_flagged" / "palette.json").read_text(encoding="utf-8")))
    rows = [["id", "部位", "基本色", "影1", "影2", "ハイライト"]]
    for p in pal.parts:
        rows.append([p.name, p.name_ja, ",".join(map(str, p.normal)), ",".join(map(str, p.shadow)) if p.shadow else "", ",".join(map(str, p.shadow2)) if p.shadow2 else "", ",".join(map(str, p.highlight)) if p.highlight else ""])
    rows.append(["line", "線", ",".join(map(str, pal.line_color))])
    t = cs.read_table("x.csv", csv_bytes(rows))
    m = cs.detect(t)
    m.columns[0] = "name"
    m.columns[1] = "name_ja"  # the sheet has both an id and a Japanese name
    b = cs.build(t, m, character=pal.character, tolerance_delta_e=pal.tolerance_delta_e)
    assert b.palette is not None and not b.warnings, b.warnings
    assert b.palette.line_color == pal.line_color and [(p.name, p.normal, p.shadow, p.shadow2, p.highlight) for p in b.palette.parts] == [(p.name, p.normal, p.shadow, p.shadow2, p.highlight) for p in pal.parts]
    assert [p.name_ja for p in b.palette.parts] == [p.name_ja for p in pal.parts]


def test_the_cli_previews_writes_and_never_overwrites_without_force(tmp_path: Path) -> None:
    f = tmp_path / "sheet.csv"
    f.write_bytes(csv_bytes(SHEET))
    out = tmp_path / "palette.json"
    r = CliRunner().invoke(cli_app, ["import-colour-sheet", str(f), "--out", str(out), "--preview"])
    assert r.exit_code == 0 and "heading row 3" in r.output and "preview only" in r.output and not out.exists()
    r = CliRunner().invoke(cli_app, ["import-colour-sheet", str(f), "--out", str(out)])
    assert r.exit_code == 0 and Palette(**json.loads(out.read_text(encoding="utf-8"))).character == "ユイ"
    assert CliRunner().invoke(cli_app, ["import-colour-sheet", str(f), "--out", str(out)]).exit_code == 1
    assert CliRunner().invoke(cli_app, ["import-colour-sheet", str(f), "--out", str(out), "--force", "--character", "ミオ"]).exit_code == 0 and json.loads(out.read_text(encoding="utf-8"))["character"] == "ミオ"
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"x")
    assert CliRunner().invoke(cli_app, ["import-colour-sheet", str(bad)]).exit_code == 1
    r = CliRunner().invoke(cli_app, ["import-colour-sheet", str(f), "--out", str(tmp_path / "m.json"), "--header-row", "3", "--map", "name=1,normal=2"])
    assert r.exit_code == 0 and "1=name, 2=normal" in r.output


# ---------------------------------------------------------------- the studio profile wizard's backend
def test_the_profile_is_checked_merged_and_never_replaced_without_overwrite(tmp_path: Path) -> None:
    (tmp_path / "studio_profile.json").write_text(json.dumps({"studio": "Old", "psd": {"layers": {"A": "cel_a"}}, "video": {"ignore_boxes": [[0, 0, 10, 10]]}}), encoding="utf-8")
    new = {"studio": " Studio X ", "canvas": {"width": 1920, "height": 1080, "dpi": "", "bit_depth": 8}, "naming": {"file_pattern": r"^[A-Z]_\d{4}$", "layer_pattern": ""}, "skip_layers": [" 下書き ", "", "memo"]}
    with pytest.raises(pio.ProfileExists):
        pio.save_profile(tmp_path, new)
    assert json.loads((tmp_path / "studio_profile.json").read_text(encoding="utf-8"))["studio"] == "Old", "nothing was written"
    pio.save_profile(tmp_path, new, overwrite=True)
    got = json.loads((tmp_path / "studio_profile.json").read_text(encoding="utf-8"))
    assert got["studio"] == "Studio X" and got["canvas"] == {"width": 1920, "height": 1080, "bit_depth": 8} and got["naming"] == {"file_pattern": r"^[A-Z]_\d{4}$"} and got["skip_layers"] == ["下書き", "memo"]
    assert got["psd"] == {"layers": {"A": "cel_a"}} and got["video"] == {"ignore_boxes": [[0, 0, 10, 10]]}, "other rules are kept"
    pio.save_profile(tmp_path, {"studio": "Only"}, overwrite=True)
    assert "canvas" not in json.loads((tmp_path / "studio_profile.json").read_text(encoding="utf-8")), "an answer left empty removes that key"


def test_a_profile_that_would_break_a_check_later_is_refused_now(tmp_path: Path) -> None:
    for bad in ({"naming": {"file_pattern": "([unclosed"}}, {"canvas": {"width": -5}}, {"canvas": {"bit_depth": 99}}, {"skip_layers": "memo"}, {"skip_layers": [1]}):
        with pytest.raises(pio.ProfileError) as e:
            pio.clean(bad)
        assert "/" in str(e.value)
    with pytest.raises(pio.ProfileError):
        pio.save_profile(tmp_path / "nothing", {"studio": "x"})


def test_a_palette_is_checked_before_it_is_written_and_not_replaced_without_overwrite(tmp_path: Path) -> None:
    good = json.loads((ROOT / "demo" / "cut_flagged" / "palette.json").read_text(encoding="utf-8"))
    pio.save_palette(tmp_path, good)
    with pytest.raises(pio.ProfileExists):
        pio.save_palette(tmp_path, good)
    pio.save_palette(tmp_path, good, overwrite=True)
    with pytest.raises(pio.ProfileError):
        pio.save_palette(tmp_path, {"character": "x"}, overwrite=True)
    assert Palette(**json.loads((tmp_path / "palette.json").read_text(encoding="utf-8"))).character == good["character"]


# ---------------------------------------------------------------- the routes
@pytest.fixture(scope="module")
def srv():  # type: ignore[no-untyped-def]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token=TOKEN), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield SimpleNamespace(port=port)
    server.should_exit = True
    thread.join(10)


def call(srv, method: str, path: str, body: dict | None = None, token: str | None = TOKEN):  # type: ignore[no-untyped-def]
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=60)
    headers = {"X-AnimeCheck-Token": token} if token else {}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body), "application/json"
    conn.request(method, path, body=data, headers=headers)
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8")
    conn.close()
    try:
        return resp.status, json.loads(raw)
    except ValueError:
        return resp.status, raw


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def test_the_setup_routes_read_preview_build_and_save(srv, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    status, html = call(srv, "GET", "/setup", token=None)
    assert status == 200 and TOKEN in html and "__TOKEN__" not in html
    assert call(srv, "POST", "/api/setup/read", {"name": "a.csv", "data": b64(csv_bytes(SHEET))}, token=None)[0] == 403
    status, r = call(srv, "POST", "/api/setup/read", {"name": "ユイ.csv", "data": b64(csv_bytes(SHEET))})
    assert status == 200 and r["mapping"]["header_row"] == 2 and r["character"] == "ユイ" and r["rows"][3][0] == "肌" and r["sheets"] == ["CSV"]
    assert call(srv, "POST", "/api/setup/read", {"name": "a.pdf", "data": b64(b"x")})[0] == 400
    assert call(srv, "POST", "/api/setup/read", {"name": "a.csv", "data": "!!!"})[0] == 400
    body = {"name": "ユイ.csv", "data": b64(csv_bytes(SHEET)), "mapping": r["mapping"], "character": None, "line_color": None, "tolerance": 2.0}
    status, b = call(srv, "POST", "/api/setup/build", body)
    assert status == 200 and b["used"] == 3 and b["palette"]["character"] == "ユイ" and b["parts"][0]["shadow2"] == [192, 128, 96] and b["warnings"] == []
    assert call(srv, "POST", "/api/setup/build", {**body, "line_color": "zzz"})[0] == 400
    body["mapping"] = {"header_row": 2, "columns": {"1": "normal"}}
    assert call(srv, "POST", "/api/setup/build", body)[1]["palette"] is None, "a mapping without the name column makes no palette and says why"
    folder = tmp_path / "cut_x"
    folder.mkdir()
    assert call(srv, "POST", "/api/setup/save-palette", {"path": str(folder), "palette": b["palette"]})[0] == 200
    assert call(srv, "POST", "/api/setup/save-palette", {"path": str(folder), "palette": b["palette"]})[0] == 409
    assert call(srv, "POST", "/api/setup/save-palette", {"path": str(folder), "palette": b["palette"], "overwrite": True})[0] == 200
    assert call(srv, "POST", "/api/setup/save-palette", {"path": str(tmp_path / "none"), "palette": b["palette"]})[0] == 400
    assert Palette(**json.loads((folder / "palette.json").read_text(encoding="utf-8"))).character == "ユイ"


def test_the_profile_routes_load_validate_save_and_ask_before_replacing(srv, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    assert call(srv, "GET", "/api/setup/profile?path=" + str(tmp_path))[1] == {"exists": False, "profile": {}}
    prof = {"studio": "Studio X", "canvas": {"width": 1920, "height": 1080}, "naming": {"file_pattern": r"^[A-Z]_\d{4}$"}, "skip_layers": ["memo"]}
    assert call(srv, "POST", "/api/setup/save-profile", {"path": str(tmp_path), "profile": prof})[0] == 200
    assert call(srv, "POST", "/api/setup/save-profile", {"path": str(tmp_path), "profile": prof})[0] == 409
    assert call(srv, "POST", "/api/setup/save-profile", {"path": str(tmp_path), "profile": {"naming": {"file_pattern": "(["}}, "overwrite": True})[0] == 400
    got = call(srv, "GET", "/api/setup/profile?path=" + str(tmp_path))[1]
    assert got["exists"] and got["profile"]["studio"] == "Studio X" and got["profile"]["canvas"]["width"] == 1920


def test_the_setup_page_has_both_tools_in_three_languages() -> None:
    for text in ("色指定表を取り込む", "Import a colour sheet", "导入色指定表", "スタジオ設定ウィザード", "Studio profile wizard", "工作室设置向导", "/api/setup/read", "/api/setup/build", "/api/setup/save-palette", "/api/setup/save-profile", "/api/setup/profile",
                 "既存の設定を読み込む", "r_shadow2", "file_pattern", "layer_pattern", "skip_layers"):
        assert text in SETUP_PAGE, text
    assert "http://" not in SETUP_PAGE and "https://" not in SETUP_PAGE
    from animecheck.web.page import PAGE

    assert 'location.href = "/setup"' in PAGE and "色指定表・スタジオ設定" in PAGE and "色指定表与工作室设置" in PAGE
