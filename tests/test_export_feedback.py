import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck import feedback as fb
from animecheck.cli import app
from animecheck.config import VERSION
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures.builder import clean_line, clean_paint, write_cut

runner = CliRunner()


def entry(verdict: str, code: str = "DUST", bbox=(4, 4, 2, 2), conf: float = 0.9, drawing: str = "0001") -> fb.Entry:
    return fb.Entry(verdict=verdict, code=code, layer="A", drawing=drawing, bbox=bbox, confidence=conf)


def episode(tmp_path: Path) -> Path:
    ep = tmp_path / "ep"
    for name in ("cut_a", "cut_b"):
        write_cut(ep / name, line={"0001": clean_line()}, paint={"0001": clean_paint()})
    fb.set_verdict(ep / "cut_a", entry("correct"), fb.flag_key("DUST", "A", "0001", (4, 4, 2, 2)))
    fb.set_verdict(ep / "cut_a", entry("false_alarm", "WRONG_COLOR", (34, 15, 15, 34), 0.95), fb.flag_key("WRONG_COLOR", "A", "0001", (34, 15, 15, 34)))
    fb.set_verdict(ep / "cut_b", entry("false_alarm", "FRAME_ORDER", None, 1.0), fb.flag_key("FRAME_ORDER", "A", "0001", None))
    return ep


def tree(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def test_one_line_per_flag_with_every_field(tmp_path: Path) -> None:
    ep, out = episode(tmp_path), tmp_path / "out" / "feedback.jsonl"
    res = fb.export_feedback(ep, out)
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert res.rows == len(rows) == 3 and res.crops == 2 and res.missing_cuts == []
    dust = next(r for r in rows if r["code"] == "DUST")
    assert dust["label"] == "correct" and dust["confidence"] == 0.9 and dust["bbox"] == [4, 4, 2, 2]
    assert dust["cut"] == "cut_a" and dust["layer"] == "A" and dust["drawing"] == "0001" and dust["app_version"] == VERSION
    assert len(dust["cut_hash"]) == 64 and len(dust["palette_hash"]) == 64
    wrong = next(r for r in rows if r["code"] == "WRONG_COLOR")
    assert wrong["label"] == "false_alarm"
    a, b = (next(r for r in rows if r["cut"] == c) for c in ("cut_a", "cut_b"))
    assert a["palette_hash"] == b["palette_hash"]  # same palette content, same hash


def test_crops_are_copied_next_to_the_file_and_are_never_full_frames(tmp_path: Path) -> None:
    ep, out = episode(tmp_path), tmp_path / "out" / "feedback.jsonl"
    fb.export_feedback(ep, out)
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    for r in rows:
        if r["bbox"] is None:
            assert r["crop"] is None  # a frame-level flag has no crop: that would be a whole frame
        else:
            crop = out.parent / r["crop"]
            assert crop.is_file() and crop.parent.name == "feedback_crops"
    # on a real-size frame the crop is a small window, not the frame
    big = generate_cut(tmp_path / "big" / "cut_big", GenerateParams(seed=1, width=640, height=360, drawings=2))
    fb.set_verdict(big, fb.Entry(verdict="correct", code="DUST", layer="A", drawing="0001", bbox=(100, 100, 3, 3), confidence=0.9), "k")
    fb.export_feedback(big.parent, tmp_path / "big.jsonl")
    crop = Image.open(tmp_path / "big_crops" / next((tmp_path / "big_crops").iterdir()).name)
    assert crop.width <= 120 and crop.height <= 120 and crop.size != (640, 360)


def test_export_never_modifies_the_cuts_and_refuses_to_write_inside_one(tmp_path: Path) -> None:
    ep = episode(tmp_path)
    before = tree(ep)
    fb.export_feedback(ep, tmp_path / "x" / "f.jsonl")
    assert tree(ep) == before
    with pytest.raises(ValueError, match="inside the cut"):
        fb.export_feedback(ep, ep / "cut_a" / "f.jsonl")
    assert tree(ep) == before


def test_one_cut_folder_exports_only_that_cut(tmp_path: Path) -> None:
    ep = episode(tmp_path)
    res = fb.export_feedback(ep / "cut_b", tmp_path / "b.jsonl")
    assert res.rows == 1 and json.loads((tmp_path / "b.jsonl").read_text(encoding="utf-8"))["cut"] == "cut_b"


def test_a_cut_that_moved_still_exports_without_crop_or_hashes(tmp_path: Path) -> None:
    ep = episode(tmp_path)
    import shutil

    shutil.rmtree(ep / "cut_b")
    res = fb.export_feedback(ep, tmp_path / "f.jsonl")
    assert res.missing_cuts == ["cut_b"] and res.rows == 3
    row = next(json.loads(line) for line in (tmp_path / "f.jsonl").read_text(encoding="utf-8").splitlines() if '"cut_b"' in line)
    assert row["crop"] is None and row["cut_hash"] is None and row["palette_hash"] is None


def test_the_cut_hash_changes_when_the_art_changes(tmp_path: Path) -> None:
    ep = episode(tmp_path)
    h1 = fb.cut_hash(ep / "cut_a")
    img = Image.open(ep / "cut_a" / "paint" / "A_0001.png").convert("RGBA")
    img.putpixel((20, 20), (1, 2, 3, 255))
    img.save(ep / "cut_a" / "paint" / "A_0001.png")
    assert fb.cut_hash(ep / "cut_a") != h1


def test_cli_export_feedback(tmp_path: Path) -> None:
    ep = episode(tmp_path)
    res = runner.invoke(app, ["export-feedback", str(ep), "--out", str(tmp_path / "feedback.jsonl")])
    assert res.exit_code == 0 and "3 rows, 2 crops" in res.output
    empty = tmp_path / "empty"
    empty.mkdir()
    res = runner.invoke(app, ["export-feedback", str(empty), "--out", str(tmp_path / "n.jsonl")])
    assert res.exit_code == 1 and "nothing has been marked" in res.output
