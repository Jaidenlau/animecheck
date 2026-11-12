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
