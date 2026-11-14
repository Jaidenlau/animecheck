"""Pixel helpers shared by the checks. Read-only: nothing here writes or draws."""

from __future__ import annotations

import sys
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
        if cut.is_skipped(layer):
            continue  # an effect, camera or background layer: not checked as paint (SPEC 4); the report says so
        for drawing in cut.drawings_on_disk(kind, layer):
            yield layer, drawing


def load(cut: Cut, kind: str, layer: str, drawing: str) -> np.ndarray | None:
    """A drawing as (H, W, 4). A file whose size differs from the cut's canvas is cropped or padded with transparency to it, so one odd
    file cannot stop every check (the canvas-spec check reports the real size)."""
    path = cut.path_for(kind, layer, drawing)
    if path is None:
        return None
    img = read_rgba(path)
    h, w = cut.meta.height, cut.meta.width
    if img.shape[:2] != (h, w):
        fixed = np.zeros((h, w, 4), np.uint8)
        hh, ww = min(h, img.shape[0]), min(w, img.shape[1])
        fixed[:hh, :ww] = img[:hh, :ww]
        return fixed
    return img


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


def line_margin(line_rgba: np.ndarray) -> np.ndarray:
    """Pixels within the palette check's margin of a line: paint there is edge, not flat colour."""
    m = 2 * config.PALETTE_LINE_MARGIN_PX + 1
    return cv2.dilate(line_mask(line_rgba).astype(np.uint8), np.ones((m, m), np.uint8)).astype(bool)


def flat_regions(paint_rgba: np.ndarray, line_rgba: np.ndarray | None, near: np.ndarray | None = None) -> list[Region]:
    """SPEC 7.1 steps 1-2: connected regions of identical, opaque, edge-free paint colour.

    ``near`` is the line margin (``line_margin``) when the caller has it already, so one drawing's line layer is not
    dilated again for each of its paint, shadow and highlight images.

    Speed: the colour key is a 32-bit view of the RGBA bytes (no int32 copy of the frame), and each colour's regions are
    found on that colour's bounding box rather than on the whole frame. Colours are still visited in ascending
    (R, G, B) order and a box labels its components in the same raster order as the frame would, so the regions come out
    in the same order with the same boxes, masks and areas.
    """
    opaque = (paint_rgba[..., 3] > config.PALETTE_ALPHA_MIN).astype(np.uint8)
    k = 2 * config.PALETTE_ERODE_PX + 1
    cand = cv2.erode(opaque, np.ones((k, k), np.uint8)).astype(bool)
    if near is None and line_rgba is not None:
        near = line_margin(line_rgba)
    if near is not None:
        cand &= ~near
    packed = _packed_colour(paint_rgba)
    values = np.unique(packed[cand])
    # visit the colours in ascending (R, G, B) order, as the original key (R << 16 | G << 8 | B) did
    rgb_order = np.argsort(((values & 255) << 16) | (values & 0xFF00) | ((values >> 16) & 255), kind="stable")
    regions: list[Region] = []
    for value in values[rgb_order]:
        same = cand & (packed == value)
        bx, by, bw, bh = cv2.boundingRect(same.view(np.uint8))
        n, labels, stats, _ = cv2.connectedComponentsWithStats(same[by : by + bh, bx : bx + bw].astype(np.uint8), connectivity=4)
        color = (int(value & 255), int((value >> 8) & 255), int((value >> 16) & 255))
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if area >= config.PALETTE_MIN_REGION_PX:
                regions.append(Region(color, (x + bx, y + by, w, h), labels[y : y + h, x : x + w] == i, area))
    return regions


def _packed_colour(paint_rgba: np.ndarray) -> np.ndarray:
    """One integer per pixel that identifies its RGB: (B << 16 | G << 8 | R) on a little-endian machine."""
    if sys.byteorder == "little" and paint_rgba.dtype == np.uint8 and paint_rgba.ndim == 3 and paint_rgba.shape[2] == 4:
        return np.ascontiguousarray(paint_rgba).view(np.uint32)[..., 0] & np.uint32(0x00FFFFFF)
    rgb = paint_rgba[..., :3].astype(np.uint32)  # the same packing, built the slow way
    return rgb[..., 0] | (rgb[..., 1] << 8) | (rgb[..., 2] << 16)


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


def make_nearest(entries: list[PaletteEntry]):  # type: ignore[no-untyped-def]
    """``nearest`` for a fixed palette: the palette's Lab values are computed once and each colour is looked up once.

    A frame has a handful of distinct colours and thousands of regions, and ``nearest`` is a pure function of the colour,
    so the answers are the same as calling ``nearest`` for every region.
    """
    refs = _lab([e.rgb for e in entries])
    seen: dict[RGB, tuple[PaletteEntry, float]] = {}

    def lookup(color: RGB) -> tuple[PaletteEntry, float]:
        hit = seen.get(color)
        if hit is None:
            de = deltaE_ciede2000(_lab([color]), refs)
            i = int(np.argmin(de))
            hit = seen[color] = (entries[i], float(de[i]))
        return hit

    return lookup


def delta_e_matrix(colors: list[RGB], refs: list[RGB]) -> np.ndarray:
    """CIEDE2000 between every colour and every reference: shape (len(colors), len(refs))."""
    return deltaE_ciede2000(_lab(colors)[:, None, :], _lab(refs)[None, :, :])


# ---------------------------------------------------------------- gradients (グラデーション) and airbrush

def blend_residual(color: RGB, a: RGB, b: RGB) -> tuple[float, float]:
    """(position t along the straight blend from ``a`` to ``b``, CIEDE2000 between ``color`` and that blend point)."""
    pa, pb, pc = (np.array(v, float) for v in (a, b, color))
    d = pb - pa
    denom = float(d @ d)
    t = 0.0 if denom == 0 else float(np.clip((pc - pa) @ d / denom, 0.0, 1.0))
    point = tuple(int(round(v)) for v in pa + t * d)
    return t, float(delta_e_matrix([color], [point])[0, 0])  # type: ignore[arg-type]


def ramp_pairs(palette: Palette) -> list[tuple[RGB, RGB, bool]]:
    """Every pair of palette colours a ramp may run between: (colour, colour, declared in palette.json's ``gradients``)."""
    names = palette.colour_names()
    declared = {frozenset(pair) for pair in palette.gradients}
    items = sorted(names.items())
    out: list[tuple[RGB, RGB, bool]] = []
    for i, (na, ca) in enumerate(items):
        for nb, cb in items[i + 1 :]:
            if ca != cb:
                out.append((ca, cb, frozenset((na, nb)) in declared))
    return out


def on_blend(color: RGB, pairs: list[tuple[RGB, RGB, bool]], tol: float, include_ends: bool = False) -> bool:
    """True when ``color`` lies on the straight blend between two palette colours, strictly between the ends (or at them, with
    ``include_ends``): within one tolerance for any pair (a ramp found in the picture), 1.5 for a pair the palette declares."""
    from animecheck import config

    for a, b, declared in pairs:
        t, de = blend_residual(color, a, b)
        inside = include_ends or config.PALETTE_RAMP_END_MARGIN < t < 1 - config.PALETTE_RAMP_END_MARGIN
        if inside and de <= tol * (config.PALETTE_RAMP_DECLARED_FACTOR if declared else 1.0):
            return True
    return False


def touching_colours(paint_rgba: np.ndarray, region: Region, near: np.ndarray | None, reach: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Colours of the paint touching a region (the ring ``reach`` pixels around it, opaque, outside the line margin when ``near``
    is given), other than its own, and how many pixels of each: ((n, 3) uint8, (n,) counts)."""
    from animecheck import config

    h, w = paint_rgba.shape[:2]
    x, y, bw, bh = region.bbox
    x0, y0, x1, y1 = max(x - reach, 0), max(y - reach, 0), min(x + bw + reach, w), min(y + bh + reach, h)
    mask = np.zeros((y1 - y0, x1 - x0), np.uint8)
    mask[y - y0 : y - y0 + bh, x - x0 : x - x0 + bw] = region.mask
    ring = (cv2.dilate(mask, np.ones((2 * reach + 1, 2 * reach + 1), np.uint8)) > 0) & (mask == 0)
    crop = paint_rgba[y0:y1, x0:x1]
    ring &= crop[..., 3] > config.PALETTE_ALPHA_MIN
    if near is not None:
        ring &= ~near[y0:y1, x0:x1]
    colours, counts = np.unique(crop[ring][:, :3], axis=0, return_counts=True)
    keep = ~np.all(colours == np.array(region.color), axis=1)
    return colours[keep], counts[keep]


def smooth_share(paint_rgba: np.ndarray, region: Region, near: np.ndarray | None) -> tuple[int, float]:
    """(touching paint pixels of another colour, share of them that differ from the region by a smooth step only).

    A band of a gradient touches the next band, a step of ΔE ~1; a hard-edged patch touches colours that are ΔE 4 or more away.
    """
    from animecheck import config

    colours, counts = touching_colours(paint_rgba, region, near)
    if len(colours) == 0:
        return 0, 0.0
    de = delta_e_matrix([region.color], [tuple(int(v) for v in c) for c in colours])[0]
    return int(counts.sum()), float(counts[de <= config.PALETTE_RAMP_STEP_DE].sum() / counts.sum())


def make_known_colour(palette: Palette, tol: float):  # type: ignore[no-untyped-def]
    """A lookup: is this colour one of the colour model's (any part, any kind) or the line colour, within ``tol``? Cached per colour."""
    refs = _lab([e.rgb for e in palette_entries(palette, ("normal", "shadow", "shadow2", "highlight"))] + [palette.line_color])
    seen: dict[RGB, bool] = {}

    def known(color: RGB) -> bool:
        hit = seen.get(color)
        if hit is None:
            hit = seen[color] = bool(deltaE_ciede2000(_lab([color]), refs).min() < tol)
        return hit

    return known


def is_edge_blend(paint_rgba: np.ndarray, region: Region, line_color: RGB, tol: float, known) -> bool:  # type: ignore[no-untyped-def]
    """A 1 to 3 px band between two colours whose colour is the blend of them: the soft edge of an anti-aliased or resized cel.

    The band is thin (``PALETTE_EDGE_BAND_MAX_PX``), and its colour lies on the straight blend between two colours within that
    many pixels of it (the line margin does not hide them: beside a line the band is the soft edge, and the colour it blends into
    may lie on the far side of the line), or between one such colour and the line colour. Within 1.5 tolerances of the blend.
    The colours it blends must themselves be colour-model colours (``known``) or the line colour: a ramp towards a colour that is
    not in the model is not a soft edge, however thin its bands.
    """
    from animecheck import config

    if min(region.bbox[2], region.bbox[3]) > config.PALETTE_EDGE_BAND_MAX_PX:
        return False
    colours, counts = touching_colours(paint_rgba, region, None, config.PALETTE_EDGE_BAND_MAX_PX)
    ends = [tuple(int(v) for v in c) for c, n in zip(colours, counts) if n >= config.PALETTE_EDGE_MIN_TOUCH_PX]
    ends = [c for c in ends if known(c)]
    if not ends:
        return False
    pairs = [(a, b, False) for i, a in enumerate(ends) for b in ends[i + 1 :]] + [(a, line_color, False) for a in ends]
    return on_blend(region.color, pairs, tol * config.PALETTE_EDGE_BLEND_FACTOR)
