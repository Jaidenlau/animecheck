"""Section 8.2 fill missed paint: flat-fill a fully unpainted enclosed area with the one palette
colour that surrounds it. Anything needing judgement is left as a flag.

The surroundings are read just past the enclosing line. They must be fully painted, a single exact
colour, and a colour from the colour model. Otherwise nothing is filled.
"""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.missed_paint import find_blobs
from animecheck.fixes.log import Fix, Unfixed
from animecheck.schemas import Flag, Palette


def fill_missed(
    paint_rgba: np.ndarray,
    line_rgba: np.ndarray,
    covered: np.ndarray,
    palette: Palette,
    flags: list[Flag],
) -> tuple[np.ndarray, list[Fix], list[Unfixed]]:
    out = paint_rgba.copy()
    fixes: list[Fix] = []
    unfixed: list[Unfixed] = []
    eligible = {f.bbox: f for f in flags if f.code == "MISSED_PAINT" and f.bbox is not None}
    if not eligible:
        return out, fixes, unfixed
    entries = rg.palette_entries(palette, ("normal", "shadow", "highlight"))
    lines = rg.line_mask(line_rgba)
    r = 2 * config.FIX_FILL_REACH_PX + 1
    for blob in find_blobs(line_rgba, covered):
        flag = eligible.get(blob.bbox)
        if flag is None:
            continue

        def skip(reason: str, flag: Flag = flag) -> None:
            unfixed.append(Unfixed(code="MISSED_PAINT", layer=flag.layer, drawing=flag.drawing, bbox=flag.bbox, reason=reason))

        if flag.confidence < config.FIX_FILL_MIN_CONFIDENCE:
            skip(f"confidence {flag.confidence:.2f} is below {config.FIX_FILL_MIN_CONFIDENCE}")
            continue
        ring = cv2.dilate(blob.mask.astype(np.uint8), np.ones((r, r), np.uint8)).astype(bool) & ~blob.mask & ~lines
        if not ring.any() or not (paint_rgba[ring][:, 3] > config.PALETTE_ALPHA_MIN).all():
            skip("border is not fully painted")
            continue
        colours = {tuple(int(v) for v in px) for px in np.unique(paint_rgba[ring][:, :3], axis=0)}
        if len(colours) != 1:
            skip(f"border touches {len(colours)} colours")
            continue
        colour = next(iter(colours))
        if not entries or rg.nearest(colour, entries)[1] >= palette.tolerance_delta_e:
            skip("border colour is not in the colour model")
            continue
        out[blob.mask] = (*colour, 255)
        fixes.append(Fix(code="MISSED_PAINT", layer=flag.layer, drawing=flag.drawing, kind="paint",
                         action="filled with the surrounding palette colour", bbox=blob.bbox,
                         pixels=blob.area, color=colour, region=blob.bbox))  # type: ignore[arg-type]
    return out, fixes, unfixed
