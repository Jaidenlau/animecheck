"""7.18 REUSE_MISMATCH (兼用): a cel marked as reused from another cut must match the original within a small tolerance."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.reuse import ReuseCheck
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures.builder import LEFT, RIGHT, clean_line, clean_paint, clean_shadow, fill, write_cut


def drawings(n: int = 3):  # type: ignore[no-untyped-def]
    nums = [f"{i:04d}" for i in range(1, n + 1)]
    lines = {}
    for i, d in enumerate(nums):
        lines[d] = clean_line()
        fill(lines[d], (14 + 6 * i, 8, 16 + 6 * i, 11), (20, 15, 15))
    return nums, lines


def pair(tmp_path: Path, reuse: dict | list | None = None, *, drawing: str = "0002", mutate=None, n: int = 3) -> Path:  # type: ignore[no-untyped-def]
    """An original cut (``orig``) and a cut (``this``) that reuses ``drawing`` from it; ``mutate(kind, arr)`` changes this cut's copy."""
    nums, lines = drawings(n)
    orig = write_cut(tmp_path / "orig", line=lines, paint={d: clean_paint() for d in nums}, shadow={d: clean_shadow() for d in nums})
    planes = {"line": dict(lines), "paint": {d: clean_paint() for d in nums}, "shadow": {d: clean_shadow() for d in nums}}
    if mutate is not None:
        for kind in planes:
            planes[kind][drawing] = mutate(kind, planes[kind][drawing].copy())
    this = write_cut(tmp_path / "this", line=planes["line"], paint=planes["paint"], shadow=planes["shadow"])
    meta = json.loads((this / "cut.json").read_text())
    meta["reused"] = [{"layer": "A", "drawing": drawing, "source": "../orig"}] if reuse is None else reuse
    (this / "cut.json").write_text(json.dumps(meta))
    return this


def run(root: Path):  # type: ignore[no-untyped-def]
    return ReuseCheck().run(load_cut(root))


def test_registered_and_silent_without_reused_cels(tmp_path: Path) -> None:
    assert ReuseCheck in ALL_CHECKS
    assert run(pair(tmp_path, reuse=[])) == []


def test_an_identical_reused_cel_has_no_flag(tmp_path: Path) -> None:
    assert run(pair(tmp_path)) == []


def test_differences_within_the_tolerance_are_not_flagged(tmp_path: Path) -> None:
    def tweak(kind: str, arr: np.ndarray) -> np.ndarray:
        arr[..., :3] = np.clip(arr[..., :3].astype(int) + 4, 0, 255).astype(np.uint8)  # a re-export: 4 levels everywhere
        return arr

    assert run(pair(tmp_path, mutate=tweak)) == []


def test_a_changed_patch_of_paint_is_flagged_with_its_place(tmp_path: Path) -> None:
    flags = run(pair(tmp_path, mutate=lambda k, a: fill(a, (20, 20, 27, 27), (10, 200, 10)) if k == "paint" else a))
    (flag,) = flags
    assert (flag.code, flag.layer, flag.drawing, flag.frames, flag.severity) == ("REUSE_MISMATCH", "A", "0002", [2], "high")
    assert flag.confidence == config.COMPARE_CONFIDENCE and flag.bbox == (20, 20, 8, 8)
    assert "paint" in flag.message_en and "塗り" in flag.message_ja and "A_0002" in flag.message_en and "orig" in flag.message_en


def test_a_changed_line_and_shadow_are_each_flagged_on_their_plane(tmp_path: Path) -> None:
    def tweak(kind: str, arr: np.ndarray) -> np.ndarray:
        if kind == "line":
            fill(arr, (20, 30, 30, 38), (20, 15, 15))
        if kind == "shadow":
            arr[15:26, 15:31] = 0
        return arr

    flags = run(pair(tmp_path, mutate=tweak))
    assert len(flags) == 2 and {("line" in f.message_en, "shadow" in f.message_en) for f in flags} == {(True, False), (False, True)}
    assert all(f.confidence >= 0.6 for f in flags)


def test_a_few_pixels_are_below_the_display_line(tmp_path: Path) -> None:
    flags = run(pair(tmp_path, mutate=lambda k, a: fill(a, (20, 20, 21, 20), (10, 200, 10)) if k == "paint" else a))
    assert [f.confidence for f in flags] == [config.COMPARE_TINY_CONFIDENCE] and flags[0].severity == "low"


def test_a_medium_patch_is_flagged_at_the_lower_confidence(tmp_path: Path) -> None:
    flags = run(pair(tmp_path, mutate=lambda k, a: fill(a, (20, 20, 22, 22), (10, 200, 10)) if k == "paint" else a))  # 9 px
    assert [f.confidence for f in flags] == [config.COMPARE_SMALL_CONFIDENCE]


def test_a_plane_missing_on_one_side_is_flagged_but_a_blank_one_is_not(tmp_path: Path) -> None:
    root = pair(tmp_path)
    (root / "shadow" / "A_0002.png").unlink()
    (flag,) = run(root)
    assert flag.confidence == 0.9 and "shadow" in flag.message_en and "missing here" in flag.message_en
    Image.fromarray(np.zeros((64, 64, 4), np.uint8), "RGBA").save(root / "shadow" / "A_0002.png")  # present but blank, the original's is not
    (flag,) = run(root)
    assert flag.bbox is not None and "shadow" in flag.message_en
    for p in (root.parent / "orig" / "shadow").glob("A_0002.png"):
        Image.fromarray(np.zeros((64, 64, 4), np.uint8), "RGBA").save(p)
    assert run(root) == []  # blank on both sides


def test_the_original_can_use_other_layer_and_drawing_numbers(tmp_path: Path) -> None:
    root = pair(tmp_path, reuse=[{"layer": "A", "drawing": "0003", "source": "../orig", "source_layer": "A", "source_drawing": "0002"}])
    flags = run(root)
    assert flags and all(f.drawing == "0003" and "A_0002" in f.message_en for f in flags)  # the lines differ: the bump moved
    ok = pair(tmp_path / "x", reuse=[{"layer": "A", "drawing": "0002", "source": "../orig", "source_drawing": "0002"}])
    assert run(ok) == []


def test_a_different_canvas_is_one_flag_at_0_95(tmp_path: Path) -> None:
    root = pair(tmp_path)
    meta = json.loads((root.parent / "orig" / "cut.json").read_text())
    meta["width"] = 80
    (root.parent / "orig" / "cut.json").write_text(json.dumps(meta))
    (flag,) = run(root)
    assert flag.confidence == 0.95 and "canvas" in flag.message_en and flag.bbox is None


def test_an_unreadable_original_cannot_be_verified_and_stays_below_the_display_line(tmp_path: Path) -> None:
    (flag,) = run(pair(tmp_path, reuse=[{"layer": "A", "drawing": "0002", "source": "../nowhere"}]))
    assert flag.confidence == config.REUSE_UNVERIFIED_CONFIDENCE < config.REPORT_MIN_CONFIDENCE and "cannot be verified" in flag.message_en
    root = pair(tmp_path / "y", reuse=[{"layer": "A", "drawing": "0002", "source": "../orig", "source_drawing": "0009"}])
    (flag,) = run(root)
    assert "no drawing A_0009" in flag.message_en and flag.confidence < config.REPORT_MIN_CONFIDENCE


def test_an_absolute_source_path_works(tmp_path: Path) -> None:
    root = pair(tmp_path)
    meta = json.loads((root / "cut.json").read_text())
    meta["reused"][0]["source"] = str((tmp_path / "orig").resolve())
    (root / "cut.json").write_text(json.dumps(meta))
    assert run(root) == []


def test_a_reused_cel_on_a_not_checked_layer_is_not_judged(tmp_path: Path) -> None:
    root = pair(tmp_path, mutate=lambda k, a: fill(a, (20, 20, 27, 27), (10, 200, 10)) if k == "paint" else a)
    meta = json.loads((root / "cut.json").read_text())
    meta["layer_names"] = {"A": "BG"}
    (root / "cut.json").write_text(json.dumps(meta))
    assert run(root) == []


def test_the_original_is_only_read(tmp_path: Path) -> None:
    root = pair(tmp_path, mutate=lambda k, a: fill(a, (20, 20, 27, 27), (10, 200, 10)) if k == "paint" else a)
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob("*") if p.is_file()}
    run(root)
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_a_layer_the_cut_does_not_have_is_refused_at_load(tmp_path: Path) -> None:
    with pytest.raises(CutFormatError, match="reused.*layer Z"):
        load_cut(pair(tmp_path, reuse=[{"layer": "Z", "drawing": "0001", "source": "../orig"}]))


def test_cut_json_without_reused_is_written_as_before() -> None:
    from animecheck.schemas import CutMeta

    assert "reused" not in json.loads(CutMeta(cut_id="1", width=4, height=4, fps=24, layers=["A"]).model_dump_json())


def test_a_clean_synthetic_cut_reused_from_its_copy_has_no_flag_and_a_broken_copy_is_found(tmp_path: Path) -> None:
    """The required clean-cut test, with reuse declared on every drawing of layer A; then one drawing of the copy is damaged."""
    import shutil

    orig = generate_cut(tmp_path / "orig", GenerateParams(seed=5, width=480, height=270, drawings=4))
    this = tmp_path / "this"
    shutil.copytree(orig, this)
    meta = json.loads((this / "cut.json").read_text())
    drawings_a = sorted(p.stem[2:] for p in (this / "paint").glob("A_*.png"))
    meta["reused"] = [{"layer": "A", "drawing": d, "source": "../orig"} for d in drawings_a]
    (this / "cut.json").write_text(json.dumps(meta))
    assert [f for f in run_all(load_cut(this)).flags if f.confidence >= 0.6] == []
    path = this / "paint" / "A_0003.png"
    img = np.asarray(Image.open(path).convert("RGBA")).copy()
    ys, xs = np.nonzero(img[..., 3] > 0)
    cy, cx = int(ys.mean()), int(xs.mean())
    img[cy - 6 : cy + 6, cx - 6 : cx + 6] = (10, 200, 10, 255)
    Image.fromarray(img, "RGBA").save(path)
    found = [f for f in run_all(load_cut(this)).flags if f.code == "REUSE_MISMATCH" and f.confidence >= 0.6]
    assert [(f.drawing, f.layer) for f in found] == [("0003", "A")]
    x, y, w, h = found[0].bbox
    assert x <= cx - 6 + 1 and cx + 5 <= x + w + 1 and y <= cy - 6 + 1 and cy + 5 <= y + h + 1


def test_the_report_renders_for_boxed_and_boxless_flags(tmp_path: Path) -> None:
    from animecheck.report.html import write_html

    root = pair(tmp_path, mutate=lambda k, a: fill(a, (20, 20, 27, 27), (10, 200, 10)) if k == "paint" else a)
    cut = load_cut(root)
    report = run_all(cut)
    assert any(f.code == "REUSE_MISMATCH" and f.bbox for f in report.flags)
    assert "兼用違い" in write_html(tmp_path / "r.html", cut, report).read_text(encoding="utf-8")
    gone = load_cut(pair(tmp_path / "g", reuse=[{"layer": "A", "drawing": "0002", "source": "../nowhere"}]))
    report = run_all(gone)
    assert any(f.code == "REUSE_MISMATCH" and f.bbox is None for f in report.flags)
    write_html(tmp_path / "r2.html", gone, report)
