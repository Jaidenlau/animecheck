"""Injector tests (SPEC.md Section 6). Each injected error is verified against the pixels."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import cv2
import numpy as np
import pytest
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.cut_folder import load_cut, read_rgba
from animecheck.synthetic.generate import GenerateParams, build_palette, generate_cut
from animecheck.synthetic.inject import CODES, InjectionError, _de, _shift, inject_errors
from animecheck.synthetic.truth import Truth, TruthError, load_truth

PAL = build_palette()
NORMALS = {tuple(p.normal) for p in PAL.parts}
SHADOWS = {tuple(p.shadow) for p in PAL.parts}
TRACES = {tuple(c) for c in PAL.trace_colors.values()}


def _digest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("inj") / "cut_001", GenerateParams(seed=1, width=960, height=540))


@pytest.fixture(scope="module")
def broken(clean: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Truth]:
    out = tmp_path_factory.mktemp("inj_out") / "cut_001_broken"
    inject_errors(clean, out, n_errors=20, seed=7)
    return out, load_truth(out / "truth.json")


def _plane(root: Path, plane: str, e: TruthError, drawing: str | None = None) -> np.ndarray:
    return read_rgba(root / plane / f"{e.layer}_{drawing or e.drawing}.png")


def _crop(a: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    x0, y0, x1, y1 = box
    return a[y0:y1, x0:x1]


def _by_code(truth: Truth, code: str) -> list[TruthError]:
    return [e for e in truth.errors if e.code == code]


def test_exactly_twenty_errors_covering_all_codes(broken: tuple[Path, Truth]) -> None:
    _, truth = broken
    assert len(truth.errors) == 20
    assert {e.code for e in truth.errors} == set(CODES)
    assert all(len(_by_code(truth, c)) >= 2 for c in CODES)


def test_truth_file_round_trips_and_boxes_are_in_frame(broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    assert load_truth(out / "truth.json") == truth
    for e in truth.errors:
        for b in ([e.bbox] if e.bbox else []) + e.boxes:
            x0, y0, x1, y1 = b
            assert 0 <= x0 < x1 <= 960 and 0 <= y0 < y1 <= 540


def test_source_cut_is_never_modified(clean: Path, tmp_path: Path) -> None:
    before = _digest(clean)
    inject_errors(clean, tmp_path / "b", n_errors=20, seed=3)
    assert _digest(clean) == before


def test_deterministic_per_seed(clean: Path, broken: tuple[Path, Truth], tmp_path: Path) -> None:
    out, _ = broken
    inject_errors(clean, tmp_path / "same", n_errors=20, seed=7)
    inject_errors(clean, tmp_path / "other", n_errors=20, seed=8)
    assert _digest(tmp_path / "same") == _digest(out)
    assert _digest(tmp_path / "other") != _digest(out)


def test_wrong_color_is_always_off_palette(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    palette_cols = [c for p in PAL.parts for c in (p.normal, p.shadow, p.highlight) if c is not None]
    for e in _by_code(truth, "WRONG_COLOR"):
        old, new = _crop(_plane(clean, "paint", e), e.bbox), _crop(_plane(out, "paint", e), e.bbox)
        changed = np.any(old != new, axis=2)
        assert changed.sum() >= 300
        new_cols = {tuple(int(v) for v in c) for c in new[changed][:, :3]}
        assert len(new_cols) == 1
        (colour,) = new_cols
        orig = tuple(int(v) for v in old[changed][0][:3])
        assert orig == next(p.normal for p in PAL.parts if p.name == e.part)
        assert 4.0 <= _de(orig, colour) <= 12.0
        assert all(_de(c, colour) >= 4.0 for c in palette_cols), "must not be near any palette colour"
        assert colour not in NORMALS | SHADOWS


@pytest.mark.parametrize("seed", range(1, 9))
def test_wrong_color_off_palette_across_seeds(clean: Path, tmp_path: Path, seed: int) -> None:
    truth = inject_errors(clean, tmp_path / "b", n_errors=20, seed=seed)
    palette_cols = [c for p in PAL.parts for c in (p.normal, p.shadow, p.highlight) if c is not None]
    for e in _by_code(truth, "WRONG_COLOR"):
        old, new = _crop(_plane(clean, "paint", e), e.bbox), _crop(_plane(tmp_path / "b", "paint", e), e.bbox)
        changed = np.any(old != new, axis=2)
        (colour,) = {tuple(int(v) for v in c) for c in new[changed][:, :3]}
        assert all(_de(c, colour) >= 4.0 for c in palette_cols)
        assert "off-palette" in e.note


def test_cross_part_colour_is_a_flicker_not_a_wrong_color(broken: tuple[Path, Truth]) -> None:
    _, truth = broken
    assert all("shows" not in e.note for e in _by_code(truth, "WRONG_COLOR"))
    assert all("colour on this drawing only" in e.note for e in _by_code(truth, "FLICKER"))


def test_missed_paint(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    for e in _by_code(truth, "MISSED_PAINT"):
        old, new = _crop(_plane(clean, "paint", e), e.bbox), _crop(_plane(out, "paint", e), e.bbox)
        erased = (old[..., 3] == 255) & (new[..., 3] == 0)
        assert erased.sum() >= 50
        assert (new[erased][:, 3] == 0).all()


def test_dust(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    for e in _by_code(truth, "DUST"):
        assert 1 <= len(e.boxes) <= 8
        old, new = _plane(clean, e.plane, e), _plane(out, e.plane, e)
        union = np.zeros(old.shape[:2], np.uint8)
        for p in ("line", "paint", "shadow"):
            union |= (_plane(clean, p, e)[..., 3] > 0).astype(np.uint8)
        near = cv2.dilate(union, np.ones((25, 25), np.uint8)) > 0  # at least 12 px from anything
        for b in e.boxes:
            assert 2 <= b[2] - b[0] <= 10
            assert (_crop(new, b)[..., 3] == 255).any() and not (_crop(old, b)[..., 3] > 0).any()
            assert not _crop(near, b).any()
        for b in e.boxes:  # other errors may share this drawing, so judge only the speck boxes
            area = (b[2] - b[0]) * (b[3] - b[1])
            assert 0 < int((_crop(new, b)[..., 3] == 255).sum()) <= area


def test_line_gap(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    for e in _by_code(truth, "LINE_GAP"):
        old, new = _crop(_plane(clean, "line", e), e.bbox), _crop(_plane(out, "line", e), e.bbox)
        assert (old[..., 3] > 0).sum() > (new[..., 3] > 0).sum()
        full = _plane(out, "line", e)[..., 3] > 128
        assert 3 <= max(e.bbox[2] - e.bbox[0], e.bbox[3] - e.bbox[1]) <= 11
        assert full.sum() < (_plane(clean, "line", e)[..., 3] > 128).sum()


def test_trace_left(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    for e in _by_code(truth, "TRACE_LEFT"):
        new = _crop(_plane(out, "line", e), e.bbox)
        coloured = (new[..., 3] > 0) & np.array([tuple(int(v) for v in px) in TRACES for px in new[..., :3].reshape(-1, 3)]).reshape(new.shape[:2])
        assert coloured.sum() >= 40
        old = _crop(_plane(clean, "line", e), e.bbox)
        assert np.array_equal(old[..., 3], new[..., 3]), "alpha must be unchanged; only the colour changes"


def test_wrong_layer(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    for e in _by_code(truth, "WRONG_LAYER"):
        if e.plane == "paint":
            new = _crop(_plane(out, "paint", e), e.bbox)
            hit = {tuple(int(v) for v in c) for c in new[new[..., 3] == 255][:, :3]} & SHADOWS
            assert hit, "a shadow colour should now sit on the paint layer"
            assert not (_crop(_plane(out, "shadow", e), e.bbox)[..., 3] > 0).all()
        else:
            new = _crop(_plane(out, "shadow", e), e.bbox)
            assert {tuple(int(v) for v in c) for c in new[new[..., 3] == 255][:, :3]} & NORMALS


def test_frame_order(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    src, cut = load_cut(clean), load_cut(out)
    errors = _by_code(truth, "FRAME_ORDER")
    assert len(errors) >= 2
    for e in errors:
        if "swapped" in e.note:
            a, b = e.drawings
            assert src.timesheet.frames_showing(e.layer, a) == cut.timesheet.frames_showing(e.layer, b)
            assert src.timesheet.frames_showing(e.layer, b) == cut.timesheet.frames_showing(e.layer, a)
            assert sorted(e.frames) == sorted(src.timesheet.frames_showing(e.layer, a) + src.timesheet.frames_showing(e.layer, b))
        elif "deleted" in e.note:
            assert e.drawing in cut.timesheet.drawings(e.layer)
            assert e.frames == cut.timesheet.frames_showing(e.layer, e.drawing)
            assert all(cut.path_for(k, e.layer, e.drawing) is None for k in ("line", "paint", "shadow"))
        else:
            assert e.drawing not in cut.timesheet.drawings(e.layer)
            assert e.frames == []
            assert all(cut.path_for(k, e.layer, e.drawing) is not None for k in ("line", "paint", "shadow"))
            assert not np.array_equal(read_rgba(cut.path_for("line", e.layer, e.drawing)),  # type: ignore[arg-type]
                                      read_rgba(src.path_for("line", e.layer, e.drawing[:-1] + "1") or clean / "line" / "A_0001.png"))


def test_registration(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    for e in _by_code(truth, "REGISTRATION"):
        matched = None
        for dx in range(-12, 13):
            for dy in range(-12, 13):
                if 3 <= math.hypot(dx, dy) <= 12 and all(
                    np.array_equal(_shift(_plane(clean, p, e), dx, dy), _plane(out, p, e)) for p in ("line", "paint", "shadow")
                ):
                    matched = (dx, dy)
        assert matched, "every plane of the drawing must be shifted together by 3-12 px"
        assert e.frames


def test_flicker(clean: Path, broken: tuple[Path, Truth]) -> None:
    out, truth = broken
    for e in _by_code(truth, "FLICKER"):
        i = int(e.drawing)
        for n in (f"{i - 1:04d}", f"{i + 1:04d}"):
            assert np.array_equal(_plane(clean, "paint", e, n), _plane(out, "paint", e, n)), "neighbours must stay clean"
        old, new = _crop(_plane(clean, "paint", e), e.bbox), _crop(_plane(out, "paint", e), e.bbox)
        changed = np.any(old != new, axis=2)
        new_cols = {tuple(int(v) for v in c) for c in new[changed][:, :3]}
        assert len(new_cols) == 1 and new_cols <= NORMALS
        assert new_cols != {next(p.normal for p in PAL.parts if p.name == e.part)}


def test_errors_do_not_pile_onto_one_drawing(broken: tuple[Path, Truth]) -> None:
    _, truth = broken
    seen: dict[tuple[str, str], int] = {}
    for e in truth.errors:
        seen[(e.layer, e.drawing)] = seen.get((e.layer, e.drawing), 0) + 1
    assert max(seen.values()) <= 3


def test_shadow_on_paint_cut_gets_no_wrong_layer(tmp_path: Path) -> None:
    src = generate_cut(tmp_path / "cut_s", GenerateParams(seed=4, width=640, height=360, shadow_layer=False))
    truth = inject_errors(src, tmp_path / "out", n_errors=8, seed=1)
    assert len(truth.errors) == 8
    assert "WRONG_LAYER" not in {e.code for e in truth.errors}


def test_too_many_errors_for_tiny_cut_fails_clearly(tmp_path: Path) -> None:
    src = generate_cut(tmp_path / "cut_t", GenerateParams(seed=1, width=320, height=180, drawings=2))
    with pytest.raises(InjectionError):
        inject_errors(src, tmp_path / "out", n_errors=60, seed=1)


def test_refuses_existing_output_and_nested_output(clean: Path, broken: tuple[Path, Truth], tmp_path: Path) -> None:
    out, _ = broken
    with pytest.raises(FileExistsError):
        inject_errors(clean, out, n_errors=2, seed=1)
    with pytest.raises(ValueError):
        inject_errors(clean, clean / "inside", n_errors=2, seed=1)


def test_cli_inject(clean: Path, tmp_path: Path) -> None:
    out = tmp_path / "cut_001_broken"
    res = CliRunner().invoke(app, ["inject", str(clean), "--errors", "20", "--seed", "7", "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "Injected 20 errors" in res.output
    assert len(load_truth(out / "truth.json").errors) == 20
    assert CliRunner().invoke(app, ["inject", str(clean), "--out", str(out)]).exit_code == 1


@pytest.mark.parametrize("seed", range(1, 9))
def test_flickers_on_a_layer_have_at_least_three_drawings_between_them(clean: Path, tmp_path: Path, seed: int) -> None:
    """No X Y X Y X colour patterns: the middle X would be a flicker the truth does not list."""
    truth = inject_errors(clean, tmp_path / "b", n_errors=20, seed=seed)
    by_layer: dict[str, list[int]] = {}
    for e in _by_code(truth, "FLICKER"):
        by_layer.setdefault(e.layer, []).append(int(e.drawing))
    assert sum(map(len, by_layer.values())) >= 2
    for layer, numbers in by_layer.items():
        numbers.sort()
        assert all(b - a >= 4 for a, b in zip(numbers, numbers[1:])), (layer, numbers)


def test_the_spacing_constant_matches_the_rule() -> None:
    from animecheck.synthetic.inject import FLICKER_MIN_BETWEEN

    assert FLICKER_MIN_BETWEEN == 3


# ---------------------------------------------------------------- cuts painted edge to edge (converted screenshots)

def _full_frame_cut(tmp_path):  # type: ignore[no-untyped-def]
    from animecheck.io.adapters import frame_image as fi
    from tests.test_frame_image import screenshot

    return fi.frame_to_cut(screenshot(tmp_path / "f.png", noise=2.0), tmp_path / "cut_f")


def test_dust_needs_the_option_on_a_cut_painted_edge_to_edge(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from animecheck.checks.dust import DustCheck
    from animecheck.synthetic.inject import InjectionError, inject_errors

    src = _full_frame_cut(tmp_path)
    only_dust = ("WRONG_COLOR", "MISSED_PAINT", "LINE_GAP", "WRONG_LAYER", "FRAME_ORDER", "REGISTRATION", "FLICKER", "TRACE_LEFT")
    with pytest.raises(InjectionError, match="DUST"):
        inject_errors(src, tmp_path / "a", n_errors=1, skip=only_dust)  # no empty space to put a speck in
    truth = inject_errors(src, tmp_path / "b", n_errors=3, skip=only_dust, dust_on_paint=True)
    assert [e.code for e in truth.errors] == ["DUST"] * 3 and all(e.plane == "line" for e in truth.errors)
    flags = DustCheck().run(load_cut(tmp_path / "b"))
    assert any(f.code == "DUST" for f in flags)


def test_the_per_drawing_cap_can_be_raised_and_never_below_one(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from animecheck.synthetic.inject import InjectionError, inject_errors

    src = _full_frame_cut(tmp_path)
    skip = ("WRONG_COLOR", "MISSED_PAINT", "LINE_GAP", "WRONG_LAYER", "FRAME_ORDER", "REGISTRATION", "FLICKER", "TRACE_LEFT")  # DUST only
    kw = dict(skip=skip, dust_on_paint=True)
    assert len(inject_errors(src, tmp_path / "a", n_errors=3, max_per_drawing=3, **kw).errors) == 3
    with pytest.raises(InjectionError):
        inject_errors(src, tmp_path / "b", n_errors=4, **kw)  # the default cap is 3 per drawing
    assert len(inject_errors(src, tmp_path / "c", n_errors=4, max_per_drawing=4, **kw).errors) == 4
    with pytest.raises(ValueError, match="at least 1"):
        inject_errors(src, tmp_path / "d", n_errors=1, max_per_drawing=0)


def test_skip_rejects_unknown_codes_and_skipping_everything(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from animecheck.synthetic.inject import CODES, inject_errors

    src = _full_frame_cut(tmp_path)
    with pytest.raises(ValueError, match="NOPE"):
        inject_errors(src, tmp_path / "a", n_errors=1, skip=("NOPE",))
    with pytest.raises(ValueError, match="nothing to inject"):
        inject_errors(src, tmp_path / "b", n_errors=1, skip=CODES)


def test_defaults_are_unchanged_for_the_synthetic_cuts(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from animecheck.synthetic.generate import GenerateParams, generate_cut
    from animecheck.synthetic.inject import MAX_PER_DRAWING, inject_errors

    assert MAX_PER_DRAWING == 3
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=1, width=640, height=360, drawings=6))
    a = inject_errors(clean, tmp_path / "a", n_errors=8, seed=7)
    b = inject_errors(clean, tmp_path / "b", n_errors=8, seed=7, max_per_drawing=3, skip=(), dust_on_paint=False)
    assert [(e.code, e.bbox) for e in a.errors] == [(e.code, e.bbox) for e in b.errors]


def test_inject_command_takes_the_new_options(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from typer.testing import CliRunner

    from animecheck.cli import app

    src = _full_frame_cut(tmp_path)
    res = CliRunner().invoke(app, ["inject", str(src), "--out", str(tmp_path / "o"), "--errors", "3", "--seed", "7", "--max-per-drawing", "3",
                                   "--skip", "FLICKER", "--skip", "REGISTRATION", "--skip", "FRAME_ORDER", "--dust-on-paint"])
    assert res.exit_code == 0, res.output
    bad = CliRunner().invoke(app, ["inject", str(src), "--out", str(tmp_path / "o2"), "--skip", "NOPE"])
    assert bad.exit_code == 1 and "NOPE" in bad.output
