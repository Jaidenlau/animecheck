"""PNG / TIFF sequence adapter: 8 and 16 bits, with and without alpha, naming, refusals in both languages, originals untouched."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.adapters import image_seq
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import PALETTE
from tests.fixtures.image_builder import png_bytes, tiff_bytes
from tests.fixtures.tga_builder import picture


def put(folder: Path, name: str, data: bytes) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def src_with(tmp_path: Path, files: dict[str, bytes]) -> Path:
    src = tmp_path / "src"
    for name, data in files.items():
        put(src, name, data)
    (src / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    return src


def pic16() -> np.ndarray:
    """A picture whose channels are not multiples of 257 / 255 apart, so a wrong scaling shows."""
    pic = picture()
    pic[0, 0] = (255, 128, 0, 255)
    pic[1, 1] = (10, 20, 30, 200)
    pic[2, 2] = (0, 0, 0, 0)
    return pic


@pytest.mark.parametrize("fmt", ["png", "tiff"])
@pytest.mark.parametrize("bits", [8, 16])
@pytest.mark.parametrize("alpha", [False, True])
def test_every_format_depth_and_channel_count_reads_the_same_picture(tmp_path: Path, fmt: str, bits: int, alpha: bool) -> None:
    pic = pic16()
    data = png_bytes(pic, bits=bits, alpha=alpha) if fmt == "png" else tiff_bytes(pic, bits=bits, alpha=alpha)
    got, got_bits, got_alpha = image_seq.read_image(put(tmp_path, f"A_0001.{fmt}", data))
    want = pic.copy()
    if not alpha:
        want[..., 3] = 255
    assert (got == want).all() and got_bits == bits and got_alpha is alpha


def test_big_endian_16_bit_tiff(tmp_path: Path) -> None:
    pic = pic16()
    got, bits, _ = image_seq.read_image(put(tmp_path, "A_0001.tif", tiff_bytes(pic, bits=16, big_endian=True)))
    assert (got == pic).all() and bits == 16


@pytest.mark.parametrize("name,layer,number", [("A0001.png", "A", 1), ("A_0001.tif", "A", 1), ("A-001.TIFF", "A", 1), ("b_12.PNG", "B", 12), ("A/0007.png", "A", 7)])
def test_naming_styles_and_extensions(tmp_path: Path, name: str, layer: str, number: int) -> None:
    src = src_with(tmp_path, {name: png_bytes(picture())})
    found, _ = image_seq.find_images(src)
    assert [(f.layer, f.number) for f in found] == [(layer, number)]


def test_converts_a_mixed_sequence_to_a_loadable_cut_and_never_touches_the_source(tmp_path: Path) -> None:
    pic = pic16()
    src = src_with(tmp_path, {
        "line/A_0001.png": png_bytes(pic, bits=16),
        "line/A_0002.tif": tiff_bytes(pic, bits=16),
        "paint/A_0001.tif": tiff_bytes(pic, alpha=False),
        "paint/A_0002.png": png_bytes(pic, alpha=False, bits=16),
    })
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in src.rglob("*") if p.is_file()}
    res = image_seq.convert_image_folder(src, tmp_path / "cut")
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in src.rglob("*") if p.is_file()} == before
    assert res.drawings == 4 and res.layers == ["A"] and res.size == (6, 4) and res.frames == 2
    assert any("16" in n and "2" in n for n in res.notes) and any("16-bit" in n for n in res.notes)
    cut = load_cut(tmp_path / "cut")
    assert (cut.meta.width, cut.meta.height) == (6, 4) and cut.meta.layers == ["A"]
    assert (np.asarray(Image.open(tmp_path / "cut" / "line" / "A_0001.png")) == pic).all()
    paint = np.asarray(Image.open(tmp_path / "cut" / "paint" / "A_0001.png"))
    assert (paint[..., 3] == 255).all()  # no alpha channel: opaque


def test_a_line_plane_without_alpha_is_noted(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"line/A_0001.png": png_bytes(picture(), alpha=False), "paint/A_0001.png": png_bytes(picture(), alpha=False)})
    res = image_seq.convert_image_folder(src, tmp_path / "cut")
    assert any("line" in n and "alpha" in n for n in res.notes) and not any("paint" in n and "no alpha" in n for n in res.notes)


def test_gap_in_numbering_is_kept_and_noted(tmp_path: Path) -> None:
    src = src_with(tmp_path, {f"A_{n:04d}.png": png_bytes(picture()) for n in (1, 2, 4)})
    res = image_seq.convert_image_folder(src, tmp_path / "cut")
    assert sorted(p.name for p in (tmp_path / "cut" / "paint").glob("*.png")) == ["A_0001.png", "A_0002.png", "A_0004.png"]
    assert any("0002" in n and "0004" in n for n in res.notes)


def _grey_png() -> bytes:
    b = io.BytesIO()
    Image.fromarray(np.zeros((4, 6), np.uint8)).save(b, "PNG")
    return b.getvalue()


def _indexed_png() -> bytes:
    b = io.BytesIO()
    Image.new("P", (6, 4)).save(b, "PNG")
    return b.getvalue()


def _grey16_png() -> bytes:
    b = io.BytesIO()
    Image.fromarray(np.zeros((4, 6), np.uint16)).save(b, "PNG")
    return b.getvalue()


def _cmyk_tiff() -> bytes:
    b = io.BytesIO()
    Image.new("CMYK", (6, 4)).save(b, "TIFF")
    return b.getvalue()


@pytest.mark.parametrize("data,expect", [
    (_grey_png(), "greyscale"),
    (_indexed_png(), "indexed"),
    (_grey16_png(), "16-bit greyscale"),
    (_cmyk_tiff(), "CMYK"),
    (tiff_bytes(picture(), pages=2), "multi-page"),
    (png_bytes(picture())[:40], "cannot be opened"),
    (b"\xff" * 200, "cannot be opened"),
])
def test_unsupported_and_damaged_files_give_bilingual_errors_naming_the_file(tmp_path: Path, data: bytes, expect: str) -> None:
    path = put(tmp_path, "A_0001.png", data)
    with pytest.raises(image_seq.ImageSeqError) as e:
        image_seq.read_image(path)
    ja, en = str(e.value).split("\n")
    assert "A_0001.png" in ja and "A_0001.png" in en and expect in en
    assert any("぀" <= c <= "ヿ" or "一" <= c <= "鿿" for c in ja)


def test_truncated_pixel_data_is_an_error_not_a_crash(tmp_path: Path) -> None:
    data = tiff_bytes(picture(), bits=16)
    with pytest.raises(image_seq.ImageSeqError, match="A_0001.tif"):
        image_seq.read_image(put(tmp_path, "A_0001.tif", data[:-20]))


def test_bad_file_leaves_no_output_and_names_the_file(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"A_0001.png": png_bytes(picture()), "A_0002.png": _grey_png()})
    with pytest.raises(image_seq.ImageSeqError, match="A_0002.png"):
        image_seq.convert_image_folder(src, tmp_path / "cut")
    assert not (tmp_path / "cut").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_a_file_that_fails_while_decoding_leaves_nothing_behind(tmp_path: Path) -> None:
    good, bad = tiff_bytes(picture(), bits=16), tiff_bytes(picture(), bits=16)[:-20]
    src = src_with(tmp_path, {"A_0001.tif": good, "A_0002.tif": bad})
    with pytest.raises(image_seq.ImageSeqError, match="A_0002.tif"):
        image_seq.convert_image_folder(src, tmp_path / "cut")
    assert not (tmp_path / "cut").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_size_mismatch_duplicates_and_refusals(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"A_0001.png": png_bytes(picture(6, 4)), "A_0002.tif": tiff_bytes(picture(5, 4))})
    with pytest.raises(image_seq.ImageSeqError, match="A_0002.tif"):
        image_seq.convert_image_folder(src, tmp_path / "c1")
    src2 = src_with(tmp_path / "x", {"A_0001.png": png_bytes(picture()), "A_0001.tif": tiff_bytes(picture())})
    with pytest.raises(image_seq.ImageSeqError, match="same drawing"):
        image_seq.convert_image_folder(src2, tmp_path / "c2")
    src3 = src_with(tmp_path / "y", {"A_0001.png": png_bytes(picture())})
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "keep.txt").write_text("x")
    with pytest.raises(image_seq.ImageSeqError, match="overwrite"):
        image_seq.convert_image_folder(src3, tmp_path / "full")
    with pytest.raises(image_seq.ImageSeqError, match="outside"):
        image_seq.convert_image_folder(src3, src3 / "inside")


def test_unreadable_name_missing_palette_and_empty_folder(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"frame.png": png_bytes(picture())})
    with pytest.raises(image_seq.ImageSeqError, match="frame.png"):
        image_seq.convert_image_folder(src, tmp_path / "cut")
    (tmp_path / "z").mkdir()
    put(tmp_path / "z", "A_0001.png", png_bytes(picture()))
    with pytest.raises(image_seq.ImageSeqError, match="palette"):
        image_seq.convert_image_folder(tmp_path / "z", tmp_path / "cut2")
    empty = src_with(tmp_path / "e", {"notes.txt": b"x"})
    with pytest.raises(image_seq.ImageSeqError, match="no .png or .tif"):
        image_seq.convert_image_folder(empty, tmp_path / "cut3")


def test_cli_from_images(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"A_0001.tif": tiff_bytes(picture(), bits=16)})
    r = CliRunner().invoke(app, ["from-images", str(src), "--out", str(tmp_path / "cut")])
    assert r.exit_code == 0, r.output
    bad = put(tmp_path / "b", "A_0001.png", b"junk")
    (tmp_path / "b" / "palette.json").write_text(json.dumps(PALETTE))
    r = CliRunner().invoke(app, ["from-images", str(bad.parent), "--out", str(tmp_path / "cut3")])
    assert r.exit_code == 1 and "A_0001.png" in r.output


def test_a_converted_synthetic_cut_round_trips_and_checks_clean(tmp_path: Path) -> None:
    """16-bit TIFF and PNG copies of a clean synthetic cut convert back to the same pixels, and the converted cut has no flag at 0.6 or above."""
    from animecheck.checks.runner import run_all
    from animecheck.synthetic.generate import GenerateParams, generate_cut

    made = generate_cut(tmp_path / "made", GenerateParams(seed=3, width=160, height=90, drawings=4))
    src = tmp_path / "seq"
    for kind in ("line", "paint"):
        for n in range(1, 5):
            png = np.asarray(Image.open(made / kind / f"A_{n:04d}.png").convert("RGBA"))
            if n % 2:
                put(src, f"{kind}/A_{n:04d}.tif", tiff_bytes(png, bits=16))
            else:
                put(src, f"{kind}/A_{n:04d}.png", png_bytes(png, bits=16))
    (src / "palette.json").write_text((made / "palette.json").read_text(encoding="utf-8"), encoding="utf-8")
    image_seq.convert_image_folder(src, tmp_path / "cut")
    for kind in ("line", "paint"):
        for n in range(1, 5):
            assert (np.asarray(Image.open(tmp_path / "cut" / kind / f"A_{n:04d}.png")) == np.asarray(Image.open(made / kind / f"A_{n:04d}.png"))).all()
    report = run_all(load_cut(tmp_path / "cut"))
    assert [f for f in report.flags if f.confidence >= 0.6] == []
