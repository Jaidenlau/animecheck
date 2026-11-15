"""15.13 INTERLACE_COMB (インターレースの残り): comb-like interlace artefacts left in the frames.

Two fields woven from different moments leave a comb on every moving edge: the even lines show the edge here, the odd lines a few pixels over. Per block of the frame, the grey difference
between a line and the line below it (the other field) is compared with the difference between a line and the next line of its own field. On a progressive picture the first is the smaller
(neighbouring lines are alike); on a comb it is much larger. A block counts as combed when

* it moves (its mean difference to the previous frame is at least ``VIDEO_COMB_MOTION``: a still picture has no comb even when it carries horizontal hatching),
* the two fields differ there (mean at least ``VIDEO_COMB_ACTIVITY`` grey levels), and
* that difference is at least ``VIDEO_COMB_RATIO`` times the difference inside a field.

A frame is combed when at least ``VIDEO_COMB_MIN_BLOCKS`` moving blocks are combed and they are at least ``VIDEO_COMB_MIN_SHARE`` of the moving blocks. Film grain, fine horizontal line art and
horizontal hatching do not pass the ratio test. Up to ``VIDEO_COMB_SAMPLES`` frames are read at full size (the analysis store is too small for this); combed frames that lie within
``VIDEO_COMB_CLUSTER_GAP`` frames of each other are one flag (a telecine pattern of two combed frames in five is one flag, not hundreds).
"""

from __future__ import annotations

import numpy as np

from animecheck import config
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.clip import Clip
from animecheck.video.fullres import gray_frames, sample_indices
from animecheck.video.schemas import VideoFlag


def comb_blocks(gray: np.ndarray, prev: np.ndarray) -> tuple[int, int, tuple[int, int, int, int] | None]:
    """(combed moving blocks, moving blocks with activity, bounding box of the combed blocks in pixels (x0, y0, x1, y1) or None)."""
    h = (gray.shape[0] // 2) * 2
    g = gray[:h].astype(np.float32)
    p = prev[:h].astype(np.float32)
    even, odd = g[0::2], g[1::2]
    across = np.abs(even - odd)
    within = (np.abs(even[:-1] - even[1:]) + np.abs(odd[:-1] - odd[1:])) / 2
    within = np.vstack([within, within[-1:]])
    move = np.abs(g - p)
    move = (move[0::2] + move[1::2]) / 2
    blk = 16 if gray.shape[1] < 640 else 32
    half = blk // 2
    ny, nx = across.shape[0] // half, across.shape[1] // blk
    if ny == 0 or nx == 0:
        return 0, 0, None

    def per_block(a: np.ndarray) -> np.ndarray:
        return a[: ny * half, : nx * blk].reshape(ny, half, nx, blk).mean(axis=(1, 3))

    a, w, m = per_block(across), per_block(within), per_block(move)
    active = (m >= config.VIDEO_COMB_MOTION) & (a >= config.VIDEO_COMB_ACTIVITY)
    combed = active & (a >= config.VIDEO_COMB_RATIO * (w + 0.5))
    n_comb, n_act = int(combed.sum()), int(active.sum())
    if n_comb == 0:
        return 0, n_act, None
    ys, xs = np.nonzero(combed)
    return n_comb, n_act, (int(xs.min() * blk), int(ys.min() * blk), int((xs.max() + 1) * blk), int((ys.max() + 1) * blk))


class InterlaceCheck(VideoCheck):
    code = "INTERLACE_COMB"

    def run(self, clip: Clip) -> list[VideoFlag]:
        if clip.count < 8:
            return []
        combed: list[tuple[int, tuple[int, int, int, int]]] = []
        for i, gray, prev in gray_frames(clip.path, sample_indices(clip.count, config.VIDEO_COMB_SAMPLES), with_previous=True):
            if prev is None or prev.shape != gray.shape:
                continue
            n, act, box = comb_blocks(gray, prev)
            if box is not None and n >= config.VIDEO_COMB_MIN_BLOCKS and n >= config.VIDEO_COMB_MIN_SHARE * act:
                combed.append((i, box))
        flags: list[VideoFlag] = []
        s = clip.scale
        for cluster in _clusters(combed):
            frames = [i for i, _ in cluster][:60]
            x0, y0, x1, y1 = cluster[0][1]
            n = len(cluster)
            flags.append(make_flag(
                clip, self.code, frames, config.VIDEO_COMB_CONFIDENCE if n >= 2 else config.VIDEO_COMB_SINGLE_CONFIDENCE,
                "clean lines on moving edges", "comb-like double edges", bbox_blocks=(int(x0 / s), int(y0 / s), int(x1 / s) + 1, int(y1 / s) + 1),
                detail_ja=f"{n}コマで動く輪郭が櫛状にずれています", detail_en=f"{n} sampled frame{'s' if n != 1 else ''} with comb-like edges"))
        return flags


def _clusters(combed: list[tuple[int, tuple[int, int, int, int]]]) -> list[list[tuple[int, tuple[int, int, int, int]]]]:
    out: list[list[tuple[int, tuple[int, int, int, int]]]] = []
    for item in combed:
        if out and item[0] - out[-1][-1][0] <= config.VIDEO_COMB_CLUSTER_GAP:
            out[-1].append(item)
        else:
            out.append([item])
    return out
