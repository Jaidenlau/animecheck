"""Step 41, `animecheck run`: one command from a delivery in any supported format to the Japanese report and the retake list. Hand-made inputs only; the delivery is never written."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck import pipeline
from animecheck.cli import app
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors
from tests.fixtures.builder import PALETTE
from tests.fixtures.image_builder import png_bytes
from tests.fixtures.tga_builder import make_tga, picture
from tests.test_pbc import make_character
from tests.test_tlv import STYLES, _box
from tests.tlv_writer import pixel, write_tlv, write_tpl


def digest(root: Path) -> dict[str, str]:
    if root.is_file():
        return {root.name: hashlib.sha256(root.read_bytes()).hexdigest()}
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def run(*args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(app, ["run", *args])


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("c") / "cut_001", GenerateParams(seed=2, width=640, height=360, drawings=6))


def tga_delivery(tmp_path: Path) -> Path:
    src = tmp_path / "tga_delivery"
    for name in ("line/A_0001.tga", "line/A_0002.tga", "paint/A_0001.tga", "paint/A_0002.tga"):
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_bytes(make_tga(picture(), alpha=True))
    (src / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    return src


def png_delivery(tmp_path: Path) -> Path:
    src = tmp_path / "png_delivery"
    for name in ("line/A_0001.png", "paint/A_0001.png"):
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_bytes(png_bytes(picture()))
    (src / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    return src


def tlv_delivery(tmp_path: Path) -> Path:
    folder = tmp_path / "tlv_delivery"
    folder.mkdir()
    a, b = _box(), _box()
    b[0, 0] = pixel(1, 4, 0)
    write_tlv(folder / "A_painted.tlv", {1: (a, (2, 1)), 2: (b, (2, 1))}, (8, 6))
    write_tpl(folder / "A_painted.tpl", STYLES)
    return folder


# ---------------------------------------------------------------- what is it

def test_each_format_is_recognised(clean: Path, tmp_path: Path) -> None:
    assert pipeline.detect(clean).kind == "cut"
    assert pipeline.detect(tga_delivery(tmp_path)).kind == "tga"
    assert pipeline.detect(png_delivery(tmp_path)).kind == "images"
    tlv_folder = tlv_delivery(tmp_path)
    assert pipeline.detect(tlv_folder).kind == "tlv" and pipeline.detect(tlv_folder / "A_painted.tlv").kind == "tlv"
    assert pipeline.detect(make_character(tmp_path)).kind == "pbc"


def test_a_psd_delivery_wins_over_its_colour_model_png(clean: Path, tmp_path: Path) -> None:
    pytest.importorskip("psd_tools")
    from tests.fixtures.delivery import write_delivery

    src = write_delivery(clean, tmp_path / "delivery", palette="image")
    assert any(p.suffix == ".png" for p in src.iterdir()) and pipeline.detect(src).kind == "psd"


# ---------------------------------------------------------------- the whole chain, per format

def check_outputs(folder: Path) -> None:
    assert (folder / "report.html").is_file() and (folder / "report.json").is_file()
    assert (folder / "retake_list_ja.html").is_file() and (folder / "retake_list_ja.xlsx").is_file()
    assert "<html" in (folder / "report.html").read_text(encoding="utf-8").lower()


def test_a_clean_cut_folder_passes_and_is_never_written(clean: Path, tmp_path: Path) -> None:
    before = digest(clean)
    res = run(str(clean), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0, res.output
    assert "合格" in res.output and "Traceback" not in res.output
    check_outputs(tmp_path / "out")
    assert digest(clean) == before


def test_a_broken_cut_lists_its_problems(clean: Path, tmp_path: Path) -> None:
    broken = tmp_path / "broken"
    inject_errors(clean, broken, 8, 7)
    res = run(str(broken), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0 and "要修正" in res.output, res.output
    check_outputs(tmp_path / "out")
    assert json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))["flags"]


@pytest.mark.parametrize("make", [tga_delivery, png_delivery, tlv_delivery])
def test_tga_png_and_tlv_deliveries_become_a_cut_report_and_retake_list(make, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    src = make(tmp_path)
    before = digest(src)
    res = run(str(src), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0, res.output
    check_outputs(tmp_path / "out")
    assert (tmp_path / "out" / "cut" / "cut.json").is_file(), "the converted cut is kept next to the report"
    assert digest(src) == before


def test_a_tlv_file_can_be_given_directly(tmp_path: Path) -> None:
    folder = tlv_delivery(tmp_path)
    res = run(str(folder / "A_painted.tlv"), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0, res.output
    check_outputs(tmp_path / "out")


def test_a_psd_delivery(clean: Path, tmp_path: Path) -> None:
    pytest.importorskip("psd_tools")
    from tests.fixtures.delivery import write_delivery

    src = write_delivery(clean, tmp_path / "delivery")
    before = digest(src)
    res = run(str(src), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0 and "合格" in res.output, res.output
    check_outputs(tmp_path / "out")
    assert digest(src) == before


def test_a_paintbucket_folder_gives_one_report_per_clip(tmp_path: Path) -> None:
    char = make_character(tmp_path, frames=80)
    res = run(str(char), "--out", str(tmp_path / "out"), "--format", "html")
    assert res.exit_code == 0, res.output
    folders = [p for p in (tmp_path / "out").iterdir() if (p / "report.html").is_file()]
    assert len(folders) == 2 and all((p / "retake_list_ja.html").is_file() for p in folders)


def test_the_retake_list_language_and_formats_can_be_chosen(clean: Path, tmp_path: Path) -> None:
    res = run(str(clean), "--out", str(tmp_path / "out"), "--lang", "all", "--format", "csv,html")
    assert res.exit_code == 0, res.output
    names = {p.name for p in (tmp_path / "out").iterdir()}
    assert {"retake_list_ja.csv", "retake_list_en.csv", "retake_list_zh.html"} <= names


# ---------------------------------------------------------------- refusals: said in both languages, never a traceback

def refused(res, *words: str) -> None:  # type: ignore[no-untyped-def]
    assert res.exit_code == 1 and "Traceback" not in res.output
    for w in words:
        assert w in res.output, (w, res.output)


def test_nothing_readable_in_the_folder_says_what_it_saw(tmp_path: Path) -> None:
    src = tmp_path / "odd"
    src.mkdir()
    (src / "notes.docx").write_bytes(b"x")
    refused(run(str(src), "--out", str(tmp_path / "out")), "読める形式が見つかりません", "No supported format", ".docx")
    assert not (tmp_path / "out").exists(), "a refused run leaves no folder behind"


def test_footage_and_clip_files_point_to_the_right_tool(tmp_path: Path) -> None:
    video, clip = tmp_path / "a.mp4", tmp_path / "a.clip"
    video.write_bytes(b"x")
    clip.write_bytes(b"x")
    refused(run(str(video), "--out", str(tmp_path / "o1")), "check-video")
    refused(run(str(clip), "--out", str(tmp_path / "o2")), ".clip", "PSD")


def test_a_missing_path_and_two_tlvs_and_a_bad_lang(tmp_path: Path, clean: Path) -> None:
    refused(run(str(tmp_path / "nope"), "--out", str(tmp_path / "o1")), "見つかりません", "does not exist")
    folder = tlv_delivery(tmp_path)
    (folder / "B_painted.tlv").write_bytes((folder / "A_painted.tlv").read_bytes())
    refused(run(str(folder), "--out", str(tmp_path / "o2")), "1つずつ", "one .tlv file at a time")
    refused(run(str(clean), "--out", str(tmp_path / "o3"), "--lang", "fr"), "--lang")


def test_an_output_folder_that_is_not_empty_or_is_inside_the_delivery_is_refused(clean: Path, tmp_path: Path) -> None:
    full = tmp_path / "full"
    full.mkdir()
    (full / "keep.txt").write_text("mine", encoding="utf-8")
    refused(run(str(clean), "--out", str(full)), "上書きしません", "refusing to overwrite")
    assert (full / "keep.txt").read_text(encoding="utf-8") == "mine"
    refused(run(str(clean), "--out", str(clean / "report_out")), "納品フォルダの外", "outside the delivery")
    assert not (clean / "report_out").exists()


def test_a_damaged_file_is_a_message_not_a_stack_trace_and_leaves_nothing(tmp_path: Path) -> None:
    src = tga_delivery(tmp_path)
    (src / "paint" / "A_0002.tga").write_bytes(b"\x00" * 7)
    before = digest(src)
    res = run(str(src), "--out", str(tmp_path / "out"))
    refused(res, "A_0002.tga")
    assert not (tmp_path / "out").exists() and digest(src) == before


def test_an_unexpected_error_is_reported_calmly_and_logged(clean: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(cut):  # type: ignore[no-untyped-def]
        raise RuntimeError("deep inside")

    monkeypatch.setattr(pipeline, "run_all", boom)
    res = run(str(clean), "--out", str(tmp_path / "out"))
    refused(res, "予期しないエラー", "unexpected error", "RuntimeError", "log-path")
    assert "deep inside" not in res.output and not (tmp_path / "out").exists()


def test_a_folder_that_already_existed_and_was_empty_is_kept_after_a_refusal(tmp_path: Path) -> None:
    src = tmp_path / "odd"
    src.mkdir()
    (src / "x.docx").write_bytes(b"x")
    out = tmp_path / "out"
    out.mkdir()
    refused(run(str(src), "--out", str(out)), "No supported format")
    assert out.is_dir()


def test_psd_without_its_settings_says_what_to_pass(clean: Path, tmp_path: Path) -> None:
    pytest.importorskip("psd_tools")
    from tests.fixtures.delivery import write_delivery

    src = write_delivery(clean, tmp_path / "delivery")
    (src / "studio_profile.json").unlink()
    refused(run(str(src), "--out", str(tmp_path / "o1")), "スタジオ設定", "--studio-profile")
    src2 = write_delivery(clean, tmp_path / "delivery2")
    (src2 / "palette.json").unlink()
    refused(run(str(src2), "--out", str(tmp_path / "o2")), "色指定", "--palette")


# ---------------------------------------------------------------- odd files (Step 41 hardening)

def test_a_second_format_in_the_folder_is_named_not_silently_dropped(tmp_path: Path) -> None:
    src = tga_delivery(tmp_path)
    (src / "B_0001.png").write_bytes(png_bytes(picture()))
    res = run(str(src), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0 and "PNG / TIFF 1個" in res.output and "were not used" in res.output, res.output


def test_a_colour_model_png_beside_psds_is_not_a_warning(clean: Path, tmp_path: Path) -> None:
    pytest.importorskip("psd_tools")
    from tests.fixtures.delivery import write_delivery

    src = write_delivery(clean, tmp_path / "delivery")
    (src / "model.png").write_bytes(png_bytes(picture()))
    res = run(str(src), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0 and "使っていません" not in res.output, res.output


@pytest.mark.parametrize("bad", ["[1, 2, 3]", "{not json", '{"parts": 5}'])
def test_a_palette_json_that_is_not_a_colour_model_is_named(bad: str, tmp_path: Path) -> None:
    src = tga_delivery(tmp_path)
    (src / "palette.json").write_text(bad, encoding="utf-8")
    res = run(str(src), "--out", str(tmp_path / "out"))
    refused(res, "色指定 palette.json を読めません", "Cannot read the colour model palette.json")
    assert "unexpected" not in res.output and not (tmp_path / "out").exists()


@pytest.mark.parametrize("mode", ["L", "LA", "P", "1", "CMYK"])
def test_wrong_colour_modes_are_refused_with_the_export_advice(mode: str, tmp_path: Path) -> None:
    from PIL import Image

    src = tmp_path / "d"
    for kind in ("line", "paint"):
        (src / kind).mkdir(parents=True)
        Image.new(mode, (6, 4)).save(src / kind / ("A_0001.tif" if mode == "CMYK" else "A_0001.png"), "TIFF" if mode == "CMYK" else "PNG")
    (src / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    res = run(str(src), "--out", str(tmp_path / "out"))
    refused(res, "export RGB or RGBA")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("name,data", [("A_0001.tga", b""), ("A_0001.png", b""), ("A_0001.png", b"not a picture"), ("A_0001.tif", b"II*\x00")])
def test_empty_and_fake_picture_files_are_refused(name: str, data: bytes, tmp_path: Path) -> None:
    src = tmp_path / "d"
    src.mkdir()
    (src / name).write_bytes(data)
    (src / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    res = run(str(src), "--out", str(tmp_path / "out"))
    refused(res, name)
    assert not (tmp_path / "out").exists()


def test_a_picture_that_claims_an_absurd_size_is_refused_before_it_is_read(tmp_path: Path) -> None:
    import struct
    import zlib

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    src = tmp_path / "d"
    src.mkdir()
    (src / "A_0001.png").write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 200000, 200000, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\0" * 100)) + chunk(b"IEND", b""))
    (src / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    refused(run(str(src), "--out", str(tmp_path / "out")), "A_0001.png")


def test_japanese_and_spaced_folder_names_work(tmp_path: Path) -> None:
    src = tga_delivery(tmp_path)
    renamed = src.rename(tmp_path / "納品 第3話 C012")
    res = run(str(renamed), "--out", str(tmp_path / "出力 先"))
    assert res.exit_code == 0, res.output
    check_outputs(tmp_path / "出力 先")


def test_ctrl_c_leaves_no_half_written_folder(clean: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def stop(cut):  # type: ignore[no-untyped-def]
        raise KeyboardInterrupt

    monkeypatch.setattr(pipeline, "run_all", stop)
    res = run(str(clean), "--out", str(tmp_path / "out"))
    assert res.exit_code != 0 and not (tmp_path / "out").exists()


@pytest.mark.parametrize("err", [PermissionError(13, "Permission denied"), OSError(28, "No space left on device")])
def test_a_disk_that_cannot_be_written_is_a_message(err: OSError, clean: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*a, **k):  # type: ignore[no-untyped-def]
        raise err

    monkeypatch.setattr(pipeline, "write_html", fail)
    res = run(str(clean), "--out", str(tmp_path / "out"))
    refused(res, "読み書きできませんでした", "free space", err.strerror or "")
    assert not (tmp_path / "out").exists()


def test_pictures_too_big_for_the_machine_get_a_heads_up_and_still_run(clean: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from animecheck import batch

    monkeypatch.setattr(batch, "default_memory_mb", lambda: 50.0)
    res = run(str(clean), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0 and "メモリ不足" in res.output and "out of memory" in res.output, res.output
    check_outputs(tmp_path / "out")


def test_run_works_on_a_machine_without_the_optional_psd_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CI installs only the base and web packages: a TGA delivery must not need psd-tools, and a PSD delivery must say what to install."""
    import sys

    for name in [m for m in sys.modules if m.startswith(("animecheck.io.importer", "animecheck.io.adapters.psd", "psd_tools"))]:
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, "psd_tools", None)  # an import of it now raises ImportError
    res = run(str(tga_delivery(tmp_path)), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0, res.output
    check_outputs(tmp_path / "out")
    psd = tmp_path / "psd_delivery"
    psd.mkdir()
    (psd / "A_0001.psd").write_bytes(b"8BPS")
    refused(run(str(psd), "--out", str(tmp_path / "o2")), "追加パッケージ", "optional package")
    assert not (tmp_path / "o2").exists()
