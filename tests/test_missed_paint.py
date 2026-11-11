from pathlib import Path

from animecheck import config
from animecheck.checks.missed_paint import MissedPaintCheck
from animecheck.io.cut_folder import load_cut

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def run(name: str):
    return MissedPaintCheck().run(load_cut(CUTS / name))


def test_clean_image_has_zero_flags() -> None:
    assert run("clean") == []


def test_fully_unpainted_cell_is_flagged_certain_and_high() -> None:
    (flag,) = run("missed_full")
    assert flag.code == "MISSED_PAINT"
    assert flag.confidence == 0.95
    assert flag.severity == "high"
    assert (flag.layer, flag.drawing, flag.frames) == ("A", "0001", [1])
    assert flag.bbox == (34, 15, 15, 34)


def test_mostly_unpainted_cell_bordered_by_two_parts_is_only_a_question() -> None:
    (flag,) = run("missed_most")  # SPEC 7.2 step 5: its own paint and the next cell's colour both border it
    assert flag.confidence == 0.5 and "要確認" in flag.message_ja
    assert flag.bbox == (34, 15, 12, 34)


def test_blob_inside_a_painted_cell_is_flagged_without_any_minimum_fraction() -> None:
    (flag,) = run("missed_blob")  # 80 px of a 510 px cell: a hole inside one part (SPEC 7.2 step 5)
    assert flag.confidence == 0.95
    assert flag.severity == "low"  # 80 px is under 200
    assert flag.bbox == (38, 20, 8, 10)


def test_hole_under_30_px_after_erosion_is_not_flagged() -> None:
    assert run("minor_hole") == []
    assert run("small_blob") == []


def test_shadow_layer_paint_counts_as_painted() -> None:
    # paint layer empty on the cell, but the shadow layer covers it entirely
    from tests.fixtures.builder import RIGHT, clean_paint, clean_shadow, erase, fill, write_cut
    import tempfile

    p = erase(clean_paint(), RIGHT)
    s = clean_shadow()
    fill(s, RIGHT, (140, 20, 20))
    with tempfile.TemporaryDirectory() as d:
        write_cut(Path(d) / "c", paint={"0001": p}, shadow={"0001": s})
        assert MissedPaintCheck().run(load_cut(Path(d) / "c")) == []


def test_gap_in_a_line_does_not_turn_the_inside_into_outside() -> None:
    from tests.fixtures.builder import clean_line, clean_paint, erase, write_cut
    import tempfile

    ln = erase(clean_line(), (20, 12, 22, 14))  # 3 px gap in the top line
    with tempfile.TemporaryDirectory() as d:
        write_cut(Path(d) / "c", line={"0001": ln}, paint={"0001": erase(clean_paint(), (34, 15, 48, 48))})
        flags = MissedPaintCheck().run(load_cut(Path(d) / "c"))
    # the unpainted right cell is still found; the left cell (painted) is not flagged
    assert [f.bbox for f in flags] == [(34, 15, 15, 34)]


# --- 7.2 (a)/(b): areas enclosed only by the 5 px closing -------------------------------------

import tempfile  # noqa: E402

import numpy as np  # noqa: E402

from tests.fixtures.builder import LINE, blank, fill, write_cut  # noqa: E402


def _chamber(neck: str) -> np.ndarray:
    """A 12x12 chamber (interior x27..38, y15..26) reached from outside only through a 3 px opening.

    ``neck="tube"``: the opening is the top of a 3 px wide, 19 px long tube whose walls run on to the
    outside, so no pair of stroke ends faces each other. This is the generator's narrow slit.
    ``neck="gap"``: the opening is a 3 px gap in the bottom wall, the two wall ends facing each other.
    """
    ln = blank()
    for box in [(24, 12, 41, 14), (24, 12, 26, 29), (39, 12, 41, 29)]:  # top, left, right walls
        fill(ln, box, LINE)
    if neck == "tube":
        for box in [(24, 27, 31, 29), (35, 27, 41, 29), (29, 27, 31, 45), (35, 27, 37, 45)]:
            fill(ln, box, LINE)
    else:
        for box in [(24, 27, 30, 29), (34, 27, 41, 29)]:
            fill(ln, box, LINE)
    return ln


def _flags(line: np.ndarray, paint: np.ndarray | None = None) -> list:
    with tempfile.TemporaryDirectory() as d:
        write_cut(Path(d) / "c", line={"0001": line}, paint={"0001": blank() if paint is None else paint})
        return MissedPaintCheck().run(load_cut(Path(d) / "c"))


def test_the_chamber_fixtures_really_are_closing_only() -> None:
    from animecheck.checks import _regions as rg

    for neck in ("tube", "gap"):
        ln = _chamber(neck)
        strict = rg.enclosed_areas(ln, close_px=0)
        closed = rg.enclosed_areas(ln)
        assert strict.ids == [], neck  # raw lines leak to the outside
        assert len(closed.ids) == 1, neck  # the 5 px closing seals the opening


def test_unpainted_slit_with_no_line_break_is_background_not_missed_paint() -> None:
    assert _flags(_chamber("tube")) == []


def test_unpainted_area_sealed_by_a_real_line_gap_is_flagged_at_070() -> None:
    (flag,) = _flags(_chamber("gap"))
    assert (flag.code, flag.confidence) == ("MISSED_PAINT", 0.7)
    x, y, w, h = flag.bbox
    assert 27 <= x and x + w <= 39 and 15 <= y and y + h <= 27  # inside the chamber


def test_painted_area_behind_a_line_gap_is_not_flagged() -> None:
    assert _flags(_chamber("gap"), fill(blank(), (27, 15, 38, 26), (255, 220, 190))) == []


def test_strictly_enclosed_unpainted_area_is_still_flagged_without_any_gap_evidence() -> None:
    ln = blank()
    for box in [(24, 12, 41, 14), (24, 27, 41, 29), (24, 12, 26, 29), (39, 12, 41, 29)]:  # closed box, no opening
        fill(ln, box, LINE)
    (flag,) = _flags(ln)
    assert flag.confidence == 0.95


def test_sealed_area_confidence_is_below_the_auto_fill_threshold() -> None:
    from animecheck import config

    assert config.MISSED_SEALED_CONFIDENCE < config.FIX_FILL_MIN_CONFIDENCE
    assert config.MISSED_PARTIAL_CONFIDENCE < config.FIX_FILL_MIN_CONFIDENCE


def _with_mask(tmp_path: Path, name: str, box: tuple[int, int, int, int]) -> Path:
    """A copy of a fixture whose cut.json declares a transparent-region mask covering ``box`` (x0, y0, x1, y1 inclusive)."""
    import json
    import shutil

    import numpy as np
    from PIL import Image

    root = tmp_path / name
    shutil.copytree(CUTS / name, root)
    mask = np.zeros((64, 64), np.uint8)
    mask[box[1] : box[3] + 1, box[0] : box[2] + 1] = 255
    (root / "transparent").mkdir()
    Image.fromarray(mask, "L").save(root / "transparent" / "A_0001.png")
    meta = json.loads((root / "cut.json").read_text(encoding="utf-8"))
    meta["transparent_dir"] = "transparent"
    (root / "cut.json").write_text(json.dumps(meta), encoding="utf-8")
    return root


def test_hole_touching_two_parts_is_a_background_question_without_a_mask() -> None:
    (flag,) = run("hole_two_colours")
    assert flag.confidence == 0.5 < config.REPORT_MIN_CONFIDENCE
    assert "要確認: 背景の抜きか塗り残し" in flag.message_ja


def test_a_transparent_region_mask_is_authoritative(tmp_path: Path) -> None:
    root = _with_mask(tmp_path, "hole_two_colours", (25, 25, 34, 34))
    assert MissedPaintCheck().run(load_cut(root)) == []
    assert len(MissedPaintCheck().run(load_cut(root, use_masks=False))) == 1  # the heuristic alone still asks


def test_a_mask_elsewhere_does_not_hide_a_real_hole(tmp_path: Path) -> None:
    root = _with_mask(tmp_path, "hole_in_skin", (50, 50, 60, 60))
    assert len(MissedPaintCheck().run(load_cut(root))) == 1


def test_with_masks_an_unmasked_two_part_pocket_keeps_its_ordinary_confidence(tmp_path: Path) -> None:
    root = _with_mask(tmp_path, "hole_two_colours", (50, 50, 60, 60))  # masks exist, but not over this hole
    (flag,) = MissedPaintCheck().run(load_cut(root))
    assert flag.confidence >= config.REPORT_MIN_CONFIDENCE  # the mask is authoritative: no mask here means not transparent
