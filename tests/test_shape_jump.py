"""7.16 SHAPE_JUMP: hand-made 240x240 cuts (the pixel limits are for 1080 lines and do not scale down), then a production cut."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.checks.shape_jump import ShapeJumpCheck, judgeable
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject_shape import inject_shape
from tests.fixtures.builder import PALETTE

N = 240
SHADOW = (230, 180, 150)


def _png(path: Path, arr: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, "RGBA").save(path)


def _line(dx: int = 0) -> np.ndarray:
    img = np.zeros((N, N, 4), np.uint8)
    img[40 : 200, 40 : 44] = (20, 15, 15, 255)  # an outline with an inner cross, so the figure has a clear position
    img[40 : 200, 196:200] = (20, 15, 15, 255)
    img[40:44, 40:200] = (20, 15, 15, 255)
    img[196:200, 40:200] = (20, 15, 15, 255)
    img[100:104, 40:200] = (20, 15, 15, 255)
    img[40:200, 130:134] = (20, 15, 15, 255)
    return np.roll(img, dx, axis=1) if dx else img


def _plane(box: tuple[int, int, int, int] | None = (60, 110, 180, 170), colour=SHADOW) -> np.ndarray:  # type: ignore[no-untyped-def]
    img = np.zeros((N, N, 4), np.uint8)
    if box:
        x0, y0, x1, y1 = box
        img[y0:y1, x0:x1] = (*colour, 255)
    return img


def make(tmp: Path, planes: list[np.ndarray], lines: list[np.ndarray] | None = None, plane: str = "shadow") -> Path:
    root = tmp / "c"
    for i, arr in enumerate(planes):
        n = f"{i + 1:04d}"
        _png(root / "line" / f"A_{n}.png", (lines or [_line()] * len(planes))[i])
        _png(root / "paint" / f"A_{n}.png", _plane((60, 50, 180, 190), (255, 220, 190)))
        _png(root / plane / f"A_{n}.png", arr)
    (root / "timesheet.csv").write_text("frame,A\n" + "".join(f"{i + 1},{i + 1:04d}\n" for i in range(len(planes))), encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "t", "width": N, "height": N, "fps": 24, "layers": ["A"], "shadow_on_paint_layer": False}), encoding="utf-8")
    return root


def run(root: Path):  # type: ignore[no-untyped-def]
    return ShapeJumpCheck().run(load_cut(root))


def test_a_steady_shadow_has_no_flags(tmp_path: Path) -> None:
    assert run(make(tmp_path, [_plane()] * 5)) == []


def test_a_shadow_that_jumps_in_one_drawing_is_flagged_on_that_drawing_only(tmp_path: Path) -> None:
    planes = [_plane(), _plane(), _plane((90, 130, 210, 190)), _plane(), _plane()]
    flags = run(make(tmp_path, planes))
    assert flags and {f.drawing for f in flags} == {"0003"}
    assert all(f.code == "SHAPE_JUMP" and f.frames == [3] and f.bbox is not None for f in flags)
    assert {f.confidence for f in flags} <= {config.SHAPE_CONFIDENCE, config.SHAPE_STRONG_CONFIDENCE}
    assert "shadow" in flags[0].message_en and "影" in flags[0].message_ja


def test_a_vanished_shadow_is_flagged_as_missing(tmp_path: Path) -> None:
    flags = run(make(tmp_path, [_plane(), _plane(), _plane(None), _plane(), _plane()]))
    assert flags and {f.drawing for f in flags} == {"0003"}
    assert "missing" in flags[0].message_en and "消えている" in flags[0].message_ja


def test_a_blob_that_appears_in_one_drawing_is_flagged_as_extra(tmp_path: Path) -> None:
    odd = _plane()
    odd[60:100, 150:190] = (*SHADOW, 255)
    (flag,) = run(make(tmp_path, [_plane(), _plane(), odd, _plane(), _plane()]))
    assert flag.drawing == "0003" and "appears" in flag.message_en
    x, y, w, h = flag.bbox
    assert 140 <= x and x + w <= 200 and 50 <= y and y + h <= 110


def test_a_clear_case_with_steady_line_art_is_0_7_and_medium(tmp_path: Path) -> None:
    flags = run(make(tmp_path, [_plane(), _plane(), _plane(None), _plane(), _plane()]))
    assert {(f.confidence, f.severity) for f in flags} == {(config.SHAPE_STRONG_CONFIDENCE, "medium")}


def test_a_small_change_is_below_the_minimum_area(tmp_path: Path) -> None:
    odd = _plane()
    odd[60:70, 150:160] = (*SHADOW, 255)  # 100 px
    assert run(make(tmp_path, [_plane(), _plane(), odd, _plane(), _plane()])) == []


def test_a_shadow_that_travels_steadily_is_not_flagged(tmp_path: Path) -> None:
    planes = [_plane((40 + 15 * i, 110, 120 + 15 * i, 170)) for i in range(5)]
    assert run(make(tmp_path, planes)) == []


def test_a_small_highlight_that_hops_each_drawing_is_not_flagged_because_the_neighbours_disagree(tmp_path: Path) -> None:
    # a 30 px blob 60 px further along in every drawing: n is far from both neighbours, but p and q differ, so n is not "the odd one"
    planes = [_plane((50 + 40 * i, 110, 80 + 40 * i, 140)) for i in range(5)]
    assert run(make(tmp_path, planes)) == []


def test_two_odd_drawings_in_a_row_are_not_flagged(tmp_path: Path) -> None:
    odd = _plane(None)
    assert run(make(tmp_path, [_plane(), _plane(), odd, odd, _plane(), _plane()])) == []


def test_the_first_and_last_drawings_are_not_judged(tmp_path: Path) -> None:
    assert run(make(tmp_path, [_plane(None), _plane(), _plane(), _plane(None)])) == []


def test_fewer_than_three_drawings_are_not_judged(tmp_path: Path) -> None:
    assert run(make(tmp_path, [_plane(), _plane(None)])) == []


def test_a_figure_that_moves_a_lot_is_never_judged(tmp_path: Path) -> None:
    lines = [_line(0), _line(0), _line(12), _line(0), _line(0)]  # line art of the middle drawing 12 px over
    odd = [_plane(), _plane(), _plane(None), _plane(), _plane()]
    root = make(tmp_path, odd, lines)
    assert run(root) == []
    assert not judgeable(load_cut(root), "A", "shadow", "0003")


def test_redrawn_line_art_is_never_judged(tmp_path: Path) -> None:
    redrawn = _line()
    redrawn[40:200, 130:134] = 0  # the cross is gone, the outline is the same
    redrawn[100:104, 40:200] = 0
    redrawn[60:64, 60:190] = (20, 15, 15, 255)
    redrawn[150:154, 60:190] = (20, 15, 15, 255)
    lines = [_line(), _line(), redrawn, _line(), _line()]
    assert run(make(tmp_path, [_plane(), _plane(), _plane(None), _plane(), _plane()], lines)) == []


def test_a_moving_figure_with_its_shadow_is_not_flagged(tmp_path: Path) -> None:
    # the line art and the shadow move together by 2 px per drawing: ordinary motion
    lines = [_line(2 * i) for i in range(5)]
    planes = [np.roll(_plane(), 2 * i, axis=1) for i in range(5)]
    assert run(make(tmp_path, planes, lines)) == []


def test_the_highlight_and_second_shadow_planes_are_judged_too(tmp_path: Path) -> None:
    for plane, ja in (("highlight", "ハイライト"), ("shadow2", "影2")):
        sub = tmp_path / plane
        sub.mkdir()
        flags = run(make(sub, [_plane(), _plane(), _plane(None), _plane(), _plane()], plane=plane))
        assert flags and ja in flags[0].message_ja


def test_a_layer_without_a_plane_file_is_silent(tmp_path: Path) -> None:
    root = make(tmp_path, [_plane()] * 4)
    for p in (root / "shadow").glob("*.png"):
        p.unlink()
    assert run(root) == []


def test_the_check_never_writes_to_the_cut(tmp_path: Path) -> None:
    root = make(tmp_path, [_plane(), _plane(), _plane(None), _plane(), _plane()])
    digest = lambda: {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}  # noqa: E731
    before = digest()
    run(root)
    assert digest() == before


def test_code_labels_in_both_languages_and_registered() -> None:
    assert "SHAPE_JUMP" in config.CODES
    for lang in ("ja", "en"):
        assert config.CODE_LABELS[lang]["SHAPE_JUMP"] and config.CODE_MESSAGES[lang]["SHAPE_JUMP"]
    assert config.CODE_LABELS["ja"]["SHAPE_JUMP"] == "影・ハイライトの形飛び"
    assert ShapeJumpCheck in ALL_CHECKS


@pytest.fixture(scope="module")
def prod(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("sj") / "cut", GenerateParams(seed=3, width=960, height=540, presets=["production"], frames=16, characters=1, cut_id="sj"))


def test_a_clean_production_cut_has_no_shape_jump_at_or_above_the_display_threshold(prod: Path) -> None:
    flags = [f for f in run_all(load_cut(prod)).flags if f.code == "SHAPE_JUMP"]
    assert [f for f in flags if f.confidence >= config.REPORT_MIN_CONFIDENCE] == []


def test_the_injector_changes_only_shadow_and_highlight_files(prod: Path, tmp_path: Path) -> None:
    out = tmp_path / "broken"
    truth = inject_shape(prod, out, n=3, seed=5)
    assert len(truth.errors) == 3 and all(e.code == "SHAPE_JUMP" and e.plane in config.SHAPE_PLANES for e in truth.errors)
    assert {e.note.split()[1] for e in truth.errors} == {"shift", "erase", "add"}
    changed = {p.relative_to(out).as_posix() for p in out.rglob("*.png") if p.read_bytes() != (prod / p.relative_to(out)).read_bytes()}
    assert len(changed) == 3 and all(c.split("/")[0] in config.SHAPE_PLANES for c in changed), changed
    assert all(e.bbox and e.frames for e in truth.errors)
    with pytest.raises(FileExistsError):
        inject_shape(prod, out)


def test_the_injected_errors_are_found_where_the_line_art_is_steady(prod: Path, tmp_path: Path) -> None:
    out = tmp_path / "broken"
    truth = inject_shape(prod, out, n=6, seed=7)
    cut, flags = load_cut(out), ShapeJumpCheck().run(load_cut(out))
    steady = [t for t in truth.errors if judgeable(load_cut(prod), t.layer, t.plane or "", t.drawing)]
    hit = [t for t in steady if any(f.layer == t.layer and f.drawing == t.drawing for f in flags)]
    assert steady and len(hit) >= max(1, len(steady) // 3), (len(hit), len(steady))
    assert all(f.confidence <= config.SHAPE_STRONG_CONFIDENCE for f in flags)
    assert cut.meta.height == 540
