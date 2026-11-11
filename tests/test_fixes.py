import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from animecheck.checks.dust import DustCheck
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.fixes.apply import fix_cut
from animecheck.io.cut_folder import load_cut, read_rgba
from tests.fixtures.builder import SKIN, clean_line, clean_paint, fill, hole_line, hole_paint, write_cut

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def checksums(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def copy_fixture(name: str, tmp: Path) -> Path:
    shutil.copytree(CUTS / name, tmp / name)
    return tmp / name


def test_originals_are_byte_for_byte_unchanged(tmp_path: Path) -> None:
    ln, pt = hole_line(), hole_paint()
    fill(ln, (4, 4, 5, 5), (20, 15, 15))  # dust + hole: both fixes will run
    src = write_cut(tmp_path / "src", line={"0001": ln}, paint={"0001": pt})
    before = checksums(src)
    log = fix_cut(src, tmp_path / "fixed")
    assert checksums(src) == before
    assert {f.code for f in log.fixes} == {"DUST", "MISSED_PAINT"}


def test_dust_is_removed_in_the_new_folder_only(tmp_path: Path) -> None:
    src = copy_fixture("dust_line", tmp_path)
    log = fix_cut(src, tmp_path / "out")
    fixed = load_cut(tmp_path / "out")
    assert DustCheck().run(fixed) == []
    assert DustCheck().run(load_cut(src)) != []  # the original still has its speck
    (fix,) = log.fixes
    assert (fix.code, fix.layer, fix.drawing, fix.kind) == ("DUST", "A", "0001", "line")
    assert fix.bbox == (4, 4, 2, 2) and fix.pixels == 4
    # nothing but the speck changed
    a, b = read_rgba(src / "line" / "A_0001.png"), read_rgba(tmp_path / "out" / "line" / "A_0001.png")
    changed = np.argwhere((a != b).any(axis=2))
    assert changed.min() >= 2 and changed.max() <= 7


def test_paint_layer_dust_is_not_auto_removed(tmp_path: Path) -> None:
    src = copy_fixture("dust_paint", tmp_path)  # confidence 0.85 < 0.9
    log = fix_cut(src, tmp_path / "out")
    assert log.fixes == []
    assert [(u.code, u.drawing) for u in log.unfixed] == [("DUST", "0001")]
    assert len(DustCheck().run(load_cut(tmp_path / "out"))) == 1


def test_hole_bordered_by_one_palette_colour_is_filled_with_it(tmp_path: Path) -> None:
    src = copy_fixture("hole_in_skin", tmp_path)
    assert len(MissedPaintCheck().run(load_cut(src))) == 1
    log = fix_cut(src, tmp_path / "out")
    assert MissedPaintCheck().run(load_cut(tmp_path / "out")) == []
    (fix,) = log.fixes
    assert (fix.code, fix.kind, fix.color, fix.pixels) == ("MISSED_PAINT", "paint", SKIN, 100)
    px = read_rgba(tmp_path / "out" / "paint" / "A_0001.png")
    assert tuple(px[30, 30]) == (*SKIN, 255)
    original = read_rgba(src / "paint" / "A_0001.png")
    assert (original[25:35, 25:35, 3] == 0).all()  # the original hole is still a hole


def test_hole_touching_two_colours_is_left_as_a_flag(tmp_path: Path) -> None:
    src = copy_fixture("hole_two_colours", tmp_path)
    log = fix_cut(src, tmp_path / "out")
    assert log.fixes == []
    (u,) = log.unfixed
    assert u.code == "MISSED_PAINT" and "confidence 0.50" in u.reason  # two bordering parts: only a question (7.2 step 5)
    assert len(MissedPaintCheck().run(load_cut(tmp_path / "out"))) == 1


def test_cell_next_to_unpainted_margin_is_not_filled(tmp_path: Path) -> None:
    # the right cell borders skin on one side and empty margin on the others: judgement needed, so no fix
    src = copy_fixture("missed_full", tmp_path)
    log = fix_cut(src, tmp_path / "out")
    assert log.fixes == [] and len(log.unfixed) == 1 and "not fully painted" in log.unfixed[0].reason


def test_hole_inside_one_part_is_filled_even_when_the_cell_is_partly_painted(tmp_path: Path) -> None:
    src = copy_fixture("missed_blob", tmp_path)  # a hole in the shirt: one bordering part, confidence 0.95
    log = fix_cut(src, tmp_path / "out")
    assert len(log.fixes) == 1 and log.unfixed == []


def test_fixes_json_lists_every_change(tmp_path: Path) -> None:
    ln, pt = hole_line(), hole_paint()
    fill(ln, (4, 4, 5, 5), (20, 15, 15))
    src = write_cut(tmp_path / "src", line={"0001": ln}, paint={"0001": pt})
    fix_cut(src, tmp_path / "out")
    data = json.loads((tmp_path / "out" / "fixes.json").read_text(encoding="utf-8"))
    assert data["cut_id"] == "src" and len(data["fixes"]) == 2 and data["unfixed"] == []
    assert {f["code"] for f in data["fixes"]} == {"DUST", "MISSED_PAINT"}


def test_other_files_are_copied_untouched(tmp_path: Path) -> None:
    src = copy_fixture("dust_line", tmp_path)
    fix_cut(src, tmp_path / "out")
    for rel in ("palette.json", "cut.json", "timesheet.csv", "paint/A_0001.png"):
        assert (src / rel).read_bytes() == (tmp_path / "out" / rel).read_bytes()


def test_clean_cut_gives_an_empty_log(tmp_path: Path) -> None:
    log = fix_cut(copy_fixture("clean", tmp_path), tmp_path / "out")
    assert log.fixes == [] and log.unfixed == []


@pytest.mark.parametrize("where", ["same", "inside", "existing"])
def test_refuses_to_write_over_or_inside_the_original(tmp_path: Path, where: str) -> None:
    src = copy_fixture("clean", tmp_path)
    out = {"same": src, "inside": src / "fixed", "existing": tmp_path}[where]
    if where == "existing":
        (tmp_path / "keep.txt").write_text("x")
    with pytest.raises(ValueError):
        fix_cut(src, out)
    assert not (src / "fixed").exists()


def test_area_sealed_by_a_line_gap_is_flagged_but_never_auto_filled(tmp_path: Path) -> None:
    from tests.fixtures.builder import blank
    from tests.test_missed_paint import _chamber

    src = write_cut(tmp_path / "src", line={"0001": _chamber("gap")}, paint={"0001": blank()})
    assert [f.confidence for f in MissedPaintCheck().run(load_cut(src))] == [0.7]
    log = fix_cut(src, tmp_path / "out")
    assert log.fixes == []
    assert "below" in log.unfixed[0].reason
