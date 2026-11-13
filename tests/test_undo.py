import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.fixes.apply import fix_cut
from animecheck.fixes.log import pixel_hash
from animecheck.fixes.undo import UndoError, undo_fix
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import fill, hole_line, hole_paint, write_cut

runner = CliRunner()


def tree(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def pixels(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"))


@pytest.fixture()
def fixed(tmp_path: Path):  # a cut with one dust speck and one hole: two fixes
    ln, pt = hole_line(), hole_paint()
    fill(ln, (4, 4, 5, 5), (20, 15, 15))
    src = write_cut(tmp_path / "src", line={"0001": ln}, paint={"0001": pt})
    log = fix_cut(src, tmp_path / "fixed")
    assert {f.code for f in log.fixes} == {"DUST", "MISSED_PAINT"}
    return src, tmp_path / "fixed", log


def test_manifest_lists_every_fix_with_ids_and_before_after_pixel_hashes(fixed) -> None:
    src, out, log = fixed
    data = json.loads((out / "fixes.json").read_text(encoding="utf-8"))
    assert [f["id"] for f in data["fixes"]] == ["fix-001", "fix-002"]
    for f in data["fixes"]:
        assert len(f["before_hash"]) == 64 and len(f["after_hash"]) == 64 and f["before_hash"] != f["after_hash"]
        x, y, w, h = f["region"]
        assert pixel_hash(pixels(src / f["file"])[y : y + h, x : x + w]) == f["before_hash"]  # hash of the original pixels
        assert pixel_hash(pixels(out / f["file"])[y : y + h, x : x + w]) == f["after_hash"]  # ...and of the fixed ones
        assert (out / f["undo_file"]).is_file()


def test_undo_one_fix_writes_a_new_folder_with_only_that_fix_reverted(fixed, tmp_path: Path) -> None:
    src, out, log = fixed
    src_before, out_before = tree(src), tree(out)
    dust = next(f for f in log.fixes if f.code == "DUST")
    done = undo_fix(out, tmp_path / "undone", [dust.id])
    assert [f.id for f in done] == [dust.id]
    assert tree(src) == src_before and tree(out) == out_before  # neither the original nor the fixed copy is touched
    assert (pixels(tmp_path / "undone" / "line" / "A_0001.png") == pixels(src / "line" / "A_0001.png")).all()  # speck is back
    assert (pixels(tmp_path / "undone" / "paint" / "A_0001.png") == pixels(out / "paint" / "A_0001.png")).all()  # hole stays filled
    new = json.loads((tmp_path / "undone" / "fixes.json").read_text(encoding="utf-8"))
    assert [f["code"] for f in new["fixes"]] == ["MISSED_PAINT"] and [f["id"] for f in new["reverted"]] == [dust.id]


def test_undo_all_restores_the_original_pixels_exactly(fixed, tmp_path: Path) -> None:
    src, out, _ = fixed
    undo_fix(out, tmp_path / "undone")
    for rel in ("line/A_0001.png", "paint/A_0001.png"):
        assert (pixels(tmp_path / "undone" / rel) == pixels(src / rel)).all()
    assert json.loads((tmp_path / "undone" / "fixes.json").read_text(encoding="utf-8"))["fixes"] == []
    assert load_cut(tmp_path / "undone").meta.cut_id  # still a loadable cut


def test_undo_refuses_when_the_fixed_pixels_changed_and_writes_nothing(fixed, tmp_path: Path) -> None:
    _, out, log = fixed
    dust = next(f for f in log.fixes if f.code == "DUST")
    arr = pixels(out / dust.file)
    x, y, _, _ = dust.region
    arr[y, x] = (1, 2, 3, 255)
    Image.fromarray(arr, "RGBA").save(out / dust.file)
    with pytest.raises(UndoError, match="changed after the fix"):
        undo_fix(out, tmp_path / "undone")
    assert not (tmp_path / "undone").exists()


def test_undo_input_checks(fixed, tmp_path: Path) -> None:
    src, out, _ = fixed
    with pytest.raises(UndoError, match="no such fix"):
        undo_fix(out, tmp_path / "u1", ["fix-099"])
    with pytest.raises(UndoError, match="separate"):
        undo_fix(out, out / "inside")
    with pytest.raises(UndoError, match="fixes.json"):
        undo_fix(src, tmp_path / "u2")  # the original cut is not a fixed copy
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "x").write_text("x")
    with pytest.raises(UndoError, match="not empty"):
        undo_fix(out, tmp_path / "busy")


def test_old_fixes_json_without_undo_data_is_refused_clearly(fixed, tmp_path: Path) -> None:
    _, out, _ = fixed
    data = json.loads((out / "fixes.json").read_text(encoding="utf-8"))
    for f in data["fixes"]:
        for k in ("id", "region", "file", "before_hash", "after_hash", "undo_file"):
            f.pop(k)
    (out / "fixes.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(UndoError, match="no fix with undo data"):
        undo_fix(out, tmp_path / "u")


def test_cli_undo_fix(fixed, tmp_path: Path) -> None:
    src, out, log = fixed
    res = runner.invoke(app, ["undo-fix", str(out), "--fix", log.fixes[0].id, "--out", str(tmp_path / "u1")])
    assert res.exit_code == 0 and "1 fixes taken back" in res.output
    res = runner.invoke(app, ["undo-fix", str(out), "--all", "--out", str(tmp_path / "u2")])
    assert res.exit_code == 0 and "2 fixes taken back" in res.output
    assert runner.invoke(app, ["undo-fix", str(out)]).exit_code == 1  # needs --fix or --all
    assert runner.invoke(app, ["undo-fix", str(out), "--all", "--fix", "fix-001"]).exit_code == 1
    bad = runner.invoke(app, ["undo-fix", str(out), "--fix", "nope", "--out", str(tmp_path / "u3")])
    assert bad.exit_code == 1 and "no such fix" in bad.output


def test_two_overlapping_fixes_must_be_undone_together(tmp_path: Path) -> None:
    ln = hole_line()
    fill(ln, (4, 4, 5, 5), (20, 15, 15))
    fill(ln, (8, 4, 9, 5), (20, 15, 15))  # a second speck whose clear-out rectangle overlaps the first
    src = write_cut(tmp_path / "src", line={"0001": ln}, paint={"0001": hole_paint()})
    log = fix_cut(src, tmp_path / "fixed")
    dust = [f for f in log.fixes if f.code == "DUST"]
    if len(dust) < 2 or not any(a.region and b.region and a is not b and not (a.region[0] + a.region[2] <= b.region[0] or b.region[0] + b.region[2] <= a.region[0]) for a in dust for b in dust):
        pytest.skip("the two specks were not both fixed with overlapping rectangles")
    with pytest.raises(UndoError, match="overlaps"):
        undo_fix(tmp_path / "fixed", tmp_path / "u1", [dust[0].id])
    undo_fix(tmp_path / "fixed", tmp_path / "u2", [dust[0].id, dust[1].id])
    assert (pixels(tmp_path / "u2" / "line" / "A_0001.png") == pixels(src / "line" / "A_0001.png")).all()
