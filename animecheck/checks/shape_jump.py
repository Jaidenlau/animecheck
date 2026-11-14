"""7.16 Shape jump check (影・ハイライトの形飛び): a shadow or highlight that changes shape, jumps or vanishes in one drawing.

Only judged where the line art is steady across three consecutive drawings (p, n, q) of one layer: the figure's shift is small and the
lines of the neighbours lie on the lines of n. The plane's masks of p and q are moved onto n; what n has far from both neighbours
("extra") or what both neighbours have deeply and n lacks ("missing") is a candidate, and only when p and q agree around it. Everything
else (a moving figure, a redrawn line, a shadow that travels from p to q, an unestimable shift) is not judged: a miss, never a false alarm.
Confidence stays low (0.5) except for clear cases (0.7): a deliberate in-between looks the same.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.checks.registration import line_shift
from animecheck.schemas import Cut, Flag

PLANE_NAMES = {"shadow": ("影", "shadow"), "shadow2": ("影2", "second shadow"), "highlight": ("ハイライト", "highlight")}


def _scale(cut: Cut) -> float:
    return max(1.0, cut.meta.height / 1080.0)


def _ellipse(radius: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))


def _translate(mask: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """``mask`` moved by (dx, dy) px; what leaves the frame is dropped, what enters is empty."""
    h, w = mask.shape
    out = np.zeros_like(mask)
    x0, x1 = max(0, dx), min(w, w + dx)
    y0, y1 = max(0, dy), min(h, h + dy)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = mask[y0 - dy : y1 - dy, x0 - dx : x1 - dx]
    return out


def _coverage(a: np.ndarray, b: np.ndarray, near: np.ndarray) -> float:
    """Share of ``a``'s pixels within the dilated ``b`` (``near`` is the structuring element)."""
    n = int(a.sum())
    if n == 0:
        return 1.0 if not b.any() else 0.0
    return float((a & cv2.dilate(b.astype(np.uint8), near).astype(bool)).sum()) / n


@dataclass
class _Pair:
    """The figure's move between two consecutive drawings and how well the line art agrees after it."""

    dx: int
    dy: int
    shift: float  # length of the estimated shift, px
    coverage: float  # the worse of the two directions


def _pair(cut: Cut, layer: str, a: str, b: str, line_a: np.ndarray, line_b: np.ndarray, scale: float) -> _Pair | None:
    est = line_shift(cut, layer, a, b)
    if est is None:
        return None
    dx, dy = round(est[0]), round(est[1])
    near = _ellipse(config.SHAPE_LINE_NEAR_PX)
    moved = _translate(line_a, dx, dy)  # a onto b's position
    cov = min(_coverage(moved, line_b, near), _coverage(line_b, moved, near))
    return _Pair(dx, dy, float(np.hypot(*est)), cov)


class ShapeJumpCheck(Check):
    code = "SHAPE_JUMP"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        for layer in cut.timesheet.layers:
            if cut.is_skipped(layer):
                continue
            for plane in config.SHAPE_PLANES:
                if cut.files.get(plane, {}).get(layer):
                    flags += self._plane(cut, layer, plane)
        return sorted(flags, key=lambda f: (f.layer, f.drawing, f.bbox or (0, 0, 0, 0)))

    @staticmethod
    def _sequence(cut: Cut, layer: str, plane: str) -> list[str]:
        """Drawings in sheet order, holds collapsed, that have both a line file and a file of this plane."""
        seq: list[str] = []
        for f in cut.timesheet.frames:
            d = cut.timesheet.rows[f].get(layer)
            if d is not None and cut.path_for("line", layer, d) and cut.path_for(plane, layer, d) and (not seq or seq[-1] != d):
                seq.append(d)
        return seq

    def _plane(self, cut: Cut, layer: str, plane: str) -> list[Flag]:
        seq = self._sequence(cut, layer, plane)
        if len(seq) < 3:
            return []
        scale = _scale(cut)
        lines: dict[str, np.ndarray] = {}
        planes: dict[str, np.ndarray] = {}

        def line(d: str) -> np.ndarray:
            if d not in lines:
                lines[d] = rg.load(cut, "line", layer, d)[..., 3] > config.LINE_ALPHA_MIN  # type: ignore[index]
            return lines[d]

        def mask(d: str) -> np.ndarray:
            if d not in planes:
                planes[d] = rg.load(cut, plane, layer, d)[..., 3] > 128  # type: ignore[index]
            return planes[d]

        pairs: dict[int, _Pair | None] = {}

        def pair(i: int) -> _Pair | None:  # drawings i -> i + 1
            if i not in pairs:
                pairs[i] = _pair(cut, layer, seq[i], seq[i + 1], line(seq[i]), line(seq[i + 1]), scale)
            return pairs[i]

        flags: list[Flag] = []
        limit = config.SHAPE_MAX_LINE_SHIFT_PX * scale
        for k in range(1, len(seq) - 1):
            pn, nq = pair(k - 1), pair(k)
            if pn is None or nq is None:
                continue
            if max(pn.shift, nq.shift) > limit or min(pn.coverage, nq.coverage) < config.SHAPE_LINE_COVERAGE:
                continue  # the figure moved or the line art changed: not judged
            flags += self._triplet(cut, layer, plane, seq, k, mask, pn, nq, scale)
        return flags

    def _triplet(self, cut, layer, plane, seq, k, mask, pn: _Pair, nq: _Pair, scale: float) -> list[Flag]:  # type: ignore[no-untyped-def]
        n_mask = mask(seq[k])
        p_mask = _translate(mask(seq[k - 1]), pn.dx, pn.dy)  # p onto n
        q_mask = _translate(mask(seq[k + 1]), -nq.dx, -nq.dy)  # q onto n
        r = max(2, round(config.SHAPE_TOLERANCE_PX * scale))
        ker = _ellipse(r)
        either = (p_mask | q_mask).astype(np.uint8)
        both = (p_mask & q_mask).astype(np.uint8)
        extra = n_mask & ~cv2.dilate(either, ker).astype(bool)
        missing = cv2.erode(both, ker).astype(bool) & ~cv2.dilate(n_mask.astype(np.uint8), ker).astype(bool)
        min_area = config.SHAPE_MIN_AREA_PX * scale * scale
        flags: list[Flag] = []
        for kind, cand in (("extra", extra), ("missing", missing)):
            if not cand.any():
                continue
            count, labels, stats, _ = cv2.connectedComponentsWithStats(cand.astype(np.uint8), connectivity=8)
            for i in range(1, count):
                x, y, w, h, area = (int(v) for v in stats[i])
                if area < min_area:
                    continue
                grow = config.SHAPE_WINDOW_GROW * r
                H, W = n_mask.shape
                x0, y0, x1, y1 = max(0, x - grow), max(0, y - grow), min(W, x + w + grow), min(H, y + h + grow)
                pw, qw = p_mask[y0:y1, x0:x1], q_mask[y0:y1, x0:x1]
                union = int((pw | qw).sum())
                agree = 1.0 if union == 0 else int((pw & qw).sum()) / union
                if agree < config.SHAPE_NEIGHBOUR_AGREE:
                    continue  # the neighbours disagree here: a shadow that travels, not an odd drawing
                strong = (
                    max(pn.shift, nq.shift) <= config.SHAPE_STRONG_LINE_SHIFT_PX * scale
                    and min(pn.coverage, nq.coverage) >= config.SHAPE_STRONG_COVERAGE
                    and agree >= config.SHAPE_STRONG_AGREE
                    and area >= config.SHAPE_STRONG_AREA_FACTOR * min_area
                )
                flags.append(self._flag(cut, layer, plane, seq, k, kind, (x, y, w, h), strong))
        return flags

    @staticmethod
    def _flag(cut: Cut, layer: str, plane: str, seq: list[str], k: int, kind: str, bbox: tuple[int, int, int, int], strong: bool) -> Flag:
        ja_name, en_name = PLANE_NAMES[plane]
        d, before, after = seq[k], seq[k - 1], seq[k + 1]
        if kind == "extra":
            ja = f"{ja_name}が{d}だけ前後の動画（{before}・{after}）にない場所に現れています"
            en = f"The {en_name} appears in drawing {d} where drawings {before} and {after} have none"
            expected, found = f"no {en_name} here, as in {before} and {after}", f"{en_name} present"
        else:
            ja = f"{ja_name}が{d}だけ消えている、または別の場所に動いています（前後の動画：{before}・{after}）"
            en = f"The {en_name} is missing or moved away in drawing {d}; drawings {before} and {after} have it here"
            expected, found = f"{en_name} here, as in {before} and {after}", f"no {en_name}"
        return Flag(
            code="SHAPE_JUMP", layer=layer, drawing=d, frames=cut.timesheet.frames_showing(layer, d), bbox=bbox,
            confidence=config.SHAPE_STRONG_CONFIDENCE if strong else config.SHAPE_CONFIDENCE,
            severity="medium" if strong else "low", message_ja=ja, message_en=en, expected=expected, found=found,
        )


def judgeable(cut: Cut, layer: str, plane: str, drawing: str) -> bool:
    """True when the check can judge ``drawing`` at all: it has a neighbour on each side and the line art is steady across the three."""
    seq = ShapeJumpCheck._sequence(cut, layer, plane)
    if drawing not in seq or not 0 < seq.index(drawing) < len(seq) - 1:
        return False
    k, scale = seq.index(drawing), _scale(cut)
    line = lambda d: rg.load(cut, "line", layer, d)[..., 3] > config.LINE_ALPHA_MIN  # type: ignore[index]  # noqa: E731
    pn = _pair(cut, layer, seq[k - 1], seq[k], line(seq[k - 1]), line(seq[k]), scale)
    nq = _pair(cut, layer, seq[k], seq[k + 1], line(seq[k]), line(seq[k + 1]), scale)
    return (pn is not None and nq is not None and max(pn.shift, nq.shift) <= config.SHAPE_MAX_LINE_SHIFT_PX * scale
            and min(pn.coverage, nq.coverage) >= config.SHAPE_LINE_COVERAGE)
