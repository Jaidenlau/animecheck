"""Step 24: SEMI_TRANSPARENT, LINE_COLOR, ALPHA_HOLE, CANVAS_SPEC, NAMING and LAYER_COUNT, each on tiny shapes drawn by hand, plus the
injector that the eval uses."""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

from animecheck import config
from animecheck.checks.alpha_checks import AlphaHoleCheck, SemiTransparentCheck
from animecheck.checks.layer_count import LayerCountCheck
from animecheck.checks.line_color import LineColorCheck
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.checks.studio_spec import CanvasSpecCheck, NamingCheck, png_facts
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject_extra import EXTRA_CODES, add_studio_profile, inject_extra
from tests.fixtures.builder import LINE, PALETTE, SKIN, fill, write_png

W, H = 640, 360
RED = (255, 0, 0)
VIOLET = (150, 40, 200)


def blank() -> np.ndarray:
    return np.zeros((H, W, 4), np.uint8)


def cut_of(root: Path, drawings: list[tuple[np.ndarray, np.ndarray | None]], palette: dict | None = None, profile: dict | None = None, layers: str = "A") -> Path:
    for i, (line, paint) in enumerate(drawings, start=1):
        write_png(root / "line" / f"A_{i:04d}.png", line)
        if paint is not None:
            write_png(root / "paint" / f"A_{i:04d}.png", paint)
    (root / "timesheet.csv").write_text("frame,A\n" + "".join(f"{i},{i:04d}\n" for i in range(1, len(drawings) + 1)), encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(palette or PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "c", "width": W, "height": H, "fps": 24, "layers": list(layers)}), encoding="utf-8")
    if profile is not None:
        (root / "studio_profile.json").write_text(json.dumps(profile), encoding="utf-8")
    return root


def cell_with_outline() -> tuple[np.ndarray, np.ndarray]:
    line, paint = blank(), blank()
    fill(paint, (100, 100, 220, 220), SKIN)
    for box in ((98, 98, 222, 100), (98, 220, 222, 222), (98, 100, 100, 220), (220, 100, 222, 220)):
        fill(line, box, LINE)
    return line, paint


def shown(flags) -> list:  # type: ignore[no-untyped-def]
    return [f for f in flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]


def test_the_six_codes_are_registered_and_have_both_languages() -> None:
    names = {c.__name__ for c in ALL_CHECKS}
    assert {"SemiTransparentCheck", "LineColorCheck", "AlphaHoleCheck", "CanvasSpecCheck", "NamingCheck", "LayerCountCheck"} <= names
    for code in EXTRA_CODES:
        assert config.CODE_LABELS["ja"][code] and config.CODE_LABELS["en"][code] and config.CODE_MESSAGES["ja"][code] and config.CODE_MESSAGES["en"][code]
        assert code in config.CODES


# -- SEMI_TRANSPARENT -----------------------------------------------------------------------------------------

def test_a_flat_half_opaque_patch_in_solid_paint_is_flagged_and_a_ramp_or_a_rim_is_not(tmp_path: Path) -> None:
    line, paint = cell_with_outline()
    paint[140:170, 140:170, 3] = 128  # a half-opacity patch inside the cell
    flags = shown(SemiTransparentCheck().run(load_cut(cut_of(tmp_path / "flat", [(line, paint)]))))
    assert [f.bbox[:2] for f in flags] == [(140, 140)] and "50%" in flags[0].message_en
    line, paint = cell_with_outline()
    paint[130:190, 130:190, 3] = np.tile(np.linspace(255, 40, 60).astype(np.uint8), (60, 1))  # an airbrush ramp
    assert shown(SemiTransparentCheck().run(load_cut(cut_of(tmp_path / "ramp", [(line, paint)])))) == []
    line, paint = cell_with_outline()
    paint[100:103, 100:220, 3] = 128  # the soft rim of the shape (3 px), touching clear paper
    assert shown(SemiTransparentCheck().run(load_cut(cut_of(tmp_path / "rim", [(line, paint)])))) == []


# -- LINE_COLOR -----------------------------------------------------------------------------------------------

def test_a_line_in_a_colour_the_palette_does_not_allow_is_flagged_unless_declared_or_a_trace_colour(tmp_path: Path) -> None:
    line, paint = cell_with_outline()
    fill(line, (300, 150, 340, 154), VIOLET)
    assert [f.bbox[:2] for f in shown(LineColorCheck().run(load_cut(cut_of(tmp_path / "off", [(line, paint)]))))] == [(300, 150)]
    declared = {**PALETTE, "line_colors": [[150, 40, 200]]}
    assert shown(LineColorCheck().run(load_cut(cut_of(tmp_path / "ok", [(line, paint)], palette=declared)))) == []
    line, paint = cell_with_outline()
    fill(line, (300, 150, 340, 154), RED)  # a leftover guide line is TRACE_LEFT's finding, not this one's
    assert shown(LineColorCheck().run(load_cut(cut_of(tmp_path / "trace", [(line, paint)])))) == []


# -- ALPHA_HOLE -----------------------------------------------------------------------------------------------

def test_a_pinhole_in_solid_paint_and_a_paint_island_are_flagged_and_normal_art_is_not(tmp_path: Path) -> None:
    line, paint = blank(), blank()
    fill(paint, (100, 100, 220, 220), SKIN)  # a big painted area with no outline near its middle
    fill(line, (100, 99, 220, 100), LINE)
    paint[150:154, 150:154] = 0  # a 4 x 4 pinhole
    flags = shown(AlphaHoleCheck().run(load_cut(cut_of(tmp_path / "pin", [(line, paint)]))))
    assert [f.bbox[:2] for f in flags] == [(150, 150)]
    line, paint = cell_with_outline()
    fill(paint, (400, 250, 440, 290), SKIN)  # a 40 x 40 island far from any line
    flags = shown(AlphaHoleCheck().run(load_cut(cut_of(tmp_path / "island", [(line, paint)]))))
    assert [f.bbox[:2] for f in flags] == [(400, 250)]
    line, paint = cell_with_outline()
    assert shown(AlphaHoleCheck().run(load_cut(cut_of(tmp_path / "normal", [(line, paint)])))) == []
    line, paint = cell_with_outline()
    paint[150:160, 150:160] = 0  # 100 px unpainted: MISSED_PAINT's, not a pinhole
    assert shown(AlphaHoleCheck().run(load_cut(cut_of(tmp_path / "big", [(line, paint)])))) == []


# -- CANVAS_SPEC ----------------------------------------------------------------------------------------------

def png16(path: Path) -> None:
    raw = b"".join(b"\x00" + b"\x00" * (4 * 2 * 4) for _ in range(4))  # 4 x 4 RGBA, 16 bits per channel
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 16, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_png_facts_reads_size_bit_depth_and_dpi(tmp_path: Path) -> None:
    png16(tmp_path / "a.png")
    assert png_facts(tmp_path / "a.png") == (4, 4, 16, None)
    Image.new("RGBA", (5, 3)).save(tmp_path / "b.png", dpi=(300, 300))
    w, h, depth, dpi = png_facts(tmp_path / "b.png")  # type: ignore[misc]
    assert (w, h, depth) == (5, 3, 8) and abs(dpi - 300) < 0.01
    (tmp_path / "c.png").write_bytes(b"not a png")
    assert png_facts(tmp_path / "c.png") is None


def test_canvas_spec_flags_a_size_a_depth_and_a_dpi_that_differ_from_the_spec(tmp_path: Path) -> None:
    line, paint = cell_with_outline()
    spec = {"canvas": {"width": W, "height": H, "dpi": 300, "bit_depth": 8}}
    root = cut_of(tmp_path / "c", [(line, paint), (line, paint)], profile=spec)
    flags = CanvasSpecCheck().run(load_cut(root))
    assert {f.drawing for f in flags} == {"0001", "0002"} and all("dpi" in f.message_en for f in flags), "the files carry no dpi tag"
    for p in sorted((root / "line").glob("*.png")) + sorted((root / "paint").glob("*.png")):
        Image.open(p).save(p, dpi=(300, 300))
    assert CanvasSpecCheck().run(load_cut(root)) == []
    Image.open(root / "paint" / "A_0002.png").crop((0, 0, W - 6, H)).save(root / "paint" / "A_0002.png", dpi=(300, 300))
    flags = CanvasSpecCheck().run(load_cut(root))
    assert [(f.drawing, "634x360" in f.message_en) for f in flags] == [("0002", True)]
    spec16 = {"canvas": {"bit_depth": 16}}
    flags = CanvasSpecCheck().run(load_cut(cut_of(tmp_path / "d", [(line, paint)], profile=spec16)))
    assert flags and "8-bit" in flags[0].message_en


def test_a_cut_without_a_spec_is_judged_against_its_own_canvas_and_the_other_checks_survive_an_odd_sized_file(tmp_path: Path) -> None:
    line, paint = cell_with_outline()
    root = cut_of(tmp_path / "c", [(line, paint), (line, paint)])
    assert CanvasSpecCheck().run(load_cut(root)) == []
    Image.open(root / "paint" / "A_0001.png").crop((0, 0, 600, H)).save(root / "paint" / "A_0001.png")
    cut = load_cut(root)
    assert [f.drawing for f in CanvasSpecCheck().run(cut)] == ["0001"]
    run_all(cut)  # every other check still runs on the odd file


# -- NAMING ---------------------------------------------------------------------------------------------------

def test_naming_needs_a_studio_profile_and_flags_stray_files_and_layer_names(tmp_path: Path) -> None:
    line, paint = cell_with_outline()
    root = cut_of(tmp_path / "c", [(line, paint)])
    (root / "paint" / "A_0001_copy.png").write_bytes((root / "paint" / "A_0001.png").read_bytes())
    assert NamingCheck().run(load_cut(root)) == [], "no studio profile, no rule to break"
    (root / "studio_profile.json").write_text(json.dumps({"naming": {"layer_pattern": "^[A-Z]$"}}), encoding="utf-8")
    flags = NamingCheck().run(load_cut(root))
    assert [(f.layer, f.drawing) for f in flags] == [("A", "0001")] and "A_0001_copy.png" in flags[0].message_en
    meta = json.loads((root / "cut.json").read_text(encoding="utf-8"))
    meta["layer_names"] = {"A": "cel one"}
    (root / "cut.json").write_text(json.dumps(meta), encoding="utf-8")
    assert {(f.layer, f.drawing) for f in NamingCheck().run(load_cut(root))} == {("A", "0001"), ("A", "")}


# -- LAYER_COUNT ----------------------------------------------------------------------------------------------

def test_layer_count_compares_the_cut_the_sheet_and_the_files(tmp_path: Path) -> None:
    line, paint = cell_with_outline()
    root = cut_of(tmp_path / "ok", [(line, paint)])
    assert LayerCountCheck().run(load_cut(root)) == []
    root2 = cut_of(tmp_path / "noskel", [(line, paint)], layers="AB")
    (root2 / "timesheet.csv").write_text("frame,A,B\n1,0001,0001\n", encoding="utf-8")  # a sheet column B with no files
    assert [(f.layer, "no drawing file" in f.message_en) for f in LayerCountCheck().run(load_cut(root2))] == [("B", True)]
    root3 = cut_of(tmp_path / "nocol", [(line, paint)], layers="AB")
    write_png(root3 / "line" / "B_0001.png", line)
    write_png(root3 / "paint" / "B_0001.png", paint)
    assert [(f.layer, "no column" in f.message_en) for f in LayerCountCheck().run(load_cut(root3))] == [("B", True)]


# -- the injector the eval uses -------------------------------------------------------------------------------

def test_the_injector_places_every_new_code_and_the_checks_find_each(tmp_path: Path) -> None:
    src = generate_cut(tmp_path / "src", GenerateParams(seed=3, width=960, height=540, drawings=8, presets=["plain"]))
    add_studio_profile(src)
    assert [f for f in run_all(load_cut(src)).flags if f.code in EXTRA_CODES and f.confidence >= config.REPORT_MIN_CONFIDENCE] == [], "a clean cut with a matching profile is clean"
    truth = inject_extra(src, tmp_path / "broken", n_per_code=1)
    assert sorted(e.code for e in truth.errors) == sorted(EXTRA_CODES)
    flags = shown(run_all(load_cut(tmp_path / "broken")).flags)
    for e in truth.errors:
        assert any(f.code == e.code and f.layer == e.layer and f.drawing == e.drawing for f in flags), (e.code, e.note)
