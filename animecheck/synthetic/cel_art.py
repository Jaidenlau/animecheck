"""The ``cel`` preset: a character that looks like a finished anime cel, for the demo (SPEC Step 14).

Drawn with PIL polygons and ellipses into a label map (one integer per region, painter's order), exactly like the plain
character in ``generate.py``: the outlines are the region boundaries, the paint is flat palette colours, and a clean cut has
no mistakes by construction. No image model, no photo, nothing copied: every shape below is a few lines of geometry.

What is in the picture: long hair with a sway, bangs, a face with eyes (a blink on one drawing), eye glints, a mouth,
eyebrows and a nose mark as free ink strokes, a neck, a school-uniform top with a ribbon, a pleated-looking skirt, legs and
shoes, and two arms with sleeves. Shadows come from the shared shadow-layer routine (light from the upper left); hair has a
shine band as its highlight.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

# Label id -> palette part name (back to front).
CEL_LABELS: dict[int, str] = {
    1: "hair", 2: "shirt", 3: "skin", 4: "skin", 5: "shoe", 6: "shirt", 7: "skirt", 8: "skin", 9: "ribbon",
    10: "shirt", 11: "skin", 12: "skin", 13: "eye", 14: "glint", 15: "mouth", 16: "hair", 17: "hair_shine",
}
FIT = 0.82  # the whole figure is drawn at this fraction of the 1080 p design so it fits the frame
BLINK_DRAWING = 5  # the drawing (0-based) on which the eyes are closed

Point = tuple[float, float]


def _arm(d: ImageDraw.ImageDraw, shoulder: Point, theta: float, side: int, k: float, sleeve: int, skin: int) -> None:
    """A sleeve (upper arm) and a skin forearm with a round hand, swung ``theta`` radians out from straight down."""
    dx, dy = side * math.sin(theta), math.cos(theta)
    px, py = -dy, dx
    sx, sy = shoulder
    mx, my = sx + 120 * k * dx, sy + 120 * k * dy
    ex, ey = mx + 115 * k * dx, my + 115 * k * dy
    hw0, hw1, hw2 = 30 * k, 26 * k, 17 * k
    d.polygon([(sx + px * hw0, sy + py * hw0), (mx + px * hw1, my + py * hw1), (mx - px * hw1, my - py * hw1), (sx - px * hw0, sy - py * hw0)], fill=sleeve)
    d.polygon([(mx + px * hw2, my + py * hw2), (ex + px * hw2, ey + py * hw2), (ex - px * hw2, ey - py * hw2), (mx - px * hw2, my - py * hw2)], fill=skin)
    r = 24 * k
    d.ellipse((ex - r, ey - r, ex + r, ey + r), fill=skin)


def _ellipse(d: ImageDraw.ImageDraw, c: Point, rx: float, ry: float, fill: int) -> None:
    d.ellipse((c[0] - rx, c[1] - ry, c[0] + rx, c[1] + ry), fill=fill)


def cel_labels(
    width: int, height: int, i: int, n: int, sway: float, ph_bob: float, ph_arm: float, head: float, body: float,
) -> tuple[np.ndarray, list[list[Point]]]:
    """Drawing ``i`` of ``n`` as a label map, and the free ink strokes (eyebrows, nose) that are not region boundaries."""
    k = height / 1080
    t = i / n
    cx = width * 0.5 + sway * 0.5 * k * math.sin(math.tau * t + ph_bob)
    cy = height * 0.19 + 14 * k * math.sin(2 * math.tau * t + ph_bob)
    hs = head * k * FIT  # head scale
    bs = body * k * FIT  # body scale
    lock = 26 * k * math.sin(math.tau * t + ph_arm)  # hair sway
    swing = 0.32 + 0.22 * math.sin(math.tau * t + ph_arm)
    swing2 = 0.32 + 0.22 * math.sin(math.tau * t + ph_arm + math.pi)
    img = Image.new("L", (width, height), 0)
    d = ImageDraw.Draw(img)

    face_c = (cx, cy)
    fr_x, fr_y = 118 * hs, 135 * hs

    # back hair: a rounded mass behind the head and two long locks that swing
    _ellipse(d, (cx, cy - 18 * hs), 160 * hs, 175 * hs, 1)
    for side in (-1, 1):
        d.polygon(
            [(cx + side * 150 * hs, cy - 10 * hs), (cx + side * 168 * hs, cy + 120 * hs),
             (cx + side * 150 * hs + lock * side * 0.4 + 6 * k, cy + 330 * bs), (cx + side * 118 * hs + lock * 1.1, cy + 372 * bs),
             (cx + side * 82 * hs + lock * 0.6, cy + 300 * bs), (cx + side * 72 * hs, cy + 130 * hs)],
            fill=1,
        )

    shoulder_y = cy + 205 * bs
    _arm(d, (cx - 112 * bs, shoulder_y), swing, -1, bs, 2, 3)  # back arm

    hem = cy + 640 * bs
    for side in (-1, 1):  # legs and shoes sit under the skirt
        x0 = cx + side * 62 * bs
        d.rectangle((x0 - 26 * bs, hem - 20 * bs, x0 + 26 * bs, hem + 135 * bs), fill=4)
        _ellipse(d, (x0 + side * 10 * bs, hem + 142 * bs), 54 * bs, 24 * bs, 5)

    d.polygon([(cx - 112 * bs, cy + 190 * bs), (cx + 112 * bs, cy + 190 * bs), (cx + 104 * bs, cy + 440 * bs), (cx - 104 * bs, cy + 440 * bs)], fill=6)  # top
    d.rounded_rectangle((cx - 112 * bs, cy + 186 * bs, cx + 112 * bs, cy + 232 * bs), radius=int(20 * bs), fill=6)  # shoulders

    pts: list[Point] = [(cx - 104 * bs, cy + 430 * bs)]  # skirt: a flare with a wavy hem
    for j in range(9):
        u = j / 8
        pts.append((cx - 176 * bs + 352 * bs * u, hem + 9 * bs * math.sin(math.tau * (2 * u + t))))
    pts.append((cx + 104 * bs, cy + 430 * bs))
    d.polygon(pts, fill=7)

    d.rectangle((cx - 30 * hs, cy + 110 * hs, cx + 30 * hs, cy + 214 * bs), fill=8)  # neck

    bow = (cx, cy + 222 * bs)  # ribbon: two wings and a knot
    for side in (-1, 1):
        d.polygon([bow, (bow[0] + side * 78 * bs, bow[1] - 26 * bs), (bow[0] + side * 84 * bs, bow[1] + 34 * bs)], fill=9)
    _ellipse(d, bow, 20 * bs, 17 * bs, 9)
    d.polygon([(bow[0] - 14 * bs, bow[1] + 10 * bs), (bow[0] - 30 * bs, bow[1] + 100 * bs), (bow[0] - 6 * bs, bow[1] + 88 * bs)], fill=9)

    _arm(d, (cx + 112 * bs, shoulder_y), swing2, +1, bs, 10, 11)  # front arm

    _ellipse(d, face_c, fr_x, fr_y, 12)  # face and chin
    d.polygon([(cx - 92 * hs, cy + 60 * hs), (cx + 92 * hs, cy + 60 * hs), (cx, cy + 176 * hs)], fill=12)

    blink = i == BLINK_DRAWING % n
    for side in (-1, 1):  # eyes with a glint
        ec = (cx + side * 54 * hs, cy + 58 * hs)
        _ellipse(d, ec, 22 * hs, (5 if blink else 31) * hs, 13)
        if not blink:
            _ellipse(d, (ec[0] - 7 * hs, ec[1] - 10 * hs), 8 * hs, 9 * hs, 14)
    _ellipse(d, (cx, cy + 122 * hs), 17 * hs, 9 * hs, 15)  # mouth

    zig = [(cx - 132 * hs, cy + 22 * hs)]  # bangs: a cap over the forehead with a zigzag edge
    for j in range(1, 8):
        u = j / 8
        zig.append((cx - 132 * hs + 264 * hs * u + (lock * 0.15 if j % 2 == 0 else 0), cy + (6 if j % 2 else -32) * hs))
    zig.append((cx + 132 * hs, cy + 22 * hs))
    arc = [(cx + 150 * hs * math.cos(a), cy - 18 * hs - 168 * hs * math.sin(a)) for a in np.linspace(0, math.pi, 26)]
    d.polygon(arc + zig[::-1], fill=16)

    band_out = [(cx + 118 * hs * math.cos(a), cy - 22 * hs - 130 * hs * math.sin(a)) for a in np.linspace(0.30 * math.pi, 0.80 * math.pi, 16)]
    band_in = [(cx + 100 * hs * math.cos(a), cy - 20 * hs - 108 * hs * math.sin(a)) for a in np.linspace(0.74 * math.pi, 0.36 * math.pi, 16)]
    d.polygon(band_out + band_in, fill=17)  # shine band

    strokes: list[list[Point]] = []
    for side in (-1, 1):  # eyebrows (free ink strokes) and a small nose mark
        strokes.append([(cx + side * 90 * hs, cy + 18 * hs), (cx + side * 62 * hs, cy + 11 * hs), (cx + side * 34 * hs, cy + 18 * hs)])
    strokes.append([(cx - 5 * hs, cy + 92 * hs), (cx + 5 * hs, cy + 96 * hs), (cx + 9 * hs, cy + 92 * hs)])
    return np.asarray(img).copy(), strokes
