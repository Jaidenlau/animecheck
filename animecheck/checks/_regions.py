"""Pixel helpers shared by the checks. Read-only: nothing here writes or draws."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import cv2
import numpy as np
from skimage.color import deltaE_ciede2000, rgb2lab

from animecheck import config
from animecheck.io.cut_folder import read_rgba
from animecheck.schemas import RGB, Cut, Palette, PalettePart


def line_mask(line_rgba: np.ndarray) -> np.ndarray:
    return line_rgba[..., 3] > config.LINE_ALPHA_MIN


def iter_drawings(cut: Cut, kind: str) -> Iterator[tuple[str, str]]:
    """(layer, drawing) for every file of this kind on disk, in layer then number order."""
    for layer in sorted(cut.files.get(kind, {})):
        for drawing in cut.drawings_on_disk(kind, layer):
            yield layer, drawing


def load(cut: Cut, kind: str, layer: str, drawing: str) -> np.ndarray | None:
    path = cut.path_for(kind, layer, drawing)
    return read_rgba(path) if path is not None else None


@dataclass(frozen=True)
class Enclosed:
    """Areas of a drawing that the (gap-closed) lines fully surround."""

    labels: np.ndarray  # int32, 0 = line, 1.. = free areas
    ids: list[int]  # labels of enclosed areas only
    areas: dict[int, int]


def enclosed_areas(line_rgba: np.ndarray, close_px: int | None = None) -> Enclosed:
    """SPEC 7.2: label the free areas of the line mask and drop those touching the border.

    ``close_px`` is the size of the morphological closing applied first (default
    ``MISSED_CLOSE_PX``, so a small gap does not make the inside read as outside). Pass 0 for the
    raw mask: areas that are enclosed with no closing at all.
    """
    k = config.MISSED_CLOSE_PX if close_px is None else close_px
    closed = line_mask(line_rgba).astype(np.uint8)
    if k > 1:
        closed = cv2.morphologyEx(closed, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats((closed == 0).astype(np.uint8), connectivity=4)
    h, w = closed.shape
    ids: list[int] = []
    areas: dict[int, int] = {}
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if x == 0 or y == 0 or x + bw == w or y + bh == h:
            continue  # touches the border: outside
        ids.append(i)
        areas[i] = area
    return Enclosed(labels=labels, ids=ids, areas=areas)


@dataclass(frozen=True)
class Region:
    color: RGB
    bbox: tuple[int, int, int, int]  # x, y, w, h
    mask: np.ndarray  # bool crop of size (h, w)
    area: int


def flat_regions(paint_rgba: np.ndarray, line_rgba: np.ndarray | None) -> list[Region]:
    """SPEC 7.1 steps 1-2: connected regions of identical, opaque, edge-free paint colour."""
    opaque = (paint_rgba[..., 3] > config.PALETTE_ALPHA_MIN).astype(np.uint8)
    k = 2 * config.PALETTE_ERODE_PX + 1
    cand = cv2.erode(opaque, np.ones((k, k), np.uint8)).astype(bool)
    if line_rgba is not None:
        m = 2 * config.PALETTE_LINE_MARGIN_PX + 1
        near = cv2.dilate(line_mask(line_rgba).astype(np.uint8), np.ones((m, m), np.uint8)).astype(bool)
        cand &= ~near
    rgb = paint_rgba[..., :3].astype(np.int32)
    key = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    regions: list[Region] = []
    for value in np.unique(key[cand]):
        same = (cand & (key == value)).astype(np.uint8)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(same, connectivity=4)
        color = (int(value >> 16), int((value >> 8) & 255), int(value & 255))
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if area >= config.PALETTE_MIN_REGION_PX:
                regions.append(Region(color, (x, y, w, h), labels[y : y + h, x : x + w] == i, area))
    return regions


@dataclass(frozen=True)
class PaletteEntry:
    part: PalettePart
    kind: str  # "normal" | "shadow" | "highlight"
    rgb: RGB


def palette_entries(palette: Palette, kinds: tuple[str, ...]) -> list[PaletteEntry]:
    out: list[PaletteEntry] = []
    for part in palette.parts:
        for kind in kinds:
            rgb = getattr(part, kind)
            if rgb is not None:
                out.append(PaletteEntry(part, kind, rgb))
    return out


def _lab(rgbs: list[RGB]) -> np.ndarray:
    return rgb2lab(np.array(rgbs, dtype=float).reshape(1, -1, 3) / 255.0).reshape(-1, 3)


def nearest(color: RGB, entries: list[PaletteEntry]) -> tuple[PaletteEntry, float]:
    """Palette entry closest to ``color`` by CIEDE2000, and that distance."""
    de = deltaE_ciede2000(_lab([color]), _lab([e.rgb for e in entries]))
    i = int(np.argmin(de))
    return entries[i], float(de[i])


def delta_e_matrix(colors: list[RGB], refs: list[RGB]) -> np.ndarray:
    """CIEDE2000 between every colour and every reference: shape (len(colors), len(refs))."""
    return deltaE_ciede2000(_lab(colors)[:, None, :], _lab(refs)[None, :, :])
