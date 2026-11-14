"""Step 39: timesheet importers on hand-made samples (CSV, a traditional hold-mark sheet, xlsx built in memory, XDTS / TDTS text, bad input)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.adapters.colour_sheet import SheetError
from animecheck.io.adapters.timesheet_import import from_table, import_timesheet
from animecheck.io.adapters.colour_sheet import Table


def table(*rows: list[str]) -> Table:
    return Table(rows=[list(r) for r in rows])


def test_our_own_csv_round_trips() -> None:
    r = from_table(table(["frame", "A", "B"], ["1", "0001", "0001"], ["2", "0001", "0001"], ["3", "0002", ""]))
    assert r.sheet.layers == ["A", "B"] and r.blank == "empty"
    assert r.sheet.rows[3] == {"A": "0002", "B": None} and r.sheet.rows[2]["A"] == "0001"


def test_japanese_headings_and_short_numbers() -> None:
    r = from_table(table(["コマ", "Aセル", "B 原画"], ["1", "1", "3"], ["2", "1", "3"], ["3", "2", "4"]))
    assert r.sheet.layers == ["A", "B"] and r.sheet.rows[1] == {"A": "0001", "B": "0003"}


def test_traditional_sheet_with_hold_marks_and_blanks_as_hold() -> None:
    r = from_table(table(["フレーム", "A", "B"], ["1", "1", "1"], ["2", "|", ""], ["3", "↓", ""], ["4", "2", "2"], ["5", "", ""]))
    assert r.blank == "hold"  # no number repeats, and blanks sit between numbers
    assert [r.sheet.rows[f]["A"] for f in (1, 2, 3, 4, 5)] == ["0001", "0001", "0001", "0002", "0002"]
    assert r.sheet.rows[5]["B"] == "0002"


def test_blank_can_be_forced_and_cross_mark_is_empty() -> None:
    r = from_table(table(["frame", "A"], ["1", "1"], ["2", ""], ["3", "×"]), blank="hold")
    assert [r.sheet.rows[f]["A"] for f in (1, 2, 3)] == ["0001", "0001", None]


def test_no_frame_column_uses_row_numbers_and_unknown_headings_are_kept_and_reported() -> None:
    r = from_table(table(["A", "背景"], ["1", "1"], ["1", "1"], ["2", "1"]))
    assert r.frame_col is None and r.sheet.frames == [1, 2, 3] and "背景" in r.sheet.layers
    assert any("背景" in w for w in r.warnings)


def test_explicit_mapping_overrides_the_detection() -> None:
    r = from_table(table(["frame", "x", "y"], ["1", "1", "9"], ["2", "2", "9"]), layer_cols={"A": 1})
    assert r.sheet.layers == ["A"] and r.sheet.rows[2]["A"] == "0002"


def test_odd_cells_and_frame_gaps_are_reported_not_hidden() -> None:
    r = from_table(table(["frame", "A"], ["2", "1"], ["4", "zz"], ["4", "1"]))
    text = " ".join(r.warnings)
    assert r.sheet.rows[4]["A"] is None and "zz" in text and "skip" in text and "twice" in text and "not 1" in text


def test_a_sheet_without_headings_or_layers_is_refused() -> None:
    with pytest.raises(SheetError):
        from_table(table(["1", "2"], ["3", "4"]))
    with pytest.raises(SheetError):
        from_table(table(["frame"], ["1"]))


def _xlsx(rows: list[list[str]]) -> bytes:
    sst = [c for r in rows for c in r]
    cells = "".join(f'<row r="{i + 1}">' + "".join(f'<c r="{chr(65 + j)}{i + 1}" t="s"><v>{sst.index(c)}</v></c>' for j, c in enumerate(r)) + "</row>" for i, r in enumerate(rows))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + "".join(f"<si><t>{c}</t></si>" for c in sst) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{cells}</sheetData></worksheet>')
    return buf.getvalue()


def test_xlsx_is_read(tmp_path: Path) -> None:
    p = tmp_path / "t.xlsx"
    p.write_bytes(_xlsx([["frame", "A", "B"], ["1", "1", "5"], ["2", "2", "5"]]))
    r = import_timesheet(p)
    assert r.sheet.layers == ["A", "B"] and r.sheet.rows[2] == {"A": "0002", "B": "0005"}


XDTS = {"version": 5, "header": {"cut": "1", "scene": "1"}, "timeTables": [{"name": "t", "duration": 4, "fields": [{"fieldId": 0, "tracks": [
    {"trackNo": 0, "frames": [{"frame": 0, "data": [{"id": 0, "values": ["1"]}]}, {"frame": 2, "data": [{"id": 0, "values": ["2"]}]}]}]}],
    "timeTableHeaders": [{"fieldId": 0, "names": ["A"]}]}]}


def test_xdts_and_tdts_text_are_read_and_other_tdts_is_refused(tmp_path: Path) -> None:
    text = "exchangeDigitalTimeSheet Save Data\n" + json.dumps(XDTS)
    for ext in (".xdts", ".tdts"):
        p = tmp_path / f"s{ext}"
        p.write_text(text, encoding="utf-8")
        r = import_timesheet(p)
        assert r.sheet.layers == ["A"] and [r.sheet.rows[f]["A"] for f in (1, 2, 3, 4)] == ["0001", "0001", "0002", "0002"]
    bad = tmp_path / "other.tdts"
    bad.write_bytes(b"\x00\x01binary")
    with pytest.raises(SheetError):
        import_timesheet(bad)


def test_cli_writes_timesheet_csv(tmp_path: Path) -> None:
    src = tmp_path / "in.csv"
    src.write_text("コマ,A\n1,1\n2,|\n3,2\n", encoding="utf-8")
    out = tmp_path / "cut"
    out.mkdir()
    res = CliRunner().invoke(app, ["import-timesheet", str(src), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert (out / "timesheet.csv").read_text(encoding="utf-8") == "frame,A\n1,0001\n2,0001\n3,0002\n"
    assert CliRunner().invoke(app, ["import-timesheet", str(tmp_path / "nope.doc"), "--out", str(out)]).exit_code != 0
