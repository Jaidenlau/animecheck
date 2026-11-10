from pathlib import Path

from animecheck.checks.dust import DustCheck
from animecheck.io.cut_folder import load_cut

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def run(name: str):
    return DustCheck().run(load_cut(CUTS / name))


def test_clean_image_has_zero_flags() -> None:
    assert run("clean") == []


def test_line_layer_speck_is_flagged() -> None:
    (flag,) = run("dust_line")
    assert flag.code == "DUST"
    assert flag.confidence == 0.9
    assert flag.severity == "medium"
    assert flag.bbox == (4, 4, 2, 2)


def test_paint_layer_speck_outside_the_lines_is_flagged() -> None:
    (flag,) = run("dust_paint")
    assert flag.confidence == 0.85
    assert flag.bbox == (59, 59, 3, 3)


def test_small_mark_within_6_px_of_a_line_is_not_flagged() -> None:
    assert run("mark_near_line") == []


def test_tiny_paint_island_inside_a_painted_cell_is_not_dust() -> None:
    assert run("island_in_cell") == []
