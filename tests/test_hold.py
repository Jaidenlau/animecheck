"""7.19 HOLD_BROKEN (止め): nothing may change inside a hold that cut.json declares."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.hold import HoldCheck
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures.builder import clean_line, clean_paint, clean_shadow, fill, write_cut


def make(tmp_path: Path, holds: list[dict] | None, sheet: str, paints: dict[str, np.ndarray] | None = None, name: str = "c") -> Path:
    """Drawings 0001 and 0002 differ only by what ``paints`` says; the sheet decides where they are shown."""
    paints = {"0001": clean_paint(), "0002": clean_paint(), **(paints or {})}
    root = write_cut(tmp_path / name, line={d: clean_line() for d in paints}, paint=paints, shadow={d: clean_shadow() for d in paints}, timesheet=sheet)
    meta = json.loads((root / "cut.json").read_text())
    if holds is not None:
        meta["holds"] = holds
    (root / "cut.json").write_text(json.dumps(meta))
    return root


SHEET = "frame,A\n1,0001\n2,0001\n3,0002\n4,0002\n5,0002\n"
CHANGED = {"0002": fill(clean_paint(), (20, 20, 29, 29), (10, 200, 10))}


def run(root: Path):  # type: ignore[no-untyped-def]
    return HoldCheck().run(load_cut(root))


def test_registered_and_silent_without_holds(tmp_path: Path) -> None:
    assert HoldCheck in ALL_CHECKS
    assert run(make(tmp_path, None, SHEET, CHANGED)) == []


def test_a_change_inside_a_hold_is_flagged_on_the_drawing_that_changed(tmp_path: Path) -> None:
    (flag,) = run(make(tmp_path, [{"start": 1, "end": 5}], SHEET, CHANGED))
    assert (flag.code, flag.layer, flag.drawing, flag.frames, flag.severity) == ("HOLD_BROKEN", "A", "0002", [3, 4, 5], "high")
    assert flag.confidence == config.COMPARE_CONFIDENCE and flag.bbox == (20, 20, 10, 10)
    assert "paint" in flag.found and "A_0001" in flag.expected
    assert "止め" in flag.message_ja and "hold" in flag.message_en.lower() and "1 to 5" in flag.message_en


def test_the_same_change_outside_a_hold_is_not_flagged(tmp_path: Path) -> None:
    assert run(make(tmp_path, [{"start": 1, "end": 2}], SHEET, CHANGED)) == []
    assert run(make(tmp_path, [{"start": 3, "end": 5}], SHEET, CHANGED)) == []  # inside 3-5 it is 0002 throughout


def test_a_new_drawing_number_with_the_same_picture_is_not_a_change(tmp_path: Path) -> None:
    assert run(make(tmp_path, [{"start": 1, "end": 5}], SHEET)) == []  # 0001 and 0002 are pixel-identical here


def test_a_hold_on_one_drawing_cannot_change(tmp_path: Path) -> None:
    assert run(make(tmp_path, [{"start": 3, "end": 5}], SHEET, CHANGED)) == []


def test_a_layer_holds_only_when_named_and_all_layers_when_not(tmp_path: Path) -> None:
    root = make(tmp_path, [{"layer": "A", "start": 1, "end": 5}], SHEET, CHANGED)
    assert len(run(root)) == 1
    meta = json.loads((root / "cut.json").read_text())
    meta["holds"] = [{"start": 1, "end": 5}]
    (root / "cut.json").write_text(json.dumps(meta))
    assert len(run(root)) == 1  # the only layer


def test_a_few_pixels_stay_below_the_display_line(tmp_path: Path) -> None:
    flags = run(make(tmp_path, [{"start": 1, "end": 5}], SHEET, {"0002": fill(clean_paint(), (20, 20, 20, 21), (10, 200, 10))}))
    assert [f.confidence for f in flags] == [config.COMPARE_TINY_CONFIDENCE] and flags[0].severity == "low"


def test_a_cel_that_appears_inside_a_hold_is_a_change(tmp_path: Path) -> None:
    (flag,) = run(make(tmp_path, [{"start": 1, "end": 4}], "frame,A\n1,0001\n2,0001\n3,\n4,\n"))
    assert flag.confidence == 0.9 and flag.frames == [3, 4] and flag.bbox is None and "shown at the start" in flag.message_en
    (flag,) = run(make(tmp_path, [{"start": 1, "end": 4}], "frame,A\n1,\n2,0001\n3,0001\n4,0001\n", name="d"))
    assert flag.frames == [2, 3, 4] and "empty at the start" in flag.message_en


def test_a_plane_that_exists_for_one_drawing_only_is_a_change(tmp_path: Path) -> None:
    root = make(tmp_path, [{"start": 1, "end": 5}], SHEET)
    (root / "shadow" / "A_0002.png").unlink()
    (flag,) = run(root)
    assert flag.drawing == "0002" and "shadow" in flag.message_en and flag.confidence == 0.9


def test_a_hold_longer_than_the_sheet_is_fine(tmp_path: Path) -> None:
    assert len(run(make(tmp_path, [{"start": 1, "end": 99}], SHEET, CHANGED))) == 1


def test_a_bad_hold_is_refused_at_load(tmp_path: Path) -> None:
    with pytest.raises(CutFormatError, match="holds"):
        load_cut(make(tmp_path, [{"start": 5, "end": 2}], SHEET))
    with pytest.raises(CutFormatError, match="layer Z"):
        load_cut(make(tmp_path, [{"layer": "Z", "start": 1, "end": 2}], SHEET, name="z"))
    with pytest.raises(CutFormatError, match="holds"):
        load_cut(make(tmp_path, [{"start": 0, "end": 2}], SHEET, name="zero"))


def test_cut_json_without_holds_is_written_as_before() -> None:
    from animecheck.schemas import CutMeta

    assert "holds" not in json.loads(CutMeta(cut_id="1", width=4, height=4, fps=24, layers=["A"]).model_dump_json())


def test_clean_synthetic_cut_with_a_hold_on_a_held_drawing_is_silent_and_a_hold_across_motion_is_found(tmp_path: Path) -> None:
    """The generator holds each drawing of A on 2s: a hold of exactly one pair of frames cannot change; stretching it over two drawings does."""
    clean = generate_cut(tmp_path / "clean", GenerateParams(seed=2, width=480, height=270, drawings=4))
    ok = tmp_path / "ok"
    shutil.copytree(clean, ok)
    meta = json.loads((ok / "cut.json").read_text())
    meta["holds"] = [{"layer": "A", "start": 1, "end": 2}, {"layer": "A", "start": 3, "end": 4}]
    (ok / "cut.json").write_text(json.dumps(meta))
    assert [f for f in run_all(load_cut(ok)).flags if f.confidence >= 0.6] == []
    moving = tmp_path / "moving"
    shutil.copytree(clean, moving)
    meta["holds"] = [{"layer": "A", "start": 1, "end": 4}]
    (moving / "cut.json").write_text(json.dumps(meta))
    flags = [f for f in run_all(load_cut(moving)).flags if f.code == "HOLD_BROKEN" and f.confidence >= 0.6]
    assert flags and {f.layer for f in flags} == {"A"} and {f.drawing for f in flags} == {"0002"}


def test_the_report_renders_for_boxed_and_boxless_flags(tmp_path: Path) -> None:
    from animecheck.report.html import write_html

    for name, sheet, paints in (("a", SHEET, CHANGED), ("b", "frame,A\n1,0001\n2,0001\n3,\n4,\n", None)):
        cut = load_cut(make(tmp_path, [{"start": 1, "end": 4}], sheet, paints, name=name))
        report = run_all(cut)
        assert any(f.code == "HOLD_BROKEN" for f in report.flags)
        assert "止め違い" in write_html(tmp_path / f"{name}.html", cut, report).read_text(encoding="utf-8")
