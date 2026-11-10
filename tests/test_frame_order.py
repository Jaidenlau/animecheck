from pathlib import Path

import numpy as np

from animecheck.checks.frame_order import FrameOrderCheck
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import SIZE, clean_line, clean_paint, fill, write_cut


def sheet(rows: dict[int, str]) -> str:
    return "frame,A\n" + "".join(f"{f},{d}\n" for f, d in rows.items())


def make(tmp: Path, numbers: list[str], rows: dict[int, str]) -> Path:
    """Drawings on disk are `numbers`; the timing sheet is `rows`. Each drawing looks different."""
    line, paint = {}, {}
    for i, n in enumerate(numbers):
        ln = clean_line()
        fill(ln, (4 + 5 * i, 56, 5 + 5 * i, 57), (20, 15, 15))  # unique mark so none are identical
        line[n], paint[n] = ln, clean_paint()
    return write_cut(tmp / "c", line=line, paint=paint, timesheet=sheet(rows))


def run(root: Path):
    return FrameOrderCheck().run(load_cut(root))


def test_matching_sheet_and_files_have_zero_flags(tmp_path: Path) -> None:
    root = make(tmp_path, ["0001", "0002", "0003"], {1: "0001", 2: "0001", 3: "0002", 4: "0003"})
    assert run(root) == []


def test_referenced_but_missing_drawing_reports_the_frames(tmp_path: Path) -> None:
    rows = {1: "0001", 2: "0001", 3: "0002", 4: "0002", 5: "0003", 6: "0003", 7: "0004", 8: "0004"}
    (flag,) = run(make(tmp_path, ["0001", "0002", "0003"], rows))
    assert (flag.code, flag.layer, flag.drawing) == ("FRAME_ORDER", "A", "0004")
    assert (flag.severity, flag.confidence, flag.frames) == ("high", 1.0, [7, 8])
    assert flag.message_en == "A_0004 referenced on frames 7 to 8 but not found."
    assert "A_0004" in flag.message_ja and "7" in flag.message_ja and "8" in flag.message_ja
    assert flag.bbox is None


def test_missing_paint_file_of_a_referenced_drawing_is_reported(tmp_path: Path) -> None:
    root = make(tmp_path, ["0001", "0002"], {1: "0001", 2: "0002"})
    (root / "paint" / "A_0002.png").unlink()
    (flag,) = run(root)
    assert (flag.drawing, flag.severity, flag.confidence) == ("0002", "high", 1.0)
    assert "paint" in flag.message_en


def test_file_never_referenced_is_medium(tmp_path: Path) -> None:
    root = make(tmp_path, ["0001", "0002", "0003"], {1: "0001", 2: "0002", 3: "0003"})
    (root / "timesheet.csv").write_text(sheet({1: "0001", 2: "0002"}), encoding="utf-8")
    (flag,) = run(root)
    assert (flag.drawing, flag.severity, flag.confidence, flag.frames) == ("0003", "medium", 0.9, [])
    assert flag.message_en == "A_0003 exists but is not on the sheet."


def test_numbering_gap_is_low_confidence_060(tmp_path: Path) -> None:
    root = make(tmp_path, ["0001", "0002", "0004"], {1: "0001", 2: "0002", 3: "0004"})
    (flag,) = run(root)
    assert (flag.drawing, flag.severity, flag.confidence) == ("0003", "low", 0.6)


def test_duplicate_file_for_one_number_is_high(tmp_path: Path) -> None:
    root = make(tmp_path, ["0001", "0002"], {1: "0001", 2: "0002"})
    (root / "line" / "A_0002 (1).png").write_bytes((root / "line" / "A_0002.png").read_bytes())
    (flag,) = run(root)
    assert (flag.drawing, flag.severity, flag.confidence) == ("0002", "high", 1.0)
    assert "A_0002 (1).png" in flag.message_en


def test_two_numbers_with_identical_line_art_are_medium_080(tmp_path: Path) -> None:
    root = make(tmp_path, ["0004", "0005"], {1: "0004", 2: "0005"})
    (root / "line" / "A_0005.png").write_bytes((root / "line" / "A_0004.png").read_bytes())
    (flag,) = run(root)
    assert (flag.drawing, flag.severity, flag.confidence, flag.frames) == ("0005", "medium", 0.8, [2])
    assert flag.message_en == "A_0004 and A_0005 are identical, possible wrong export."


def test_blank_line_layers_are_not_called_identical(tmp_path: Path) -> None:
    blank = np.zeros((SIZE, SIZE, 4), dtype=np.uint8)
    root = write_cut(
        tmp_path / "c",
        line={"0001": blank, "0002": blank.copy()},
        paint={"0001": clean_paint(), "0002": clean_paint()},
        timesheet=sheet({1: "0001", 2: "0002"}),
    )
    assert run(root) == []


def test_swapped_numbers_on_the_sheet_are_flagged_low_060(tmp_path: Path) -> None:
    nums = ["0001", "0002", "0003", "0004", "0005", "0006"]
    # 0004 and 0005 swapped on the sheet; each drawing held on 2s
    shown = ["0001", "0002", "0003", "0005", "0004", "0006"]
    rows = {2 * i + k + 1: n for i, n in enumerate(shown) for k in (0, 1)}
    (flag,) = run(make(tmp_path, nums, rows))
    assert (flag.code, flag.layer, flag.drawing) == ("FRAME_ORDER", "A", "0004")
    assert (flag.severity, flag.confidence, flag.frames) == ("low", 0.6, [9, 10])
    assert "A_0005" in flag.message_en and "not ascending" in flag.message_en
    assert flag.bbox is None


def test_holds_and_ascending_order_are_not_flagged(tmp_path: Path) -> None:
    rows = {1: "0001", 2: "0001", 3: "0001", 4: "0002", 5: "0003", 6: "0003"}
    assert run(make(tmp_path, ["0001", "0002", "0003"], rows)) == []


def test_a_looped_cycle_is_flagged_but_only_low_confidence(tmp_path: Path) -> None:
    rows = {1: "0001", 2: "0002", 3: "0003", 4: "0001", 5: "0002", 6: "0003"}
    flags = run(make(tmp_path, ["0001", "0002", "0003"], rows))
    assert [(f.drawing, f.severity, f.confidence) for f in flags] == [("0001", "low", 0.6)]
