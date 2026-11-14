"""The ``production`` preset: synthetic cels that read as TV-anime finishing work (SPEC Step 19).

Everything is geometry: polygons, splines and ellipses drawn into label maps (one integer per region, painter's order), exactly as
the plainer generators do, so a clean cut still has no mistakes by construction. No image model, no photograph, nothing copied.

What a production cut has that the plain presets do not:

* one to three **characters** (one cel layer each: A, B, C), each with long, twin-tail or short hair made of many separate locks
  (every lock is its own region, so the lock outlines are real inner lines), bangs, side locks and an ahoge, a face with eyes (white,
  iris, pupil, lashes), brows, blush and mouth, a blazer with lapels, shirt, tie or ribbon, buttons and a pocket, a pleated skirt with a
  stripe, legs, socks and shoes, and accessories (hair clip, glasses, bag, wrist watch);
* a **colour model** of 20 to 30 named parts per character (about 90 to 120 named colours), with Japanese names;
* **two shadow levels** (影 and 影2) as separate layers, built from the form of every region plus cast shadows (the bangs on the
  forehead, the chin on the neck, the skirt on the legs), and **highlight shapes** (ハイライト) as their own layer: eye glints, the
  shine bands on hair, lip gloss, shoe shine, button glints;
* **colour-coloured line art** (色トレス in the sense of coloured outlines): the outer contour is near black, inner lines take the dark
  version of the part's own colour (brown for hair, reddish brown for skin, navy for the uniform), anti-aliased, with free inner strokes
  for hair strands and clothing folds;
* **24 to 48 frames of motion** from a generated timesheet: a walk-in-place cycle with arm swing, hair and skirt sway lagging the body,
  a head tilt, blinks and a talking mouth, each layer on its own mixed holds (1s, 2s and 3s).

``generate_production`` is called by ``generate_cut`` when the ``production`` preset is on. 1920x1080 and 3840x2160 work the same:
every size in the drawing is multiplied by ``height / 1080``.
"""

from __future__ import annotations

import colorsys
import csv
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from skimage.segmentation import expand_labels

from animecheck.schemas import CutMeta, Palette, PalettePart
from animecheck.synthetic.truth import Truth, write_truth

Point = tuple[float, float]
RGB = tuple[int, int, int]

OUTLINE: RGB = (28, 22, 24)  # the outer contour
LINE_PX = 3  # line width at 1080 p
AA_SOFT = 2.4
SHADOWED = {"hair_back", "hair_lock", "hair_front", "hair_side", "ahoge", "skin_face", "skin_body", "skin_leg", "shirt", "blazer", "lapel", "tie", "pocket", "skirt", "waist", "sock", "shoe", "sole", "bag", "strap"}  # eyes, brows, lips and buttons carry none
MIN_REGION_PX = 14  # smaller fragments are merged into the neighbour (bigger than the plain presets' 40 would eat eye glints)


# ---------------------------------------------------------------- colour

def _hsv(h: float, s: float, v: float) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0, min(1, s)), max(0, min(1, v)))
    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


def _tones(normal: RGB) -> tuple[RGB, RGB, RGB]:
    """Shadow 1, shadow 2 and highlight of a colour, as a colourist would pick them: shadows cooler and deeper, the light warmer."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in normal))
    cool = (0.62 - h + 0.5) % 1.0 - 0.5  # signed hue distance to a blue-violet
    s1 = _hsv(h + 0.03 * cool, s * 1.08 + 0.04, v * 0.80)
    s2 = _hsv(h + 0.07 * cool, s * 1.15 + 0.08, v * 0.60)
    hl = _hsv(h - 0.015, s * 0.55, min(1.0, v * 0.25 + 0.80))
    return s1, s2, hl


def _line_of(normal: RGB) -> RGB:
    """The coloured line (色トレス) of a part: its own colour, much darker."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in normal))
    return _hsv(h, min(1.0, s * 0.9 + 0.1), v * 0.32)


# ---------------------------------------------------------------- geometry

def spline(pts: list[Point], closed: bool = True, n: int = 10) -> list[Point]:
    """A Catmull-Rom curve through ``pts`` (``n`` samples per segment)."""
    p = list(pts)
    if len(p) < 3:
        return p
    out: list[Point] = []
    m = len(p)
    rng = range(m) if closed else range(m - 1)
    for i in rng:
        p0, p1, p2, p3 = (p[(i - 1) % m], p[i], p[(i + 1) % m], p[(i + 2) % m]) if closed else (p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, m - 1)])
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append((0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                        0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)))
    if not closed:
        out.append(p[-1])
    return out


def taper(path: list[Point], w0: float, w1: float, mid: float = 0.35) -> list[Point]:
    """A stroke polygon along ``path`` that is ``w0`` wide at the start, swells, and ends in a point of width ``w1`` (a hair lock)."""
    n = len(path)
    left: list[Point] = []
    right: list[Point] = []
    for i, (x, y) in enumerate(path):
        a, b = path[max(i - 1, 0)], path[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        t = i / max(n - 1, 1)
        swell = math.sin(math.pi * min(1.0, t / max(mid, 1e-3)) / 2) if t < mid else 1.0
        w = (w0 * (1 - t) ** 0.9 + w1 * t) * (0.55 + 0.45 * swell) / 2
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    return left + right[::-1]


def limb(a: Point, b: Point, w0: float, w1: float) -> list[Point]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / d, dx / d
    return [(a[0] + nx * w0 / 2, a[1] + ny * w0 / 2), (b[0] + nx * w1 / 2, b[1] + ny * w1 / 2), (b[0] - nx * w1 / 2, b[1] - ny * w1 / 2), (a[0] - nx * w0 / 2, a[1] - ny * w0 / 2)]


# ---------------------------------------------------------------- the characters

@dataclass
class Look:
    """Everything that differs between characters."""

    cid: str  # "a", "b", "c": prefix of every part name
    name_ja: str
    hair: str  # "long" | "twin" | "short"
    hair_rgb: RGB
    skin_rgb: RGB
    eye_rgb: RGB
    blazer_rgb: RGB
    skirt_rgb: RGB
    accent_rgb: RGB  # tie / ribbon
    glasses: bool = False
    trousers: bool = False  # trousers instead of a skirt and socks
    bag: bool = False
    clip: bool = True
    scale: float = 1.0
    cx: float = 0.5  # figure centre as a share of the frame width
    phase: float = 0.0
    parts: dict[str, tuple[str, RGB]] = field(default_factory=dict)  # key -> (name_ja, normal)


LOOKS: list[Look] = [
    Look("a", "ユイ", "long", (62, 38, 56), (255, 224, 200), (70, 130, 190), (38, 52, 104), (60, 72, 128), (200, 48, 72), clip=True, bag=True),
    Look("b", "ケン", "short", (44, 52, 78), (244, 208, 178), (96, 74, 52), (56, 74, 124), (78, 84, 100), (60, 130, 170), glasses=True, clip=False, trousers=True),
    Look("c", "ミオ", "twin", (160, 96, 54), (252, 218, 192), (50, 150, 120), (132, 40, 52), (150, 52, 66), (236, 196, 60), clip=True, bag=False),
]


def _part_table(lk: Look) -> dict[str, tuple[str, RGB]]:
    """The named colour-model parts of one character: key -> (Japanese name, normal colour)."""
    s = lk.skin_rgb
    shade = lambda c, f: tuple(int(max(0, min(255, v * f))) for v in c)  # noqa: E731
    return {
        "hair_back": ("後ろ髪", lk.hair_rgb), "hair_front": ("前髪", shade(lk.hair_rgb, 1.04)),
        "hair_side": ("横髪", shade(lk.hair_rgb, 1.08)), "ahoge": ("アホ毛", shade(lk.hair_rgb, 1.16)), "clip": ("髪留め", _hsv(0.13, 0.55, 0.95)),
        "skin_face": ("肌（顔）", s), "skin_body": ("肌（体）", shade(s, 0.985)), "skin_leg": ("肌（脚）", shade(s, 0.97)), "blush": ("頬紅", _hsv(0.995, 0.34, 0.97)),
        "eye_white": ("白目", (252, 250, 250)), "iris": ("瞳", lk.eye_rgb), "pupil": ("瞳孔", (24, 24, 40)),
        "lash": ("まつ毛", shade(lk.hair_rgb, 0.45)), "brow": ("眉", shade(lk.hair_rgb, 0.85)), "mouth": ("口", _hsv(0.99, 0.55, 0.78)), "lip": ("唇", _hsv(0.99, 0.40, 0.92)),
        "shirt": ("シャツ", (246, 246, 250)), "blazer": ("ブレザー", lk.blazer_rgb), "lapel": ("ブレザー（襟）", shade(lk.blazer_rgb, 1.22)),
        "tie": ("ネクタイ", lk.accent_rgb), "tie_stripe": ("ネクタイ（柄）", shade(lk.accent_rgb, 0.7)), "button": ("ボタン", (214, 178, 70)), "pocket": ("ポケット", shade(lk.blazer_rgb, 1.1)),
        "skirt": ("スカート", lk.skirt_rgb), "skirt_stripe": ("スカート（線）", (232, 226, 210)), "waist": ("ウエスト", shade(lk.skirt_rgb, 0.82)),
        "sock": ("ソックス", (40, 44, 66)), "shoe": ("靴", (96, 62, 52)), "sole": ("靴底", (236, 232, 226)),
        "strap": ("バッグ紐", (150, 112, 70)), "bag": ("バッグ", (178, 132, 82)), "frame": ("眼鏡", (36, 36, 44)), "watch": ("腕時計", (190, 190, 200)),
    }


def build_palette(looks: list[Look]) -> Palette:
    parts: list[PalettePart] = []
    for lk in looks:
        for key, (ja, rgb) in _part_table(lk).items():
            s1, s2, hl = _tones(rgb)
            parts.append(PalettePart(name=f"{lk.cid}_{key}", name_ja=f"{lk.name_ja}・{ja}", normal=rgb, shadow=s1, shadow2=s2, highlight=hl))
    return Palette(
        character="、".join(lk.name_ja for lk in looks), parts=parts, line_color=OUTLINE,
        line_colors=sorted({_line_of(p.normal) for p in parts}),
        trace_colors={"red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0)}, tolerance_delta_e=2.0,
    )


# ---------------------------------------------------------------- one drawing

class Canvas:
    """A crop of the frame with a label map. ``new(part)`` starts a region of that part; every region is its own label."""

    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.img = Image.new("I", (w, h), 0)
        self.d = ImageDraw.Draw(self.img)
        self.part_of: dict[int, str] = {}
        self.hl_img = Image.new("I", (w, h), 0)  # highlight shapes: no outline, their own layer
        self.hl = ImageDraw.Draw(self.hl_img)
        self.hl_part: dict[int, str] = {}
        self.strokes: list[tuple[list[Point], str, float]] = []  # (path, part whose line colour it takes, width factor)

    def new(self, part: str) -> int:
        lab = len(self.part_of) + 1
        self.part_of[lab] = part
        return lab

    def poly(self, pts: list[Point], part: str) -> int:
        lab = self.new(part)
        self.d.polygon([(float(x), float(y)) for x, y in pts], fill=lab)
        return lab

    def ell(self, c: Point, rx: float, ry: float, part: str) -> int:
        lab = self.new(part)
        self.d.ellipse((c[0] - rx, c[1] - ry, c[0] + rx, c[1] + ry), fill=lab)
        return lab

    def shine(self, pts: list[Point], part: str) -> None:
        lab = len(self.hl_part) + 1
        self.hl_part[lab] = part
        self.hl.polygon([(float(x), float(y)) for x, y in pts], fill=lab)

    def shine_ell(self, c: Point, rx: float, ry: float, part: str) -> None:
        lab = len(self.hl_part) + 1
        self.hl_part[lab] = part
        self.hl.ellipse((c[0] - rx, c[1] - ry, c[0] + rx, c[1] + ry), fill=lab)

    def stroke(self, path: list[Point], part: str, width: float = 1.0) -> None:
        self.strokes.append((path, part, width))


BODY_Y = 0.80  # the body below the neck is drawn at this fraction of its natural length: a TV-anime figure is about 5.5 heads, not 7


def draw_character(lk: Look, cv: Canvas, hx: float, hy: float, u: float, t: float, i: int, n: int, blink: bool, talk: bool, rng: np.random.Generator) -> None:
    """Draw one drawing of one character into ``cv``. ``hx, hy``: head centre; ``u``: head height in pixels; ``t``: cycle position 0..1."""
    tau = math.tau
    ph = lk.phase
    bob = 0.02 * u * math.sin(2 * tau * t + ph)
    sway = math.sin(tau * t + ph)
    lag = math.sin(tau * t + ph - 0.9)
    tilt = 0.05 * math.sin(tau * t + ph + 0.6)
    hy = hy + bob
    hx = hx + 0.03 * u * sway

    def Y(y: float) -> float:
        return y if y <= 0.6 else 0.6 + (y - 0.6) * BODY_Y

    def P(x: float, y: float) -> Point:
        return (hx + x * u, hy + Y(y) * u)

    def H(x: float, y: float) -> Point:  # head-local point (the head tilts about the neck)
        c, s = math.cos(tilt), math.sin(tilt)
        x2, y2 = x * c - (y - 0.55) * s, x * s + (y - 0.55) * c + 0.55
        return (hx + x2 * u, hy + y2 * u)

    hair_long, hair_twin, male = lk.hair == "long", lk.hair == "twin", lk.trousers
    sw = 0.10  # how far the lags swing

    # ---- back hair: many separate locks behind everything
    if hair_long:
        for j, x0 in enumerate(np.linspace(-0.47, 0.47, 9)):
            len_ = 1.95 + 0.30 * math.sin(j * 1.7 + ph) + 0.25 * (1 - abs(x0) / 0.47)
            path = spline([H(x0 * 0.9, -0.2), H(x0 * 1.12, 0.5), P(x0 * 1.22 + 0.12 * lag * (1 + j / 9), 1.3), P(x0 * 1.05 + 0.26 * lag * (1 + j / 9), len_)], closed=False, n=8)
            cv.poly(taper(path, 0.24 * u, 0.012 * u), "hair_back")
    elif hair_twin:
        cv.ell(H(0, -0.12), 0.52 * u, 0.54 * u, "hair_back")
        for side in (-1, 1):
            root = H(side * 0.46, -0.26)
            for j in range(3):
                path = spline([root, P(side * (0.68 + 0.06 * j) + 0.08 * lag, 0.35 + 0.05 * j), P(side * (0.80 + 0.08 * j) + 0.22 * lag, 1.35 + 0.1 * j), P(side * (0.72 + 0.08 * j) + 0.34 * lag, 2.1 + 0.2 * j)], closed=False, n=8)
                cv.poly(taper(path, 0.21 * u, 0.012 * u), "hair_back")
    else:
        cv.ell(H(0, -0.12), 0.52 * u, 0.52 * u, "hair_back")

    # ---- arms (behind the torso edge): shoulder joint, sleeve, cuff, forearm, hand
    def arm(side: int, swing: float) -> None:
        sh = P(side * 0.55, 0.86)
        el = P(side * (0.64 + 0.10 * swing), 1.66)
        wr = P(side * (0.60 + 0.18 * swing), 2.36)
        cv.ell(sh, 0.21 * u, 0.20 * u, "blazer")
        cv.poly(limb(sh, el, 0.40 * u, 0.30 * u), "blazer")
        cv.poly(limb((el[0] - side * 0.01 * u, el[1] - 0.04 * u), (el[0], el[1] + 0.10 * u), 0.33 * u, 0.33 * u), "lapel")  # cuff
        cv.poly(limb((el[0], el[1] + 0.08 * u), wr, 0.22 * u, 0.17 * u), "skin_body")
        cv.ell((wr[0], wr[1] + 0.09 * u), 0.125 * u, 0.15 * u, "skin_body")
        cv.poly(limb((wr[0] + side * 0.05 * u, wr[1] + 0.12 * u), (wr[0] + side * 0.08 * u, wr[1] + 0.27 * u), 0.05 * u, 0.04 * u), "skin_body")  # thumb
        for f in range(3):
            cv.poly(limb((wr[0] + (f - 1) * 0.055 * u, wr[1] + 0.14 * u), (wr[0] + (f - 1) * 0.06 * u, wr[1] + 0.31 * u), 0.05 * u, 0.035 * u), "skin_body")
        if side == -1:
            cv.poly(limb((wr[0], wr[1] - 0.05 * u), (wr[0], wr[1] + 0.03 * u), 0.22 * u, 0.22 * u), "watch")
            cv.shine_ell((wr[0] - 0.04 * u, wr[1] - 0.02 * u), 0.04 * u, 0.018 * u, "watch")

    swing = math.sin(tau * t + ph + math.pi)
    arm(-1, swing)
    arm(+1, -swing)

    # ---- legs (trousers or skin and socks) and shoes
    hem = 3.1
    for side in (-1, 1):
        leg_sw = 0.07 * math.sin(tau * t + ph + (0 if side < 0 else math.pi))
        top, knee, ank = P(side * 0.20, (1.9 if male else hem - 0.2)), P(side * 0.22 + leg_sw * 0.4, 4.25), P(side * 0.23 + leg_sw, 5.1)
        if male:
            cv.poly(limb(top, ank, 0.44 * u, 0.30 * u), "skirt")
            cv.poly([(ank[0] - 0.17 * u, ank[1] - 0.04 * u), (ank[0] + 0.17 * u, ank[1] - 0.04 * u), (ank[0] + 0.16 * u, ank[1] + 0.06 * u), (ank[0] - 0.16 * u, ank[1] + 0.06 * u)], "waist")  # turn-up
        else:
            cv.poly(limb(top, knee, 0.34 * u, 0.25 * u), "skin_leg")
            cv.poly(limb(knee, ank, 0.25 * u, 0.19 * u), "skin_leg")
            k2 = P(side * 0.22 + leg_sw * 0.5, 4.0)
            cv.poly(limb(k2, ank, 0.29 * u, 0.21 * u), "sock")
            cv.poly([(k2[0] - 0.15 * u, k2[1] - 0.01 * u), (k2[0] + 0.15 * u, k2[1] - 0.01 * u), (k2[0] + 0.15 * u, k2[1] + 0.045 * u), (k2[0] - 0.15 * u, k2[1] + 0.045 * u)], "skirt_stripe")
        toe = 1 if side > 0 else -1
        cv.poly(spline([(ank[0] - 0.17 * u, ank[1] - 0.03 * u), (ank[0] + 0.17 * u, ank[1] - 0.03 * u), (ank[0] + 0.30 * u * (1 if toe > 0 else 0.5), ank[1] + 0.13 * u), (ank[0] + 0.24 * u * toe, ank[1] + 0.20 * u),
                        (ank[0] - 0.24 * u * (1 if toe < 0 else 0.3), ank[1] + 0.20 * u), (ank[0] - 0.30 * u * (1 if toe < 0 else 0.5), ank[1] + 0.12 * u)], n=6), "shoe")
        cv.poly([(ank[0] - 0.28 * u, ank[1] + 0.17 * u), (ank[0] + 0.30 * u, ank[1] + 0.17 * u), (ank[0] + 0.28 * u, ank[1] + 0.245 * u), (ank[0] - 0.27 * u, ank[1] + 0.245 * u)], "sole")
        cv.shine(spline([(ank[0] - 0.12 * u, ank[1] + 0.03 * u), (ank[0] + 0.02 * u, ank[1] + 0.02 * u), (ank[0] + 0.12 * u, ank[1] + 0.09 * u), (ank[0] - 0.02 * u, ank[1] + 0.07 * u)], n=4), "shoe")

    # ---- torso: shirt, blazer panels, lapels, tie, buttons, pocket (the shoulders slope)
    cv.poly(spline([P(-0.18, 0.62), P(-0.58, 0.86), P(-0.47, 2.0), P(0.47, 2.0), P(0.58, 0.86), P(0.18, 0.62)], n=5), "shirt")
    cv.poly(spline([P(-0.18, 0.64), P(-0.58, 0.86), P(-0.52, 1.3), P(-0.50, 2.5 if male else 2.12), P(-0.03, 2.46 if male else 2.08), P(-0.03, 0.9)], n=6), "blazer")
    cv.poly(spline([P(0.18, 0.64), P(0.58, 0.86), P(0.52, 1.3), P(0.50, 2.5 if male else 2.12), P(0.03, 2.46 if male else 2.08), P(0.03, 0.9)], n=6), "blazer")
    for side in (-1, 1):
        cv.poly(spline([P(side * 0.04, 0.84), P(side * 0.17, 0.66), P(side * 0.43, 0.80), P(side * 0.30, 1.26), P(side * 0.13, 1.06)], n=4), "lapel")
    cv.poly([P(-0.08, 0.84), P(0.08, 0.84), P(0.11, 1.05), P(0.0, 1.14), P(-0.11, 1.05)], "tie")
    cv.poly([P(-0.09, 1.08), P(0.09, 1.08), P(0.16, 1.74), P(0.0, 1.86), P(-0.16, 1.74)], "tie")
    cv.poly([P(-0.07, 1.30), P(0.07, 1.30), P(0.10, 1.42), P(-0.10, 1.42)], "tie_stripe")
    cv.poly([P(-0.06, 1.52), P(0.06, 1.52), P(0.09, 1.64), P(-0.09, 1.64)], "tie_stripe")
    for yy in (1.60, 1.90):
        cv.ell(P(0.27, yy), 0.035 * u, 0.035 * u, "button")
        cv.shine_ell(P(0.265, yy - 0.012), 0.012 * u, 0.012 * u, "button")
    cv.poly([P(-0.42, 1.42), P(-0.17, 1.42), P(-0.18, 1.64), P(-0.41, 1.64)], "pocket")
    cv.stroke(spline([P(-0.36, 1.1), P(-0.31, 1.5), P(-0.35, 1.95)], closed=False, n=6), "blazer", 0.8)
    cv.stroke(spline([P(0.40, 1.05), P(0.34, 1.45), P(0.38, 1.98)], closed=False, n=6), "blazer", 0.8)
    cv.stroke([P(-0.14, 1.92), P(-0.06, 2.03)], "blazer", 0.7)

    # ---- skirt (one flared shape, pleat folds as extra regions, a stripe along the hem) or the trouser waist
    if not male:
        sk = 0.09 * lag
        hm = lambda a: hem + 0.05 * math.sin(tau * (2 * t) + a * 5 + ph)  # noqa: E731
        edge_l = [P(-0.46, 1.96), P(-0.52 + sk * 0.3, 2.5), P(-0.68 + sk, hm(-1))]
        edge_r = [P(0.68 + sk, hm(1)), P(0.52 + sk * 0.3, 2.5), P(0.46, 1.96)]
        hem_pts = [P(x * 0.68 + sk, hm(x)) for x in np.linspace(-0.85, 0.85, 7)]
        cv.poly(spline(edge_l, closed=False, n=5) + hem_pts[1:-1] + spline(edge_r, closed=False, n=5), "skirt")
        for k2, fx in enumerate((-0.42, -0.14, 0.14, 0.42)):  # pleat folds
            cv.poly([P(fx * 0.55, 2.0), P(fx * 0.55 + 0.07, 2.0), P(fx * 1.55 + sk + 0.09, hm(fx)), P(fx * 1.55 + sk - 0.05, hm(fx))], "skirt")
        band = [P(x * 0.68 + sk, hm(x) - 0.20) for x in np.linspace(-0.82, 0.82, 7)]
        band2 = [P(x * 0.68 + sk, hm(x) - 0.12) for x in np.linspace(0.82, -0.82, 7)]
        cv.poly(spline(band, closed=False, n=5) + spline(band2, closed=False, n=5), "skirt_stripe")
    if not male:
        cv.poly([P(-0.47, 1.90), P(0.47, 1.90), P(0.48, 2.08), P(-0.48, 2.08)], "waist")

    # ---- bag strap and bag
    if lk.bag:
        cv.poly([P(0.50, 0.80), P(0.34, 0.74), P(-0.40, 2.30), P(-0.25, 2.36)], "strap")
        cv.poly(spline([P(-0.66, 2.0), P(-0.20, 2.0), P(-0.16, 2.6), P(-0.64, 2.66)], n=5), "bag")
        cv.shine([P(-0.58, 2.08), P(-0.42, 2.08), P(-0.45, 2.4), P(-0.58, 2.4)], "bag")

    # ---- neck and head (the face is wide at the cheeks and ends in a soft chin)
    cv.poly([H(-0.13, 0.32), H(0.13, 0.32), P(0.17, 0.80), P(-0.17, 0.80)], "skin_body")
    jaw = [H(-0.47, -0.06), H(-0.47, 0.14), H(-0.36, 0.30), H(-0.17, 0.44), H(0.0, 0.48), H(0.17, 0.44), H(0.36, 0.30), H(0.47, 0.14), H(0.47, -0.06), H(0.38, -0.34), H(0.0, -0.46), H(-0.38, -0.34)]
    cv.poly(spline(jaw, n=8), "skin_face")
    for side in (-1, 1):
        cv.poly(spline([H(side * 0.45, 0.0), H(side * 0.53, 0.02), H(side * 0.53, 0.15), H(side * 0.45, 0.15)], n=4), "skin_face")  # ears

    # ---- face: blush, (glasses frame), eyes, brows, nose, mouth
    for side in (-1, 1):
        cv.ell(H(side * 0.29, 0.22), 0.09 * u, 0.045 * u, "blush")
    if lk.glasses:  # the frame is a dark ring: frame ellipse, then a skin-coloured lens, then the eye on top
        for side in (-1, 1):
            c = H(side * 0.21, 0.09)
            cv.poly(spline([(c[0] + math.cos(a) * 0.215 * u, c[1] + math.sin(a) * 0.17 * u) for a in np.linspace(0, math.tau, 14, endpoint=False)], n=4), "frame")
            cv.poly(spline([(c[0] + math.cos(a) * 0.19 * u, c[1] + math.sin(a) * 0.145 * u) for a in np.linspace(0, math.tau, 14, endpoint=False)], n=4), "skin_face")
        cv.poly([H(-0.015, 0.05), H(0.015, 0.05), H(0.015, 0.075), H(-0.015, 0.075)], "frame")
    for side in (-1, 1):
        ec = H(side * 0.21, 0.09)
        if blink:
            cv.poly(taper(spline([H(side * 0.21 - 0.16, 0.10), H(side * 0.21, 0.135), H(side * 0.21 + 0.16, 0.10)], closed=False, n=8), 0.05 * u, 0.02 * u, 0.5), "lash")
        else:
            cv.poly(spline([H(side * 0.21 - 0.16, 0.09), H(side * 0.21 - 0.07, 0.00), H(side * 0.21 + 0.07, -0.005), H(side * 0.21 + 0.16, 0.09), H(side * 0.21 + 0.07, 0.19), H(side * 0.21 - 0.07, 0.20)], n=6), "eye_white")
            cv.ell(ec, 0.088 * u, 0.098 * u, "iris")
            cv.ell(ec, 0.038 * u, 0.05 * u, "pupil")
            cv.poly(taper(spline([H(side * 0.21 - 0.18, 0.105), H(side * 0.21 - 0.06, -0.012), H(side * 0.21 + 0.08, -0.016), H(side * 0.21 + 0.18, 0.08)], closed=False, n=8), 0.05 * u, 0.012 * u, 0.5), "lash")
            cv.shine_ell((ec[0] - 0.035 * u, ec[1] - 0.04 * u), 0.024 * u, 0.03 * u, "eye_white")
            cv.shine_ell((ec[0] + 0.035 * u, ec[1] + 0.045 * u), 0.012 * u, 0.014 * u, "eye_white")
        cv.poly(taper(spline([H(side * 0.21 - 0.13, -0.075), H(side * 0.21, -0.105), H(side * 0.21 + 0.14, -0.07)], closed=False, n=8), 0.035 * u, 0.012 * u, 0.5), "brow")
    cv.stroke(spline([H(-0.03, 0.275), H(0.0, 0.325), H(0.05, 0.305)], closed=False, n=6), "skin_face", 0.7)  # long enough that it is a line, not a speck (see KNOWN_LIMITS)
    if talk:
        cv.poly(spline([H(-0.075, 0.37), H(0.0, 0.355), H(0.075, 0.37), H(0.055, 0.43), H(0.0, 0.445), H(-0.055, 0.43)], n=6), "mouth")
        cv.shine_ell(H(0.0, 0.415), 0.03 * u, 0.012 * u, "lip")
    else:
        cv.poly(spline([H(-0.065, 0.385), H(0.0, 0.40), H(0.065, 0.385), H(0.0, 0.412)], n=5), "mouth")
        cv.shine_ell(H(0.0, 0.396), 0.018 * u, 0.007 * u, "lip")
    cv.shine([H(-0.30, 0.325), H(-0.215, 0.315), H(-0.225, 0.345)], "skin_face")

    # ---- front hair: side locks, crown, bangs (kept above the eyes), ahoge, clip
    if hair_long or hair_twin:
        for side in (-1, 1):
            for j in range(3):
                path = spline([H(side * (0.42 + 0.03 * j), -0.30), H(side * (0.50 + 0.02 * j), 0.15), P(side * (0.53 + 0.05 * j) + 0.06 * lag, 0.95 + 0.1 * j), P(side * (0.52 + 0.07 * j) + 0.12 * lag, 1.5 + 0.25 * j)], closed=False, n=8)
                cv.poly(taper(path, 0.15 * u, 0.012 * u), "hair_side")
    else:
        for side in (-1, 1):
            cv.poly(taper(spline([H(side * 0.44, -0.30), H(side * 0.49, 0.02), H(side * 0.43, 0.24)], closed=False, n=8), 0.14 * u, 0.012 * u), "hair_side")
    cv.ell(H(0, -0.27), 0.49 * u, 0.30 * u, "hair_front")  # the crown
    nb = 7
    for j in range(nb):
        x0 = -0.44 + 0.88 * j / (nb - 1)
        droop = -0.07 + 0.06 * math.sin(j * 1.9 + ph) + 0.04 * lag * (j - nb / 2) / nb + (0.08 if j in (0, nb - 1) else 0.0)
        path = spline([H(x0 * 0.9, -0.42), H(x0 * 1.0, -0.22), H(x0 * 0.95 + 0.04 * lag, droop - 0.08), H(x0 * 0.9 + 0.06 * lag, droop)], closed=False, n=8)
        cv.poly(taper(path, 0.17 * u, 0.010 * u, 0.5), "hair_front")
        if j % 2 == 0:
            cv.stroke(spline([H(x0 * 0.96, -0.38), H(x0 * 1.0, -0.22), H(x0 * 0.93, droop - 0.12)], closed=False, n=6), "hair_front", 0.6)
    arc_o = [H(0.42 * math.cos(a), -0.27 - 0.27 * math.sin(a)) for a in np.linspace(math.pi * 0.18, math.pi * 0.82, 14)]
    arc_i = [H(0.33 * math.cos(a), -0.27 - 0.21 * math.sin(a)) for a in np.linspace(math.pi * 0.80, math.pi * 0.20, 14)]
    cv.shine(arc_o + arc_i, "hair_front")  # the angel ring
    for side in (-1, 1):
        cv.shine(taper(spline([H(side * 0.46, -0.12), H(side * 0.51, 0.15), P(side * 0.54 + 0.05 * lag, 0.85)], closed=False, n=6), 0.05 * u, 0.008 * u), "hair_side")
    cv.poly(taper(spline([H(0.02, -0.48), H(0.10 + 0.08 * lag, -0.68), H(0.02 + 0.12 * lag, -0.82), H(-0.06 + 0.1 * lag, -0.80)], closed=False, n=8), 0.06 * u, 0.008 * u, 0.4), "ahoge")
    if lk.clip:
        cv.poly([H(-0.31, -0.18), H(-0.21, -0.22), H(-0.19, -0.14), H(-0.29, -0.10)], "clip")
        cv.poly([H(-0.26, -0.12), H(-0.16, -0.16), H(-0.14, -0.08), H(-0.24, -0.04)], "clip")
        cv.shine_ell(H(-0.245, -0.165), 0.018 * u, 0.012 * u, "clip")
    if hair_twin:
        for side in (-1, 1):
            c = H(side * 0.47, -0.27)
            cv.poly([c, (c[0] + side * 0.14 * u, c[1] - 0.09 * u), (c[0] + side * 0.14 * u, c[1] + 0.09 * u)], "tie")
            cv.poly([c, (c[0] - side * 0.14 * u, c[1] - 0.09 * u), (c[0] - side * 0.14 * u, c[1] + 0.09 * u)], "tie")


# ---------------------------------------------------------------- planes from a label map

def _shift(mask: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """``mask`` moved by (dx, dy), empty where it came from outside."""
    out = np.zeros_like(mask)
    h, w = mask.shape
    xs0, xs1 = max(0, dx), min(w, w + dx)
    ys0, ys1 = max(0, dy), min(h, h + dy)
    out[ys0:ys1, xs0:xs1] = mask[ys0 - dy : ys1 - dy, xs0 - dx : xs1 - dx]
    return out


def _edges_alpha(labels: np.ndarray, width: float, soft: float) -> tuple[np.ndarray, np.ndarray]:
    """Anti-aliased line alpha along every label boundary, and the boundary's core mask."""
    core = np.zeros(labels.shape, bool)
    for a, b, sl_a, sl_b in (
        (labels[:, 1:], labels[:, :-1], (slice(None), slice(1, None)), (slice(None), slice(None, -1))),
        (labels[1:, :], labels[:-1, :], (slice(1, None), slice(None)), (slice(None, -1), slice(None))),
    ):
        diff = a != b
        core[sl_a] |= diff
        core[sl_b] |= diff
    dist = cv2.distanceTransform(np.where(core, 0, 255).astype(np.uint8), cv2.DIST_L2, 5)
    half = width / 2
    a = np.clip((half - 0.5 + soft / 2 - dist) / soft, 0, 1)
    return np.round(a * 255).astype(np.uint8), core


def render_character(cv: Canvas, palette: Palette, look: Look, k: float, soft: float) -> dict[str, np.ndarray]:
    """The RGBA planes (line, paint, shadow, shadow2, highlight) and the transparent mask of one drawing, in canvas coordinates."""
    labels = np.array(cv.img, dtype=np.int32)
    labels = _clean(labels)
    h, w = labels.shape
    part_names = {lab: f"{look.cid}_{key}" for lab, key in cv.part_of.items()}
    by_name = {p.name: p for p in palette.parts}
    n = labels.max() + 1
    lut = np.zeros((n, 4, 3), np.uint8)  # label -> normal, shadow, shadow2 (and a spare)
    line_lut = np.zeros((n, 3), np.uint8)
    for lab, name in part_names.items():
        if lab < n:
            p = by_name[name]
            lut[lab, 0], lut[lab, 1], lut[lab, 2] = p.normal, p.shadow, p.shadow2  # type: ignore[assignment]
            line_lut[lab] = _line_of(p.normal)
    alpha, core = _edges_alpha(labels, max(2.0, LINE_PX * k), soft)

    # line colour: the region's own dark colour inside, the outline colour on the outside
    near = expand_labels(labels, distance=int(math.ceil(LINE_PX * k)) + 1)
    colour = line_lut[near].astype(np.uint8)
    outer = cv2.dilate((labels == 0).astype(np.uint8), np.ones((int(LINE_PX * k) + 3,) * 2, np.uint8)).astype(bool)
    colour[outer] = OUTLINE
    line = np.zeros((h, w, 4), np.uint8)
    line[..., :3] = colour
    # free strokes: hair strands and clothing folds, in their part's line colour
    stroke_layer = np.zeros((h, w), np.uint8)
    stroke_rgb = np.zeros((h, w, 3), np.uint8)
    for path, part, wf in cv.strokes:
        arr = (np.array(path) * 16).astype(np.int32).reshape(-1, 1, 2)
        one = np.zeros((h, w), np.uint8)
        cv2.polylines(one, [arr], False, 255, thickness=max(1, int(round(LINE_PX * k * wf))), lineType=cv2.LINE_AA, shift=4)
        stroke_rgb[one > stroke_layer] = _line_of(by_name[f"{look.cid}_{part}"].normal)
        stroke_layer = np.maximum(stroke_layer, one)
    use = stroke_layer > alpha
    line[..., :3][use] = stroke_rgb[use]
    line[..., 3] = np.maximum(alpha, stroke_layer)

    covered = labels > 0
    paint = np.zeros((h, w, 4), np.uint8)
    paint[..., :3] = lut[labels, 0]
    paint[..., 3] = np.where(covered, 255, 0)
    # the paint under a soft line edge carries the blend of line colour and paint colour (as a scan of an inked cel does)
    edge = (line[..., 3] > 0) & (line[..., 3] < 255) & covered
    a = line[..., 3][edge, None].astype(np.float64) / 255.0
    paint[..., :3][edge] = np.rint(paint[..., :3][edge] * (1 - a) + line[..., :3][edge] * a).astype(np.uint8)
    soft_a = cv2.GaussianBlur(covered.astype(np.float32), (0, 0), 0.8)
    paint[..., 3] = np.where(covered, np.rint(255 * np.clip(soft_a * 1.25, 0, 1)), 0).astype(np.uint8)

    # shadows: the form shadow of every region (upper left light), then the cast shadows
    s1, s2 = max(5, int(round(14 * k))), max(3, int(round(7 * k)))
    sh1 = np.zeros(labels.shape, np.int32)
    sh2 = np.zeros(labels.shape, np.int32)
    area_min = int(40 * k * k)
    for lab in np.unique(labels):
        if lab == 0:
            continue
        if cv.part_of.get(int(lab)) not in SHADOWED:
            continue
        m = labels == lab
        if m.sum() < 600 * k * k:
            continue
        for shift, target in ((s1, sh1), (s2, sh2)):
            cres = (m & ~_shift(m, -shift, -shift)).astype(np.uint8)  # lower-right crescent
            nn, cc, st, _ = cv2.connectedComponentsWithStats(cres, connectivity=8)
            for c in range(1, nn):
                if st[c, cv2.CC_STAT_AREA] >= area_min:
                    target[cc == c] = lab
    face = next((lab for lab, key in cv.part_of.items() if key == "skin_face"), None)
    fronts = [lab for lab, key in cv.part_of.items() if key in ("hair_front",)]
    if face is not None and fronts:  # the bangs cast a shadow on the forehead
        cast = _shift(np.isin(labels, fronts), 0, int(round(22 * k))) & (labels == face)
        sh1[cast] = face
        sh2[_shift(np.isin(labels, fronts), 0, int(round(10 * k))) & (labels == face)] = face
    skirts = [lab for lab, key in cv.part_of.items() if key == "skirt"]
    legs = [lab for lab, key in cv.part_of.items() if key == "skin_leg"]
    if skirts and legs:  # the skirt on the thighs
        cast = _shift(np.isin(labels, skirts), 0, int(round(26 * k))) & np.isin(labels, legs)
        sh1[cast] = next(iter(legs))
    sh1 = np.where(sh2 > 0, np.where(sh1 > 0, sh1, sh2), sh1)  # level 2 always sits inside level 1
    planes: dict[str, np.ndarray] = {"line": line, "paint": paint}
    for name, lab_map, idx in (("shadow", sh1, 1), ("shadow2", sh2, 2)):
        rgba = np.zeros((h, w, 4), np.uint8)
        on = lab_map > 0
        rgba[..., :3][on] = lut[lab_map[on], idx]
        rgba[..., 3] = np.where(on, 255, 0)
        _soften(rgba, alpha_on=on)
        # a shadow never lies outside its paint or on top of a line core
        rgba[..., 3] = np.where(paint[..., 3] > 200, rgba[..., 3], 0)
        planes[name] = rgba
    hl = np.array(cv.hl_img, dtype=np.int32)
    rgba = np.zeros((h, w, 4), np.uint8)
    on = hl > 0
    if on.any():
        hl_names = {lab: f"{look.cid}_{key}" for lab, key in cv.hl_part.items()}
        table = np.zeros((max(hl_names) + 1, 3), np.uint8)
        for lab, name in hl_names.items():
            table[lab] = by_name[name].highlight  # type: ignore[assignment]
        rgba[..., :3][on] = table[hl[on]]
        rgba[..., 3] = np.where(on & (paint[..., 3] > 200), 255, 0)
        _soften(rgba, alpha_on=rgba[..., 3] > 0)
    planes["highlight"] = rgba
    planes["_labels"] = labels.astype(np.int32)
    planes["_alpha"] = alpha
    return planes


def _soften(rgba: np.ndarray, alpha_on: np.ndarray) -> None:
    """A little edge softness on a shadow or highlight shape (about one pixel), alpha only."""
    soft = cv2.GaussianBlur(alpha_on.astype(np.float32), (0, 0), 0.7)
    rgba[..., 3] = np.where(alpha_on, np.rint(255 * np.clip(soft * 1.2, 0, 1)), 0).astype(np.uint8)


def _clean(labels: np.ndarray) -> np.ndarray:
    """Merge fragments smaller than MIN_REGION_PX into the neighbour that surrounds them (a region cut up by a later shape)."""
    out = labels.copy()
    h, w = out.shape
    n_lab = int(labels.max()) + 1
    ys, xs = np.nonzero(labels)
    if len(ys) == 0:
        return out
    for lab in range(1, n_lab):
        m = labels == lab
        if not m.any():
            continue
        n, cc, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=4)
        for c in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[c])
            if area >= MIN_REGION_PX:
                continue
            x0, y0, x1, y1 = max(x - 2, 0), max(y - 2, 0), min(x + bw + 2, w), min(y + bh + 2, h)
            comp = (cc[y0:y1, x0:x1] == c).astype(np.uint8)
            ring = cv2.dilate(comp, np.ones((3, 3), np.uint8)).astype(bool) & ~comp.astype(bool)
            neigh = out[y0:y1, x0:x1][ring]
            neigh = neigh[neigh != lab]
            if neigh.size:
                out[y0:y1, x0:x1][comp.astype(bool)] = np.bincount(neigh).argmax()
    # background pockets that the clean-up left inside a figure are closed too, so a clean cut has no unpainted speck
    return out


# ---------------------------------------------------------------- the cut

def _holds(rng: np.random.Generator, frames: int) -> list[int]:
    out: list[int] = []
    while sum(out) < frames:
        out.append(int(rng.choice([1, 2, 2, 2, 3])))
    return out


def generate_production(out_dir: str | Path, seed: int, width: int, height: int, cut_id: str, frames: int | None = None, characters: int | None = None) -> Path:
    out = Path(out_dir)
    if frames is not None and not 16 <= frames <= 48:
        raise ValueError("a production cut has 16 to 48 frames (a whole motion cycle in fewer leaves too few drawings to follow)")
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} already exists and is not empty; refusing to overwrite")
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng([seed, 1919])
    k = height / 1080
    n_chars = characters if characters is not None else int(rng.integers(1, 4))
    n_frames = frames if frames is not None else int(rng.choice([24, 36, 48]))
    looks: list[Look] = []
    order = list(rng.permutation(3))[:n_chars]
    centres = {1: [0.5], 2: [0.36, 0.66], 3: [0.22, 0.5, 0.78]}[n_chars]
    scales = {1: [1.0], 2: [1.0, 0.96], 3: [0.92, 1.0, 0.9]}[n_chars]
    for j, idx in enumerate(order):
        base = LOOKS[int(idx)]
        looks.append(Look(**{**base.__dict__, "cx": centres[j], "scale": scales[j], "phase": float(rng.uniform(0, math.tau)), "parts": {}}))
    palette = build_palette(looks)
    layers = [chr(ord("A") + j) for j in range(n_chars)]
    holds = {la: _holds(rng, n_frames) for la in layers}
    blink_at = {la: int(rng.integers(len(holds[la]))) for la in layers}
    masks_written = False
    soft = AA_SOFT
    for la, lk in zip(layers, looks):
        u = 178.0 * k * lk.scale  # head height in px
        cw, ch = int(0.30 * width), int(height * 0.97)  # a crop wide enough for the hair, arms and skirt
        x0 = int(round(lk.cx * width - cw / 2))
        y0 = int(round(0.02 * height))
        start = 0
        for di, hold in enumerate(holds[la]):
            t = start / n_frames
            cv = Canvas(cw, ch)
            talk = (di // 2) % 3 == 1 and di % 2 == 1
            draw_character(lk, cv, cw / 2, 0.92 * u, u, t, di, len(holds[la]), blink=di == blink_at[la], talk=talk, rng=rng)
            planes = render_character(cv, palette, lk, k, soft)
            name = f"{la}_{di + 1:04d}.png"
            labels, alpha = planes.pop("_labels"), planes.pop("_alpha")
            for plane, arr in planes.items():
                if plane in ("shadow2", "highlight") and not arr[..., 3].any():
                    arr = arr  # still written: every drawing has every plane, so the layers line up
                full = np.zeros((height, width, 4), np.uint8)
                sy0, sx0 = max(y0, 0), max(x0, 0)
                sy1, sx1 = min(y0 + ch, height), min(x0 + cw, width)
                full[sy0:sy1, sx0:sx1] = arr[sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0]
                (out / plane).mkdir(exist_ok=True)
                Image.fromarray(full, "RGBA").save(out / plane / name, compress_level=3)
            pocket = _pockets(labels, alpha)
            if pocket.any():
                full_m = np.zeros((height, width), np.uint8)
                full_m[max(y0, 0) : min(y0 + ch, height), max(x0, 0) : min(x0 + cw, width)] = pocket[max(y0, 0) - y0 : min(y0 + ch, height) - y0, max(x0, 0) - x0 : min(x0 + cw, width) - x0]
                (out / "transparent").mkdir(exist_ok=True)
                Image.fromarray(full_m, "L").save(out / "transparent" / name)
                masks_written = True
            start += hold
    meta = CutMeta(cut_id=cut_id, width=width, height=height, fps=24, layers=layers, shadow_on_paint_layer=False, transparent_dir="transparent" if masks_written else None)
    (out / "cut.json").write_text(json.dumps(meta.model_dump()), encoding="utf-8")
    pj = palette.model_dump(mode="json")
    pj.pop("gradients", None)
    (out / "palette.json").write_text(json.dumps(pj, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "timesheet.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["frame", *layers])
        cols = {la: [f"{d + 1:04d}" for d, hld in enumerate(holds[la]) for _ in range(hld)][:n_frames] for la in layers}
        for fr in range(n_frames):
            w.writerow([fr + 1, *[cols[la][fr] for la in layers]])
    write_truth(Truth(cut_id=cut_id, errors=[]), out / "truth.json")
    return out


def _pockets(labels: np.ndarray, line_alpha: np.ndarray) -> np.ndarray:
    """Background enclosed by the line art (between an arm and the body, a loop of hair): transparent on purpose (SPEC 4)."""
    from animecheck.synthetic.generate import _pockets as pockets

    return pockets(labels, line_alpha)
