"""7.7 Registration check (ズレ): a drawing shifted away from where its neighbours put it.

``line_shift`` is the shift estimate (phase correlation of the blurred line alpha between two
drawings). 7.8 uses it to align regions before matching them.

The check is the jump-and-jump-back rule. Real animation moves, so a drawing is never judged by
how far it moved. Instead the figure's position track is built from the shift between consecutive
drawings, and each drawing is compared with the position its neighbours predict (a cubic through
the four nearest other drawings). A registration error shows as one drawing off that trend by
3 px or more with its neighbours "jumping back" the other way (a shift s leaves about -2s/3 at
each neighbour). Ordinary acceleration and direction reversals fit the cubic and leave almost
nothing.

A blip of size s at one drawing leaves a known pattern in the residuals of its neighbours (about
-2s/3 on each side, from the cubic's own weights). The check fits that pattern at every candidate
drawing and keeps the one that explains the residuals around it, which also stops a neighbour of
the shifted drawing from being blamed instead.

Choices that keep it silent on clean art:
* The track follows drawing numbers, not sheet order. Motion belongs to the drawings; a swapped
  sheet is 7.6's finding and must not read as a registration error as well.
* Each axis is judged only if its own motion is smooth (a bouncing ball moves smoothly in x and
  kinks in y, so only x is used for it).
* Only drawings with two neighbours on each side are judged, at 3 px. The first two and the last
  two take part only as the neighbours that must jump back (a one-sided cubic cannot tell the
  shifted drawing from its neighbour, and a clean figure reaches 4.7 px of residual there).
* Both the drawing before and the drawing after must jump back: a real shift leaves an echo on
  each side, while other damage in the track usually leaves one.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag

Shift = tuple[float, float]

_CACHE: dict[tuple[tuple[str, int, int], tuple[str, int, int]], Shift | None] = {}
_WINDOWS: dict[tuple[int, int], np.ndarray] = {}


def _stamp(cut: Cut, layer: str, drawing: str) -> tuple[str, int, int] | None:
    path = cut.path_for("line", layer, drawing)
    if path is None:
        return None
    st = path.stat()
    return (str(path.resolve()), st.st_mtime_ns, st.st_size)


_PREPARED: dict[tuple[str, int, int], np.ndarray | None] = {}
_PREPARED_MAX = 2  # the sheet is walked in pairs, so the drawing just prepared is the first of the next pair


def _prepare(cut: Cut, layer: str, drawing: str) -> np.ndarray | None:
    """Blurred line alpha as float32, or None when the drawing has no line pixels.

    The last two results are kept (keyed by file, modification time and size): neighbouring pairs share a drawing, and
    reading and blurring it twice was half of the cost. The arrays are only ever read.
    """
    stamp = _stamp(cut, layer, drawing)
    if stamp is not None and stamp in _PREPARED:
        return _PREPARED[stamp]
    img = rg.load(cut, "line", layer, drawing)
    if img is None or not (img[..., 3] > 0).any():
        out = None
    else:
        out = cv2.GaussianBlur(img[..., 3].astype(np.float32) / 255.0, (0, 0), config.REG_BLUR_SIGMA_PX)
    if stamp is not None:
        while len(_PREPARED) >= _PREPARED_MAX:
            _PREPARED.pop(next(iter(_PREPARED)))
        _PREPARED[stamp] = out
    return out


def _correlate(a: np.ndarray | None, b: np.ndarray | None) -> Shift | None:
    if a is None or b is None or a.shape != b.shape:
        return None
    h, w = a.shape
    if (w, h) not in _WINDOWS:
        _WINDOWS[(w, h)] = cv2.createHanningWindow((w, h), cv2.CV_32F)
    # phaseCorrelate may apply its window to the arrays it is given, in place (when the size needs no padding). The inputs are
    # shared through the ``_prepare`` memo, so it gets copies and the memoised arrays stay exactly as prepared.
    (dx, dy), response = cv2.phaseCorrelate(a.copy(), b.copy(), _WINDOWS[(w, h)])
    if not (math.isfinite(dx) and math.isfinite(dy)) or response < config.REG_MIN_RESPONSE:
        return None
    return float(dx), float(dy)


def line_shift(cut: Cut, layer: str, a: str, b: str) -> Shift | None:
    """Displacement (dx, dy) in px of the figure from drawing ``a`` to drawing ``b``, or None when
    it cannot be estimated (a blank line layer or a weak correlation peak)."""
    sa, sb = _stamp(cut, layer, a), _stamp(cut, layer, b)
    if sa is None or sb is None:
        return None
    key = (sa, sb)
    if key not in _CACHE:
        if len(_CACHE) > 4096:
            _CACHE.clear()
        _CACHE[key] = _correlate(_prepare(cut, layer, a), _prepare(cut, layer, b))
    return _CACHE[key]


def track_order(cut: Cut, layer: str) -> list[str]:
    """Drawings that are on the sheet and have a line file, in drawing-number order."""
    shown = {d for f in cut.timesheet.frames if (d := cut.timesheet.rows[f].get(layer)) is not None}
    return sorted(d for d in shown if cut.path_for("line", layer, d) is not None)


def cubic_nodes(xs: list[float], k: int) -> list[tuple[int, float]]:
    """The four drawings nearest to k (by drawing number) and the Lagrange weight each has when the
    cubic through them is evaluated at k. Empty for the first and last drawing and for fewer than
    five drawings. Using drawing numbers as the axis means a missing drawing is only a longer step."""
    n = len(xs)
    if n < 5 or k < 1 or k > n - 2:
        return []
    nodes = sorted((i for i in range(n) if i != k), key=lambda i: (abs(xs[i] - xs[k]), i))[:4]
    out: list[tuple[int, float]] = []
    for i in nodes:
        w = 1.0
        for j in nodes:
            if j != i:
                w *= (xs[k] - xs[j]) / (xs[i] - xs[j])
        out.append((i, w))
    return out


def cubic_residual(xs: list[float], p: np.ndarray, k: int) -> np.ndarray | None:
    """Position ``p[k]`` minus the cubic through the four nearest other positions, evaluated at k.
    None for the first and last drawing, which have no neighbours on one side."""
    nodes = cubic_nodes(xs, k)
    return None if not nodes else p[k] - sum(w * p[i] for i, w in nodes)


def _opposite(a: np.ndarray, b: np.ndarray) -> bool:
    """b points back against a with at least REG_BACK_MIN_RATIO of its size."""
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0 or nb == 0:
        return False
    cos = float(np.dot(a, b)) / (na * nb)
    return cos <= config.REG_BACK_MAX_COS and nb >= config.REG_BACK_MIN_RATIO * na


class RegistrationCheck(Check):
    code = "REGISTRATION"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        for layer in cut.timesheet.layers:
            if cut.is_skipped(layer):
                continue
            seq = track_order(cut, layer)
            n = len(seq)
            if n < config.REG_MIN_DRAWINGS:
                continue
            steps = [line_shift(cut, layer, a, b) for a, b in zip(seq, seq[1:])]
            if any(s is None for s in steps):
                continue  # a gap in the track: nothing reliable to compare against
            p = np.vstack([[0.0, 0.0], np.cumsum(np.array(steps, dtype=float), axis=0)])
            xs = [float(int(d)) for d in seq]
            res = [cubic_residual(xs, p, k) for k in range(n)]
            inner = np.abs(np.array([r for r in res if r is not None]))
            scale = max(1.0, cut.meta.height / config.REG_REFERENCE_HEIGHT_PX)  # taller frames move more pixels for the same motion
            judged = np.percentile(inner, 25, axis=0) <= config.REG_SMOOTH_P25_PX * scale  # per axis: x, y
            if not judged.any():
                continue  # the layer's own motion is not smooth enough to see a 3 px blip in
            res = [None if r is None else r * judged for r in res]
            for k, jump in self._blips(res, xs, config.REG_JUMP_MIN_PX * scale):
                flags.append(self._flag(cut, layer, seq[k], jump, judged))
        return flags

    @staticmethod
    def _blips(res: list[np.ndarray | None], xs: list[float], min_px: float = config.REG_JUMP_MIN_PX) -> list[tuple[int, np.ndarray]]:
        """Drawings whose residual pattern is a single jump with the neighbours jumping back.

        Only drawings with two neighbours on each side are candidates, and only their residuals are
        used to fit the pattern. The second and second-to-last drawings are used just to check that
        a neighbour jumped back: a one-sided cubic scales a neighbour's echo differently and cannot
        tell the shifted drawing from its neighbour."""
        n = len(xs)
        fits: dict[int, tuple[np.ndarray, float]] = {}  # drawing -> (blip size vector, share of local energy explained)
        for h in range(2, n - 2):
            idx = list(range(max(2, h - 2), min(n - 3, h + 2) + 1))  # two-sided residuals only
            t = np.array([1.0 if i == h else -dict(cubic_nodes(xs, i)).get(h, 0.0) for i in idx])
            obs = np.array([res[i] for i in idx])  # type: ignore[misc]
            energy = float((obs**2).sum())
            size = (t[:, None] * obs).sum(axis=0) / float(t @ t)
            fits[h] = (size, float((size**2).sum() * (t @ t) / energy) if energy > 0 else 0.0)
        out: list[tuple[int, np.ndarray]] = []
        for h, (size, explained) in fits.items():
            mag = float(np.linalg.norm(size))
            if mag < min_px or explained < config.REG_MIN_EXPLAINED:
                continue
            if any(float(np.linalg.norm(fits[o][0])) > mag for o in (h - 1, h + 1) if o in fits):
                continue  # a neighbour fits the pattern better
            echoes = [res[o] for o in (h - 1, h + 1)]
            if not all(e is not None and _opposite(size, e) for e in echoes):
                continue  # the drawing before and the drawing after must both jump back
            out.append((h, size))
        return out

    @staticmethod
    def _flag(cut: Cut, layer: str, drawing: str, jump: np.ndarray, judged: np.ndarray) -> Flag:
        line = rg.load(cut, "line", layer, drawing)
        assert line is not None
        ys, xs = np.nonzero(line[..., 3] > 0)
        x, y = int(xs.min()), int(ys.min())
        where = ", ".join(f"{name} {v:+.0f}" for name, v, used in zip("xy", jump, judged) if used)
        size = float(np.linalg.norm(jump))
        return Flag(
            code="REGISTRATION", layer=layer, drawing=drawing,
            frames=cut.timesheet.frames_showing(layer, drawing),
            bbox=(x, y, int(xs.max()) - x + 1, int(ys.max()) - y + 1),
            confidence=config.REG_CONFIDENCE, severity="high",
            message_ja=f"{layer}_{drawing} が前後の動画の動きから約{size:.0f}px（{where}）ずれています",
            message_en=f"{layer}_{drawing} is about {size:.0f} px off the position its neighbours give it "
                       f"({where}), and the next drawing jumps back",
            expected="a position that continues the motion of the neighbouring drawings",
            found=f"shifted by {where} px",
        )
