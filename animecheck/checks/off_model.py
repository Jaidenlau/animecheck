"""7.20 Off-model check (作画崩れ): a character's shape that goes wrong in one drawing while the rest of the drawing matches its neighbours.

Judged like the shape-jump check (7.16), on the character's outline (the painted area together with the line art) instead of a shadow:
only where three consecutive drawings (p, n, q of one layer) are the same figure (it moves a few pixels at most and most of n's line
art lies on its neighbours'), and only where p and q agree with each other around the place and n alone differs from both by a patch
of real size. A deformed head, a limb that swells, a face that slides: the line art in that patch is different too, while everything
outside it matches. A change of the paint alone (the line unchanged) is not an off-model drawing; the other checks see it.

An odd drawing between two like ones is also what an intended pose, a blink or a smear looks like, so the confidence is low (0.45, the
low-confidence list) by default. It is raised to 0.65 only when the evidence is strong: two drawings on each side of n all agree with
each other there (a held pose, not a motion that passes through it), the figure hardly moves, the line art outside the patch matches
almost exactly, and the patch is large. Never above 0.65. Nothing else is judged: a moving figure, a redrawn line, neighbours that
disagree, the first and last drawings.
"""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.checks.shape_jump import _coverage, _ellipse, _Pair, _pair, _scale, _translate
from animecheck.schemas import Cut, Flag


class OffModelCheck(Check):
    code = "OFF_MODEL"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        for layer in cut.timesheet.layers:
            if cut.is_skipped(layer):
                continue
            seq = self._sequence(cut, layer)
            if len(seq) >= 3:
                flags += self._layer(cut, layer, seq)
        return sorted(flags, key=lambda f: (f.layer, f.drawing, f.bbox or (0, 0, 0, 0)))

    @staticmethod
    def _sequence(cut: Cut, layer: str) -> list[str]:
        """Drawings in sheet order, holds collapsed, that have both a line file and a paint file."""
        seq: list[str] = []
        for f in cut.timesheet.frames:
            d = cut.timesheet.rows[f].get(layer)
            if d is not None and cut.path_for("line", layer, d) and cut.path_for("paint", layer, d) and (not seq or seq[-1] != d):
                seq.append(d)
        return seq

    def _layer(self, cut: Cut, layer: str, seq: list[str]) -> list[Flag]:
        scale = _scale(cut)
        lines: dict[str, np.ndarray] = {}
        shapes: dict[str, np.ndarray] = {}

        def line(d: str) -> np.ndarray:
            if d not in lines:
                lines[d] = rg.load(cut, "line", layer, d)[..., 3] > config.LINE_ALPHA_MIN  # type: ignore[index]
            return lines[d]

        def shape(d: str) -> np.ndarray:
            if d not in shapes:
                paint = rg.load(cut, "paint", layer, d)[..., 3] > 128  # type: ignore[index]
                shapes[d] = paint | line(d)
            return shapes[d]

        pairs: dict[int, _Pair | None] = {}

        def pair(i: int) -> _Pair | None:  # drawings i -> i + 1
            if i not in pairs:
                pairs[i] = _pair(cut, layer, seq[i], seq[i + 1], line(seq[i]), line(seq[i + 1]), scale)
            return pairs[i]

        flags: list[Flag] = []
        limit = config.OFF_MAX_SHIFT_PX * scale
        for k in range(1, len(seq) - 1):
            pn, nq = pair(k - 1), pair(k)
            if pn is None or nq is None:
                continue
            if max(pn.shift, nq.shift) > limit or min(pn.coverage, nq.coverage) < config.OFF_LINE_COVERAGE:
                continue  # the figure moved or the line art was redrawn: not judged
            flags += self._triplet(cut, layer, seq, k, line, shape, pair, scale)
        return flags

    def _triplet(self, cut, layer, seq, k, line, shape, pair, scale: float) -> list[Flag]:  # type: ignore[no-untyped-def]
        pn, nq = pair(k - 1), pair(k)
        n_shape = shape(seq[k])
        p_shape = _translate(shape(seq[k - 1]), pn.dx, pn.dy)
        q_shape = _translate(shape(seq[k + 1]), -nq.dx, -nq.dy)
        n_line = line(seq[k])
        p_line = _translate(line(seq[k - 1]), pn.dx, pn.dy)
        q_line = _translate(line(seq[k + 1]), -nq.dx, -nq.dy)
        r = max(2, round(config.OFF_TOLERANCE_PX * scale))
        ker = _ellipse(r)
        either = (p_shape | q_shape).astype(np.uint8)
        both = (p_shape & q_shape).astype(np.uint8)
        extra = n_shape & ~cv2.dilate(either, ker).astype(bool)
        missing = cv2.erode(both, ker).astype(bool) & ~cv2.dilate(n_shape.astype(np.uint8), ker).astype(bool)
        min_area = config.OFF_MIN_AREA_PX * scale * scale
        near = _ellipse(config.SHAPE_LINE_NEAR_PX)
        H, W = n_shape.shape
        found: list[tuple[str, tuple[int, int, int, int], int, tuple[int, int, int, int], float]] = []
        for kind, cand in (("extra", extra), ("missing", missing)):
            if not cand.any():
                continue
            count, _labels, stats, _ = cv2.connectedComponentsWithStats(cand.astype(np.uint8), connectivity=8)
            for i in range(1, count):
                x, y, w, h, area = (int(v) for v in stats[i])
                if area < min_area:
                    continue
                grow = config.SHAPE_WINDOW_GROW * r
                x0, y0, x1, y1 = max(0, x - grow), max(0, y - grow), min(W, x + w + grow), min(H, y + h + grow)
                pw, qw = p_shape[y0:y1, x0:x1], q_shape[y0:y1, x0:x1]
                union = int((pw | qw).sum())
                agree = 1.0 if union == 0 else int((pw & qw).sum()) / union
                if agree < config.SHAPE_NEIGHBOUR_AGREE:
                    continue  # the neighbours disagree here: a motion passing through, not an odd drawing
                lg = config.OFF_LINE_WINDOW_GROW * r
                tight = (max(0, x - lg), max(0, y - lg), min(W, x + w + lg), min(H, y + h + lg))
                if not self._line_changed(n_line, p_line, q_line, tight, near):
                    continue  # the line art did not change there: not a drawing off model (a paint change is for the other checks)
                found.append((kind, (x, y, w, h), area, (x0, y0, x1, y1), agree))
        if not found:
            return []
        # "The rest of the drawing matches": n's line art outside every patch's window (a deformed head is two patches, one each side).
        outside = n_line.copy()
        for _, _, _, (x0, y0, x1, y1), _ in found:
            outside[y0:y1, x0:x1] = False
        cov_out = _coverage(outside, p_line | q_line, near)
        if cov_out < config.OFF_OUTSIDE_COVERAGE_MIN:
            return []  # the rest of the drawing does not match either: a redraw, not a deformation of one part
        flags: list[Flag] = []
        for kind, bbox, area, window, agree in found:
            strong = (
                max(pn.shift, nq.shift) <= config.OFF_STRONG_SHIFT_PX * scale
                and cov_out >= config.OFF_STRONG_OUTSIDE_COVERAGE
                and agree >= config.OFF_STRONG_AGREE
                and area >= config.OFF_STRONG_AREA_FACTOR * min_area
                and self._held_pose(seq, k, shape, pair, window, pn, nq, p_shape, q_shape)
            )
            flags.append(self._flag(cut, layer, seq, k, kind, bbox, strong, area))
        return flags

    @staticmethod
    def _line_changed(n_line: np.ndarray, p_line: np.ndarray, q_line: np.ndarray, box: tuple[int, int, int, int], near: np.ndarray) -> bool:
        """Inside the window, does n's line art differ from both neighbours' (a share of its pixels, or theirs, away from the other's)?"""
        x0, y0, x1, y1 = box
        n = n_line[y0:y1, x0:x1]
        pq = (p_line | q_line)[y0:y1, x0:x1]
        if not n.any() and not pq.any():
            return False
        n_far = n & ~cv2.dilate(pq.astype(np.uint8), near).astype(bool)
        pq_far = pq & ~cv2.dilate(n.astype(np.uint8), near).astype(bool)
        share = max(int(n_far.sum()) / max(1, int(n.sum())), int(pq_far.sum()) / max(1, int(pq.sum())))
        return share >= config.OFF_LINE_CHANGE_SHARE

    @staticmethod
    def _held_pose(seq, k, shape, pair, box, pn, nq, p_shape, q_shape) -> bool:  # type: ignore[no-untyped-def]
        """True when the two drawings before n and the two after it all agree with each other in the window: n is the one odd drawing of a
        steady pose, not a motion passing through. Needs two drawings on each side, each pair of them steady."""
        if k < 2 or k + 2 >= len(seq):
            return False
        pp_p, q_qq = pair(k - 2), pair(k + 1)
        if pp_p is None or q_qq is None:
            return False
        if max(pp_p.shift, q_qq.shift) > config.OFF_STRONG_SHIFT_PX or min(pp_p.coverage, q_qq.coverage) < config.OFF_LINE_COVERAGE:
            return False
        pp = _translate(shape(seq[k - 2]), pp_p.dx + pn.dx, pp_p.dy + pn.dy)
        qq = _translate(shape(seq[k + 2]), -(nq.dx + q_qq.dx), -(nq.dy + q_qq.dy))
        x0, y0, x1, y1 = box
        masks = [m[y0:y1, x0:x1] for m in (pp, p_shape, q_shape, qq)]
        union = np.logical_or.reduce(masks)
        inter = np.logical_and.reduce(masks)
        total = int(union.sum())
        return total == 0 or int(inter.sum()) / total >= config.OFF_STRONG_AGREE

    @staticmethod
    def _flag(cut: Cut, layer: str, seq: list[str], k: int, kind: str, bbox: tuple[int, int, int, int], strong: bool, area: int) -> Flag:
        d, before, after = seq[k], seq[k - 1], seq[k + 1]
        if kind == "extra":
            ja = f"作画崩れの疑い: {d} だけ、前後の動画（{before}・{after}）にない形がはみ出しています（{area}px、線画も違います）"
            en = f"Possible off-model drawing: {d} has a shape that drawings {before} and {after} do not have ({area} px; the line art differs there too)"
            expected, found = f"the shape of {before} and {after}", f"{area} px of shape beyond both"
        else:
            ja = f"作画崩れの疑い: {d} だけ、前後の動画（{before}・{after}）にある形が欠けています（{area}px、線画も違います）"
            en = f"Possible off-model drawing: {d} lacks a shape that drawings {before} and {after} have ({area} px; the line art differs there too)"
            expected, found = f"the shape of {before} and {after}", f"{area} px of shape missing"
        return Flag(
            code="OFF_MODEL", layer=layer, drawing=d, frames=cut.timesheet.frames_showing(layer, d), bbox=bbox,
            confidence=config.OFF_STRONG_CONFIDENCE if strong else config.OFF_CONFIDENCE, severity="medium" if strong else "low",
            message_ja=ja, message_en=en, expected=expected, found=found,
        )
