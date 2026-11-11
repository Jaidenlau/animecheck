"""PSD adapter, tested on hand-written PSDs (tests/fixtures/psd_builder.py). No real studio PSD was available."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("psd_tools")

from animecheck.checks.runner import run_all  # noqa: E402
from animecheck.io.adapters import psd as adapter  # noqa: E402
from animecheck.io.adapters.psd import (  # noqa: E402
    PsdImportError,
    StudioProfile,
    convert_psds,
    drawing_files,
    load_profile,
    read_psd,
    write_drawing,
)
from animecheck.io.cut_folder import load_cut, read_rgba  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from tests.fixtures.psd_builder import BLEND_MULTIPLY, G, L, build_psd, rect  # noqa: E402

W, H = 120, 90
LINE, SKIN, SHADOW, HILITE = (20, 15, 15), (255, 220, 190), (230, 180, 150), (250, 245, 235)
EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "studio_profile.json"

PROFILE = StudioProfile(
    rules=[
        {"match": "^(線|line)$", "kind": "line"},
        {"match": "^(塗り|paint)$", "kind": "paint"},
        {"match": "^(影|shadow)$", "kind": "shadow"},
        {"match": "^(ハイライト|highlight)$", "kind": "highlight"},
    ],
    ignore=["^(背景|memo)$"],
)
GROUP_PROFILE = StudioProfile(
    file_pattern=r"^(?P<number>\d{1,4})$",
    match_on="path",
    rules=[
        {"match": r"^(?P<cel>[A-Z])/線$", "kind": "line"},
        {"match": r"^(?P<cel>[A-Z])/塗り$", "kind": "paint"},
    ],
)


def save(tmp: Path, name: str, items: list, **kw) -> Path:  # type: ignore[no-untyped-def]
    path = tmp / name
    path.write_bytes(build_psd(W, H, items, **kw))
    return path


def basic_items() -> list:
    return [
        L("背景", rect(W, H, (0, 0, W, H), (255, 255, 255))),
        L("ハイライト", rect(W, H, (20, 20, 30, 30), HILITE)),
        L("影", rect(W, H, (30, 30, 58, 58), SHADOW)),
        L("塗り", rect(W, H, (12, 12, 58, 58), SKIN)),
        L("線", rect(W, H, (10, 10, 60, 60), LINE)),
    ]


def colours(arr: np.ndarray) -> set[tuple[int, int, int, int]]:
    return {tuple(int(v) for v in c) for c in np.unique(arr[arr[..., 3] > 0].reshape(-1, 4), axis=0)}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- reading

def test_a_drawing_is_mapped_by_layer_name_and_file_name(tmp_path: Path) -> None:
    d = read_psd(save(tmp_path, "a_1.psd", basic_items()), PROFILE)
    assert (d.number, d.size, sorted(d.planes)) == ("0001", (W, H), ["A"])
    assert sorted(d.planes["A"]) == ["highlight", "line", "paint", "shadow"]
    assert d.planes["A"]["paint"].shape == (H, W, 4)
    assert colours(d.planes["A"]["paint"]) == {(*SKIN, 255)} and colours(d.planes["A"]["line"]) == {(*LINE, 255)}
    assert d.planes["A"]["paint"][12:58, 12:58, 3].min() == 255 and d.planes["A"]["paint"][0, 0, 3] == 0
    assert any("背景" in n and "ignored" in n for n in d.notes)


def test_the_example_profile_works_with_japanese_and_english_names(tmp_path: Path) -> None:
    profile = load_profile(EXAMPLE)
    items = [L("lineart", rect(W, H, (10, 10, 60, 60), LINE)), L("ぬり", rect(W, H, (12, 12, 58, 58), SKIN)),
             L("Shadow", rect(W, H, (30, 30, 58, 58), SHADOW)), L("メモ", rect(W, H, (0, 0, 4, 4), (1, 2, 3)))]
    d = read_psd(save(tmp_path, "B-0012.psd", items), profile)
    assert (d.number, sorted(d.planes), sorted(d.planes["B"])) == ("0012", ["B"], ["line", "paint", "shadow"])


def test_cel_letters_can_come_from_group_names(tmp_path: Path) -> None:
    items = [
        G("B", [L("線", rect(W, H, (70, 10, 110, 50), LINE)), L("塗り", rect(W, H, (72, 12, 108, 48), (200, 40, 40)))]),
        G("A", [L("線", rect(W, H, (10, 10, 60, 60), LINE)), L("塗り", rect(W, H, (12, 12, 58, 58), SKIN))]),
    ]
    d = read_psd(save(tmp_path, "0007.psd", items), GROUP_PROFILE)
    assert d.number == "0007" and sorted(d.planes) == ["A", "B"]
    assert colours(d.planes["A"]["paint"]) == {(*SKIN, 255)} and colours(d.planes["B"]["paint"]) == {(200, 40, 40, 255)}


def test_hidden_layers_and_hidden_groups_are_skipped_unless_asked(tmp_path: Path) -> None:
    items = [G("x", [L("影", rect(W, H, (30, 30, 58, 58), SHADOW))], visible=False),
             L("塗り", rect(W, H, (12, 12, 58, 58), SKIN), visible=False), L("線", rect(W, H, (10, 10, 60, 60), LINE))]
    path = save(tmp_path, "A_0001.psd", items)
    d = read_psd(path, PROFILE)
    assert sorted(d.planes["A"]) == ["line"] and sum("hidden" in n for n in d.notes) == 2
    shown = read_psd(path, PROFILE.model_copy(update={"skip_hidden": False}))
    assert sorted(shown.planes["A"]) == ["line", "paint", "shadow"]


def test_unmatched_layers_are_skipped_and_listed(tmp_path: Path) -> None:
    items = [L("sketch 3", rect(W, H, (0, 0, 20, 20), (9, 9, 9))), L("線", rect(W, H, (10, 10, 60, 60), LINE))]
    d = read_psd(save(tmp_path, "A_0001.psd", items), PROFILE)
    assert sorted(d.planes["A"]) == ["line"]
    assert any("'sketch 3'" in n and "matches no rule" in n for n in d.notes)
    assert any("no paint layer found" in n for n in d.notes)


def test_opacity_and_blend_mode_are_reported_and_pixels_stay_raw(tmp_path: Path) -> None:
    items = [L("影", rect(W, H, (30, 30, 58, 58), SHADOW), opacity=128, blend=BLEND_MULTIPLY), L("線", rect(W, H, (10, 10, 60, 60), LINE))]
    d = read_psd(save(tmp_path, "A_0001.psd", items), PROFILE)
    assert colours(d.planes["A"]["shadow"]) == {(*SHADOW, 255)}  # exact RGB, not dimmed or multiplied
    assert any("opacity 128/255 not applied" in n for n in d.notes) and any("blend mode" in n for n in d.notes)


def test_layers_of_one_kind_are_merged_bottom_to_top(tmp_path: Path) -> None:
    lower, upper = (255, 0, 0), (0, 255, 0)
    items = [L("塗り", rect(W, H, (30, 30, 70, 70), upper)), L("paint", rect(W, H, (10, 10, 50, 50), lower)), L("線", rect(W, H, (5, 5, 6, 6), LINE))]
    d = read_psd(save(tmp_path, "A_0001.psd", items), PROFILE)
    paint = d.planes["A"]["paint"]
    assert tuple(paint[20, 20]) == (*lower, 255) and tuple(paint[60, 60]) == (*upper, 255)
    assert tuple(paint[40, 40]) == (*upper, 255), "the layer higher in the stack wins where they overlap"
    assert any("2 layers merged" in n for n in d.notes)


def test_a_layer_that_reaches_outside_the_canvas_is_clipped() -> None:
    from PIL import Image as PI

    class Fake:
        offset = (-5, -3)

        def topil(self, **kw):  # type: ignore[no-untyped-def]
            im = PI.new("RGBA", (20, 10), (9, 8, 7, 255))
            return im

    out = adapter._place(Fake(), 30, 20)
    assert out is not None and tuple(out[0, 0]) == (9, 8, 7, 255)
    assert (out[..., 3] > 0).sum() == 15 * 7 and out[7, 15, 3] == 0 and out[6, 14, 3] == 255


def test_non_pixel_layers_are_skipped_with_a_note(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        name, kind, visible = "title", "type", True

        def is_group(self) -> bool:
            return False

    real = adapter._walk
    monkeypatch.setattr(adapter, "_walk", lambda parent, path, hidden: iter([(Fake(), [], False), *real(parent, path, hidden)]))
    d = read_psd(save(tmp_path, "A_0001.psd", basic_items()), PROFILE)
    assert any("'title'" in n and "type layer, not read" in n for n in d.notes)


# ---------------------------------------------------------------- refusals

def test_nothing_mapped_is_an_error_not_an_empty_drawing(tmp_path: Path) -> None:
    with pytest.raises(PsdImportError, match="no layer matched"):
        read_psd(save(tmp_path, "A_0001.psd", [L("sketch", rect(W, H, (0, 0, 9, 9), (1, 1, 1)))]), PROFILE)


def test_a_cel_letter_must_come_from_somewhere(tmp_path: Path) -> None:
    with pytest.raises(PsdImportError, match="which cel layer"):
        read_psd(save(tmp_path, "0007.psd", [L("線", rect(W, H, (10, 10, 20, 20), LINE))]),
                 StudioProfile(file_pattern=r"^(?P<number>\d+)$", rules=[{"match": "線", "kind": "line"}]))


@pytest.mark.parametrize("name", ["drawing.psd", "AB_0001.psd", "A_x.psd"])
def test_file_names_must_match_the_profile(tmp_path: Path, name: str) -> None:
    with pytest.raises(PsdImportError, match="file_pattern"):
        read_psd(save(tmp_path, name, basic_items()), PROFILE)


def test_drawing_numbers_must_fit_four_digits(tmp_path: Path) -> None:
    with pytest.raises(PsdImportError, match="four digits"):
        read_psd(save(tmp_path, "A_12345.psd", basic_items()), StudioProfile(file_pattern=r"^(?P<cel>[A-Z])_(?P<number>\d+)$", rules=PROFILE.rules))


def test_only_8_bit_rgb_is_accepted(tmp_path: Path) -> None:
    from psd_tools import PSDImage

    cmyk = tmp_path / "A_0001.psd"
    PSDImage.new("CMYK", (32, 32)).save(cmyk)
    with pytest.raises(PsdImportError, match="not supported"):
        read_psd(cmyk, PROFILE)
    deep = tmp_path / "A_0002.psd"
    PSDImage.new("RGB", (32, 32), depth=16).save(deep)
    with pytest.raises(PsdImportError, match="not supported"):
        read_psd(deep, PROFILE)


def test_a_file_that_is_not_a_psd_is_a_clear_error(tmp_path: Path) -> None:
    bad = tmp_path / "A_0001.psd"
    bad.write_text("not a psd", encoding="utf-8")
    with pytest.raises(PsdImportError, match="cannot read"):
        read_psd(bad, PROFILE)
    with pytest.raises(PsdImportError, match="cannot read"):
        read_psd(tmp_path / "missing.psd", PROFILE)


def test_bad_profiles_are_refused_with_the_reason(tmp_path: Path) -> None:
    def profile(text: str) -> Path:
        p = tmp_path / "p.json"
        p.write_text(text, encoding="utf-8")
        return p

    for text, reason in [
        ("{", "studio profile"),
        (json.dumps({"rules": []}), "at least one rule"),
        (json.dumps({"rules": [{"match": "(", "kind": "line"}]}), "regular expression"),
        (json.dumps({"rules": [{"match": "x", "kind": "colour"}]}), "kind"),
        (json.dumps({"file_pattern": r"^(?P<cel>A)$", "rules": [{"match": "x", "kind": "line"}]}), "number"),
    ]:
        with pytest.raises(PsdImportError, match=reason):
            load_profile(profile(text))
    with pytest.raises(PsdImportError):
        load_profile(tmp_path / "nope.json")


# ---------------------------------------------------------------- writing and converting

def test_write_drawing_makes_our_folder_layout_and_never_touches_the_psd(tmp_path: Path) -> None:
    src = save(tmp_path, "A_0001.psd", basic_items())
    before = digest(src)
    d = read_psd(src, PROFILE)
    out = tmp_path / "cut"
    files = write_drawing(d, out)
    assert sorted(p.relative_to(out).as_posix() for p in files) == [
        "highlight/A_0001.png", "line/A_0001.png", "paint/A_0001.png", "shadow/A_0001.png"]
    assert np.array_equal(read_rgba(out / "paint" / "A_0001.png"), d.planes["A"]["paint"])
    assert digest(src) == before
    with pytest.raises(PsdImportError, match="refusing to overwrite"):
        write_drawing(d, out)
    assert drawing_files(d, out) == files or sorted(drawing_files(d, out)) == sorted(files)


def test_convert_checks_everything_before_writing_anything(tmp_path: Path) -> None:
    good = save(tmp_path, "A_0001.psd", basic_items())
    bad = tmp_path / "A_0002.psd"
    bad.write_bytes(build_psd(W + 10, H, basic_items()))  # a different canvas size
    out = tmp_path / "cut"
    with pytest.raises(PsdImportError, match="different canvas sizes"):
        convert_psds([good, bad], PROFILE, out)
    assert not out.exists()
    dup = tmp_path / "a-1.psd"
    shutil.copy(good, dup)
    with pytest.raises(PsdImportError, match="both drawing A_0001"):
        convert_psds([good, dup], PROFILE, out)
    assert not out.exists()
    convert_psds([good], PROFILE, out)
    with pytest.raises(PsdImportError, match="refusing to overwrite"):
        convert_psds([good], PROFILE, out)


def test_a_whole_synthetic_cut_survives_a_trip_through_psd_with_zero_flags(tmp_path: Path) -> None:
    """Wrap every drawing of a clean cut in a PSD, convert back, and run all the checks."""
    src = generate_cut(tmp_path / "cut_001", GenerateParams(seed=2, width=640, height=360, drawings=6))
    psd_dir = tmp_path / "psd"
    psd_dir.mkdir()
    names = {"line": "線", "paint": "塗り", "shadow": "影"}
    for line_png in sorted((src / "line").glob("*.png")):
        stem = line_png.stem
        items = [L(names[k], read_rgba(src / k / f"{stem}.png")) for k in ("shadow", "paint", "line")]
        (psd_dir / f"{stem}.psd").write_bytes(build_psd(640, 360, [L("背景", rect(640, 360, (0, 0, 640, 360), (255, 255, 255))), *items]))

    out = tmp_path / "converted"
    result = convert_psds(sorted(psd_dir.glob("*.psd")), PROFILE, out)
    assert result.size == (640, 360) and len(result.drawings) == 10  # 6 on layer A, 4 on layer B
    for name in ("cut.json", "palette.json", "timesheet.csv"):
        shutil.copy(src / name, out / name)

    for kind in ("line", "paint", "shadow"):
        for original in sorted((src / kind).glob("*.png")):
            a, b = read_rgba(original), read_rgba(out / kind / original.name)
            assert np.array_equal(a[..., 3], b[..., 3]), original.name
            assert np.array_equal(a[a[..., 3] > 0], b[a[..., 3] > 0]), original.name  # opaque pixels identical
    assert run_all(load_cut(out)).flags == [], "a clean cut must stay clean after the PSD round trip"
    assert any("背景" in n for n in result.notes)
