"""Pixel comparison of two drawings of the same size, shared by the reused-cel check (7.18) and the held-frame check (7.19).

Read-only. A difference is a pixel where the two images are not the same within a tolerance: the alpha differs, or (where either is
visible) a colour channel differs. Differences that lie close together are one finding, measured by the raw differing pixels in it.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from animecheck import config

PLANES: tuple[str, ...] = ("line", "paint", "shadow", "shadow2", "highlight")


@dataclass(frozen=True)
class Change:
    bbox: tuple[int, int, int, int]  # x, y, w, h of the differing pixels
    area: int  # differing pixels


def difference_mask(a: np.ndarray, b: np.ndarray, tolerance: int | None = None) -> np.ndarray:
    """True where two (H, W, 4) uint8 drawings differ by more than ``tolerance`` levels (alpha, or colour where either is visible)."""
    tol = config.COMPARE_PIXEL_TOLERANCE if tolerance is None else tolerance
    ai, bi = a.astype(np.int16), b.astype(np.int16)
    alpha = np.abs(ai[..., 3] - bi[..., 3]) > tol
    visible = (a[..., 3] > config.COMPARE_VISIBLE_ALPHA) | (b[..., 3] > config.COMPARE_VISIBLE_ALPHA)
    colour = (np.abs(ai[..., :3] - bi[..., :3]).max(axis=2) > tol) & visible
    return alpha | colour


def changes(mask: np.ndarray) -> list[Change]:
    """Group the differing pixels of ``mask``: pixels within ``COMPARE_MERGE_PX`` of each other are one change. Largest first."""
    if not mask.any():
        return []
    k = 2 * config.COMPARE_MERGE_PX + 1
    grown = cv2.dilate(mask.astype(np.uint8), np.ones((k, k), np.uint8))
    count, labels = cv2.connectedComponents(grown, connectivity=8)
    out: list[Change] = []
    for i in range(1, count):
        own = mask & (labels == i)
        area = int(own.sum())
        if area == 0:
            continue
        ys, xs = np.nonzero(own)
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        out.append(Change((x0, y0, x1 - x0, y1 - y0), area))
    return sorted(out, key=lambda c: (-c.area, c.bbox))


def confidence(area: int) -> float:
    """How sure a change of this many differing pixels is a real difference: a few pixels are as likely noise from a re-export."""
    if area >= config.COMPARE_STRONG_AREA_PX:
        return config.COMPARE_CONFIDENCE
    if area >= config.COMPARE_MIN_AREA_PX:
        return config.COMPARE_SMALL_CONFIDENCE
    return config.COMPARE_TINY_CONFIDENCE


def is_empty(img: np.ndarray) -> bool:
    """A plane with nothing visible in it (a layer file that is there but blank)."""
    return not bool((img[..., 3] > config.COMPARE_VISIBLE_ALPHA).any())
