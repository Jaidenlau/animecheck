"""Section 8.1 dust removal: delete flagged specks from the line layer by setting alpha to 0.

Deletes only. Never draws.
"""

from __future__ import annotations

import numpy as np

from animecheck import config
from animecheck.fixes.log import Fix
from animecheck.schemas import Flag


def remove_dust(line_rgba: np.ndarray, flags: list[Flag]) -> tuple[np.ndarray, list[Fix]]:
    """Return a copy of ``line_rgba`` with eligible DUST flags removed, and a Fix for each."""
    out = line_rgba.copy()
    h, w = out.shape[:2]
    fixes: list[Fix] = []
    for f in flags:
        if f.code != "DUST" or f.bbox is None or f.confidence < config.FIX_DUST_MIN_CONFIDENCE:
            continue
        x, y, bw, bh = f.bbox
        pad = config.FIX_DUST_PAD_PX
        x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(w, x + bw + pad), min(h, y + bh + pad)
        region = out[y0:y1, x0:x1, 3]
        n = int((region > 0).sum())
        region[:] = 0
        fixes.append(Fix(code="DUST", layer=f.layer, drawing=f.drawing, kind="line",
                         action="removed speck (alpha set to 0)", bbox=f.bbox, pixels=n,
                         region=(x0, y0, x1 - x0, y1 - y0)))
    return out, fixes
