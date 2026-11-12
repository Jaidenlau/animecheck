"""Effect, camera and background layers are not checked as paint (SPEC 4), and the report says so."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from markupsafe import escape

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.layers import match_skip
from animecheck.report.html import render_html
from animecheck.report.json_out import report_to_json
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors
from tests.fixtures.builder import PALETTE, clean_line, clean_paint, fill, write_png

DIRTY_COLOUR = (123, 77, 201)  # in no palette


def dirty_line():  # type: ignore[no-untyped-def]
    return fill(clean_line(), (3, 3, 7, 7), (20, 15, 15))  # a speck far from the art: DUST


def dirty_paint():  # type: ignore[no-untyped-def]
    return fill(clean_paint(), (16, 16, 29, 47), DIRTY_COLOUR)  # a whole cell in a colour that is not in the colour model


def two_layer_cut(root: Path, names: dict[str, str] | None = None, **meta) -> Path:  # type: ignore[no-untyped-def]
    """Layers A and B carry the SAME dirty pixels (a speck and a wrong colour)."""
    for letter in "AB":
        write_png(root / "line" / f"{letter}_0001.png", dirty_line())
        write_png(root / "paint" / f"{letter}_0001.png", dirty_paint())
    (root / "timesheet.csv").write_text("frame,A,B\n1,0001,0001\n", encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE, ensure_ascii=False), encoding="utf-8")
    cut = {"cut_id": "t", "width": 64, "height": 64, "fps": 24, "layers": ["A", "B"], "shadow_on_paint_layer": True, **meta}
    if names is not None:
        cut["layer_names"] = names
    (root / "cut.json").write_text(json.dumps(cut, ensure_ascii=False), encoding="utf-8")
    return root


def flags_of(root: Path):  # type: ignore[no-untyped-def]
    return run_all(load_cut(root)).flags


# ---------------------------------------------------------------- the three things asked for

def test_an_effect_layer_with_dust_and_wrong_colours_gives_zero_flags(tmp_path: Path) -> None:
    root = two_layer_cut(tmp_path / "c", {"A": "原画", "B": "特効"})
    flags = flags_of(root)
    assert [f for f in flags if f.layer == "B"] == [], "nothing on the effect layer is checked as paint"
    only_effect = tmp_path / "e"
    (only_effect / "line").mkdir(parents=True)
    write_png(only_effect / "line" / "A_0001.png", dirty_line())
    (only_effect / "paint").mkdir()
    write_png(only_effect / "paint" / "A_0001.png", dirty_paint())
    (only_effect / "timesheet.csv").write_text("frame,A\n1,0001\n", encoding="utf-8")
    (only_effect / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (only_effect / "cut.json").write_text(json.dumps({"cut_id": "e", "width": 64, "height": 64, "fps": 24, "layers": ["A"],
                                                       "shadow_on_paint_layer": True, "layer_names": {"A": "エフェクト"}}), encoding="utf-8")
    assert flags_of(only_effect) == []


def test_the_same_pixels_on_a_normal_layer_are_still_flagged(tmp_path: Path) -> None:
    root = two_layer_cut(tmp_path / "c", {"A": "原画", "B": "特効"})
    codes_a = {f.code for f in flags_of(root) if f.layer == "A"}
    assert {"WRONG_COLOR", "DUST"} <= codes_a, "the normal layer keeps all its findings"
    # and with no skipped layer the very same pixels are flagged on B as well
    normal = two_layer_cut(tmp_path / "n", {"A": "原画", "B": "動画"})
    by_layer = {la: {f.code for f in flags_of(normal) if f.layer == la} for la in "AB"}
    assert by_layer["A"] == by_layer["B"] and {"WRONG_COLOR", "DUST"} <= by_layer["B"]


def test_the_report_lists_the_skipped_layer_with_the_reason_in_both_languages(tmp_path: Path) -> None:
    root = two_layer_cut(tmp_path / "c", {"A": "原画", "B": "特効"})
    cut = load_cut(root)
    report = run_all(cut)
    (skipped,) = report.skipped_layers
    assert (skipped.layer, skipped.name, skipped.pattern, skipped.source) == ("B", "特効", "特効", "cut")
    assert "特効" in skipped.reason_ja and "検査は行っていません" in skipped.reason_ja
    assert "'特効'" in skipped.reason_en and "not run" in skipped.reason_en and "numbering is still checked" in skipped.reason_en
    page = render_html(cut, report)
    assert 'id="skipped"' in page and "未検査レイヤー" in page and "Not checked" in page
    assert str(escape(skipped.reason_ja)) in page and str(escape(skipped.reason_en)) in page and "B · 特効" in page  # the page is autoescaped
    saved = json.loads(report_to_json(report))
    assert saved["skipped_layers"][0]["layer"] == "B" and saved["skipped_layers"][0]["reason_en"] == skipped.reason_en


def test_nothing_is_listed_when_nothing_is_skipped(tmp_path: Path) -> None:
    cut = load_cut(two_layer_cut(tmp_path / "c", {"A": "原画", "B": "動画"}))
    report = run_all(cut)
    assert report.skipped_layers == [] and 'id="skipped"' not in render_html(cut, report)


# ---------------------------------------------------------------- which names match

@pytest.mark.parametrize("name", ["特効", "エフェクト", "effect", "fx", "撮影", "撮影処理", "BG", "背景",  # the default list itself
                                  "EFFECT", "Fx", "bg", "ＢＧ", "ｆｘ",  # case and full-width letters
                                  "BG01", "fx2", "特効01", "エフェクト_雲", "A_BG", "bg-layer", "effect layer", "背景BG", "撮影処理_2"])
def test_names_on_the_default_list_are_skipped(name: str) -> None:
    assert match_skip(name, config.SKIP_LAYER_NAMES) is not None, name


@pytest.mark.parametrize("name", ["A", "B", "原画", "動画", "セル", "background", "subgroup", "fxcloud", "effects", "lineart", "BGM", ""])
def test_other_names_are_checked(name: str) -> None:
    assert match_skip(name, config.SKIP_LAYER_NAMES) is None, name


def test_the_default_list_is_the_one_asked_for() -> None:
    assert config.SKIP_LAYER_NAMES == ("特効", "エフェクト", "effect", "fx", "撮影", "撮影処理", "BG", "背景")


def test_the_entry_that_matched_is_reported() -> None:
    assert match_skip("A_BG", config.SKIP_LAYER_NAMES) == "BG" and match_skip("撮影処理", config.SKIP_LAYER_NAMES) == "撮影"
    assert match_skip("cloud", ["", "  ", "Cloud"]) == "Cloud", "empty entries match nothing"


# ---------------------------------------------------------------- where the list comes from

def test_cut_json_can_replace_the_list(tmp_path: Path) -> None:
    custom = two_layer_cut(tmp_path / "a", {"A": "原画", "B": "雲"}, skip_layers=["雲"])
    assert [f for f in flags_of(custom) if f.layer == "B"] == [] and load_cut(custom).skipped["B"].pattern == "雲"
    # the default entry no longer applies once the studio gives its own list
    replaced = two_layer_cut(tmp_path / "b", {"A": "原画", "B": "特効"}, skip_layers=["雲"])
    assert load_cut(replaced).skipped == {} and {f.code for f in flags_of(replaced) if f.layer == "B"} >= {"WRONG_COLOR", "DUST"}
    nothing = two_layer_cut(tmp_path / "c", {"A": "原画", "B": "特効"}, skip_layers=[])
    assert load_cut(nothing).skipped == {}, "an empty list skips nothing"


def test_a_studio_profile_beside_cut_json_supplies_the_list_and_cut_json_wins(tmp_path: Path) -> None:
    root = two_layer_cut(tmp_path / "a", {"A": "原画", "B": "雲"})
    (root / "studio_profile.json").write_text(json.dumps({"studio": "x", "rules": [], "skip_layers": ["雲"]}, ensure_ascii=False), encoding="utf-8")
    assert list(load_cut(root).skipped) == ["B"]
    both = two_layer_cut(tmp_path / "b", {"A": "原画", "B": "雲"}, skip_layers=["別"])
    shutil.copy(root / "studio_profile.json", both / "studio_profile.json")
    assert load_cut(both).skipped == {}, "cut.json's own list beats the profile beside it"


def test_a_broken_studio_profile_is_an_error_not_a_silent_default(tmp_path: Path) -> None:
    root = two_layer_cut(tmp_path / "a", {"B": "特効"})
    (root / "studio_profile.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(CutFormatError, match="studio_profile.json"):
        load_cut(root)
    (root / "studio_profile.json").write_text(json.dumps({"skip_layers": "特効"}), encoding="utf-8")
    with pytest.raises(CutFormatError, match="list of names"):
        load_cut(root)


def test_a_layer_without_a_name_is_known_by_its_letter(tmp_path: Path) -> None:
    assert load_cut(two_layer_cut(tmp_path / "a")).skipped == {}
    named = load_cut(two_layer_cut(tmp_path / "b", {"B": "fx"}))
    assert list(named.skipped) == ["B"]


# ---------------------------------------------------------------- what is still checked

def test_numbering_is_still_checked_on_a_skipped_layer(tmp_path: Path) -> None:
    root = two_layer_cut(tmp_path / "c", {"A": "原画", "B": "特効"})
    for kind in ("line", "paint"):
        (root / kind / "B_0001.png").unlink()  # the sheet still refers to B_0001
    flags = flags_of(root)
    assert any(f.code == "FRAME_ORDER" and f.layer == "B" and "not found" in f.message_en for f in flags)
    assert [f for f in flags if f.layer == "B" and f.code != "FRAME_ORDER"] == []


def test_identical_drawings_on_a_skipped_layer_are_not_called_a_wrong_export(tmp_path: Path) -> None:
    def with_two_identical(names: dict[str, str]) -> Path:
        root = two_layer_cut(tmp_path / ("x" if "特効" in names.values() else "y"), names)
        for kind in ("line", "paint"):
            for letter in "AB":
                shutil.copy(root / kind / f"{letter}_0001.png", root / kind / f"{letter}_0002.png")
        (root / "timesheet.csv").write_text("frame,A,B\n1,0001,0001\n2,0002,0002\n", encoding="utf-8")
        return root

    skipped = flags_of(with_two_identical({"A": "原画", "B": "特効"}))
    assert not any(f.layer == "B" and "identical" in f.message_en for f in skipped)
    assert any(f.layer == "A" and "identical" in f.message_en for f in skipped), "the normal layer still gets the 7.6 rule"


def test_every_pixel_check_skips_the_layer_on_a_full_cut_with_injected_errors(tmp_path: Path) -> None:
    """Palette, missed paint, dust, line gaps, wrong layer, trace, flicker and registration: none reports on layer A once it is an effect layer."""
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=14, presets=["hard"], width=640, height=360, drawings=12))
    broken = tmp_path / "b"
    inject_errors(clean, broken, n_errors=24, seed=4)
    before = {f.code for f in flags_of(broken) if f.layer == "A"}
    assert before - {"FRAME_ORDER"}, "layer A must have pixel findings for the comparison to mean anything"
    meta = json.loads((broken / "cut.json").read_text(encoding="utf-8"))
    meta["layer_names"] = {"A": "特効"}
    (broken / "cut.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    flags = flags_of(broken)
    assert {f.code for f in flags if f.layer == "A"} <= {"FRAME_ORDER"}, "only numbering findings may remain on a skipped layer"
    assert {f.layer for f in flags} - {"A"}, "the other layers are still checked"


def test_the_check_command_names_the_layers_it_did_not_check(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from animecheck.cli import app

    root = two_layer_cut(tmp_path / "c", {"A": "原画", "B": "特効"})
    res = CliRunner().invoke(app, ["check", str(root), "--out", str(tmp_path / "r.html")])
    assert res.exit_code == 0, res.output
    assert "未検査レイヤー" in res.output and "B 特効" in res.output
    plain = CliRunner().invoke(app, ["check", str(two_layer_cut(tmp_path / "p", {"B": "動画"})), "--out", str(tmp_path / "p.html")])
    assert "未検査レイヤー" not in plain.output
