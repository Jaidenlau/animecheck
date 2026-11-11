"""Sample the flat colour swatches of a colour model image (a manual first step towards palette.json).

Studios keep the colour model (色指定) as a PNG or PSD with labelled swatches. There is no standard
layout, so this tool makes a few plain assumptions and asks a person to name what it found.

Assumptions (anything else is refused with a message, never guessed at)
-----------------------------------------------------------------------
* A swatch is a flat, single-colour region: every pixel exactly the same RGB, as flat paint is.
  Lossy images (JPEG, or a PNG saved from one) have noisy swatches and are not found; use a PNG.
* A swatch is at least ``min_area`` pixels (default 400) and fills at least 85% of its bounding box
  and is at least 6 px on each side. That keeps text, thin outlines and sheet borders out.
* The background is the most common colour on the image border. Transparent pixels are background.
* One row of swatches is one part, read left to right as normal, shadow, highlight (one, two or
  three swatches). ``layout="columns"`` reads one column per part, top to bottom, instead.
* Labels on the sheet are not read. A person types the part names in the terminal.

Not handled: swatches that are gradients or patterns, more than three swatches for one part, and
sheets that mix the two layouts.
"""

from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel
from PIL import Image

from animecheck import config
from animecheck.schemas import RGB, Palette, PalettePart

MIN_AREA_DEFAULT = 400
MIN_FILL = 0.85
MIN_SIDE = 6
MAX_PER_PART = 3
SLOTS = ("normal", "shadow", "highlight")
DEFAULT_LINE_COLOR: RGB = (20, 15, 15)
DEFAULT_TRACE_COLORS: dict[str, RGB] = {"red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0)}


class PaletteImageError(ValueError):
    """The image or the answers cannot make a palette."""


class Swatch(BaseModel):
    rgb: RGB
    bbox: tuple[int, int, int, int]  # x, y, w, h
    area: int

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.bbox
        return x + w / 2, y + h / 2


def load_rgba(path: str | Path) -> np.ndarray:
    try:
        with Image.open(path) as im:
            return np.asarray(im.convert("RGBA")).copy()
    except (OSError, ValueError) as e:
        raise PaletteImageError(f"cannot read the image {path}: {e}") from e


def _background(rgba: np.ndarray) -> tuple[int, int, int] | None:
    """Most common opaque colour on the image border; None if the border is all transparent."""
    border = np.concatenate([rgba[0], rgba[-1], rgba[:, 0], rgba[:, -1]])
    border = border[border[:, 3] == 255][:, :3]
    if len(border) == 0:
        return None
    colours, counts = np.unique(border, axis=0, return_counts=True)
    c = colours[int(counts.argmax())]
    return int(c[0]), int(c[1]), int(c[2])


def find_swatches(rgba: np.ndarray, min_area: int = MIN_AREA_DEFAULT) -> list[Swatch]:
    """Flat single-colour rectangles in the image, in no particular order."""
    opaque = rgba[..., 3] == 255
    bg = _background(rgba)
    rgb = rgba[..., :3].astype(np.uint32)
    key = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    candidate = opaque.copy()
    if bg is not None:
        candidate &= key != ((bg[0] << 16) | (bg[1] << 8) | bg[2])
    values, counts = np.unique(key[candidate], return_counts=True)
    found: list[Swatch] = []
    for value, count in zip(values.tolist(), counts.tolist()):
        if count < min_area:
            continue
        mask = (candidate & (key == value)).astype(np.uint8)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if area < min_area or w < MIN_SIDE or h < MIN_SIDE or area / (w * h) < MIN_FILL:
                continue
            found.append(Swatch(rgb=(value >> 16, (value >> 8) & 255, value & 255), bbox=(x, y, w, h), area=area))
    return found


def group_parts(swatches: list[Swatch], layout: str = "rows") -> list[list[Swatch]]:
    """Group swatches into parts: one row (or column) each, ordered top to bottom (left to right)."""
    if layout not in ("rows", "columns"):
        raise PaletteImageError("layout must be 'rows' or 'columns'")
    if not swatches:
        return []
    cross, along = (1, 0) if layout == "rows" else (0, 1)  # index into (x, y) centre
    sizes = [s.bbox[3] if layout == "rows" else s.bbox[2] for s in swatches]
    gap = float(np.median(sizes)) / 2
    ordered = sorted(swatches, key=lambda s: (s.center[cross], s.center[along]))
    groups: list[list[Swatch]] = [[ordered[0]]]
    for s in ordered[1:]:
        mean = float(np.mean([m.center[cross] for m in groups[-1]]))
        if abs(s.center[cross] - mean) <= gap:
            groups[-1].append(s)
        else:
            groups.append([s])
    return [sorted(g, key=lambda s: s.center[along]) for g in groups]


def parse_color(text: str) -> RGB:
    """'20,15,15', '20 15 15' or '#141010' -> (20, 15, 15)."""
    t = text.strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", t)
    if m and (t.startswith("#") or not re.fullmatch(r"\d{1,3}", t)):
        h = m.group(1)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    parts = re.split(r"[,\s]+", t)
    if len(parts) == 3 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        return int(parts[0]), int(parts[1]), int(parts[2])
    raise PaletteImageError(f"not a colour: {text!r} (use r,g,b such as 20,15,15, or #RRGGBB)")


def hex_of(rgb: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def build_palette(
    parts: list[tuple[str, str, list[Swatch]]],
    *,
    character: str,
    line_color: RGB = DEFAULT_LINE_COLOR,
    tolerance_delta_e: float = config.DEFAULT_TOLERANCE_DELTA_E,
) -> Palette:
    """``parts`` is (name, name_ja, swatches left to right = normal, shadow, highlight)."""
    built: list[PalettePart] = []
    for name, name_ja, sw in parts:
        if not 1 <= len(sw) <= MAX_PER_PART:
            raise PaletteImageError(f"{name}: {len(sw)} swatches; a part has 1 to {MAX_PER_PART} (normal, shadow, highlight)")
        slots = {SLOTS[i]: s.rgb for i, s in enumerate(sw)}
        built.append(PalettePart(name=name, name_ja=name_ja, **slots))
    if not built:
        raise PaletteImageError("no parts: every row was skipped")
    return Palette(
        character=character,
        parts=built,
        line_color=line_color,
        trace_colors=dict(DEFAULT_TRACE_COLORS),
        tolerance_delta_e=tolerance_delta_e,
    )
