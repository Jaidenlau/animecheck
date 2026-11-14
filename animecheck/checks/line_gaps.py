"""7.4 Line gap check (線切れ). Best effort in v0: it must stay silent on clean art.

Two signals:
1. Pairs of skeleton endpoints a few px apart that point at each other (confidence 0.8).
2. A gap that the 5 px closing seals: a small bridge between two stroke ends that face each other and separates
   two regions which were joined through the gap (confidence 0.7). SPEC 7.4 step 4 words this as
   "merges two enclosed areas"; closing separates, it never merges, so the test is written that way.
Intentional open lines (hair strands, motion lines) are left alone: they have no partner end pointing back, and the two
edges of a tapering tip end side by side pointing the same way (``_End.open_tip``), which a real break never does.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import cv2
import numpy as np
from skimage.morphology import skeletonize

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag

_NEIGHBOURS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]  # orthogonal first


@dataclass(frozen=True)
class _End:
    x: int
    y: int
    direction: tuple[float, float] | None  # unit vector pointing out of the stroke
    stroke_px: int  # skeleton pixels in this stroke's connected piece
    open_tip: bool = False  # another end runs beside this one in the same direction: the two edges of a tapering tip
    taper: float | None = None  # line width over the last few px divided by the width a few px further back (1 = blunt end)


def _endpoints(skel: np.ndarray, dist: np.ndarray | None = None) -> list[_End]:
    """Skeleton endpoints with their direction; with ``dist`` (the distance transform of the line mask) also their taper."""
    s = skel.astype(np.uint8)
    count = cv2.filter2D(s, cv2.CV_8U, np.ones((3, 3), np.float32), borderType=cv2.BORDER_CONSTANT) - s
    ys, xs = np.nonzero(skel & (count == 1))
    if len(xs) == 0:
        return []
    _, labels, stats, _ = cv2.connectedComponentsWithStats(s, connectivity=8)
    h, w = skel.shape
    ends: list[_End] = []
    for x, y in zip(xs.tolist(), ys.tolist()):
        path = [(x, y)]
        seen = {(x, y)}
        for _ in range(max(config.LINE_GAP_DIR_STEPS, config.LINE_GAP_BODY_END_STEP)):
            cx, cy = path[-1]
            nxt = next(
                ((cx + dx, cy + dy) for dx, dy in _NEIGHBOURS
                 if 0 <= cx + dx < w and 0 <= cy + dy < h and skel[cy + dy, cx + dx] and (cx + dx, cy + dy) not in seen),
                None,
            )
            if nxt is None:
                break
            path.append(nxt)
            seen.add(nxt)
        direction = None
        far = path[min(config.LINE_GAP_DIR_STEPS, len(path) - 1)]
        if len(path) - 1 >= config.LINE_GAP_MIN_DIR_STEPS:
            dx, dy = x - far[0], y - far[1]
            norm = math.hypot(dx, dy)
            direction = (dx / norm, dy / norm) if norm else None
        taper = None
        if dist is not None and len(path) > config.LINE_GAP_BODY_START_STEP + 1:
            tip = np.mean([2 * dist[py, px] for px, py in path[: config.LINE_GAP_TIP_STEPS]])
            body = np.mean([2 * dist[py, px] for px, py in path[config.LINE_GAP_BODY_START_STEP : config.LINE_GAP_BODY_END_STEP]])
            taper = float(tip / body) if body > 0 else None
        ends.append(_End(x, y, direction, int(stats[labels[y, x], cv2.CC_STAT_AREA]), taper=taper))
    return _mark_open_tips(ends)


def _mark_open_tips(ends: list[_End]) -> list[_End]:
    """Set ``open_tip`` on every end that has a partner: another end close by pointing the same way. A hair strand or a brush
    tip ends as two edges side by side, and that opening is intentional; a real break leaves two ends that face each other,
    never two that point alike.

    Only ends within reach of each other are compared (the ends are sorted along x and a window is taken), and the test on
    them is the same arithmetic as comparing every pair: distance at most ``LINE_GAP_TIP_PARTNER_PX`` (integers, so the squared
    comparison is exact) and a dot product of the directions of at least ``LINE_GAP_TIP_PARALLEL_DOT``.
    """
    n = len(ends)
    xs = np.array([e.x for e in ends], np.float64)
    ys = np.array([e.y for e in ends], np.float64)
    has = np.array([e.direction is not None for e in ends])
    dx = np.array([e.direction[0] if e.direction is not None else 0.0 for e in ends])
    dy = np.array([e.direction[1] if e.direction is not None else 0.0 for e in ends])
    reach = config.LINE_GAP_TIP_PARTNER_PX
    order = np.argsort(xs, kind="stable")
    sx = xs[order]
    result: list[_End] = []
    for i, e in enumerate(ends):
        partner = False
        if has[i]:
            cand = order[np.searchsorted(sx, xs[i] - reach, "left") : np.searchsorted(sx, xs[i] + reach, "right")]
            cand = cand[(cand != i) & has[cand]]
            ox, oy = xs[cand] - xs[i], ys[cand] - ys[i]
            near = ox * ox + oy * oy <= reach * reach
            dot = dx[i] * dx[cand] + dy[i] * dy[cand]
            partner = bool(np.any(near & (dot >= config.LINE_GAP_TIP_PARALLEL_DOT)))
        result.append(replace(e, open_tip=partner))
    return result


def _face_each_other(a: _End, b: _End) -> bool:
    if a.direction is None or b.direction is None:
        return False
    vx, vy = b.x - a.x, b.y - a.y
    dist = math.hypot(vx, vy)
    if dist == 0:
        return False
    to_b = (vx / dist, vy / dist)
    return (_angle(a.direction, to_b) <= config.LINE_GAP_MAX_ANGLE_DEG
            and _angle(b.direction, (-to_b[0], -to_b[1])) <= config.LINE_GAP_MAX_ANGLE_DEG)


def _angle(a: tuple[float, float], b: tuple[float, float]) -> float:
    dot = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1]))
    return round(math.degrees(math.acos(dot)), 3)  # rounded so an exact 45 degrees is not lost to float noise


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def detect_gaps(line: np.ndarray) -> list[tuple[tuple[int, int, int, int], float, float]]:
    """The 7.4 detector on one line layer: (bbox x y w h, confidence, gap px) for each break found.

    Shared with 7.2, which only trusts a region that is enclosed solely by the closing when a
    line break is found on its boundary.
    """
    return analyse(line)[0]


def analyse(line: np.ndarray) -> tuple[list[tuple[tuple[int, int, int, int], float, float]], list[_End]]:
    """``detect_gaps`` plus the stroke ends it found them from, so the check does not extract the ends a second time."""
    mask = rg.line_mask(line)
    if not mask.any():
        return [], []
    ends = _endpoints(skeletonize(mask), cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3))
    found = LineGapCheck._facing_pairs(ends)
    found += [b for b in LineGapCheck._sealed(line, mask, ends) if not any(_overlaps(b[0], f[0]) for f in found)]
    # A soft edge is not a break: where faint line alpha runs the whole way between the two ends (anti-aliased or resized art whose
    # edge fell under the line threshold) nothing is reported, here or for 7.2, which trusts this detector.
    found = [g for g in found if (pair := _gap_ends(ends, g[0])) is None or not _soft_bridge(line[..., 3], pair[0], pair[1])]
    return found, ends


def gap_confidence(a: _End, b: _End, consequence: bool) -> float:
    """SPEC 7.4 steps 5 and 6: how sure is it that this break is worth a retake?

    0.9 when the paint shows it. 0.75 when the two ends are collinear and both blunt: one line cut cleanly in two, the
    width kept right up to each end. Anything else (tapering ends, ends side by side but not in line) is 0.4.
    """
    if consequence:
        return config.LINE_GAP_CONSEQUENCE_CONFIDENCE
    if a.direction is None or b.direction is None or a.taper is None or b.taper is None:
        return config.LINE_GAP_NO_CONSEQUENCE_CONFIDENCE
    vx, vy = b.x - a.x, b.y - a.y
    lateral = max(abs(a.direction[0] * vy - a.direction[1] * vx), abs(b.direction[0] * vy - b.direction[1] * vx))
    blunt = min(a.taper, b.taper) >= config.LINE_GAP_BLUNT_MIN_TAPER
    if blunt and lateral <= config.LINE_GAP_COLLINEAR_PX:
        return config.LINE_GAP_BLUNT_CONFIDENCE
    return config.LINE_GAP_NO_CONSEQUENCE_CONFIDENCE


def _gap_ends(ends: list[_End], bbox: tuple[int, int, int, int]) -> tuple[_End, _End] | None:
    """The two facing stroke ends inside a gap's box."""
    x, y, w, h = bbox
    m = config.LINE_GAP_BRIDGE_ENDPOINT_PX  # a sealed bridge's ends lie just outside its box
    inside = [e for e in ends if x - m <= e.x < x + w + m and y - m <= e.y < y + h + m]
    best = None
    for i, a in enumerate(inside):
        for b in inside[i + 1 :]:
            if _face_each_other(a, b):
                d = math.hypot(a.x - b.x, a.y - b.y)
                if best is None or d < best[0]:
                    best = (d, a, b)
    return None if best is None else (best[1], best[2])


def _groups(pixels: np.ndarray) -> dict[tuple[int, ...], int]:
    """Distinct paint values (RGBA, transparent included) among the given pixels, with their counts."""
    values, counts = np.unique(pixels, axis=0, return_counts=True)
    return {tuple(int(c) for c in v): int(n) for v, n in zip(values, counts)}


def _extent(paint: np.ndarray, value: tuple[int, ...], x: float, y: float, dx: float, dy: float, limit: int) -> int:
    """Steps from (x, y) along (dx, dy) while the paint keeps the value, up to ``limit``."""
    h, w = paint.shape[:2]
    for k in range(1, limit + 1):
        px, py = int(round(x + dx * k)), int(round(y + dy * k))
        if not (0 <= px < w and 0 <= py < h) or tuple(int(c) for c in paint[py, px]) != value:
            return k - 1
    return limit


def _separates_paints(paint: np.ndarray, a: tuple[float, float], b: tuple[float, float], baked: np.ndarray | None) -> bool:
    """Does the line between ends ``a`` and ``b`` have different paint on its two sides? Looked at LINE_GAP_SIDE_PX off the line at
    each end and in the middle. True when any of the three pairs differs; when no pair can be read (baked line, off the frame) the
    answer is True, so an unreadable case keeps the earlier behaviour."""
    h, w = paint.shape[:2]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return True
    nx, ny = -dy / length, dx / length
    known = False
    for px, py in (a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), b):
        sides = []
        for sign in (-1, 1):
            x, y = int(round(px + sign * nx * config.LINE_GAP_SIDE_PX)), int(round(py + sign * ny * config.LINE_GAP_SIDE_PX))
            if 0 <= x < w and 0 <= y < h and not (baked is not None and baked[y, x]):
                sides.append(tuple(int(c) for c in paint[y, x]))
        if len(sides) == 2:
            known = True
            if sides[0] != sides[1]:
                return True
    return not known


def paint_consequence(
    paint: np.ndarray, a: tuple[float, float], b: tuple[float, float], line_rgb: tuple[int, int, int] | None = None, require_separation: bool = False
) -> bool:
    """SPEC 7.4 step 5: does the paint show the break between line ends ``a`` and ``b``?

    Looked at with a small disc at the middle of the gap and a ring beyond it.
    (a) Paint leaks: the ring holds two or more different paint values (transparent counts as one) while the disc holds
        just one: one part's paint ran across the line. With correct paint the disc straddles the boundary and holds both.
    (b) An unpainted region results: a good part of the disc is unpainted while the ring is almost fully painted.
    A leak is paint, so a bare core (the background strip of a finger slit between two outlines) is not one.
    A leak happens in a real region: the core's paint must run at least ``LINE_GAP_REGION_MIN_PX`` across the line on one
    side. A hair-thin sliver of paint (a tapered tip, a strand between two outlines) has no boundary to leak across.
    ``line_rgb`` is the palette's line colour: paint pixels of that colour are the line baked into a flattened paint layer, so they are
    left out of every count (they are not a second paint value). ``require_separation`` (used for a pair of facing stroke ends, not for a
    gap sealed between two enclosed areas, where two regions are the premise) adds: the paint on the two sides of the line must differ,
    else the stroke is a decoration inside one region and a colour edge nearby is not a leak.
    """
    h, w = paint.shape[:2]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return False
    cx, cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    # Everything below lies within ``reach`` of the gap's middle, so the distances and masks are built for that window only
    # (the same pixels get the same values as on the whole frame, so nothing found changes; a 5 Mpx grid per gap was the cost).
    reach = max(length / 2 + config.LINE_GAP_RING_END_PX, config.LINE_GAP_DISC_PX)
    x0, x1 = max(0, math.floor(cx - reach) - 1), min(w, math.ceil(cx + reach) + 2)
    y0, y1 = max(0, math.floor(cy - reach) - 1), min(h, math.ceil(cy + reach) + 2)
    win = paint[y0:y1, x0:x1]
    dist = np.hypot(np.arange(x0, x1)[None, :] - cx, np.arange(y0, y1)[:, None] - cy)
    disc = dist <= config.LINE_GAP_DISC_PX
    ring = (dist > length / 2 + config.LINE_GAP_RING_START_PX) & (dist <= length / 2 + config.LINE_GAP_RING_END_PX)
    if not disc.any() or not ring.any():
        return False
    full_baked = None
    if line_rgb is not None:
        baked = (np.abs(win[..., :3].astype(int) - np.array(line_rgb)).max(axis=2) <= config.LINE_GAP_BAKED_LINE_TOL) & (win[..., 3] >= 128)
        disc, ring = disc & ~baked, ring & ~baked
        if not disc.any() or not ring.any():
            return False
        full_baked = (np.abs(paint[..., :3].astype(int) - np.array(line_rgb)).max(axis=2) <= config.LINE_GAP_BAKED_LINE_TOL) & (paint[..., 3] >= 128)
    disc_groups = _groups(win[disc])
    ring_groups = {k for k, n in _groups(win[ring]).items() if n >= config.LINE_GAP_RING_MIN_PX}
    if max(disc_groups.values()) / int(disc.sum()) >= config.LINE_GAP_DISC_UNIFORM and len(ring_groups) >= 2:
        core = max(disc_groups, key=lambda k: disc_groups[k])
        if core[3] < 128:
            return False  # one part's paint ran across, so the middle is paint; a bare strip between two outlines (a finger slit) is not
        if require_separation and not _separates_paints(paint, a, b, full_baked):
            return False  # the same paint on both sides of the line: a decoration inside one region, nothing leaked
        nx, ny = -dy / length, dx / length
        reach = max(_extent(paint, core, cx, cy, sign * nx, sign * ny, config.LINE_GAP_REGION_MIN_PX) for sign in (-1, 1))
        if reach >= config.LINE_GAP_REGION_MIN_PX:
            return True
    unpainted = lambda m: float((win[m][:, 3] < 128).mean())  # noqa: E731
    return unpainted(disc) >= config.LINE_GAP_HOLE_DISC_SHARE and unpainted(ring) <= config.LINE_GAP_HOLE_RING_SHARE


def _soft_bridge(alpha: np.ndarray, a: _End, b: _End) -> bool:
    """True when faint line alpha runs the whole way between two stroke ends: the line is only soft there (anti-aliased or
    resized art whose edge fell under the line threshold), not broken. A real break is clear: alpha 0 in its middle."""
    n = int(max(abs(b.x - a.x), abs(b.y - a.y)))
    if n < 2:
        return False
    near = cv2.dilate(alpha, np.ones((config.LINE_GAP_SOFT_DILATE_PX,) * 2, np.uint8))  # the bridge is a straight line between two skeleton points, the stroke may bend by a pixel
    xs = np.rint(np.linspace(a.x, b.x, n + 1)[1:-1]).astype(int)
    ys = np.rint(np.linspace(a.y, b.y, n + 1)[1:-1]).astype(int)
    return bool(near[ys, xs].min() >= config.LINE_GAP_SOFT_MIN_ALPHA)


class LineGapCheck(Check):
    code = "LINE_GAP"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        for layer, drawing in rg.iter_drawings(cut, "line"):
            line = rg.load(cut, "line", layer, drawing)
            assert line is not None
            frames = cut.timesheet.frames_showing(layer, drawing)
            paint = rg.load(cut, "paint", layer, drawing)
            gaps, ends = analyse(line)
            for bbox, conf, gap in gaps:
                if paint is not None:
                    pair = _gap_ends(ends, bbox)  # every flag has two facing ends (SPEC 7.4); none found means nothing to judge by
                    if pair is None:
                        conf = config.LINE_GAP_NO_CONSEQUENCE_CONFIDENCE
                    else:
                        conf = gap_confidence(pair[0], pair[1], paint_consequence(paint, (pair[0].x, pair[0].y), (pair[1].x, pair[1].y), cut.palette.line_color, conf == config.LINE_GAP_PAIR_CONFIDENCE))
                flags.append(
                    Flag(
                        code="LINE_GAP", layer=layer, drawing=drawing, frames=frames, bbox=bbox,
                        confidence=conf, severity="medium",
                        message_ja=f"線が途切れています（約{gap:.0f}px）",
                        message_en=f"Line is broken: about {gap:.0f} px gap between two stroke ends",
                        expected="continuous line", found=f"gap of about {gap:.0f} px",
                    )
                )
        self._in_the_art(cut, flags)
        return flags

    @staticmethod
    def _in_the_art(cut: Cut, flags: list[Flag]) -> None:
        """A break on the frame's edge (a stroke that leaves the picture), or the same break near the same place on the drawing before or after (in drawing-number order), is how the cel is
        drawn, not one drawing's slip: below the display threshold. Measured on 30 clean near-real cuts: 4 of the 9 gaps shown, against
        none of the 59 injected gaps found there and none of the 54 on evalset50_v8 (precision over recall)."""
        from animecheck.checks.registration import track_order

        radius = config.LINE_GAP_PERSISTENT_RADIUS_RATIO * cut.meta.height
        orders = {layer: track_order(cut, layer) for layer in {f.layer for f in flags}}
        centres = [(f, (f.bbox[0] + f.bbox[2] / 2, f.bbox[1] + f.bbox[3] / 2)) for f in flags if f.bbox is not None]
        demote = []
        for f, (cx, cy) in centres:
            if f.confidence < config.REPORT_MIN_CONFIDENCE or f.bbox is None:
                continue
            x, y, w, h = f.bbox
            edge = x <= 0 or y <= 0 or x + w >= cut.meta.width or y + h >= cut.meta.height
            order = orders[f.layer]
            at = order.index(f.drawing) if f.drawing in order else -10
            twins = {g.drawing for g, (gx, gy) in centres if g.layer == f.layer and g.drawing in order and abs(order.index(g.drawing) - at) == 1 and (gx - cx) ** 2 + (gy - cy) ** 2 <= radius * radius}
            if edge or len(twins) >= config.LINE_GAP_PERSISTENT_MIN_DRAWINGS:
                demote.append(f)
        for f in demote:
            f.confidence = min(f.confidence, config.LINE_GAP_ART_CONFIDENCE)

    @staticmethod
    def _facing_pairs(ends: list[_End]) -> list[tuple[tuple[int, int, int, int], float, float]]:
        out = []
        n = len(ends)
        if n < 2:
            return out
        xs = np.array([e.x for e in ends], np.float64)
        ys = np.array([e.y for e in ends], np.float64)
        usable = np.array([e.direction is not None and not e.open_tip for e in ends])
        order = np.argsort(xs, kind="stable")
        sx = xs[order]
        reach = config.LINE_GAP_MAX_END_DIST_PX + 1  # a window that holds every pair the exact test below can accept
        lo2, hi2 = (config.LINE_GAP_MIN_END_DIST_PX - 1) ** 2, reach**2
        for i, a in enumerate(ends):
            if not usable[i]:
                continue
            cand = order[np.searchsorted(sx, xs[i] - reach, "left") : np.searchsorted(sx, xs[i] + reach, "right")]
            cand = cand[(cand > i) & usable[cand]]
            ox, oy = xs[cand] - xs[i], ys[cand] - ys[i]
            d2 = ox * ox + oy * oy
            for j in np.sort(cand[(d2 >= lo2) & (d2 <= hi2)]).tolist():  # the exact tests, on the few that are close enough
                b = ends[j]
                if a.direction is None or b.direction is None or a.open_tip or b.open_tip:
                    continue
                if min(a.stroke_px, b.stroke_px) <= config.LINE_GAP_MIN_STROKE_PX:
                    continue
                vx, vy = b.x - a.x, b.y - a.y
                dist = math.hypot(vx, vy)
                if not config.LINE_GAP_MIN_END_DIST_PX <= dist <= config.LINE_GAP_MAX_END_DIST_PX:
                    continue
                to_b = (vx / dist, vy / dist)
                if (_angle(a.direction, to_b) <= config.LINE_GAP_MAX_ANGLE_DEG
                        and _angle(b.direction, (-to_b[0], -to_b[1])) <= config.LINE_GAP_MAX_ANGLE_DEG):
                    x0, y0 = max(0, min(a.x, b.x) - 2), max(0, min(a.y, b.y) - 2)
                    box = (x0, y0, max(a.x, b.x) + 3 - x0, max(a.y, b.y) + 3 - y0)
                    out.append((box, config.LINE_GAP_PAIR_CONFIDENCE, max(0.0, dist - config.LINE_GAP_END_SHRINK_PX)))
        return out

    @staticmethod
    def _sealed(line: np.ndarray, mask: np.ndarray, ends: list[_End]) -> list[tuple[tuple[int, int, int, int], float, float]]:
        k = config.MISSED_CLOSE_PX
        closed = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((k, k), np.uint8)).astype(bool)
        bridges = closed & ~mask
        if not bridges.any() or not ends:
            return []
        enclosed = rg.enclosed_areas(line)
        if not enclosed.ids:
            return []
        n, blabels, stats, _ = cv2.connectedComponentsWithStats(bridges.astype(np.uint8), connectivity=8)
        out = []
        ex = np.array([e.x for e in ends])
        ey = np.array([e.y for e in ends])
        free_end = np.array([not e.open_tip for e in ends])
        enclosed_ids = set(enclosed.ids)
        fh, fw = blabels.shape
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if area > config.LINE_GAP_BRIDGE_MAX_PX or max(w, h) > config.LINE_GAP_BRIDGE_MAX_SIDE_PX:
                continue
            m = config.LINE_GAP_BRIDGE_ENDPOINT_PX
            near = [ends[k] for k in np.flatnonzero((ex >= x - m) & (ex < x + w + m) & (ey >= y - m) & (ey < y + h + m) & free_end)]
            # SPEC 7.4: only a break whose two ends point at each other. One lone end next to a bridge could just as well be an
            # intentional open end (a hair strand stopping near the body line), so it is not flagged.
            if not any(_face_each_other(a, b) for i, a in enumerate(near) for b in near[i + 1 :]):
                continue
            # the ring is one pixel around the bridge, so the bridge's box plus a margin holds all of it
            y0, y1, x0, x1 = max(0, y - 2), min(fh, y + h + 2), max(0, x - 2), min(fw, x + w + 2)
            own = blabels[y0:y1, x0:x1] == i
            ring = cv2.dilate(own.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~own
            touching = {int(v) for v in np.unique(enclosed.labels[y0:y1, x0:x1][ring]) if v > 0}
            if len(touching) >= 2 and touching & enclosed_ids:
                out.append(((x, y, w, h), config.LINE_GAP_SEAL_CONFIDENCE, float(max(w, h))))
        return out
