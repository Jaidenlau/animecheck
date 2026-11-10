from pathlib import Path

from animecheck.checks.wrong_layer import WrongLayerCheck
from animecheck.io.cut_folder import load_cut

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def run(name: str):
    return WrongLayerCheck().run(load_cut(CUTS / name))


def test_clean_cuts_have_zero_flags() -> None:
    assert run("clean") == []
    assert run("clean_with_shadow") == []


def test_shadow_colour_on_the_paint_layer_is_flagged() -> None:
    (flag,) = run("shadow_colour_on_paint")
    assert flag.code == "WRONG_LAYER"
    assert (flag.layer, flag.drawing, flag.frames) == ("A", "0001", [1])
    assert (flag.confidence, flag.severity) == (0.9, "medium")
    x, y, w, h = flag.bbox
    assert 15 <= x and x + w <= 31 and 15 <= y and y + h <= 49  # inside the left cell
    assert "skin" in flag.message_en and "paint" in flag.message_en
    assert "レイヤー" in flag.message_ja


def test_normal_colour_on_the_shadow_layer_is_flagged() -> None:
    (flag,) = run("normal_colour_on_shadow")
    assert flag.code == "WRONG_LAYER" and flag.confidence == 0.9
    assert "shadow" in flag.message_en


def test_skipped_when_the_studio_paints_shadows_on_the_paint_layer() -> None:
    assert run("shadow_on_paint") == []


def test_an_off_palette_colour_is_not_a_layer_problem() -> None:
    assert run("wrong_color") == []
