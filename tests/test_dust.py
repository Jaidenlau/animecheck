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


def test_threshold_is_area_under_100_px() -> None:
    from animecheck import config

    assert config.DUST_MAX_AREA_PX == 100  # SPEC 7.3: injector specks go up to about 78 px in area


def test_long_thin_strand_under_100_px_is_not_dust_but_a_10px_speck_is() -> None:
    import numpy as np

    from animecheck.checks.dust import _is_speck

    def stat(w: int, h: int, area: int) -> np.ndarray:
        return np.array([0, 0, w, h, area])

    assert not _is_speck(stat(31, 3, 93))  # the strand_alone fixture shape
    assert _is_speck(stat(10, 10, 78))  # biggest injected speck
    assert _is_speck(stat(2, 2, 4))
    assert not _is_speck(stat(10, 10, 100))
