"""Draw drawings and magenta boxes for the report. Display only: nothing here touches the cut."""

from __future__ import annotations

from PIL import Image, ImageDraw

from animecheck.schemas import Cut

MAGENTA = (255, 0, 255)
_LAYER_ORDER = ("paint", "shadow", "highlight", "line")  # line art on top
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
