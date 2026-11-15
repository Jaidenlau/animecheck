"""15.14 BLOCK_BANDING (ブロックノイズ・バンディング): visible block noise or colour banding in the frames.

Both are read from the frames at their own size (the 320 px analysis store hides them): up to ``VIDEO_BLOCK_SAMPLES`` frames are read again, once and in order.

* **Block noise.** Compression in 8x8 (or 16x16) blocks leaves a step at every block edge. For each frame, the mean size of the steps between neighbouring pixels (steps of
  ``VIDEO_BLOCK_STEP_LO`` to ``VIDEO_BLOCK_STEP_HI`` grey levels; a one-level step is a plain gradient and is left out) is taken per column and per row, folded onto an 8 (or 16) pixel period.
  A frame has block noise when its strongest phase is at least ``VIDEO_BLOCK_RATIO`` times the rest and the step there averages at least ``VIDEO_BLOCK_PEAK`` grey levels over the frame (a step
  that small cannot be seen). Content that merely repeats at 8 pixels moves with the picture, so a flag needs ``VIDEO_BLOCK_MIN_FRAMES`` such sampled frames close together.
* **Banding.** A smooth gradient with too few levels shows as bands: along a row the value changes by one level at a time, in one direction, with flat runs of at least ``VIDEO_BAND_MIN_RUN``
  pixels between the steps. A row (or column) is banded when it has at least ``VIDEO_BAND_MIN_STEPS`` such steps and most of its changes are of that kind; a frame is banded when at least
  ``VIDEO_BAND_SHARE`` of its rows or columns are. Flat colour (no steps), cel outlines (large steps), texture and film grain (many changes) are not banded.

A clip narrower than ``VIDEO_BLOCK_MIN_WIDTH`` (480 px) or shorter than 24 frames is not judged. Each is one flag per run of such frames (frames within ``VIDEO_BLOCK_CLUSTER_GAP`` of each other), with confidence 0.7: how bad is a matter of judgement.
"""

from __future__ import annotations

import numpy as np

from animecheck import config
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.clip import Clip
from animecheck.video.fullres import gray_frames, sample_indices
from animecheck.video.schemas import VideoFlag


def block_stat(gray: np.ndarray) -> tuple[float, float]:
    """(ratio of the strongest block-edge phase to the rest, size of that phase in grey levels), best of the 8 and 16 pixel periods, columns and rows."""
    g = gray.astype(np.float32)
    candidates: list[tuple[float, float]] = []  # (size of the strongest phase, its ratio to the rest)
    for axis in (1, 0):
        d = np.abs(np.diff(g, axis=axis))
        w = np.where((d >= config.VIDEO_BLOCK_STEP_LO) & (d <= config.VIDEO_BLOCK_STEP_HI), d, 0.0)
        profile = w.mean(axis=0 if axis == 1 else 1)
        for period in (8, 16):
            n = len(profile) // period * period
            if n < 4 * period:
                continue
            m = profile[:n].reshape(-1, period).mean(axis=0)
            peak = float(m.max())
            candidates.append((peak, peak / (float(np.delete(m, m.argmax()).mean()) + 0.02)))
    if not candidates:
        return 0.0, 0.0
    peak, ratio = max(candidates, key=lambda c: c[0] * min(c[1], 10.0))
    return ratio, peak


def _banded_lines(g: np.ndarray) -> list[int]:
    """Indices of the sampled rows of ``g`` that are staircases."""
    out: list[int] = []
    width = g.shape[1]
    for y in range(0, g.shape[0], config.VIDEO_BAND_ROW_STEP):
        d = np.diff(g[y])
        idx = np.flatnonzero(d)
        if len(idx) < config.VIDEO_BAND_MIN_STEPS or len(idx) > width // 6:
            continue
        steps = d[idx]
        if int(np.abs(steps).max()) > 2:
            continue
        if max(int((steps > 0).sum()), int((steps < 0).sum())) < 0.8 * len(steps):
            continue
        if float(np.median(np.diff(idx))) >= config.VIDEO_BAND_MIN_RUN:
            out.append(y)
    return out


def band_share(gray: np.ndarray) -> tuple[float, tuple[int, int, int, int] | None]:
    """(share of the sampled rows or columns that are banded, the box of the banded rows (x0, y0, x1, y1) in pixels or None); the larger of rows and columns."""
    g = gray.astype(np.int16)
    rows = _banded_lines(g)
    cols = _banded_lines(g.T.copy())
    sr = len(rows) / max(1, len(range(0, g.shape[0], config.VIDEO_BAND_ROW_STEP)))
    sc = len(cols) / max(1, len(range(0, g.shape[1], config.VIDEO_BAND_ROW_STEP)))
    if max(sr, sc) == 0:
        return 0.0, None
    if sr >= sc:
        return sr, (0, min(rows), g.shape[1], max(rows) + 1)
    return sc, (min(cols), 0, max(cols) + 1, g.shape[0])


class BlockBandCheck(VideoCheck):
    code = "BLOCK_BANDING"

    def run(self, clip: Clip) -> list[VideoFlag]:
        if clip.count < 24 or clip.info.width < config.VIDEO_BLOCK_MIN_WIDTH:
            return []
        blocky: list[tuple[int, tuple[int, int, int, int] | None]] = []
        banded: list[tuple[int, tuple[int, int, int, int] | None]] = []
        measured: dict[int, tuple[float, float]] = {}
        for i, gray, _ in gray_frames(clip.path, sample_indices(clip.count, config.VIDEO_BLOCK_SAMPLES, first=0)):
            ratio, peak = block_stat(gray)
            if ratio >= config.VIDEO_BLOCK_RATIO and peak >= config.VIDEO_BLOCK_PEAK:
                blocky.append((i, None))
                measured[i] = (ratio, peak)
            share, box = band_share(gray)
            if share >= config.VIDEO_BAND_SHARE:
                banded.append((i, box))
        flags: list[VideoFlag] = []
        s = clip.scale
        for kind, items in (("block", blocky), ("band", banded)):
            for cluster in _clusters(items):
                if len(cluster) < config.VIDEO_BLOCK_MIN_FRAMES:
                    continue
                frames = [i for i, _ in cluster][:60]
                box = cluster[0][1]
                bb = None if box is None else (int(box[0] / s), int(box[1] / s), int(box[2] / s) + 1, int(box[3] / s) + 1)
                if kind == "block":
                    top = max((measured[i] for i, _ in cluster), key=lambda m: m[0])
                    flags.append(make_flag(clip, self.code, frames, config.VIDEO_BLOCK_CONFIDENCE, "smooth areas without block edges",
                                           f"block edges {min(top[0], 99.0):.1f}x the rest, {top[1]:.1f} grey levels",
                                           detail_ja=f"ブロックノイズ（{len(cluster)}コマ）", detail_en=f"block noise ({len(cluster)} sampled frames)"))
                else:
                    flags.append(make_flag(clip, self.code, frames, config.VIDEO_BLOCK_CONFIDENCE, "a smooth gradient", "a gradient in visible bands", bbox_blocks=bb,
                                           detail_ja=f"バンディング（{len(cluster)}コマ）", detail_en=f"colour banding ({len(cluster)} sampled frames)"))
        return sorted(flags, key=lambda f: f.frame)


def _clusters(items: list[tuple[int, tuple[int, int, int, int] | None]]) -> list[list[tuple[int, tuple[int, int, int, int] | None]]]:
    out: list[list[tuple[int, tuple[int, int, int, int] | None]]] = []
    for item in items:
        if out and item[0] - out[-1][-1][0] <= config.VIDEO_BLOCK_CLUSTER_GAP:
            out[-1].append(item)
        else:
            out.append([item])
    return out
