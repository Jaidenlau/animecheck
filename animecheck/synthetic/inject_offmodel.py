"""Injector for OFF_MODEL (SPEC 7.20), for tests and the eval script. Kept apart from ``inject.py`` so older eval sets stay byte-for-byte.

In one drawing of a clean cut, the top part of the figure (its head and hair, by the box of the paint) is squeezed sideways (or stretched)
about its centre, in every plane file of that drawing, with nearest-neighbour sampling so flat colours stay exact. It moves existing
pixels of the synthetic art; nothing is drawn. Returns the truth box (the window that was changed).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from animecheck.io.cut_folder import load_cut, read_rgba

PLANES = ("line", "paint", "shadow", "shadow2", "highlight")


def deform(img: np.ndarray, box: tuple[int, int, int, int], fx: float) -> np.ndarray:
    """``img`` with the content of ``box`` (x0, y0, x1, y1) scaled sideways by ``fx`` about the box's centre column."""
    x0, y0, x1, y1 = box
    out = img.copy()
    crop = img[y0:y1, x0:x1]
    w = x1 - x0
    nw = max(2, int(round(w * fx)))
    scaled = cv2.resize(crop, (nw, y1 - y0), interpolation=cv2.INTER_NEAREST)
    out[y0:y1, x0:x1] = 0
    cx = (x0 + x1) // 2
    nx0 = cx - nw // 2
    sx0, dx0 = max(0, -nx0), max(0, nx0)
    ww = min(nw - sx0, img.shape[1] - dx0)
    out[y0:y1, dx0 : dx0 + ww] = scaled[:, sx0 : sx0 + ww]
    return out


def inject_off_model(src: str | Path, out: str | Path, layer: str, drawing: str, fx: float = 0.55, top: float = 0.35) -> tuple[int, int, int, int]:
    """Copy the cut ``src`` to ``out`` and deform the top ``top`` of the figure of ``layer``_``drawing`` sideways by ``fx``.
    Returns the truth box (x, y, w, h)."""
    src, out = Path(src), Path(out)
    shutil.copytree(src, out)
    cut = load_cut(out)
    paint = read_rgba(cut.path_for("paint", layer, drawing))
    ys, xs = np.nonzero(paint[..., 3] > 128)
    px0, px1, py0, py1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    box = (px0, py0, px1, py0 + int((py1 - py0) * top))
    for plane in PLANES:
        path = cut.path_for(plane, layer, drawing)
        if path is not None:
            Image.fromarray(deform(read_rgba(path), box, fx), "RGBA").save(path)
    return (box[0], box[1], box[2] - box[0], box[3] - box[1])
