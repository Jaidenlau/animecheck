"""Zoomed close-ups for the report: the problem at 4x with nearest-neighbour scaling, and what it should look like.

Display only. Nothing here changes a cut or draws anything new: a close-up is a crop of pixels that already exist, enlarged by
repeating each pixel (``Image.NEAREST``, no smoothing), with a magenta outline drawn around the flag's box *outside* the
enlarged pixels so it never covers the problem.

What sits next to the problem (the "expected" side):

* WRONG_COLOR: the expected and the found colour as swatches, named from the palette.
* FLICKER and REGISTRATION: the same spot in the nearest other drawing of that layer (the previous one when there is one).
* Everything else (and any case where the above has nothing to show): the same crop from the line layer alone.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict

from animecheck import config
from animecheck.report.overlay import draw_box
from animecheck.schemas import RGB, Cut, Flag, Palette

SCALE = 4  # enlargement of a close-up crop
CONTEXT_PX = 16  # source pixels of context kept around the flag's box
MIN_WINDOW = 40  # the crop window is never smaller than this (source px), so a 2 px speck still has surroundings
MAX_WINDOW = 120  # ...nor larger, so a close-up is at most MAX_WINDOW * SCALE = 480 px wide
MAX_WHOLE_SIDE = 480  # a flag with no box shows the whole drawing, shrunk (nearest) to at most this

_EXPECTED_RE = re.compile(r"^(?P<name>\S+) (?P<kind>normal|shadow2|shadow|highlight) RGB\((?P<r>\d+), (?P<g>\d+), (?P<b>\d+)\)")
_RGB_RE = re.compile(r"RGB\((?P<r>\d+), (?P<g>\d+), (?P<b>\d+)\)")

Pair = tuple[str, str]  # (Japanese, English)
DrawingSource = Callable[[str, str], Image.Image]


class Swatch(BaseModel):
    """One colour chip: the colour and its palette name in both languages."""

    role: Literal["expected", "found"]
    rgb: RGB
    name_ja: str
    name_en: str


class CloseUp(BaseModel):
    """The close-up of one flag. ``found`` is the zoomed problem; the expected side is swatches or a second zoomed crop."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    window: tuple[int, int, int, int]  # x, y, w, h of the source crop (the whole drawing when the flag has no box)
    scale: float  # SCALE for a boxed flag; <= SCALE for a whole-drawing crop
    found: Image.Image
    expected_kind: Literal["swatches", "previous", "next", "line", "none"]
    expected: Image.Image | None = None
    expected_drawing: str | None = None  # the other drawing shown, for "previous" / "next"
    swatches: list[Swatch] = []


def crop_window(bbox: tuple[int, int, int, int], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """The source window (x, y, w, h) around ``bbox``: context added, size kept within MIN/MAX_WINDOW, inside the image."""
    width, height = size
    x, y, w, h = bbox
    ww = min(width, max(MIN_WINDOW, min(MAX_WINDOW, w + 2 * CONTEXT_PX)))
    wh = min(height, max(MIN_WINDOW, min(MAX_WINDOW, h + 2 * CONTEXT_PX)))
    x0 = min(max(0, round(x + w / 2 - ww / 2)), width - ww)
    y0 = min(max(0, round(y + h / 2 - wh / 2)), height - wh)
    return x0, y0, ww, wh


def enlarge(img: Image.Image, bbox: tuple[int, int, int, int] | None) -> tuple[Image.Image, tuple[int, int, int, int], float]:
    """Crop around ``bbox`` and enlarge SCALE times with nearest-neighbour, outlining the box. Returns (image, window, scale).

    No box: the whole drawing at the largest whole-number scale (up to SCALE) that fits MAX_WHOLE_SIDE, or shrunk (nearest)
    when even 1x is too big. Never outlined.
    """
    if bbox is None:
        scale = float(max(1, min(SCALE, MAX_WHOLE_SIDE // max(img.size))))
        if max(img.size) * scale > MAX_WHOLE_SIDE:
            scale = MAX_WHOLE_SIDE / max(img.size)
        out = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.Resampling.NEAREST)
        return out, (0, 0, img.width, img.height), scale
    x0, y0, ww, wh = crop_window(bbox, img.size)
    zoomed = img.crop((x0, y0, x0 + ww, y0 + wh)).resize((ww * SCALE, wh * SCALE), Image.Resampling.NEAREST)
    bx, by, bw, bh = bbox
    left, top, right, bottom = (bx - x0) * SCALE, (by - y0) * SCALE, (bx + bw - x0) * SCALE, (by + bh - y0) * SCALE
    if left >= 0 and top >= 0 and right <= zoomed.width and bottom <= zoomed.height:
        return draw_box(zoomed, (left, top, right - left, bottom - top)), (x0, y0, ww, wh), float(SCALE)
    # The problem is bigger than the window: outline the part that is visible, just inside the crop edge so it can be seen.
    left, top, right, bottom = max(left, 0), max(top, 0), min(right, zoomed.width), min(bottom, zoomed.height)
    return draw_box(zoomed, (left, top, right - left, bottom - top), pad=-2), (x0, y0, ww, wh), float(SCALE)


def line_only(cut: Cut, layer: str, drawing: str) -> Image.Image | None:
    """The line layer of one drawing alone over white; None when the cut has no line file for it."""
    path = cut.path_for("line", layer, drawing)
    if path is None:
        return None
    size = (cut.meta.width, cut.meta.height)
    canvas = Image.new("RGBA", size, (255, 255, 255, 255))
    with Image.open(path) as im:
        canvas.alpha_composite(im.convert("RGBA").crop((0, 0, *size)))
    return canvas.convert("RGB")


def other_drawing(cut: Cut, flag: Flag) -> tuple[str, Literal["previous", "next"]] | None:
    """The drawing of the flag's layer on the nearest frame before it that differs (else after it): where to compare against."""
    rows = cut.timesheet.rows
    if not flag.frames or not rows:
        return None
    for f in range(min(flag.frames) - 1, min(rows) - 1, -1):
        d = rows.get(f, {}).get(flag.layer)
        if d is not None and d != flag.drawing:
            return d, "previous"
    for f in range(max(flag.frames) + 1, max(rows) + 1):
        d = rows.get(f, {}).get(flag.layer)
        if d is not None and d != flag.drawing:
            return d, "next"
    return None


def _colour_name(palette: Palette, rgb: RGB) -> Pair | None:
    """The palette name of an exact colour as ("肌 通常", "skin normal"); None when it is not a palette colour."""
    for part in palette.parts:
        for kind, value in (("normal", part.normal), ("shadow", part.shadow), ("shadow2", part.shadow2), ("highlight", part.highlight)):
            if value is not None and tuple(value) == tuple(rgb):
                return f"{part.name_ja} {config.KIND_LABELS['ja'][kind]}", f"{part.name} {config.KIND_LABELS['en'][kind]}"
    return None


def swatches_for(cut: Cut, flag: Flag) -> list[Swatch]:
    """Expected and found colour for a WRONG_COLOR flag, read from the flag's own text; [] if the text has no colours."""
    m, f = _EXPECTED_RE.match(flag.expected), _RGB_RE.search(flag.found)
    if m is None or f is None:
        return []
    exp_rgb: RGB = (int(m["r"]), int(m["g"]), int(m["b"]))
    found_rgb: RGB = (int(f["r"]), int(f["g"]), int(f["b"]))
    part = next((p for p in cut.palette.parts if p.name == m["name"]), None)
    exp_name = _colour_name(cut.palette, exp_rgb) or (
        (f"{part.name_ja} {config.KIND_LABELS['ja'][m['kind']]}", f"{m['name']} {config.KIND_LABELS['en'][m['kind']]}")
        if part
        else (m["name"], m["name"])
    )
    found_name = _colour_name(cut.palette, found_rgb) or config.NOT_IN_PALETTE
    return [
        Swatch(role="expected", rgb=exp_rgb, name_ja=exp_name[0], name_en=exp_name[1]),
        Swatch(role="found", rgb=found_rgb, name_ja=found_name[0], name_en=found_name[1]),
    ]


def build_closeup(cut: Cut, flag: Flag, drawing_of: DrawingSource) -> CloseUp:
    """The close-up of ``flag``. ``drawing_of(layer, drawing)`` returns the composited drawing (callers cache it)."""
    found, window, scale = enlarge(drawing_of(flag.layer, flag.drawing), flag.bbox)
    base = dict(window=window, scale=scale, found=found)
    if flag.code == "WRONG_COLOR":
        sw = swatches_for(cut, flag)
        if sw:
            return CloseUp(**base, expected_kind="swatches", swatches=sw)
    if flag.code in ("FLICKER", "REGISTRATION", "SHAPE_JUMP"):
        other = other_drawing(cut, flag)
        if other is not None:
            name, kind = other
            img, _, _ = enlarge(drawing_of(flag.layer, name), flag.bbox)
            return CloseUp(**base, expected_kind=kind, expected=img, expected_drawing=name)
    line = line_only(cut, flag.layer, flag.drawing)
    if line is None:
        return CloseUp(**base, expected_kind="none")
    img, _, _ = enlarge(line, flag.bbox)
    return CloseUp(**base, expected_kind="line", expected=img)


def write_closeups(directory: Path, index: int, flag: Flag, closeup: CloseUp) -> list[Path]:
    """Save the close-up PNGs of one flag into ``directory`` (the output folder, never the cut). Returns the files written."""
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{index:03d}_{flag.code}_{flag.layer}_{flag.drawing}"
    out: list[Path] = []
    for suffix, img in (("found", closeup.found), ("expected", closeup.expected)):
        if img is not None:
            path = directory / f"{stem}_{suffix}.png"
            img.save(path, format="PNG", optimize=True)
            out.append(path)
    return out
