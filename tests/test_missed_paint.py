from pathlib import Path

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


def test_mostly_unpainted_cell_is_flagged_with_partial_confidence() -> None:
    (flag,) = run("missed_most")
    assert flag.confidence == 0.75
    assert flag.bbox == (34, 15, 12, 34)


def test_blob_inside_a_painted_cell_is_flagged_without_any_minimum_fraction() -> None:
    (flag,) = run("missed_blob")  # 80 px of a 510 px cell
    assert flag.confidence == 0.75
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
