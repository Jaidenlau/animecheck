"""7.3 Dust check (ゴミ): stray specks on the line or paint layer."""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag


def _components(mask: np.ndarray) -> tuple[int, np.ndarray, np.ndarray]:
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return n, labels, stats


def size_scale(height: int) -> float:
    """How the 1080p size limits scale for a frame ``height`` px tall: height / 1080 from 540 lines up to 1080, else 1 (see config)."""
    if height < config.DUST_MIN_HEIGHT_PX:
        return 1.0
    return min(1.0, height / config.DUST_REFERENCE_HEIGHT_PX)


def line_margin(height: int) -> float:
    """How far a speck must keep from real line art: 12 px at 1080p, shrinking with the frame height down to 540 lines; the earlier 6 px under that."""
    if height < config.DUST_MIN_HEIGHT_PX:
        return config.DUST_SMALL_FRAME_MARGIN_PX
    return config.DUST_LINE_MARGIN_PX * size_scale(height)


def _is_speck(stat: np.ndarray, scale: float = 1.0) -> bool:
    """Small in area and compact: long thin marks are line art, not dust. Limits are the 1080p ones times ``scale`` (area: squared)."""
    return (
        int(stat[cv2.CC_STAT_AREA]) >= config.DUST_MIN_AREA_PX
        and int(stat[cv2.CC_STAT_AREA]) < config.DUST_MAX_AREA_PX * scale * scale
        and max(int(stat[cv2.CC_STAT_WIDTH]), int(stat[cv2.CC_STAT_HEIGHT])) <= config.DUST_MAX_SIDE_PX * scale
    )


def _min_in_component(values: np.ndarray, labels: np.ndarray, stat: np.ndarray, i: int) -> float:
    """The smallest of ``values`` over component ``i``, looking only inside the component's bounding box."""
    x, y, w, h = (int(v) for v in stat[:4])
    return values[y : y + h, x : x + w][labels[y : y + h, x : x + w] == i].min()


def _is_soft(alpha: np.ndarray, stat: np.ndarray) -> bool:
    """Airbrush or glow, not dust: most of the mark's pixels are partly transparent, so its edge fades instead of ending hard."""
    x, y, w, h = (int(v) for v in stat[:4])
    pad = config.DUST_SOFT_PAD_PX
    crop = alpha[max(y - pad, 0) : y + h + pad, max(x - pad, 0) : x + w + pad]
    present = crop > config.DUST_SOFT_MIN_ALPHA
    n = int(present.sum())
    return n > 0 and int((present & (crop < config.DUST_SOFT_EDGE_MAX_ALPHA)).sum()) >= config.DUST_SOFT_SHARE * n


def _confidence(stat: np.ndarray, base: float) -> float:
    """A long thin mark (3 times longer than wide) is a short piece of line, not dust: below the display threshold."""
    w, h = int(stat[cv2.CC_STAT_WIDTH]), int(stat[cv2.CC_STAT_HEIGHT])
    return min(base, config.DUST_PERSISTENT_CONFIDENCE) if max(w, h) >= config.DUST_ELONGATED_RATIO * max(1, min(w, h)) else base


def _persistent(flags: list[Flag], height: int) -> None:
    """A speck that turns up near the same place on other drawings of the layer too is a small part of the design (a pupil mark, a
    stitch, a fleck of shading that moves with the figure), not one drawing's dust: its confidence goes below the display threshold.
    Dust is one drawing's accident. "Near" is a few percent of the frame height because the figure moves between drawings."""
    radius = config.DUST_PERSISTENT_RADIUS_RATIO * height
    by_layer: dict[str, list[Flag]] = {}
    for f in flags:
        by_layer.setdefault(f.layer, []).append(f)
    for same in by_layer.values():
        centres = [(g, (g.bbox[0] + g.bbox[2] / 2, g.bbox[1] + g.bbox[3] / 2)) for g in same if g.bbox is not None]
        for f, (cx, cy) in centres:
            twins = {g.drawing for g, (gx, gy) in centres if g.drawing != f.drawing and (gx - cx) ** 2 + (gy - cy) ** 2 <= radius * radius}
            if len(twins) >= config.DUST_PERSISTENT_MIN_DRAWINGS:
                f.confidence = min(f.confidence, config.DUST_PERSISTENT_CONFIDENCE)


class DustCheck(Check):
    code = "DUST"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        scale = size_scale(cut.meta.height)  # paint layer only: see config.DUST_REFERENCE_HEIGHT_PX
        margin = line_margin(cut.meta.height)
        for layer, drawing in rg.iter_drawings(cut, "line"):
            line = rg.load(cut, "line", layer, drawing)
            assert line is not None
            frames = cut.timesheet.frames_showing(layer, drawing)

            n, labels, stats = _components(rg.line_mask(line))
            is_real = np.zeros(n, bool)  # a lookup by label: faster than np.isin against a list, same set of pixels
            is_real[1:] = stats[1:, cv2.CC_STAT_AREA] > config.DUST_REAL_LINE_MIN_PX
            real = is_real[labels]
            # distance from every pixel to the nearest real line pixel (inf-like when there is none)
            dist = cv2.distanceTransform((~real).astype(np.uint8), cv2.DIST_L2, 3)

            for i in range(1, n):
                # a component lies inside its own bounding box, so the nearest-line distance is read there, not over the whole frame
                if _is_speck(stats[i]) and _min_in_component(dist, labels, stats[i], i) > margin and not _is_soft(line[..., 3], stats[i]):
                    flags.append(self._flag("line", layer, drawing, frames, stats[i], _confidence(stats[i], config.DUST_LINE_CONFIDENCE)))

            paint = rg.load(cut, "paint", layer, drawing)
            if paint is None:
                continue
            enclosed = rg.enclosed_areas(line)
            is_enclosed = np.zeros(int(enclosed.labels.max()) + 1, bool)
            is_enclosed[enclosed.ids] = True
            inside_any = is_enclosed[enclosed.labels]
            pn, plabels, pstats = _components(paint[..., 3] > config.DUST_PAINT_ALPHA_MIN)
            for i in range(1, pn):
                if not _is_speck(pstats[i], scale) or _is_soft(paint[..., 3], pstats[i]):
                    continue
                x, y, w, h = (int(v) for v in pstats[i][:4])
                m = plabels[y : y + h, x : x + w] == i
                if inside_any[y : y + h, x : x + w][m].any() or dist[y : y + h, x : x + w][m].min() <= margin:
                    continue
                flags.append(self._flag("paint", layer, drawing, frames, pstats[i], _confidence(pstats[i], config.DUST_PAINT_CONFIDENCE)))
        _persistent(flags, cut.meta.height)
        return flags

    @staticmethod
    def _flag(kind: str, layer: str, drawing: str, frames: list[int], stat: np.ndarray, conf: float) -> Flag:
        x, y, w, h, area = (int(v) for v in stat)
        return Flag(
            code="DUST",
            layer=layer,
            drawing=drawing,
            frames=frames,
            bbox=(x, y, w, h),
            confidence=conf,
            severity="medium",
            message_ja=f"{'線' if kind == 'line' else '塗り'}レイヤーに不要な点（{area}px）が残っています",
            message_en=f"Stray speck ({area} px) on the {kind} layer",
            expected="no isolated marks away from the line art",
            found=f"{area} px speck at ({x}, {y})",
        )
