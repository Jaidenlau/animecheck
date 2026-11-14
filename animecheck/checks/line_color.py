"""7.12 Line colour (線の色違い): the line layer uses a colour the palette does not allow.

The allowed colours are ``line_color``, every colour of ``line_colors`` (the coloured lines, 色トレス in the finishing sense, that a studio
uses for hair, skin and cloth), and, as far as THIS check goes, the palette's ``trace_colors`` (a leftover guide line is TRACE_LEFT's finding,
not this one). A cut whose palette lists no ``line_colors`` is judged against ``line_color`` alone.
"""

from __future__ import annotations

import cv2
import numpy as np
from skimage.color import deltaE_ciede2000, rgb2lab

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag

_MAX_UNIQUE = 4000  # a line layer with more distinct colours than this is a photograph or a scan with noise: not judged


def _lab(rgbs: np.ndarray) -> np.ndarray:
    return rgb2lab(rgbs.reshape(1, -1, 3).astype(np.float64) / 255.0).reshape(-1, 3)


class LineColorCheck(Check):
    code = "LINE_COLOR"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        pal = cut.palette
        allowed = [tuple(pal.line_color), *[tuple(c) for c in pal.line_colors], *[tuple(c) for c in pal.trace_colors.values()]]
        allowed_lab = _lab(np.array(allowed, np.uint8))
        for layer, drawing in rg.iter_drawings(cut, "line"):
            line = rg.load(cut, "line", layer, drawing)
            assert line is not None
            solid = line[..., 3] >= 128
            if not solid.any():
                continue
            colours, inverse = np.unique(line[..., :3][solid], axis=0, return_inverse=True)
            if len(colours) > _MAX_UNIQUE:
                continue
            de = deltaE_ciede2000(_lab(colours)[:, None, :], allowed_lab[None, :, :]).min(axis=1)
            off = de >= config.LINE_COLOR_MIN_DE
            if not off.any():
                continue
            bad = np.zeros(line.shape[:2], bool)
            bad[solid] = off[inverse.reshape(-1)]
            n, labels, stats, _ = cv2.connectedComponentsWithStats(bad.astype(np.uint8), connectivity=8)
            frames = cut.timesheet.frames_showing(layer, drawing)
            for i in range(1, n):
                area = int(stats[i, cv2.CC_STAT_AREA])
                if area < config.LINE_COLOR_MIN_AREA_PX:
                    continue
                x, y, w, h = (int(v) for v in stats[i][:4])
                rgb = tuple(int(v) for v in np.median(line[..., :3][labels == i], axis=0))
                flags.append(Flag(
                    code="LINE_COLOR", layer=layer, drawing=drawing, frames=frames, bbox=(x, y, w, h), confidence=config.LINE_COLOR_CONFIDENCE, severity="high",
                    message_ja=f"パレットにない色の線があります（RGB{rgb}、{area}px）", message_en=f"A line has a colour the palette does not allow: RGB{rgb} ({area} px)",
                    expected=f"line colours from the palette ({len(allowed)} allowed)", found=f"RGB{rgb}",
                ))
        return flags
