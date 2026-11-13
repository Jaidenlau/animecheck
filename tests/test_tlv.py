"""TLV adapter: the LZO1X decoder, the file layout, the TPL palette, the conversion and the command (all on hand-made files)."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.adapters import tlv
from animecheck.io.cut_folder import load_cut
from tests.tlv_writer import lzo1x_compress, pixel, write_tlv, write_tpl

END = bytes([17, 0, 0])
STYLES = [("color_0", (255, 255, 255, 0)), ("solid_line", (40, 30, 20, 255)), ("skin", (220, 150, 90, 255)), ("cloth", (80, 160, 60, 255)), ("cloth", (60, 110, 40, 255))]


# ---------------------------------------------------------------- the LZO1X decoder, one opcode family at a time

def test_decoder_handles_each_instruction_family() -> None:
    d = tlv.lzo1x_decompress
    assert d(bytes([21]) + b"abcd" + bytes([0x4C, 0]) + END, 7) == b"abcdabc"  # 3-4 byte match within 2 kB
    assert d(bytes([19]) + b"ab" + bytes([0x24, 4, 0]) + END, 8) == b"abababab"  # overlapping match: dist 2, length 6
    assert d(bytes([25]) + b"abcdefgh" + bytes([0xFD, 0]) + b"Z" + END, 17) == b"abcdefghabcdefghZ"  # 5-8 byte match + 1 trailing literal
    assert d(bytes([25]) + b"abcdefgh" + bytes([0xFD, 0]) + b"Z" + bytes([0, 1]) + END, 19) == b"abcdefghabcdefghZef"  # 2 bytes after 1-3 literals
    data = bytes(i % 251 for i in range(2100))
    assert d(bytes([0] + [0] * 8 + [42]) + data + bytes([0, 0]) + END, 2103) == data + data[51:54]  # 3 bytes from 2 to 3 kB back after a long literal run
    assert d(bytes([15]) + b"abcdefghijklmnopqr" + END, 18) == b"abcdefghijklmnopqr"  # literal run of 15 + 3
    assert d(bytes([0, 3]) + b"abcdefghijklmnopqrstu" + END, 21) == b"abcdefghijklmnopqrstu"  # extended literal run: 15 + 3 + 3


def test_decoder_round_trips_what_the_test_encoder_writes() -> None:
    rng = np.random.default_rng(1)
    pix = np.concatenate([np.full(300, 7), rng.integers(0, 2**32, 40), np.full(5, 1), np.full(2, 9), rng.integers(0, 2**32, 3)]).astype("<u4")
    raw = pix.tobytes()
    assert tlv.lzo1x_decompress(lzo1x_compress(raw), len(raw)) == raw


@pytest.mark.parametrize("stream, size", [(bytes([21]) + b"abcd", 4), (bytes([21]) + b"abcd" + END, 5), (bytes([19]) + b"ab" + bytes([0x24, 4, 0]) + END, 3),
                                          (bytes([21]) + b"abcd" + bytes([0x4C, 0xFF]) + END, 7), (b"", 4), (bytes([21]) + b"ab", 4)])
def test_decoder_refuses_damaged_streams(stream: bytes, size: int) -> None:
    with pytest.raises(ValueError):
        tlv.lzo1x_decompress(stream, size)


# ---------------------------------------------------------------- the palette

def test_tpl_gives_the_real_style_names_in_id_order(tmp_path: Path) -> None:
    styles = tlv.read_palette(write_tpl(tmp_path / "a.tpl", STYLES))
    assert [(s.id, s.name, s.rgba) for s in styles][:3] == [(0, "color_0", (255, 255, 255, 0)), (1, "solid_line", (40, 30, 20, 255)), (2, "skin", (220, 150, 90, 255))]


def test_tpl_keeps_names_with_spaces_and_marks_unknown_style_types(tmp_path: Path) -> None:
    p = tmp_path / "b.tpl"
    p.write_text('<palette name=""><styles><style pickedpos="1 2">\n _1 color 3 255 0 0 255 \n</style><style>\n weird 4 1 2 \n</style></styles></palette>', encoding="utf-8")
    a, b = tlv.read_palette(p)
    assert a.name == "_1 color" and a.rgba == (255, 0, 0, 255) and b.rgba is None


def test_a_file_that_is_not_a_palette_is_refused_in_both_languages(tmp_path: Path) -> None:
    (tmp_path / "x.tpl").write_text("hello", encoding="utf-8")
    with pytest.raises(tlv.TlvError, match="TPL") as e:
        tlv.read_palette(tmp_path / "x.tpl")
    assert e.value.ja.startswith("x.tpl:") and e.value.en.startswith("x.tpl:") and "is not a TPL" in str(e.value)


# ---------------------------------------------------------------- the level

def _box() -> np.ndarray:
    box = np.full((3, 4), pixel(0, 0, 255), np.uint32)
    box[0, 0] = pixel(1, 2, 0)  # solid ink over skin paint
    box[0, 1] = pixel(1, 2, 128)  # a soft ink edge
    box[1, :] = pixel(0, 3, 255)  # paint only
    box[2, 3] = pixel(1, 0, 0)  # ink with no paint
    return box


@pytest.mark.parametrize("version", [14, 15])
def test_the_level_header_and_a_frame_are_read_and_flipped_to_top_down(tmp_path: Path, version: int) -> None:
    path = write_tlv(tmp_path / "L.tlv", {1: (_box(), (2, 1)), 3: (_box(), (0, 0))}, (8, 6), version=version)
    level = tlv.read_level(path)
    assert (level.version, level.width, level.height, [f.number for f in level.frames]) == (version, 8, 6, [1, 3])
    v = tlv.read_frame(level, level.frames[0])
    assert v.shape == (6, 8)
    # the box sits at x 2, y 1 counted from the bottom, so box row 0 is image row 6 - 1 - 1 = 4 from the top
    assert v[4, 2] == pixel(1, 2, 0) and v[4, 3] == pixel(1, 2, 128) and v[3, 2] == pixel(0, 3, 255) and v[2, 5] == pixel(1, 0, 0)
    assert v[0, 0] == 255, "outside the save box is the empty pixel"


def test_a_broken_level_is_refused_in_both_languages(tmp_path: Path) -> None:
    good = write_tlv(tmp_path / "g.tlv", {1: (_box(), (0, 0))}, (8, 6))
    cases = {
        "nottlv.tlv": b"PNG not a tlv at all.................................................................",
        "short.tlv": good.read_bytes()[:30],
        "cut.tlv": good.read_bytes()[: good.stat().st_size - 20],
        "v9.tlv": b"TLV09B1a" + good.read_bytes()[8:],
    }
    for name, data in cases.items():
        (tmp_path / name).write_bytes(data)
        with pytest.raises(tlv.TlvError) as e:
            tlv.read_level(tmp_path / name)
        assert e.value.ja.startswith(name) and e.value.en.startswith(name), name
    bad = bytearray(good.read_bytes())
    bad[8 + 40 + 28 + 36 + 8] = 0  # damage the raster type in frame 1's header
    (tmp_path / "bad.tlv").write_bytes(bytes(bad))
    level = tlv.read_level(tmp_path / "bad.tlv")
    with pytest.raises(tlv.TlvError, match="frame 1"):
        tlv.read_frame(level, level.frames[0])


# ---------------------------------------------------------------- conversion and the command

@pytest.fixture()
def level_files(tmp_path: Path) -> Path:
    a, b = _box(), _box()
    b[0, 0] = pixel(1, 4, 0)  # a different paint style on frame 2
    write_tlv(tmp_path / "A_painted.tlv", {1: (a, (2, 1)), 2: (b, (2, 1))}, (8, 6))
    write_tpl(tmp_path / "A_painted.tpl", STYLES)
    return tmp_path / "A_painted.tlv"


def test_conversion_writes_line_and_paint_planes_and_the_real_colour_model(level_files: Path, tmp_path: Path) -> None:
    before = level_files.read_bytes()
    res = tlv.convert_tlv(level_files, tmp_path / "cut")
    assert level_files.read_bytes() == before, "the original is never written"
    cut = load_cut(tmp_path / "cut")
    assert (cut.meta.width, cut.meta.height, cut.meta.layers, cut.meta.shadow_on_paint_layer) == (8, 6, ["A"], True)
    assert cut.timesheet.rows[1]["A"] == "0001" and cut.timesheet.rows[2]["A"] == "0002"
    line = np.array(Image.open(tmp_path / "cut" / "line" / "A_0001.png"))
    paint = np.array(Image.open(tmp_path / "cut" / "paint" / "A_0001.png"))
    assert tuple(line[4, 2]) == (40, 30, 20, 255) and tuple(paint[4, 2]) == (220, 150, 90, 255)
    assert tuple(line[4, 3]) == (40, 30, 20, 127) or tuple(line[4, 3]) == (40, 30, 20, 128)  # tone 128: about half ink
    assert line[3, 2, 3] == 0 and tuple(paint[3, 2]) == (80, 160, 60, 255) and paint[2, 5, 3] == 0  # ink with no paint: paint is transparent there
    assert res.parts == ["skin", "cloth #3", "cloth #4"], "two styles with one name stay two parts"
    assert [p.name for p in cut.palette.parts] == res.parts and tuple(cut.palette.line_color) == (40, 30, 20)


def test_conversion_refuses_what_it_cannot_do(level_files: Path, tmp_path: Path) -> None:
    (tmp_path / "keep").mkdir()
    (tmp_path / "keep" / "f.txt").write_text("x", encoding="utf-8")
    with pytest.raises(tlv.TlvError, match="refusing to overwrite"):
        tlv.convert_tlv(level_files, tmp_path / "keep")
    level_files.with_suffix(".tpl").rename(tmp_path / "moved.tpl")
    with pytest.raises(tlv.TlvError, match="no palette"):
        tlv.convert_tlv(level_files, tmp_path / "cut")
    assert not (tmp_path / "cut").exists(), "a refused conversion leaves nothing behind"
    write_tpl(level_files.with_suffix(".tpl"), STYLES[:3])  # styles 3 and 4 missing: ids past the palette
    res = tlv.convert_tlv(level_files, tmp_path / "cut2")
    assert any("not in the palette" in n for n in res.notes)


def test_a_style_that_is_not_a_plain_colour_is_refused_when_it_is_used(level_files: Path, tmp_path: Path) -> None:
    level_files.with_suffix(".tpl").write_text('<palette><styles><style>a 3 0 0 0 0</style><style>ink 3 0 0 0 255</style><style>fancy 4 1 2</style><style>x 3 9 9 9 255</style><style>y 3 9 9 8 255</style></styles></palette>', encoding="utf-8")
    with pytest.raises(tlv.TlvError, match="not a plain colour"):
        tlv.convert_tlv(level_files, tmp_path / "cut")


def test_from_tlv_command(level_files: Path, tmp_path: Path) -> None:
    ok = CliRunner().invoke(app, ["from-tlv", str(level_files), "--out", str(tmp_path / "cut")])
    assert ok.exit_code == 0 and "skin" in ok.output and (tmp_path / "cut" / "cut.json").is_file()
    again = CliRunner().invoke(app, ["from-tlv", str(level_files), "--out", str(tmp_path / "cut")])
    assert again.exit_code == 1 and "上書きしません" in again.output and "refusing to overwrite" in again.output
    missing = CliRunner().invoke(app, ["from-tlv", str(tmp_path / "nope.tlv"), "--out", str(tmp_path / "c2")])
    assert missing.exit_code == 1 and "ファイルではありません" in missing.output
