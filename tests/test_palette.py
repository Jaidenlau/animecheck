from pathlib import Path

import pytest

from animecheck.checks.palette import PaletteCheck
from animecheck.io.cut_folder import load_cut

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def run(name: str):
    return PaletteCheck().run(load_cut(CUTS / name))


def test_clean_image_has_zero_flags() -> None:
    assert run("clean") == []


def test_clean_shadow_layer_has_zero_flags() -> None:
    assert run("clean_with_shadow") == []


def test_far_colour_is_flagged_high_with_box_on_the_region() -> None:
    (flag,) = run("wrong_color")
    assert flag.code == "WRONG_COLOR"
    assert (flag.layer, flag.drawing, flag.frames) == ("A", "0001", [1])
    assert flag.confidence == 0.95
    assert flag.severity == "high"
    x, y, w, h = flag.bbox
    # the right cell is x 34..48, y 15..48; the box must sit inside it
    assert 34 <= x and x + w <= 49 and 15 <= y and y + h <= 49
    # colour alone cannot say which part a region is, only the nearest palette colour
    assert "ΔE" in flag.found and "色指定" in flag.message_ja


def test_near_colour_is_flagged_with_lower_confidence() -> None:
    (flag,) = run("near_color")
    assert flag.code == "WRONG_COLOR"
    assert flag.confidence == 0.7
    assert "3.1" in flag.found or "3.1" in flag.message_en


def test_colour_inside_tolerance_is_not_flagged() -> None:
    assert run("within_tolerance") == []


def test_semi_transparent_paint_is_ignored() -> None:
    assert run("semi_transparent") == []


def test_region_under_20_px_after_erosion_is_ignored() -> None:
    assert run("small_region") == []


def test_shadow_colour_on_paint_layer_allowed_when_studio_paints_shadows_there() -> None:
    assert run("shadow_on_paint") == []


def test_membership_is_checked_against_the_whole_palette_on_any_layer() -> None:
    # layer placement is 7.5's job: a shadow colour on paint, or a normal colour on shadow, passes here
    assert run("shadow_colour_on_paint") == []
    assert run("normal_colour_on_shadow") == []
