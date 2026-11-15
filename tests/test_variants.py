"""7.17 colour variants (色変え): palette.json variants, cut.json variant, WRONG_COLOR against the cut's own set, WRONG_VARIANT."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.palette import PaletteCheck
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.checks.variant import VariantCheck
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.schemas import Palette
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.variants import add_variants
from tests.fixtures.builder import PALETTE, clean_line, clean_paint, clean_shadow, fill, write_cut, LEFT, RIGHT

NIGHT = {"skin": {"normal": (170, 180, 230), "shadow": (130, 140, 200)}, "shirt": {"normal": (40, 60, 160), "shadow": (20, 30, 110)},
         "hair": {"normal": (10, 10, 40)}}
SUNSET = {"skin": {"normal": (255, 190, 150), "shadow": (220, 150, 110)}, "shirt": {"normal": (230, 90, 60), "shadow": (170, 60, 40)}}
VARIANTS = {"night": NIGHT, "sunset": SUNSET}


def hand_cut(tmp_path: Path, name: str = "base", drawings: int = 3) -> Path:
    nums = [f"{i:04d}" for i in range(1, drawings + 1)]
    lines = {}
    for i, n in enumerate(nums):  # a bump on the outline that moves, so no two drawings have identical line art (7.6 rule 6)
        lines[n] = clean_line()
        fill(lines[n], (14 + 6 * i, 8, 16 + 6 * i, 11), (20, 15, 15))
    return write_cut(tmp_path / name, line=lines, paint={n: clean_paint() for n in nums}, shadow={n: clean_shadow() for n in nums})


def made(tmp_path: Path, declared: str | None, painted, name: str = "v", drawings: int = 3) -> Path:
    return add_variants(hand_cut(tmp_path, f"src_{name}", drawings), tmp_path / name, VARIANTS, declared=declared, painted=painted)


def shown(flags, code: str | None = None):
    return [f for f in flags if f.confidence >= config.REPORT_MIN_CONFIDENCE and (code is None or f.code == code)]


# ---- the palette model

def test_resolve_lays_a_variant_over_the_base_and_keeps_what_it_leaves_out() -> None:
    pal = Palette(**{**PALETTE, "variants": VARIANTS})
    night = pal.resolve("night")
    skin = next(p for p in night.parts if p.name == "skin")
    assert skin.normal == (170, 180, 230) and skin.shadow == (130, 140, 200) and skin.highlight is None
    hair = next(p for p in night.parts if p.name == "hair")
    assert hair.normal == (10, 10, 40) and hair.shadow == (20, 20, 35)  # shadow not overridden: the base's
    assert night.variants == {} and pal.resolve(None).parts == pal.parts and pal.resolve("default").parts == pal.parts
    assert pal.variant_names() == ["default", "night", "sunset"]


def test_unknown_variant_part_and_the_reserved_name_are_refused() -> None:
    with pytest.raises(ValueError, match="unknown part"):
        Palette(**{**PALETTE, "variants": {"night": {"cape": {"normal": (1, 2, 3)}}}})
    with pytest.raises(ValueError, match="default"):
        Palette(**{**PALETTE, "variants": {"default": {"skin": {"normal": (1, 2, 3)}}}})
    with pytest.raises(ValueError, match="0-255"):
        Palette(**{**PALETTE, "variants": {"night": {"skin": {"normal": (1, 2, 300)}}}})
    with pytest.raises(ValueError, match="unknown colour variant"):
        Palette(**PALETTE).resolve("night")


def test_files_without_variants_are_written_exactly_as_before() -> None:
    assert "variants" not in json.loads(Palette(**PALETTE).model_dump_json())
    from animecheck.schemas import CutMeta

    meta = CutMeta(cut_id="1", width=4, height=4, fps=24, layers=["A"])
    assert "variant" not in json.loads(meta.model_dump_json())
    assert json.loads(CutMeta(**{**json.loads(meta.model_dump_json()), "variant": "night"}).model_dump_json())["variant"] == "night"


# ---- loading

def test_a_cut_is_judged_against_its_own_variant(tmp_path: Path) -> None:
    cut = load_cut(made(tmp_path, "night", "night"))
    skin = next(p for p in cut.palette.parts if p.name == "skin")
    assert skin.normal == (170, 180, 230) and cut.palette.variants == {} and set(cut.variants) == {"default", "night", "sunset"}
    assert load_cut(made(tmp_path, None, None, name="plain")).palette.parts[0].normal == (255, 220, 190)
    assert load_cut(made(tmp_path, "default", None, name="dflt")).meta.variant == "default"


def test_a_variant_the_palette_does_not_have_is_refused_with_the_names_it_has(tmp_path: Path) -> None:
    src = made(tmp_path, "night", "night")
    meta = json.loads((src / "cut.json").read_text())
    meta["variant"] = "dusk"
    (src / "cut.json").write_text(json.dumps(meta))
    with pytest.raises(CutFormatError, match="dusk.*default, night, sunset"):
        load_cut(src)


# ---- WRONG_COLOR against the variant set

def test_a_cut_painted_in_its_own_variant_has_no_flag_at_all(tmp_path: Path) -> None:
    for declared in ("night", "sunset"):
        cut = load_cut(made(tmp_path, declared, declared, name=declared))
        assert shown(run_all(cut).flags) == [] and [f for f in run_all(cut).flags if f.code == "WRONG_VARIANT"] == []


def test_base_colours_in_a_night_cut_are_not_wrong_colour_one_by_one(tmp_path: Path) -> None:
    """The whole cut is painted in the base set but is meant to be night: one WRONG_VARIANT per layer, not a WRONG_COLOR per region."""
    cut = load_cut(made(tmp_path, "night", None))
    flags = shown(run_all(cut).flags)
    assert [f.code for f in flags] == ["WRONG_VARIANT"]
    (flag,) = flags
    assert (flag.layer, flag.drawing, flag.frames, flag.bbox) == ("A", "0001", [1, 2, 3], None)
    assert flag.confidence == config.VARIANT_CONFIDENCE and flag.severity == "high"
    assert "default" in flag.found and "night" in flag.expected and "night" in flag.message_en and "night" in flag.message_ja


def test_every_drawing_in_sunset_in_a_night_cut_is_one_flag(tmp_path: Path) -> None:
    flags = shown(run_all(load_cut(made(tmp_path, "night", "sunset"))).flags)
    assert [f.code for f in flags] == ["WRONG_VARIANT"] and "sunset" in flags[0].found and "3 drawings" in flags[0].message_en


def test_one_drawing_in_the_wrong_variant_is_flagged_on_that_drawing_with_a_box(tmp_path: Path) -> None:
    cut = load_cut(made(tmp_path, "night", {("A", "0001"): "night", ("A", "0002"): "sunset", ("A", "0003"): "night"}))
    flags = shown(run_all(cut).flags)
    assert [(f.code, f.drawing, f.frames) for f in flags] == [("WRONG_VARIANT", "0002", [2])]
    x, y, w, h = flags[0].bbox
    assert 12 <= x and x + w <= 52 and 12 <= y and y + h <= 52 and w > 20 and h > 20
    assert "A_0002" in flags[0].message_en


def test_one_region_in_another_variants_colour_is_an_ordinary_wrong_colour(tmp_path: Path) -> None:
    root = made(tmp_path, "night", "night")
    paint = np.asarray(Image.open(root / "paint" / "A_0002.png").convert("RGBA")).copy()
    fill(paint, RIGHT, SUNSET["shirt"]["normal"])  # the shirt only, in sunset red: the skin stays night
    Image.fromarray(paint, "RGBA").save(root / "paint" / "A_0002.png")
    cut = load_cut(root)
    assert VariantCheck().run(cut) == []
    flags = [f for f in PaletteCheck().run(cut) if f.confidence >= 0.6]
    assert [(f.code, f.drawing) for f in flags] == [("WRONG_COLOR", "0002")]


def test_a_colour_that_exists_in_no_variant_is_still_wrong_colour(tmp_path: Path) -> None:
    root = made(tmp_path, "night", "night")
    paint = np.asarray(Image.open(root / "paint" / "A_0001.png").convert("RGBA")).copy()
    fill(paint, LEFT, (10, 200, 10))
    Image.fromarray(paint, "RGBA").save(root / "paint" / "A_0001.png")
    cut = load_cut(root)
    assert VariantCheck().run(cut) == [] and [f.code for f in PaletteCheck().run(cut) if f.confidence >= 0.6] == ["WRONG_COLOR"]


def test_colours_two_variants_share_do_not_make_a_wrong_variant(tmp_path: Path) -> None:
    """Night keeps the base skin; only the shirt differs. A base-painted drawing in a night cut is judged on the shirt alone."""
    variants = {"night": {"shirt": {"normal": (40, 60, 160), "shadow": (20, 30, 110)}}}
    src = hand_cut(tmp_path, "src_s")
    ok = load_cut(add_variants(src, tmp_path / "ok", variants, declared="night", painted="night"))
    assert shown(run_all(ok).flags) == []
    wrong = load_cut(add_variants(src, tmp_path / "wrong", variants, declared="night", painted=None))
    flags = shown(run_all(wrong).flags)
    assert [f.code for f in flags] == ["WRONG_VARIANT"]


def test_a_cut_with_no_declared_variant_is_not_judged_for_one(tmp_path: Path) -> None:
    cut = load_cut(made(tmp_path, None, "night"))  # painted night, nothing says it should be anything else
    assert VariantCheck().run(cut) == []


def test_variant_check_is_registered_and_silent_without_variants(tmp_path: Path) -> None:
    assert VariantCheck in ALL_CHECKS
    assert VariantCheck().run(load_cut(hand_cut(tmp_path))) == []


# ---- the synthetic cut

def test_clean_synthetic_cut_in_each_variant_has_no_flag_at_0_6(tmp_path: Path) -> None:
    """The required test: a clean generated cut, repainted in a variant and declared as it, raises nothing; the base cut with variants added too."""
    clean = generate_cut(tmp_path / "clean", GenerateParams(seed=4, width=480, height=270, drawings=4))
    pal = json.loads((clean / "palette.json").read_text())
    names = [p["name"] for p in pal["parts"]]
    variants = {
        "night": {n: {"normal": tuple(max(0, c - 90) for c in p["normal"]), "shadow": tuple(max(0, c - 110) for c in (p["shadow"] or p["normal"]))}
                  for n, p in zip(names, pal["parts"]) if n in ("skin", "hair", "shirt")},
    }
    base = load_cut(add_variants(clean, tmp_path / "base", variants, declared="default"))
    assert shown(run_all(base).flags) == []
    night = load_cut(add_variants(clean, tmp_path / "night", variants, declared="night", painted="night"))
    assert shown(run_all(night).flags) == []
    wrong = load_cut(add_variants(clean, tmp_path / "wrong", variants, declared="night", painted=None))
    got = shown(run_all(wrong).flags)
    assert got and {f.code for f in got} == {"WRONG_VARIANT"}
    assert {f.layer for f in got} <= {"A", "B"}


def test_the_report_and_closeups_render_for_a_boxed_and_a_boxless_wrong_variant(tmp_path: Path) -> None:
    from animecheck.report.html import write_html

    one = load_cut(made(tmp_path, "night", {("A", "0001"): "night", ("A", "0002"): "sunset", ("A", "0003"): "night"}, name="one"))
    many = load_cut(made(tmp_path, "night", None, name="many"))
    for cut, boxed in ((one, True), (many, False)):
        report = run_all(cut)
        flags = [f for f in report.flags if f.code == "WRONG_VARIANT"]
        assert len(flags) == 1 and (flags[0].bbox is not None) is boxed
        html = write_html(tmp_path / f"r_{boxed}.html", cut, report).read_text(encoding="utf-8")
        assert "色変え違い" in html and "night" in html
