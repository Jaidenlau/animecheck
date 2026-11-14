"""7.2 Missed paint check (塗り残し): unpainted blobs inside enclosed areas."""

from __future__ import annotations

from dataclasses import dataclass

import math

import cv2
import numpy as np
from PIL import Image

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
    share: float = 1.0  # the blob's share of the enclosed area it lies in (1.0 when it is the whole of it)


def transparent_mask(cut: Cut, layer: str, drawing: str, shape: tuple[int, int]) -> np.ndarray:
    """Pixels the cut declares intentionally transparent (SPEC 4); empty when there is no mask for this drawing."""
    path = cut.path_for("transparent", layer, drawing)
    if path is None:
        return np.zeros(shape, dtype=bool)
    with Image.open(path) as im:
        mask = np.asarray(im.convert("L")) > 128
    return mask if mask.shape == shape else np.zeros(shape, dtype=bool)


def painted_mask(cut: Cut, layer: str, drawing: str, shape: tuple[int, int]) -> np.ndarray:
    """Pixels that need no paint: painted on the paint, shadow or highlight layer, or declared transparent."""
    covered = transparent_mask(cut, layer, drawing, shape)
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
        out.append((Blob(mask, (x, y, int(xs.max()) - x + 1, int(ys.max()) - y + 1), area, whole, conf, area / max(1, int(enclosed.areas[area_id]))), area_id))
    return out


def _is_soft_sliver(blob: Blob, line_rgba: np.ndarray) -> bool:
    """A thin unpainted sliver whose surrounding line edge is soft: the gap between two strokes that anti-aliased or resized art
    has closed at its ends (plain art leaves it open to the background). Plain, hard-edged art never matches."""
    x, y, w, h = blob.bbox
    pad = config.MISSED_SOFT_RING_PX
    x0, y0 = max(x - pad, 0), max(y - pad, 0)
    mask = blob.mask[y0 : y + h + pad, x0 : x + w + pad]
    if cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3).max() > config.MISSED_SOFT_SLIVER_MAX_HALF_WIDTH_PX:
        return False
    k = 2 * pad + 1
    ring = cv2.dilate(mask.astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool) & ~mask
    alpha = line_rgba[y0 : y + h + pad, x0 : x + w + pad, 3][ring]
    present = alpha > config.DUST_SOFT_MIN_ALPHA
    # plain art's one pixel fringe is a single plateau (128); soft art has a ramp of other values
    ramp = present & (alpha < config.DUST_SOFT_EDGE_MAX_ALPHA) & (np.abs(alpha.astype(int) - 128) > config.MISSED_SOFT_PLATEAU_PX)
    return int(present.sum()) > 0 and int(ramp.sum()) >= config.MISSED_SOFT_RAMP_SHARE * int(present.sum())


def find_blobs(line_rgba: np.ndarray, covered: np.ndarray) -> list[Blob]:
    """SPEC 7.2: unpainted blobs of at least 30 px inside enclosed areas.

    (a) Areas enclosed with no closing at all: every such blob is flagged.
    (b) Areas enclosed only after the 5 px closing: a narrow slit or a real small gap. Their
        blobs are flagged (confidence 0.7) only when the 7.4 detector finds a line break on the
        area's boundary; otherwise the area is background and is skipped.
    """
    strict = rg.enclosed_areas(line_rgba, close_px=0)
    sure = np.isin(strict.labels, strict.ids)
    blobs = [b for b, _ in _blobs(sure, strict, covered) if not _is_soft_sliver(b, line_rgba)]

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


def line_bounded_share(line_rgba: np.ndarray, blob: np.ndarray) -> float:
    """The share of the pixels just outside the blob that are line: 1 for an opening between two outlines, 0 for a hole in paint."""
    ring = cv2.dilate(blob.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & ~blob
    return float((line_rgba[..., 3][ring] >= 128).mean()) if ring.any() else 0.0


def border_parts(cut: Cut, layer: str, drawing: str, blob: np.ndarray, min_share: float | None = None) -> set[str]:
    """Palette parts of the paint around an unpainted blob (SPEC 7.2 step 5): what the pocket is bordered by, across the line."""
    paint = rg.load(cut, "paint", layer, drawing)
    if paint is None:
        return set()
    k = 2 * config.MISSED_BORDER_PX + 1
    ring = cv2.dilate(blob.astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool) & ~blob & (paint[..., 3] >= 255)
    if not ring.any():
        return set()
    entries = rg.palette_entries(cut.palette, ("normal", "shadow", "shadow2", "highlight"))
    colors, counts = np.unique(paint[ring][:, :3], axis=0, return_counts=True)
    by_part: dict[str, int] = {}
    for color, n in zip(colors, counts):
        entry, de = rg.nearest((int(color[0]), int(color[1]), int(color[2])), entries)
        if de <= config.MISSED_BORDER_MAX_DE:
            by_part[entry.part.name] = by_part.get(entry.part.name, 0) + int(n)
    total = sum(by_part.values())
    parts = {name for name, n in by_part.items() if n >= config.MISSED_BORDER_MIN_PX and n >= (config.MISSED_BORDER_MIN_SHARE if min_share is None else min_share) * total}
    return parts


def _background_opening(cut: Cut, layer: str, drawing: str, line_rgba: np.ndarray, blob: Blob) -> bool:
    """A whole line-enclosed cell, mostly edged by outline, that touches two or more palette parts: the gap between an arm and a body, not a missed fill. A missed fill is a hole in
    paint (little of its edge is line) or a cell inside one part. Measured on 30 clean near-real cuts (96 such blobs: 0.57-0.66 of the edge is line, all touch 2+ parts) against 48
    injected holes (edge share 0 for 40 of them; the 8 whole-cell ones are the recall this costs: precision over recall)."""
    if blob.share < config.MISSED_WHOLE_CELL_SHARE or line_bounded_share(line_rgba, blob.mask) < config.MISSED_WHOLE_LINE_SHARE:
        return False
    return len(border_parts(cut, layer, drawing, blob.mask, config.MISSED_WHOLE_PARTS_SHARE)) >= 2


def _overlap_share(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    """Overlap of two boxes (x, y, w, h) as a share of the smaller one."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(w, 0) * max(h, 0) / max(1, min(a[2] * a[3], b[2] * b[3]))


def _same_pocket(a: tuple[int, int, int, int], b: tuple[int, int, int, int], height: int) -> bool:
    """The same opening on another drawing: the boxes overlap, or (the figure having moved) lie within a few percent of the frame
    height of each other and have a similar size."""
    if _overlap_share(a, b) >= config.MISSED_PERSISTENT_MIN_OVERLAP:
        return True
    ax, ay = a[0] + a[2] / 2, a[1] + a[3] / 2
    bx, by = b[0] + b[2] / 2, b[1] + b[3] / 2
    ratio = (a[2] * a[3]) / max(1, b[2] * b[3])
    return math.hypot(ax - bx, ay - by) <= config.MISSED_PERSISTENT_RADIUS_RATIO * height and 0.5 <= ratio <= 2.0


def _persistent(flags: list[Flag], height: int) -> None:
    """An unpainted pocket that is found at the same place on other drawings of the layer too is how the cel is drawn (a gap
    between an arm and the body, an opening in the silhouette), not one drawing's slip: its confidence goes below the display
    threshold. A missed fill is one drawing's mistake. Only boxes found on at least MISSED_PERSISTENT_MIN_DRAWINGS other drawings count."""
    by_layer: dict[str, list[Flag]] = {}
    for f in flags:
        by_layer.setdefault(f.layer, []).append(f)
    for same in by_layer.values():
        for f in same:
            if f.confidence == config.MISSED_SEALED_CONFIDENCE or f.bbox is None:
                continue
            others = {g.drawing for g in same if g.drawing != f.drawing and g.bbox is not None and _same_pocket(f.bbox, g.bbox, height)}
            if len(others) >= config.MISSED_PERSISTENT_MIN_DRAWINGS:
                f.confidence = min(f.confidence, config.MISSED_POCKET_CONFIDENCE)
                f.severity = "low"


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
            masked = bool(cut.files.get("transparent"))  # the cut declares its transparent regions: that is authoritative
            for blob in find_blobs(line, painted_mask(cut, layer, drawing, line.shape[:2])):
                confidence, question = blob.confidence, False
                if not masked and confidence != config.MISSED_SEALED_CONFIDENCE and not blob.whole and blob.share < config.MISSED_LINE_BOUNDED_MAX_CELL_SHARE and blob.area <= config.MISSED_LINE_BOUNDED_MAX_AREA_RATIO * line.shape[0] * line.shape[1] and config.MISSED_LINE_BOUNDED_SHARE <= line_bounded_share(line, blob.mask) < config.MISSED_LINE_BOUNDED_MAX_SHARE:
                    confidence, question = config.MISSED_POCKET_CONFIDENCE, True  # a partly painted cell edged by outline: an opening in the silhouette
                elif not masked and confidence != config.MISSED_SEALED_CONFIDENCE:  # step 3 blobs keep their own confidence
                    parts = border_parts(cut, layer, drawing, blob.mask)
                    if len(parts) == 1 and _background_opening(cut, layer, drawing, line, blob):
                        confidence, question = config.MISSED_POCKET_CONFIDENCE, True  # a whole cell between outlines that touches two parts: the background showing between them
                    elif len(parts) == 1:
                        confidence = config.MISSED_FULL_CONFIDENCE  # a hole inside one part
                    elif len(parts) >= 2:
                        confidence, question = config.MISSED_POCKET_CONFIDENCE, True  # most likely a background opening
                flags.append(
                    Flag(
                        code="MISSED_PAINT",
                        layer=layer,
                        drawing=drawing,
                        frames=frames,
                        bbox=blob.bbox,
                        confidence=confidence,
                        severity="low" if question else ("high" if blob.area > config.MISSED_HIGH_SEVERITY_PX else "low"),
                        message_ja=(f"要確認: 背景の抜きか塗り残し（{blob.area}px）" if question
                                    else f"線で囲まれた領域が{'全く' if blob.whole else '一部'}塗られていません（{blob.area}px）"),
                        message_en=(f"Check: background opening or missed paint ({blob.area} px)" if question
                                    else f"Enclosed area is {'completely' if blob.whole else 'partly'} unpainted ({blob.area} px)"),
                        expected="painted with a colour from the colour model",
                        found=f"{blob.area} px unpainted",
                    )
                )
        if not cut.files.get("transparent"):  # declared transparent regions are authoritative: leave them alone
            _persistent(flags, cut.meta.height)
        return flags
