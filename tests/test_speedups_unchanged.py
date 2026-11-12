"""The LINE_GAP and DUST speed-ups must not change what is found: each optimised path against the original brute-force one.

The ``reference_*`` functions are the code as it was before the speed-up (every end against every end, whole-frame masks), kept
here only as the yardstick. Inputs are seeded random, so a failure is reproducible.
"""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks import line_gaps as lg
from animecheck.checks.dust import DustCheck
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors


def random_ends(rng: np.random.Generator, n: int, size: int = 120) -> list[lg._End]:
    ends = []
    for _ in range(n):
        ang = rng.uniform(0, math.tau)
        direction = None if rng.random() < 0.1 else (math.cos(ang), math.sin(ang))
        ends.append(lg._End(int(rng.integers(0, size)), int(rng.integers(0, size)), direction, int(rng.integers(3, 60)),
                            open_tip=bool(rng.random() < 0.15), taper=float(rng.uniform(0.2, 1.2))))
    return ends


# ---------------------------------------------------------------- open tips and facing pairs

def reference_has_parallel_partner(e: lg._End, ends: list[lg._End]) -> bool:
    if e.direction is None:
        return False
    return any(
        o is not e and o.direction is not None
        and math.hypot(o.x - e.x, o.y - e.y) <= config.LINE_GAP_TIP_PARTNER_PX
        and e.direction[0] * o.direction[0] + e.direction[1] * o.direction[1] >= config.LINE_GAP_TIP_PARALLEL_DOT
        for o in ends
    )


def reference_facing_pairs(ends: list[lg._End]):  # type: ignore[no-untyped-def]
    out = []
    for i, a in enumerate(ends):
        for b in ends[i + 1 :]:
            if a.direction is None or b.direction is None or a.open_tip or b.open_tip:
                continue
            if min(a.stroke_px, b.stroke_px) <= config.LINE_GAP_MIN_STROKE_PX:
                continue
            vx, vy = b.x - a.x, b.y - a.y
            dist = math.hypot(vx, vy)
            if not config.LINE_GAP_MIN_END_DIST_PX <= dist <= config.LINE_GAP_MAX_END_DIST_PX:
                continue
            to_b = (vx / dist, vy / dist)
            if (lg._angle(a.direction, to_b) <= config.LINE_GAP_MAX_ANGLE_DEG
                    and lg._angle(b.direction, (-to_b[0], -to_b[1])) <= config.LINE_GAP_MAX_ANGLE_DEG):
                x0, y0 = max(0, min(a.x, b.x) - 2), max(0, min(a.y, b.y) - 2)
                box = (x0, y0, max(a.x, b.x) + 3 - x0, max(a.y, b.y) + 3 - y0)
                out.append((box, config.LINE_GAP_PAIR_CONFIDENCE, max(0.0, dist - config.LINE_GAP_END_SHRINK_PX)))
    return out


def test_open_tips_are_marked_exactly_as_when_every_end_was_compared_with_every_other() -> None:
    rng = np.random.default_rng(11)
    seen = set()
    for n in (0, 1, 2, 40, 300, 600):
        ends = random_ends(rng, n)
        got = [e.open_tip for e in lg._mark_open_tips(ends)]
        assert got == [reference_has_parallel_partner(e, ends) for e in ends], n
        seen.update(got)
    assert seen == {True, False}, "the random ends must exercise both outcomes"


def planted_pairs(rng: np.random.Generator, count: int, size: int) -> list[lg._End]:
    """Pairs of ends that face each other 3 to 15 px apart, a little off line, so the exact tests have both outcomes to decide."""
    ends = []
    for _ in range(count):
        ang = rng.uniform(0, math.tau)
        d = (math.cos(ang), math.sin(ang))
        x, y, gap = int(rng.integers(20, size - 20)), int(rng.integers(20, size - 20)), rng.uniform(3, 15)
        jitter = rng.uniform(-0.8, 0.8)
        back = (-d[0] * math.cos(jitter) + d[1] * math.sin(jitter), -d[1] * math.cos(jitter) - d[0] * math.sin(jitter))
        ends.append(lg._End(x, y, d, int(rng.integers(8, 60)), taper=1.0))
        ends.append(lg._End(int(round(x + d[0] * gap)), int(round(y + d[1] * gap)), back, int(rng.integers(8, 60)), taper=1.0))
    return ends


def test_facing_pairs_are_the_same_list_in_the_same_order() -> None:
    rng = np.random.default_rng(12)
    total = 0
    for n_random, n_pairs in ((0, 0), (1, 0), (0, 1), (60, 10), (200, 120), (400, 300)):
        ends = random_ends(rng, n_random, size=150) + planted_pairs(rng, n_pairs, 150)
        ends = [ends[i] for i in rng.permutation(len(ends))]  # the order the ends come in must not matter either
        got = lg.LineGapCheck._facing_pairs(ends)
        assert got == reference_facing_pairs(ends), (n_random, n_pairs)
        total += len(got)
        marked = lg._mark_open_tips(ends)
        assert lg.LineGapCheck._facing_pairs(marked) == reference_facing_pairs(marked)
    assert total > 50, "the planted pairs must give the comparison real pairs to find"


# ---------------------------------------------------------------- the paint test, on a window instead of the whole frame

def reference_paint_consequence(paint: np.ndarray, a: tuple[float, float], b: tuple[float, float]) -> bool:
    h, w = paint.shape[:2]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return False
    cx, cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    yy, xx = np.ogrid[:h, :w]
    dist = np.hypot(xx - cx, yy - cy)
    disc = dist <= config.LINE_GAP_DISC_PX
    ring = (dist > length / 2 + config.LINE_GAP_RING_START_PX) & (dist <= length / 2 + config.LINE_GAP_RING_END_PX)
    if not disc.any() or not ring.any():
        return False
    disc_groups = lg._groups(paint[disc])
    ring_groups = {k for k, n in lg._groups(paint[ring]).items() if n >= config.LINE_GAP_RING_MIN_PX}
    if max(disc_groups.values()) / int(disc.sum()) >= config.LINE_GAP_DISC_UNIFORM and len(ring_groups) >= 2:
        core = max(disc_groups, key=lambda k: disc_groups[k])
        if core[3] < 128:
            return False
        nx, ny = -dy / length, dx / length
        reach = max(lg._extent(paint, core, cx, cy, sign * nx, sign * ny, config.LINE_GAP_REGION_MIN_PX) for sign in (-1, 1))
        if reach >= config.LINE_GAP_REGION_MIN_PX:
            return True
    unpainted = lambda m: float((paint[m][:, 3] < 128).mean())  # noqa: E731
    return unpainted(disc) >= config.LINE_GAP_HOLE_DISC_SHARE and unpainted(ring) <= config.LINE_GAP_HOLE_RING_SHARE


def random_paint(rng: np.random.Generator, h: int = 90, w: int = 110) -> np.ndarray:
    paint = np.zeros((h, w, 4), np.uint8)
    colours = [(255, 220, 190, 255), (200, 40, 40, 255), (40, 40, 60, 255)]
    for _ in range(int(rng.integers(1, 5))):  # a few rectangles and discs of flat colour, some transparent gaps between
        c = colours[int(rng.integers(len(colours)))]
        if rng.random() < 0.5:
            x0, y0 = int(rng.integers(0, w - 10)), int(rng.integers(0, h - 10))
            paint[y0 : y0 + int(rng.integers(8, 60)), x0 : x0 + int(rng.integers(8, 70))] = c
        else:
            cv2.circle(paint, (int(rng.integers(0, w)), int(rng.integers(0, h))), int(rng.integers(4, 40)), c, -1)
    for _ in range(int(rng.integers(0, 3))):  # a leak: one colour pushed over a boundary
        cv2.circle(paint, (int(rng.integers(0, w)), int(rng.integers(0, h))), int(rng.integers(2, 9)), colours[int(rng.integers(3))], -1)
    return paint


def test_paint_consequence_on_a_window_equals_the_whole_frame_test() -> None:
    rng = np.random.default_rng(13)
    outcomes = set()
    for _ in range(1500):
        paint = random_paint(rng)
        h, w = paint.shape[:2]
        # ends anywhere, including on the border and right at the corners, where the window is clipped
        a = (int(rng.integers(0, w)), int(rng.integers(0, h)))
        b = (min(w - 1, max(0, a[0] + int(rng.integers(-14, 15)))), min(h - 1, max(0, a[1] + int(rng.integers(-14, 15)))))
        got, want = lg.paint_consequence(paint, a, b), reference_paint_consequence(paint, a, b)
        assert got == want, (a, b)
        outcomes.add(got)
    assert outcomes == {True, False}


# ---------------------------------------------------------------- DUST, on bounding boxes instead of whole-frame masks

def reference_dust_flags(cut):  # type: ignore[no-untyped-def]
    from animecheck.checks.dust import _components, _is_speck

    flags = []
    for layer, drawing in rg.iter_drawings(cut, "line"):
        line = rg.load(cut, "line", layer, drawing)
        frames = cut.timesheet.frames_showing(layer, drawing)
        n, labels, stats = _components(rg.line_mask(line))
        real = np.isin(labels, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] > config.DUST_REAL_LINE_MIN_PX])
        dist = cv2.distanceTransform((~real).astype(np.uint8), cv2.DIST_L2, 3)
        for i in range(1, n):
            if _is_speck(stats[i]) and dist[labels == i].min() > config.DUST_LINE_MARGIN_PX:
                flags.append(DustCheck._flag("line", layer, drawing, frames, stats[i], config.DUST_LINE_CONFIDENCE))
        paint = rg.load(cut, "paint", layer, drawing)
        if paint is None:
            continue
        enclosed = rg.enclosed_areas(line)
        inside_any = np.isin(enclosed.labels, enclosed.ids)
        pn, plabels, pstats = _components(paint[..., 3] > config.DUST_PAINT_ALPHA_MIN)
        for i in range(1, pn):
            if not _is_speck(pstats[i]):
                continue
            m = plabels == i
            if inside_any[m].any() or dist[m].min() <= config.DUST_LINE_MARGIN_PX:
                continue
            flags.append(DustCheck._flag("paint", layer, drawing, frames, pstats[i], config.DUST_PAINT_CONFIDENCE))
    return flags


def test_dust_finds_exactly_what_it_found_with_whole_frame_masks(tmp_path: Path) -> None:
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=5, presets=["hard"], width=640, height=360, drawings=6))
    inject_errors(clean, tmp_path / "broken", n_errors=24, seed=9)
    for root in (clean, tmp_path / "broken"):
        cut = load_cut(root)
        assert [f.model_dump() for f in DustCheck().run(cut)] == [f.model_dump() for f in reference_dust_flags(cut)]
    assert reference_dust_flags(load_cut(tmp_path / "broken")), "the injected dust must give the comparison something to compare"


# ================================================================ Palette and Flicker: regions, nearest colour, prepared line alpha

from animecheck.checks import registration as reg  # noqa: E402
from animecheck.checks.flicker import FlickerCheck  # noqa: E402
from animecheck.checks.palette import PaletteCheck  # noqa: E402


def reference_flat_regions(paint_rgba, line_rgba):  # type: ignore[no-untyped-def]
    """The region finder as it was: an int32 copy of the frame and whole-frame masks for every colour."""
    opaque = (paint_rgba[..., 3] > config.PALETTE_ALPHA_MIN).astype(np.uint8)
    k = 2 * config.PALETTE_ERODE_PX + 1
    cand = cv2.erode(opaque, np.ones((k, k), np.uint8)).astype(bool)
    if line_rgba is not None:
        m = 2 * config.PALETTE_LINE_MARGIN_PX + 1
        near = cv2.dilate(rg.line_mask(line_rgba).astype(np.uint8), np.ones((m, m), np.uint8)).astype(bool)
        cand &= ~near
    rgb = paint_rgba[..., :3].astype(np.int32)
    key = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    regions = []
    for value in np.unique(key[cand]):
        same = (cand & (key == value)).astype(np.uint8)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(same, connectivity=4)
        color = (int(value >> 16), int((value >> 8) & 255), int(value & 255))
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if area >= config.PALETTE_MIN_REGION_PX:
                regions.append(rg.Region(color, (x, y, w, h), labels[y : y + h, x : x + w] == i, area))
    return regions


def same_regions(a, b) -> bool:  # type: ignore[no-untyped-def]
    return len(a) == len(b) and all(
        x.color == y.color and x.bbox == y.bbox and x.area == y.area and x.mask.shape == y.mask.shape and np.array_equal(x.mask, y.mask)
        for x, y in zip(a, b)
    )


def random_painting(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    """Flat colours with transparent gaps, soft alpha edges, one-pixel specks and colours that sort differently as R,G,B or B,G,R."""
    palette = [(255, 0, 0), (0, 0, 255), (1, 2, 3), (3, 2, 1), (200, 40, 40), (40, 40, 200), (255, 220, 190), (0, 255, 0)]
    paint = np.zeros((h, w, 4), np.uint8)
    for _ in range(int(rng.integers(2, 9))):
        c = palette[int(rng.integers(len(palette)))]
        a = 255 if rng.random() < 0.8 else int(rng.integers(100, 140))  # some alpha right around the threshold
        if rng.random() < 0.5:
            x0, y0 = int(rng.integers(0, max(1, w - 4))), int(rng.integers(0, max(1, h - 4)))
            paint[y0 : y0 + int(rng.integers(3, max(4, h))), x0 : x0 + int(rng.integers(3, max(4, w)))] = (*c, a)
        else:
            cv2.circle(paint, (int(rng.integers(0, w)), int(rng.integers(0, h))), int(rng.integers(3, max(4, min(h, w) // 2))), (*c, a), -1)
    for _ in range(int(rng.integers(0, 12))):
        paint[int(rng.integers(0, h)), int(rng.integers(0, w))] = (*palette[int(rng.integers(len(palette)))], 255)
    return paint


def random_line(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    line = np.zeros((h, w, 4), np.uint8)
    for _ in range(int(rng.integers(0, 6))):
        cv2.line(line, (int(rng.integers(0, w)), int(rng.integers(0, h))), (int(rng.integers(0, w)), int(rng.integers(0, h))),
                 (20, 15, 15, 255), int(rng.integers(1, 4)))
    return line


def test_flat_regions_are_the_same_regions_in_the_same_order_as_with_whole_frame_masks() -> None:
    rng = np.random.default_rng(21)
    many = 0
    for trial in range(300):
        h, w = int(rng.integers(1, 110)), int(rng.integers(1, 130))
        paint = random_painting(rng, h, w)
        line = random_line(rng, h, w) if rng.random() < 0.7 else None
        want = reference_flat_regions(paint, line)
        assert same_regions(rg.flat_regions(paint, line), want), (trial, h, w)
        if line is not None:
            assert same_regions(rg.flat_regions(paint, line, rg.line_margin(line)), want), trial  # the caller's margin
        many += len(want) > 2
    assert many > 50, "the random paintings must give the comparison several regions to order"


def test_flat_regions_accept_a_slice_of_a_bigger_array() -> None:
    rng = np.random.default_rng(22)
    big = random_painting(rng, 120, 140)
    view = big[7:100, 11:130]  # not contiguous
    assert not view.flags["C_CONTIGUOUS"]
    assert same_regions(rg.flat_regions(view, None), reference_flat_regions(np.ascontiguousarray(view), None))


def test_flat_regions_on_real_cut_drawings_match(tmp_path: Path) -> None:
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=6, presets=["hard"], width=960, height=540, drawings=4))
    cut = load_cut(clean)
    for kind in ("paint", "shadow"):
        for layer, d in rg.iter_drawings(cut, kind):
            image, line = rg.load(cut, kind, layer, d), rg.load(cut, "line", layer, d)
            assert same_regions(rg.flat_regions(image, line), reference_flat_regions(image, line)), (kind, layer, d)


def test_make_nearest_gives_the_same_answers_as_nearest() -> None:
    rng = np.random.default_rng(23)
    cut = load_cut(Path(__file__).parent / "fixtures" / "cuts" / "clean")
    entries = rg.palette_entries(cut.palette, ("normal", "shadow", "highlight"))
    lookup = rg.make_nearest(entries)
    for _ in range(400):
        color = tuple(int(v) for v in rng.integers(0, 256, 3))
        for _repeat in range(2):  # the second ask is served from the memo
            e, de = lookup(color)
            re_, rde = rg.nearest(color, entries)
            assert e is re_ and de == rde


# ---------------------------------------------------------------- the whole checks, against the original code paths

def _reference_make_nearest(entries):  # type: ignore[no-untyped-def]
    return lambda color: rg.nearest(color, entries)


def _reference_prepare(cut, layer, drawing):  # type: ignore[no-untyped-def]
    img = rg.load(cut, "line", layer, drawing)
    if img is None or not (img[..., 3] > 0).any():
        return None
    return cv2.GaussianBlur(img[..., 3].astype(np.float32) / 255.0, (0, 0), config.REG_BLUR_SIGMA_PX)


def _as_reference(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Swap the original region finder, nearest-colour lookup and line preparation back in."""
    monkeypatch.setattr(rg, "flat_regions", lambda paint, line, near=None: reference_flat_regions(paint, line))
    monkeypatch.setattr(rg, "make_nearest", _reference_make_nearest)
    monkeypatch.setattr(reg, "_prepare", _reference_prepare)
    reg._CACHE.clear()


def _dump(flags):  # type: ignore[no-untyped-def]
    return [f.model_dump() for f in flags]


def test_palette_and_flicker_report_exactly_what_they_reported_before(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=8, presets=["hard"], width=800, height=450, drawings=12))
    broken = tmp_path / "b"
    inject_errors(clean, broken, n_errors=20, seed=3)
    for root in (clean, broken):
        reg._CACHE.clear()
        reg._PREPARED.clear()
        cut = load_cut(root)
        fast = {"palette": _dump(PaletteCheck().run(cut)), "flicker": _dump(FlickerCheck().run(cut))}
        with monkeypatch.context() as m:
            _as_reference(m)
            slow = {"palette": _dump(PaletteCheck().run(cut)), "flicker": _dump(FlickerCheck().run(cut))}
        assert fast == slow, root.name
    assert fast["palette"] and fast["flicker"], "the injected errors must give both checks something to report"


def test_prepared_line_alpha_is_the_same_array_and_follows_the_file(tmp_path: Path) -> None:
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=9, width=320, height=180, drawings=4))
    cut = load_cut(clean)
    reg._PREPARED.clear()
    for d in cut.drawings_on_disk("line", "A"):
        got = reg._prepare(cut, "A", d)
        assert np.array_equal(got, _reference_prepare(cut, "A", d))
        assert reg._prepare(cut, "A", d) is got  # served from the memo
    assert len(reg._PREPARED) <= reg._PREPARED_MAX
    d = cut.drawings_on_disk("line", "A")[0]
    first = reg._prepare(cut, "A", d)
    path = cut.path_for("line", "A", d)
    from PIL import Image

    im = Image.open(path).convert("RGBA")
    arr = np.asarray(im).copy()
    arr[10:20, 10:60] = (20, 15, 15, 255)  # edit the drawing on disk
    Image.fromarray(arr, "RGBA").save(path)
    changed = reg._prepare(load_cut(clean), "A", d)
    assert not np.array_equal(changed, first), "a changed file must not be served from the memo"
    assert np.array_equal(changed, _reference_prepare(load_cut(clean), "A", d))


def test_palette_reports_paint_flags_before_shadow_flags_whatever_the_drawing_order(tmp_path: Path) -> None:
    """One pass over the drawings must still list paint findings first, then shadow findings (kind order, as before)."""
    from PIL import Image

    clean = generate_cut(tmp_path / "c", GenerateParams(seed=4, width=640, height=360, drawings=4))
    cut = load_cut(clean)
    drawings = cut.drawings_on_disk("paint", "A")
    first, second = drawings[0], drawings[1]

    def recolour(kind: str, drawing: str) -> None:
        path = cut.path_for(kind, "A", drawing)
        arr = np.asarray(Image.open(path).convert("RGBA")).copy()
        opaque = arr[..., 3] == 255
        values, counts = np.unique(arr[opaque][:, :3], axis=0, return_counts=True)
        biggest = values[int(np.argmax(counts))]
        arr[opaque & np.all(arr[..., :3] == biggest, axis=2), :3] = (123, 77, 201)  # a colour no palette has
        Image.fromarray(arr, "RGBA").save(path)

    recolour("shadow", first)   # a shadow finding in the EARLIER drawing ...
    recolour("paint", second)   # ... and a paint finding in the LATER one
    flags = PaletteCheck().run(load_cut(clean))
    order = [f.drawing for f in flags]
    assert set(order) == {first, second}, "both the paint finding and the shadow finding must be reported"
    assert order == [second] * order.count(second) + [first] * order.count(first), "all paint findings come first, then all shadow findings"


def test_phase_correlation_does_not_change_the_arrays_it_is_given() -> None:
    """cv2.phaseCorrelate windows its inputs in place at some frame sizes; the memoised arrays must not be touched."""
    rng = np.random.default_rng(31)
    for h, w in ((720, 1280), (1080, 1920), (180, 320), (101, 203)):
        a, b = rng.random((h, w), dtype=np.float32), rng.random((h, w), dtype=np.float32)
        a0, b0 = a.copy(), b.copy()
        reg._correlate(a, b)
        assert np.array_equal(a, a0) and np.array_equal(b, b0), (h, w)


def test_shifts_along_a_sheet_are_the_same_with_and_without_the_prepared_memo(tmp_path: Path) -> None:
    """Consecutive pairs share a drawing; the shifts must equal those from freshly prepared arrays, at a size where the window is applied in place."""
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=12, presets=["hard"], width=1280, height=720, drawings=8))
    inject_errors(clean, tmp_path / "b", n_errors=12, seed=5)
    for root in (clean, tmp_path / "b"):
        cut = load_cut(root)
        for layer in cut.meta.layers:
            seq = reg.track_order(cut, layer)
            reg._CACHE.clear()
            reg._PREPARED.clear()
            got = [reg.line_shift(cut, layer, a, b) for a, b in zip(seq, seq[1:])]
            want = [reg._correlate(_reference_prepare(cut, layer, a), _reference_prepare(cut, layer, b)) for a, b in zip(seq, seq[1:])]
            assert got == want, (root.name, layer)


def test_registration_reports_the_same_whether_or_not_flicker_ran_first(tmp_path: Path) -> None:
    clean = generate_cut(tmp_path / "c", GenerateParams(seed=13, presets=["hard"], width=1280, height=720, drawings=10))
    broken = tmp_path / "b"
    inject_errors(clean, broken, n_errors=14, seed=6)
    from animecheck.checks.registration import RegistrationCheck

    cut = load_cut(broken)
    reg._CACHE.clear()
    reg._PREPARED.clear()
    alone = _dump(RegistrationCheck().run(cut))
    reg._CACHE.clear()
    reg._PREPARED.clear()
    FlickerCheck().run(cut)
    assert _dump(RegistrationCheck().run(cut)) == alone
