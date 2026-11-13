"""Draw drawings and magenta boxes for the report. Display only: nothing here touches the cut."""

from __future__ import annotations

from PIL import Image, ImageDraw

from animecheck.schemas import Cut

MAGENTA = (255, 0, 255)
_LAYER_ORDER = ("paint", "shadow", "shadow2", "highlight", "line")  # line art on top
_BOX_PAD = 2
_BOX_WIDTH = 2


def render_drawing(cut: Cut, layer: str, drawing: str) -> Image.Image:
    """All layers of one drawing composited over white. Grey placeholder if no file exists."""
    size = (cut.meta.width, cut.meta.height)
    canvas = Image.new("RGBA", size, (255, 255, 255, 255))
    found = False
    for kind in _LAYER_ORDER:
        path = cut.path_for(kind, layer, drawing)
        if path is None:
            continue
        with Image.open(path) as im:
            canvas.alpha_composite(im.convert("RGBA").crop((0, 0, *size)))
        found = True
    if not found:
        canvas = Image.new("RGBA", size, (225, 225, 225, 255))
    return canvas.convert("RGB")


def render_frame(cut: Cut, frame: int, max_side: int | None = None) -> Image.Image:
    """What the camera sees on one frame: every layer's drawing for that frame stacked (A at the bottom) over white.

    ``max_side`` shrinks each layer before it is stacked, so a filmstrip thumbnail never builds a full-size frame.
    """
    w, h = cut.meta.width, cut.meta.height
    scale = 1.0 if max_side is None else min(1.0, max_side / max(w, h))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    canvas = Image.new("RGBA", size, (255, 255, 255, 255))
    for layer in cut.meta.layers:
        drawing = cut.timesheet.rows.get(frame, {}).get(layer)
        if drawing is None:
            continue
        for kind in _LAYER_ORDER:
            path = cut.path_for(kind, layer, drawing)
            if path is None:
                continue
            with Image.open(path) as im:
                part = im.convert("RGBA").crop((0, 0, w, h))
            if scale != 1.0:
                part = part.resize(size, Image.Resampling.LANCZOS)
            canvas.alpha_composite(part)
    return canvas.convert("RGB")


def draw_box(img: Image.Image, bbox: tuple[int, int, int, int], pad: int = _BOX_PAD) -> Image.Image:
    """A copy of ``img`` with a magenta rectangle just outside ``bbox`` (x, y, w, h)."""
    out = img.copy()
    x, y, w, h = bbox
    ImageDraw.Draw(out).rectangle(
        [x - pad, y - pad, x + w - 1 + pad, y + h - 1 + pad], outline=MAGENTA, width=_BOX_WIDTH
    )
    return out


def thumbnail(img: Image.Image, bbox: tuple[int, int, int, int] | None, max_side: int = 240) -> Image.Image:
    """Shrink to ``max_side`` (never enlarge) and box the problem in thumbnail coordinates."""
    scale = min(1.0, max_side / max(img.size))
    small = img if scale == 1.0 else img.resize(
        (max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.Resampling.LANCZOS
    )
    if bbox is None:
        return small
    x, y, w, h = bbox
    return draw_box(small, (round(x * scale), round(y * scale), max(1, round(w * scale)), max(1, round(h * scale))))
