"""TGA adapter: hand-made TGAs for each case, the numbering gap, errors in both languages, originals untouched."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.adapters import tga
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import PALETTE
from tests.fixtures.tga_builder import make_tga, picture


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


@pytest.mark.parametrize("origin", ["top-left", "bottom-left", "top-right", "bottom-right"])
@pytest.mark.parametrize("rle", [False, True])
@pytest.mark.parametrize("alpha", [False, True])
def test_every_origin_rle_and_channel_count_comes_out_upright(tmp_path: Path, origin: str, rle: bool, alpha: bool) -> None:
    pic = picture()
    path = put(tmp_path, "A0001.tga", make_tga(pic, rle=rle, origin=origin, alpha=alpha))
    got = tga.read_tga(path)
    want = pic.copy()
    if not alpha:
        want[..., 3] = 255
    assert got.shape == (4, 6, 4)
    assert (got == want).all()


def test_flipped_origin_is_not_upside_down(tmp_path: Path) -> None:
    pic = picture()
    top = tga.read_tga(put(tmp_path, "a.tga", make_tga(pic, origin="top-left", alpha=True)))
    bottom = tga.read_tga(put(tmp_path, "b.tga", make_tga(pic, origin="bottom-left", alpha=True)))
    assert (top == bottom).all() and (bottom[0, 0] == [1, 2, 3, 255]).all()


@pytest.mark.parametrize("name,layer,number", [("A0001.tga", "A", 1), ("A_0001.tga", "A", 1), ("A-001.tga", "A", 1), ("b_12.TGA", "B", 12), ("A/0007.tga", "A", 7)])
def test_naming_styles(tmp_path: Path, name: str, layer: str, number: int) -> None:
    src = src_with(tmp_path, {name: make_tga(picture())})
    found, _ = tga.find_tgas(src)
    assert [(f.layer, f.number) for f in found] == [(layer, number)]


def test_converts_to_a_loadable_v0_cut_and_never_touches_the_source(tmp_path: Path) -> None:
    pic = picture()
    src = src_with(tmp_path, {
        "line/A_0001.tga": make_tga(pic, origin="bottom-left", alpha=True),
        "line/A_0002.tga": make_tga(pic, rle=True, alpha=True),
        "paint/A_0001.tga": make_tga(pic, rle=True, origin="bottom-left"),
        "paint/A_0002.tga": make_tga(pic),
    })
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in src.rglob("*") if p.is_file()}
    res = tga.convert_tga_folder(src, tmp_path / "cut")
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in src.rglob("*") if p.is_file()} == before
    assert res.drawings == 4 and res.layers == ["A"] and res.size == (6, 4) and res.frames == 2
    cut = load_cut(tmp_path / "cut")
    assert (cut.meta.width, cut.meta.height) == (6, 4)
    png = np.asarray(Image.open(tmp_path / "cut" / "line" / "A_0001.png").convert("RGBA"))
    assert (png == pic).all()


def test_gap_in_numbering_is_kept_and_noted(tmp_path: Path) -> None:
    src = src_with(tmp_path, {f"A_{n:04d}.tga": make_tga(picture()) for n in (1, 2, 4)})
    res = tga.convert_tga_folder(src, tmp_path / "cut")
    names = sorted(p.name for p in (tmp_path / "cut" / "paint").glob("*.png"))
    assert names == ["A_0001.png", "A_0002.png", "A_0004.png"]
    assert any("0002" in n and "0004" in n for n in res.notes)


@pytest.mark.parametrize("mutate,expect", [
    (lambda d: d[:10], "too short"),
    (lambda d: d[:-5], "truncated"),
    (lambda d: d[:2] + bytes([1]) + d[3:], "colour-mapped"),
    (lambda d: d[:2] + bytes([3]) + d[3:], "greyscale"),
    (lambda d: d[:16] + bytes([16]) + d[17:], "16-bit"),
    (lambda d: b"\xff" * len(d), "not a TGA"),
])
def test_bad_files_give_bilingual_errors_naming_the_file(tmp_path: Path, mutate, expect: str) -> None:
    path = put(tmp_path, "A_0001.tga", mutate(make_tga(picture())))
    with pytest.raises(tga.TgaError) as e:
        tga.read_tga(path)
    ja, en = str(e.value).split("\n")
    assert "A_0001.tga" in ja and "A_0001.tga" in en and expect in en
    assert any("぀" <= c <= "ヿ" or "一" <= c <= "鿿" for c in ja)


def test_damaged_rle_is_an_error_not_a_crash(tmp_path: Path) -> None:
    data = make_tga(picture(), rle=True)
    path = put(tmp_path, "A_0001.tga", data[:20])
    with pytest.raises(tga.TgaError, match="A_0001.tga"):
        tga.read_tga(path)


def test_bad_file_leaves_no_output_and_names_the_file(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"A_0001.tga": make_tga(picture(), rle=True), "A_0002.tga": make_tga(picture(), rle=True)[:25]})
    with pytest.raises(tga.TgaError, match="A_0002.tga"):
        tga.convert_tga_folder(src, tmp_path / "cut")
    assert not (tmp_path / "cut").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_size_mismatch_and_duplicates_and_refusals(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"A_0001.tga": make_tga(picture(6, 4)), "A_0002.tga": make_tga(picture(5, 4))})
    with pytest.raises(tga.TgaError, match="A_0002.tga"):
        tga.convert_tga_folder(src, tmp_path / "c1")
    src2 = src_with(tmp_path / "x", {"A_0001.tga": make_tga(picture()), "A-001.tga": make_tga(picture())})
    with pytest.raises(tga.TgaError, match="same drawing"):
        tga.convert_tga_folder(src2, tmp_path / "c2")
    src3 = src_with(tmp_path / "y", {"A_0001.tga": make_tga(picture())})
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "keep.txt").write_text("x")
    with pytest.raises(tga.TgaError, match="overwrite"):
        tga.convert_tga_folder(src3, tmp_path / "full")
    with pytest.raises(tga.TgaError, match="outside"):
        tga.convert_tga_folder(src3, src3 / "inside")


def test_unreadable_name_and_missing_palette(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"frame.tga": make_tga(picture())})
    with pytest.raises(tga.TgaError, match="frame.tga"):
        tga.convert_tga_folder(src, tmp_path / "cut")
    (tmp_path / "z").mkdir()
    put(tmp_path / "z", "A_0001.tga", make_tga(picture()))
    with pytest.raises(tga.TgaError, match="palette"):
        tga.convert_tga_folder(tmp_path / "z", tmp_path / "cut2")


def test_cli_from_tga(tmp_path: Path) -> None:
    src = src_with(tmp_path, {"A_0001.tga": make_tga(picture(), origin="bottom-left")})
    r = CliRunner().invoke(app, ["from-tga", str(src), "--out", str(tmp_path / "cut")])
    assert r.exit_code == 0, r.output
    bad = put(tmp_path / "b", "A_0001.tga", b"junk")
    (tmp_path / "b" / "palette.json").write_text(json.dumps(PALETTE))
    r = CliRunner().invoke(app, ["from-tga", str(bad.parent), "--out", str(tmp_path / "cut3")])
    assert r.exit_code == 1 and "A_0001.tga" in r.output


def test_tga_cut_with_a_numbering_gap_is_flagged_by_frame_order(tmp_path: Path) -> None:
    """Step 4 loose end: a real-looking cut converted from TGAs, drawing 4 missing, is reported by FRAME_ORDER; the full sequence is not."""
    from animecheck.checks.frame_order import FrameOrderCheck
    from animecheck.synthetic.generate import GenerateParams, generate_cut

    made = generate_cut(tmp_path / "made", GenerateParams(seed=3, width=160, height=90, drawings=6))

    def sequence(numbers: list[int], name: str) -> Path:
        src = tmp_path / name
        for kind in ("line", "paint"):
            for n in numbers:
                png = np.asarray(Image.open(made / kind / f"A_{n:04d}.png").convert("RGBA"))
                put(src, f"{kind}/A_{n:04d}.tga", make_tga(png, rle=n % 2 == 0, origin="bottom-left" if n % 3 else "top-left", alpha=True))
        (src / "palette.json").write_text((made / "palette.json").read_text(encoding="utf-8"), encoding="utf-8")
        return src

    full = tga.convert_tga_folder(sequence([1, 2, 3, 4, 5, 6], "full"), tmp_path / "cut_full")
    gap = tga.convert_tga_folder(sequence([1, 2, 3, 5, 6], "gap"), tmp_path / "cut_gap")
    assert full.drawings == 12 and gap.drawings == 10
    # the TGA round trip is lossless and upright
    assert (np.asarray(Image.open(tmp_path / "cut_full" / "paint" / "A_0003.png")) == np.asarray(Image.open(made / "paint" / "A_0003.png"))).all()
    assert [f for f in FrameOrderCheck().run(load_cut(tmp_path / "cut_full")) if f.confidence >= 0.6] == []
    flags = [f for f in FrameOrderCheck().run(load_cut(tmp_path / "cut_gap")) if f.confidence >= 0.6]
    assert len(flags) == 1 and flags[0].code == "FRAME_ORDER" and flags[0].layer == "A" and "0004" in flags[0].message_en


@pytest.mark.parametrize("origin", ["top-left", "bottom-right"])
@pytest.mark.parametrize("alpha", [False, True])
def test_rle_runs_that_cross_a_row_still_read(tmp_path: Path, origin: str, alpha: bool) -> None:
    """Some encoders let an RLE packet run past the end of a row (Pillow refuses those): read them, upright."""
    pic = np.zeros((4, 6, 4), np.uint8)
    pic[...] = (9, 8, 7, 255)
    pic[2, 3:] = (200, 100, 50, 255)  # a long run that wraps from row 2 into row 3
    pic[3, :] = (200, 100, 50, 255)
    path = put(tmp_path, "A_0001.tga", make_tga(pic, rle=True, origin=origin, alpha=alpha))
    with pytest.raises(Exception):
        Image.open(path).load()  # the premise: Pillow alone cannot read it
    assert (tga.read_tga(path) == pic).all()
    short = put(tmp_path, "A_0002.tga", path.read_bytes()[:-4])
    with pytest.raises(tga.TgaError, match="A_0002.tga"):
        tga.read_tga(short)
