"""7.2 Missed paint check (塗り残し): unpainted blobs inside enclosed areas."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag

_LAYERS = ("paint", "shadow", "highlight")
_GROW = np.ones((3, 3), np.uint8)


@dataclass(frozen=True)
class Blob:
    mask: np.ndarray  # full-frame bool: the unpainted pixels of this blob
    bbox: tuple[int, int, int, int]  # x, y, w, h
    area: int
    whole: bool  # the blob is the entire enclosed area


def painted_mask(cut: Cut, layer: str, drawing: str, shape: tuple[int, int]) -> np.ndarray:
    """Pixels painted on the paint, shadow or highlight layer."""
    covered = np.zeros(shape, dtype=bool)
    for kind in _LAYERS:
        img = rg.load(cut, kind, layer, drawing)
        if img is not None:
            covered |= img[..., 3] >= config.MISSED_PAINTED_ALPHA_MIN
    return covered


def find_blobs(line_rgba: np.ndarray, covered: np.ndarray) -> list[Blob]:
    """SPEC 7.2: unpainted blobs of at least 30 px (after 1 px erosion) inside enclosed areas."""
    enclosed = rg.enclosed_areas(line_rgba)
    if not enclosed.ids:
        return []
    bare = np.isin(enclosed.labels, enclosed.ids) & ~covered
    k = 2 * config.MISSED_ERODE_PX + 1
    eroded = cv2.erode(bare.astype(np.uint8), np.ones((k, k), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(eroded, connectivity=8)
    blobs: list[Blob] = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < config.MISSED_MIN_BLOB_PX:
            continue
        seed = labels == i
        mask = cv2.dilate(seed.astype(np.uint8), _GROW).astype(bool) & bare  # grow back the erosion
        ys, xs = np.nonzero(mask)
        x, y = int(xs.min()), int(ys.min())
        area_id = int(enclosed.labels[ys[0], xs[0]])
        area = int(mask.sum())
        blobs.append(Blob(mask, (x, y, int(xs.max()) - x + 1, int(ys.max()) - y + 1), area, area == enclosed.areas[area_id]))
    return blobs


class MissedPaintCheck(Check):
    code = "MISSED_PAINT"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        for layer, drawing in rg.iter_drawings(cut, "line"):
            if cut.path_for("paint", layer, drawing) is None:  # a missing file is frame-order's finding
                continue
            line = rg.load(cut, "line", layer, drawing)
            assert line is not None
            frames = cut.timesheet.frames_showing(layer, drawing)
            for blob in find_blobs(line, painted_mask(cut, layer, drawing, line.shape[:2])):
                flags.append(
                    Flag(
                        code="MISSED_PAINT",
                        layer=layer,
                        drawing=drawing,
                        frames=frames,
                        bbox=blob.bbox,
                        confidence=config.MISSED_FULL_CONFIDENCE if blob.whole else config.MISSED_PARTIAL_CONFIDENCE,
                        severity="high" if blob.area > config.MISSED_HIGH_SEVERITY_PX else "low",
                        message_ja=f"線で囲まれた領域が{'全く' if blob.whole else '一部'}塗られていません（{blob.area}px）",
                        message_en=f"Enclosed area is {'completely' if blob.whole else 'partly'} unpainted ({blob.area} px)",
                        expected="painted with a colour from the colour model",
                        found=f"{blob.area} px unpainted",
                    )
                )
        return flags
