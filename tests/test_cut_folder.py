from pathlib import Path

import pytest

from animecheck.io.cut_folder import CutFormatError, load_cut, read_rgba

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "cut_001"


def test_load_example_cut() -> None:
    cut = load_cut(EXAMPLE)
    assert cut.meta.cut_id == "001"
    assert cut.meta.layers == ["A", "B"]
    assert [p.name for p in cut.palette.parts] == ["skin", "hair", "shirt"]
    assert cut.palette.tolerance_delta_e == 2.0
    assert cut.timesheet.frames == [1, 2, 3, 4]
    assert cut.timesheet.drawings("A") == ["0001", "0002"]
    assert cut.timesheet.frames_showing("A", "0002") == [3, 4]
    assert cut.drawings_on_disk("line", "A") == ["0001", "0002"]
    path = cut.path_for("paint", "B", "0001")
    assert path is not None
    assert read_rgba(path).shape == (64, 64, 4)


def test_missing_cut_json_raises(tmp_path: Path) -> None:
    with pytest.raises(CutFormatError):
        load_cut(tmp_path)


def test_bad_timesheet_layer_raises(tmp_path: Path) -> None:
    for name in ("cut.json", "palette.json"):
        (tmp_path / name).write_text((EXAMPLE / name).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "timesheet.csv").write_text("frame,Z\n1,0001\n", encoding="utf-8")
    with pytest.raises(CutFormatError):
        load_cut(tmp_path)
