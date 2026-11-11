"""XDTS importer. Files are hand-written from the Celsys spec and OpenToonz's xdtsio.cpp."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from animecheck.io.adapters.xdts import (
    IDENTIFIER,
    XdtsError,
    parse_xdts,
    parse_xdts_text,
    timesheet_csv,
)
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import PALETTE

FIXTURE = Path(__file__).parent / "fixtures" / "xdts" / "cut_001.xdts"


def cell(frame: int, value: str | None) -> dict:
    return {"frame": frame, "data": [{"id": 0, "values": [] if value is None else [value]}]}


def doc(tracks: list[dict], *, duration: int = 6, names=("A",), extra_fields=None, version: int = 10, **top) -> dict:
    table = {
        "duration": duration,
        "name": "T",
        "timeTableHeaders": [{"fieldId": 0, "names": list(names)}],
        "fields": [{"fieldId": 0, "tracks": tracks}, *(extra_fields or [])],
    }
    return {"timeTables": [table], "version": version, **top}


def text(d: dict) -> str:
    return IDENTIFIER + "\n" + json.dumps(d)


def col(sheet, layer: str) -> list[str | None]:
    return [sheet.rows[f][layer] for f in sheet.frames]


# ---------------------------------------------------------------- the hand-written file

def test_hand_written_file_becomes_a_timesheet() -> None:
    result = parse_xdts(FIXTURE)
    sheet = result.timesheet
    assert sheet.layers == ["A", "B"] and sheet.frames == list(range(1, 13))
    assert col(sheet, "A") == ["0001", "0001", "0002", "0002", "0003", "0003", "0004", "0004", "0005", "0005", "0006", "0006"]
    # B: drawing 1 held through a tick mark, drawing 2 held through a hyphen to the end marker
    assert col(sheet, "B") == ["0001"] * 6 + ["0002"] * 6
    assert (result.name, result.duration, result.version, result.cut, result.scene) == ("C001", 12, 10, "001", "12")
    assert sheet.drawings("A") == [f"{i:04d}" for i in range(1, 7)] and sheet.frames_showing("A", "0004") == [7, 8]


def test_ignored_fields_are_reported() -> None:
    ignored = " | ".join(parse_xdts(FIXTURE).ignored)
    assert "fieldId 3 (dialog)" in ignored and "fieldId 5 (camerawork)" in ignored


def test_output_is_accepted_by_our_cut_loader(tmp_path: Path) -> None:
    sheet = parse_xdts(FIXTURE).timesheet
    (tmp_path / "timesheet.csv").write_text(timesheet_csv(sheet), encoding="utf-8")
    (tmp_path / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (tmp_path / "cut.json").write_text(
        json.dumps({"cut_id": "001", "width": 64, "height": 64, "fps": 24, "layers": ["A", "B"], "shadow_on_paint_layer": False}),
        encoding="utf-8",
    )
    loaded = load_cut(tmp_path).timesheet
    assert loaded.layers == ["A", "B"] and loaded.rows == sheet.rows
    assert timesheet_csv(sheet).splitlines()[:3] == ["frame,A,B", "1,0001,0001", "2,0001,0001"]


# ---------------------------------------------------------------- cell encoding

def test_holds_are_filled_in_between_entries() -> None:
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(0, "1"), cell(3, "2")]}])))
    assert col(r.timesheet, "A") == ["0001", "0001", "0001", "0002", "0002", "0002"]


def test_null_cell_and_rows_before_the_first_entry_are_empty() -> None:
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(2, "5"), cell(4, "SYMBOL_NULL_CELL")]}])))
    assert col(r.timesheet, "A") == [None, None, "0005", "0005", None, None]


def test_empty_values_list_is_an_empty_cell() -> None:
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(0, "1"), cell(2, None)]}])))
    assert col(r.timesheet, "A")[:4] == ["0001", "0001", None, None]


def test_hyphen_and_tick_marks_hold_the_previous_cell_and_start_empty_when_first() -> None:
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [
        cell(0, "SYMBOL_HYPHEN"), cell(1, "7"), cell(2, "SYMBOL_TICK_1"), cell(3, "SYMBOL_TICK_2"), cell(4, "SYMBOL_HYPHEN")]}])))
    assert col(r.timesheet, "A") == [None, "0007", "0007", "0007", "0007", "0007"]


def test_drawing_numbers_are_zero_padded_to_four_digits() -> None:
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(0, "12"), cell(1, "0345"), cell(2, "9999")]}], duration=3)))
    assert col(r.timesheet, "A") == ["0012", "0345", "9999"]


def test_entries_need_not_be_in_frame_order() -> None:
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(3, "2"), cell(0, "1")]}])))
    assert col(r.timesheet, "A")[:4] == ["0001", "0001", "0001", "0002"]


def test_end_marker_at_or_after_the_duration_is_dropped() -> None:
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(0, "1"), cell(6, "SYMBOL_NULL_CELL"), cell(9, "SYMBOL_NULL_CELL")]}])))
    assert col(r.timesheet, "A") == ["0001"] * 6


def test_extra_values_options_other_ids_and_subversion_are_ignored() -> None:
    fr = {"frame": 0, "data": [{"id": 0, "values": ["1", "extra"], "options": ["OPTION_KEYFRAME"]}, {"id": 9, "values": ["77"]}]}
    r = parse_xdts_text(text(doc([{"trackNo": 0, "frames": [fr]}], subversion="p1")))
    assert col(r.timesheet, "A") == ["0001"] * 6
    assert any("subversion" in note for note in r.ignored)


# ---------------------------------------------------------------- layers

def test_tracks_are_ordered_by_track_number_and_named_from_the_header() -> None:
    d = doc([{"trackNo": 1, "frames": [cell(0, "2")]}, {"trackNo": 0, "frames": [cell(0, "1")]}], names=("A", "B"))
    r = parse_xdts_text(text(d))
    assert r.timesheet.layers == ["A", "B"] and r.timesheet.rows[1] == {"A": "0001", "B": "0002"}


def test_layer_names_that_are_not_single_letters_need_a_map() -> None:
    d = doc([{"trackNo": 0, "frames": [cell(0, "1")]}], names=("cel1",))
    with pytest.raises(XdtsError, match="layer_map"):
        parse_xdts_text(text(d))
    r = parse_xdts_text(text(d), layer_map={"cel1": "A"})
    assert r.timesheet.layers == ["A"]
    with pytest.raises(XdtsError):  # a map must itself produce a single letter
        parse_xdts_text(text(d), layer_map={"cel1": "AB"})


def test_unnamed_empty_track_is_skipped_but_unnamed_track_with_cells_is_refused() -> None:
    d = doc([{"trackNo": 0, "frames": [cell(0, "1")]}, {"trackNo": 1, "frames": [cell(0, "SYMBOL_NULL_CELL")]}], names=("A", ""))
    r = parse_xdts_text(text(d))
    assert r.timesheet.layers == ["A"] and any("track 1" in n for n in r.ignored)
    d2 = doc([{"trackNo": 0, "frames": [cell(0, "1")]}, {"trackNo": 1, "frames": [cell(0, "2")]}], names=("A",))
    with pytest.raises(XdtsError, match="no layer name"):
        parse_xdts_text(text(d2))


def test_two_tracks_for_one_layer_are_refused() -> None:
    d = doc([{"trackNo": 0, "frames": [cell(0, "1")]}, {"trackNo": 1, "frames": [cell(0, "2")]}], names=("A", "A"))
    with pytest.raises(XdtsError, match="two tracks"):
        parse_xdts_text(text(d))


def test_only_the_first_timetable_is_read_unless_another_is_asked_for() -> None:
    d = doc([{"trackNo": 0, "frames": [cell(0, "1")]}])
    second = copy.deepcopy(d["timeTables"][0])
    second["fields"][0]["tracks"] = [{"trackNo": 0, "frames": [cell(0, "9")]}]
    d["timeTables"].append(second)
    first = parse_xdts_text(text(d))
    assert col(first.timesheet, "A")[0] == "0001" and any("1 other timetable" in n for n in first.ignored)
    assert col(parse_xdts_text(text(d), timetable=1).timesheet, "A")[0] == "0009"
    with pytest.raises(XdtsError, match="does not exist"):
        parse_xdts_text(text(d), timetable=2)


# ---------------------------------------------------------------- refusals

@pytest.mark.parametrize("version", [5, 10])
def test_supported_versions(version: int) -> None:
    assert parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(0, "1")]}], version=version))).version == version


def test_unsupported_version_is_refused() -> None:
    with pytest.raises(XdtsError, match="version"):
        parse_xdts_text(text(doc([{"trackNo": 0, "frames": [cell(0, "1")]}], version=7)))


def test_file_without_the_first_line_string_or_with_bad_json_is_refused() -> None:
    with pytest.raises(XdtsError, match="not an XDTS file"):
        parse_xdts_text(json.dumps(doc([])))
    with pytest.raises(XdtsError, match="not valid"):
        parse_xdts_text(IDENTIFIER + "\n{not json")


@pytest.mark.parametrize(
    "frames, message",
    [
        ([cell(0, "12A")], "letter suffix"),
        ([cell(0, "banana")], "unknown cell value"),
        ([cell(0, "10000")], "four digits"),
        ([cell(-1, "1")], "negative frame"),
        ([cell(1, "1"), cell(1, "2")], "two entries"),
        ([cell(6, "3")], "past the duration"),
    ],
)
def test_cells_we_cannot_interpret_are_refused_not_guessed(frames: list[dict], message: str) -> None:
    with pytest.raises(XdtsError, match=message):
        parse_xdts_text(text(doc([{"trackNo": 0, "frames": frames}])))


def test_missing_required_keys_are_named() -> None:
    d = doc([{"trackNo": 0, "frames": [cell(0, "1")]}])
    del d["timeTables"][0]["duration"]
    with pytest.raises(XdtsError, match="duration"):
        parse_xdts_text(text(d))
    with pytest.raises(XdtsError, match="timeTables"):
        parse_xdts_text(text({"version": 10}))


def test_unknown_field_id_is_refused() -> None:
    d = doc([{"trackNo": 0, "frames": [cell(0, "1")]}], extra_fields=[{"fieldId": 4, "tracks": []}])
    with pytest.raises(XdtsError, match="unknown fieldId"):
        parse_xdts_text(text(d))


def test_byte_order_mark_and_windows_line_endings_are_accepted(tmp_path: Path) -> None:
    body = text(doc([{"trackNo": 0, "frames": [cell(0, "1")]}])).replace("\n", "\r\n")
    path = tmp_path / "x.xdts"
    path.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))
    assert col(parse_xdts(path).timesheet, "A") == ["0001"] * 6


def test_missing_file_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(XdtsError, match="cannot read"):
        parse_xdts(tmp_path / "nope.xdts")
