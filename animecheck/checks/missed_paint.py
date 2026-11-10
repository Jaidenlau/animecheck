"""7.2 Missed paint check (塗り残し): unpainted blobs inside enclosed areas."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.checks.line_gaps import detect_gaps
from animecheck.schemas import Cut, Flag

_LAYERS = ("paint", "shadow", "highlight")
_GROW = np.ones((3, 3), np.uint8)


@dataclass(frozen=True)
class Blob:
    mask: np.ndarray  # full-frame bool: the unpainted pixels of this blob
    bbox: tuple[int, int, int, int]  # x, y, w, h
    area: int
    whole: bool  # the blob is the entire enclosed area
    confidence: float


def painted_mask(cut: Cut, layer: str, drawing: str, shape: tuple[int, int]) -> np.ndarray:
    """Pixels painted on the paint, shadow or highlight layer."""
    covered = np.zeros(shape, dtype=bool)
    for kind in _LAYERS:
        img = rg.load(cut, kind, layer, drawing)
        if img is not None:
            covered |= img[..., 3] >= config.MISSED_PAINTED_ALPHA_MIN
    return covered


def _blobs(region: np.ndarray, enclosed: rg.Enclosed, covered: np.ndarray) -> list[tuple[Blob, int]]:
    """Unpainted blobs of at least 30 px (after 1 px erosion) inside ``region``, with their area id."""
    bare = region & ~covered
    if not bare.any():
        return []
    k = 2 * config.MISSED_ERODE_PX + 1
    eroded = cv2.erode(bare.astype(np.uint8), np.ones((k, k), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(eroded, connectivity=8)
    out: list[tuple[Blob, int]] = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < config.MISSED_MIN_BLOB_PX:
            continue
        seed = labels == i
        mask = cv2.dilate(seed.astype(np.uint8), _GROW).astype(bool) & bare  # grow back the erosion
        ys, xs = np.nonzero(mask)
        x, y = int(xs.min()), int(ys.min())
        area_id = int(enclosed.labels[ys[0], xs[0]])
        area = int(mask.sum())
        whole = area == enclosed.areas[area_id]
        conf = config.MISSED_FULL_CONFIDENCE if whole else config.MISSED_PARTIAL_CONFIDENCE
        out.append((Blob(mask, (x, y, int(xs.max()) - x + 1, int(ys.max()) - y + 1), area, whole, conf), area_id))
    return out


def find_blobs(line_rgba: np.ndarray, covered: np.ndarray) -> list[Blob]:
    """SPEC 7.2: unpainted blobs of at least 30 px inside enclosed areas.

    (a) Areas enclosed with no closing at all: every such blob is flagged.
    (b) Areas enclosed only after the 5 px closing: a narrow slit or a real small gap. Their
        blobs are flagged (confidence 0.7) only when the 7.4 detector finds a line break on the
        area's boundary; otherwise the area is background and is skipped.
    """
    strict = rg.enclosed_areas(line_rgba, close_px=0)
    sure = np.isin(strict.labels, strict.ids)
    blobs = [b for b, _ in _blobs(sure, strict, covered)]

    closed = rg.enclosed_areas(line_rgba)
    sealed_only = np.isin(closed.labels, closed.ids) & ~sure
    candidates = _blobs(sealed_only, closed, covered) if sealed_only.any() else []
    if candidates:
        breaks = detect_gaps(line_rgba)
        reach = 2 * config.MISSED_CLOSE_PX + 1
        for blob, area_id in candidates:
            band = cv2.dilate((closed.labels == area_id).astype(np.uint8), np.ones((reach, reach), np.uint8)).astype(bool)
            if any(band[y : y + h, x : x + w].any() for (x, y, w, h), _, _ in breaks):
                blobs.append(Blob(blob.mask, blob.bbox, blob.area, blob.whole, config.MISSED_SEALED_CONFIDENCE))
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
                        confidence=blob.confidence,
                        severity="high" if blob.area > config.MISSED_HIGH_SEVERITY_PX else "low",
                        message_ja=f"線で囲まれた領域が{'全く' if blob.whole else '一部'}塗られていません（{blob.area}px）",
                        message_en=f"Enclosed area is {'completely' if blob.whole else 'partly'} unpainted ({blob.area} px)",
                        expected="painted with a colour from the colour model",
                        found=f"{blob.area} px unpainted",
                    )
                )
        return flags
