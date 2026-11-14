"""7.10 Semi-transparent paint (半透明の塗り) and 7.11 see-through holes and spills (透け・はみ出し).

Both read the paint layer's alpha channel, which the colour checks ignore.

SEMI_TRANSPARENT: paint that is solid in a finished cel but is partly transparent over a patch: a brush left at half opacity, a fill
at 50%. A soft edge (the anti-aliased rim of a shape, an airbrush ramp, a glow) also has partial alpha, so only a patch that is *flat*
(its alpha barely varies) and lies away from fully transparent pixels counts: a ramp varies, a rim touches clear paper.

ALPHA_HOLE: (a) a pinhole, a see-through speck smaller than a MISSED_PAINT blob, enclosed by solid paint with no line or other layer
over it; (b) a spill, a solid blob of paint outside every outline and away from any line (paint that should be transparent).
Specks smaller than DUST's limit are DUST's, and a bigger unpainted area inside a cell is MISSED_PAINT's.
"""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.checks.missed_paint import painted_mask, transparent_mask
from animecheck.schemas import Cut, Flag


def _area_scale(height: int) -> float:
    """Size limits are for 1080 p; a smaller frame has proportionally smaller marks (area: squared)."""
    return min(1.0, height / 1080) ** 2


class SemiTransparentCheck(Check):
    code = "SEMI_TRANSPARENT"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        min_area = max(8, int(config.SEMI_MIN_AREA_PX * _area_scale(cut.meta.height)))
        edge = 2 * config.SEMI_EDGE_PX + 1
        for layer, drawing in rg.iter_drawings(cut, "paint"):
            paint = rg.load(cut, "paint", layer, drawing)
            assert paint is not None
            a = paint[..., 3]
            partial = (a > config.SEMI_ALPHA_MIN) & (a < config.SEMI_ALPHA_MAX)
            if int(partial.sum()) < min_area:
                continue
            clear = cv2.dilate((a <= config.SEMI_ALPHA_MIN).astype(np.uint8), np.ones((edge, edge), np.uint8)).astype(bool)
            n, labels, stats, _ = cv2.connectedComponentsWithStats((partial & ~clear).astype(np.uint8), connectivity=8)
            frames = cut.timesheet.frames_showing(layer, drawing)
            for i in range(1, n):
                if stats[i, cv2.CC_STAT_AREA] < min_area:
                    continue
                x, y, w, h = (int(v) for v in stats[i][:4])
                vals = a[y : y + h, x : x + w][labels[y : y + h, x : x + w] == i]
                if float(vals.std()) > config.SEMI_FLAT_STD:
                    continue  # a ramp (airbrush, glow, gradient), not a flat fill
                pct = round(float(vals.mean()) / 255 * 100)
                flags.append(Flag(
                    code="SEMI_TRANSPARENT", layer=layer, drawing=drawing, frames=frames, bbox=(x, y, w, h), confidence=config.SEMI_CONFIDENCE,
                    severity="high",
                    message_ja=f"塗りが半透明です（不透明度およそ{pct}%、{int(stats[i, cv2.CC_STAT_AREA])}px）",
                    message_en=f"Paint is semi-transparent: about {pct}% opaque over {int(stats[i, cv2.CC_STAT_AREA])} px",
                    expected="solid paint (100% opaque)", found=f"about {pct}% opacity, flat over the patch",
                ))
        return flags


class AlphaHoleCheck(Check):
    code = "ALPHA_HOLE"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        scale = _area_scale(cut.meta.height)
        for layer, drawing in rg.iter_drawings(cut, "paint"):
            paint = rg.load(cut, "paint", layer, drawing)
            line = rg.load(cut, "line", layer, drawing)
            if paint is None or line is None:
                continue
            frames = cut.timesheet.frames_showing(layer, drawing)
            covered = painted_mask(cut, layer, drawing, paint.shape[:2])  # painted on any layer, or declared transparent
            flags += self._pinholes(paint, line, covered, layer, drawing, frames, scale)
            flags += self._spills(paint, line, transparent_mask(cut, layer, drawing, paint.shape[:2]), layer, drawing, frames, scale)
        return flags

    @staticmethod
    def _pinholes(paint, line, covered, layer, drawing, frames, scale) -> list[Flag]:  # type: ignore[no-untyped-def]
        a = paint[..., 3]
        see_through = (a <= config.SEMI_ALPHA_MIN) & ~covered & (line[..., 3] < 64)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(see_through.astype(np.uint8), connectivity=4)
        h, w = a.shape
        out: list[Flag] = []
        lo, hi = config.HOLE_MIN_AREA_PX, config.HOLE_MAX_AREA_PX  # a pinhole is a pixel-level defect of the brush: the same size at any frame size
        for i in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[i])
            if not lo <= area <= hi or x == 0 or y == 0 or x + bw == w or y + bh == h:
                continue  # too small / too big (MISSED_PAINT's), or open to the border: that is background
            x0, y0, x1, y1 = max(x - 3, 0), max(y - 3, 0), min(x + bw + 3, w), min(y + bh + 3, h)
            comp = labels[y0:y1, x0:x1] == i
            ring = cv2.dilate(comp.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & ~comp
            if not ring.any() or float((a[y0:y1, x0:x1][ring] >= 200).mean()) < 0.95 or (line[y0:y1, x0:x1, 3][ring] > 0).any():
                continue  # not wholly inside solid paint away from line art
            out.append(Flag(
                code="ALPHA_HOLE", layer=layer, drawing=drawing, frames=frames, bbox=(x, y, bw, bh), confidence=config.HOLE_CONFIDENCE, severity="high",
                message_ja=f"塗りの中に透けた穴（{area}px）があります", message_en=f"A see-through pinhole ({area} px) inside solid paint",
                expected="solid paint", found=f"{area} px fully transparent inside the paint",
            ))
        return out

    @staticmethod
    def _spills(paint, line, declared_clear, layer, drawing, frames, scale) -> list[Flag]:  # type: ignore[no-untyped-def]
        """A solid paint island with no line anywhere near it: paint in the empty space around the figure. Paint that continues out of a
        normal cell is joined to that cell and has line close by, so it is not an island (outlines may be open on purpose)."""
        solid = (paint[..., 3] >= 200) & ~declared_clear
        if not solid.any():
            return []
        dist = cv2.distanceTransform((~rg.line_mask(line)).astype(np.uint8), cv2.DIST_L2, 3)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(solid.astype(np.uint8), connectivity=8)
        out: list[Flag] = []
        for i in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[i])
            if area < max(40, int(config.SPILL_MIN_AREA_PX * scale)):
                continue
            m = labels[y : y + bh, x : x + bw] == i
            if float(dist[y : y + bh, x : x + bw][m].min()) <= config.SPILL_LINE_MARGIN_PX:
                continue
            out.append(Flag(
                code="ALPHA_HOLE", layer=layer, drawing=drawing, frames=frames, bbox=(x, y, bw, bh), confidence=config.SPILL_CONFIDENCE, severity="medium",
                message_ja=f"輪郭の外に塗りだけが残っています（{area}px）", message_en=f"A patch of paint ({area} px) lies away from any line, outside the figure",
                expected="transparent outside the figure", found=f"{area} px of solid paint with no line near it",
            ))
        return out
