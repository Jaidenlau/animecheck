"""Full-resolution frames of a clip, read once and in order (SPEC 15.13).

The clip's analysis store is 320 px wide: far too small for artefacts that live on single pixel lines or on 8-pixel block edges. Checks for those read a sample of frames again from the file
at its own size, in one sequential pass (a seek per frame would be slow and not exact). The file is only read.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np


def sample_indices(count: int, limit: int, first: int = 1) -> list[int]:
    """At most ``limit`` frame numbers, evenly spread over ``first`` .. ``count - 1`` (all of them when there are fewer)."""
    n = max(0, count - first)
    if n <= limit:
        return list(range(first, count))
    step = n / limit
    return sorted({first + int(i * step) for i in range(limit)})


def gray_frames(path: str | Path, indices: list[int], with_previous: bool = False) -> Iterator[tuple[int, np.ndarray, np.ndarray | None]]:
    """(frame number, grey frame, the grey frame before it or None) for each wanted frame, in order. A frame that cannot be decoded ends the pass."""
    if not indices:
        return
    wanted = set(indices)
    need = wanted | ({i - 1 for i in wanted} if with_previous else set())
    cap = cv2.VideoCapture(str(path))
    try:
        prev: np.ndarray | None = None
        prev_no = -2
        for j in range(max(indices) + 1):
            if not cap.grab():
                return
            if j not in need:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                return
            g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if j in wanted:
                yield j, g, (prev if prev_no == j - 1 else None)
            prev, prev_no = g, j
    finally:
        cap.release()
