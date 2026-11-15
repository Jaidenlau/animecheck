"""Synthetic cut generator (SPEC.md Section 5).

Draws a simple animated character (layer A) and a bouncing ball (layer B) with code and
writes a complete, valid v0 cut folder plus an empty ``truth.json``.

Construction: each drawing is first built as a *label map* (one integer per region, painter's
order). The line art is the boundary of that map, so every region is enclosed by lines and a
clean cut has no missed paint by construction. Paint is the label map in exact palette colours
with no anti-aliasing; shadows are a crescent clipped inside each region.

Difficulty presets (``GenerateParams.presets``) make the art harder without changing how it is
built, so a clean hard cut still has no errors by construction and must still produce zero flags:

* ``hair_strands``  tapered hair strands whose tips are open (no outline at the tip), plus free-floating
                    ink strokes with open ends;
* ``finger_slits``  hands with four fingers separated by slits of 2 to 8 px;
* ``thin_lines``    every line 1 px;  ``thick_lines``  every line 6 px;
* ``line_mix``      6 px outer contour, 1 px inner lines;
* ``close_colors``  a ``collar`` part whose colours are 3 delta E (CIEDE2000) from the shirt's;
* ``mixed_holds``   drawings held on 1s, 2s and 3s in a random mix, per layer;
* ``overlap_abc``   a third layer C (a scarf) that crosses both the character (A) and the ball (B).

* ``gradients``    (opt-in, not part of ``hard``) smooth blends between two palette colours on layer A: a linear gradient across the shirt, a
                    radial one on the head, airbrush spots (soft blush on the arms, a glow on the hair) and a small soft glow
                    outside the outline. ``GenerateParams.declare_gradients`` (default on) writes the blended pairs to palette.json
                    as ``gradients``; off, a check has to recognise the ramps by their shape.

* ``aa_lines``     (opt-in, not part of ``hard``) anti-aliased line art: line edges fade over 3 px instead of 1, the paint under that soft
                    edge carries the blend of line colour into paint colour, and the paint's outer edge is soft too;
* ``resized``      (opt-in, not part of ``hard``) the finished cut (line, paint, shadow, masks) scaled to 0.75x and back up with bilinear
                    filtering, so every edge between two colours has a 1 to 2 px blend band.

``hard`` switches on hair_strands, finger_slits, line_mix, close_colors, mixed_holds and overlap_abc.
Random choices for the presets come from their own generators, so a cut without presets is
byte-for-byte what it was before presets existed.
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field, field_validator
from skimage.color import deltaE_ciede2000, lab2rgb, rgb2lab

from animecheck.schemas import CutMeta, Palette, PalettePart
from animecheck.synthetic.cel_art import CEL_LABELS, cel_labels
from animecheck.synthetic.truth import Truth, write_truth

HOLD_A = 2  # layer A is animated on 2s
HOLD_B = 3  # layer B is animated on 3s (24 frames -> 8 drawings)

# Smallest region fragment kept in a drawing. Smaller slivers are merged into their neighbour
# so a clean cut never contains specks that the dust or palette checks could mistake for errors.
MIN_REGION_PX = 40
MIN_SHADOW_PX = 150

# Label id -> palette part name.
LABELS_A: dict[int, str] = {1: "skin", 2: "shirt", 3: "skin", 4: "skin", 5: "hair"}
# 1 back arm, 2 body, 3 front arm, 4 head, 5 hair (painter's order, back to front)
LABELS_B: dict[int, str] = {1: "ball"}


LABELS_C: dict[int, str] = {1: "scarf"}
LABELS_COLLAR = 6  # extra region on layer A under close_colors

PRESETS: tuple[str, ...] = (
    "hair_strands", "finger_slits", "thin_lines", "thick_lines", "line_mix", "close_colors", "mixed_holds", "overlap_abc", "gradients", "aa_lines", "resized", "cel", "production",
    "textured", "bg_animation", "crowd", "cg_mixed",
)
HARD_PRESETS: tuple[str, ...] = (
    "hair_strands", "finger_slits", "line_mix", "close_colors", "mixed_holds", "overlap_abc",
)
THIN_PX, THICK_PX = 1, 6
AA_SOFT_PX = 3.0  # aa_lines: line edges ramp over this many px (the plain art has a 1 px fringe)
RESIZE_SCALE = 0.75  # resized: the cut is scaled by this and back up
CLOSE_COLOR_DE = 3.0  # collar vs shirt, CIEDE2000
POCKET_MIN_PX = 20  # enclosed background smaller than this is not worth a mask entry
POCKET_GROW_PX = 2
TIP_SPECK_PX = 30  # a separate piece of line smaller than this inside an opened tip's disc is removed
TIP_RING_PX = 2  # width of the ring around an open tip where the strand's outline and the lines under it are both drawn
LABEL_HAIR = 5  # hair strands are painted with the hair label, so overlapping strands merge into one region
STROKE_TRIES = 200  # attempts to place a free stroke clear of the others
STROKE_CLEARANCE_PX = 40  # at 1080 p: two free strokes never end closer than this, so they never read as one broken line
SLIT_WIDTHS_PX = (2, 3, 4, 6, 8)  # narrow slits between fingers, in px at any frame size
HOLDS = (1, 2, 3)


def expand_presets(names: list[str]) -> frozenset[str]:
    """Preset names to the set of features they switch on. 'plain' is nothing, 'hard' is HARD_PRESETS."""
    out: set[str] = set()
    for name in names:
        if name == "plain":
            continue
        if name == "hard":
            out.update(HARD_PRESETS)
        elif name in PRESETS:
            out.add(name)
        else:
            raise ValueError(f"unknown preset {name!r}; choose from plain, hard, {', '.join(PRESETS)}")
    return frozenset(out)


class GenerateParams(BaseModel):
    seed: int = 1
    width: int = Field(1920, ge=160)
    height: int = Field(1080, ge=90)
    drawings: int = Field(12, ge=2, description="number of drawings on layer A")
    line_width: int = Field(3, ge=1, le=12)
    shadow_layer: bool = True
    cut_id: str = "001"
    presets: list[str] = Field(default_factory=list, description="difficulty presets; see the module docstring")
    declare_gradients: bool = Field(True, description="with the gradients preset: list the blended colour pairs in palette.json")
    frames: int | None = Field(None, ge=2, description="production preset only: frames of the cut (default 24, 36 or 48 by seed)")
    characters: int | None = Field(None, ge=1, le=3, description="production preset only: characters in the cut (default 1 to 3 by seed)")

    @field_validator("presets")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        expand_presets(v)
        return v


class _Geometry(BaseModel):
    sway: float
    ph_bob: float
    ph_arm: float
    ph_ball: float
    head: float
    body: float
    ball: float


def near_color(rgb: tuple[int, int, int], delta_e: float = CLOSE_COLOR_DE) -> tuple[int, int, int]:
    """An RGB colour whose CIEDE2000 distance from ``rgb`` is ``delta_e`` (to within rounding to 8 bits)."""
    lab = rgb2lab(np.array([[rgb]], np.float64) / 255.0)[0, 0]
    best: tuple[float, tuple[int, int, int]] | None = None
    for dl in np.linspace(0.3, 12.0, 800):
        cand = lab + np.array([dl, 0.0, 0.4 * dl])
        out = tuple(int(round(v * 255)) for v in lab2rgb(cand[None, None, :])[0, 0])
        got = float(deltaE_ciede2000(lab, rgb2lab(np.array([[out]], np.float64) / 255.0)[0, 0]))
        err = abs(got - delta_e)
        if best is None or err < best[0]:
            best = (err, out)
    assert best is not None
    return best[1]


GRADIENT_PAIRS: list[tuple[str, str]] = [("shirt", "shirt_shadow"), ("skin", "skin_shadow"), ("skin", "shirt"), ("hair", "hair_highlight")]


def build_palette(features: frozenset[str] = frozenset(), declare_gradients: bool = True) -> Palette:
    parts = [
        PalettePart(name="skin", name_ja="肌", normal=(255, 220, 190), shadow=(230, 180, 150)),
        PalettePart(name="hair", name_ja="髪", normal=(40, 40, 60), shadow=(20, 20, 35), highlight=(90, 90, 120)),
        PalettePart(name="shirt", name_ja="シャツ", normal=(200, 40, 40), shadow=(140, 20, 20)),
        PalettePart(name="ball", name_ja="ボール", normal=(235, 190, 50), shadow=(190, 140, 30)),
    ]
    if "close_colors" in features:
        parts.append(PalettePart(name="collar", name_ja="襟", normal=near_color((200, 40, 40)), shadow=near_color((140, 20, 20))))
    if "cel" in features:
        parts += [
            PalettePart(name="skirt", name_ja="スカート", normal=(60, 80, 150), shadow=(40, 55, 110)),
            PalettePart(name="eye", name_ja="瞳", normal=(70, 140, 170), shadow=(50, 105, 135)),
            PalettePart(name="glint", name_ja="ハイライト（瞳）", normal=(255, 255, 255), shadow=(235, 235, 245)),
            PalettePart(name="mouth", name_ja="口", normal=(190, 80, 90), shadow=(150, 55, 70)),
            PalettePart(name="ribbon", name_ja="リボン", normal=(210, 60, 90), shadow=(160, 40, 70)),
            PalettePart(name="shoe", name_ja="靴", normal=(110, 70, 60), shadow=(80, 50, 45)),
            PalettePart(name="hair_shine", name_ja="髪のハイライト", normal=(150, 110, 135), shadow=(120, 85, 110)),
        ]
    if "overlap_abc" in features:
        parts.append(PalettePart(name="scarf", name_ja="スカーフ", normal=(40, 150, 160), shadow=(20, 100, 115)))
    return Palette(
        character="Hero A",
        parts=parts,
        line_color=(20, 15, 15),
        trace_colors={"red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0)},
        tolerance_delta_e=2.0,
        gradients=GRADIENT_PAIRS if "gradients" in features and declare_gradients else [],
    )


def _geometry(seed: int) -> _Geometry:
    rng = np.random.default_rng(seed)
    return _Geometry(
        sway=float(rng.uniform(40, 80)),
        ph_bob=float(rng.uniform(0, math.tau)),
        ph_arm=float(rng.uniform(0, math.tau)),
        ph_ball=float(rng.uniform(0, 1)),
        head=float(rng.uniform(0.92, 1.08)),
        body=float(rng.uniform(0.92, 1.08)),
        ball=float(rng.uniform(0.9, 1.1)),
    )


# ---------------------------------------------------------------- label maps

def _arm(
    d: ImageDraw.ImageDraw, shoulder: tuple[float, float], theta: float, side: int, k: float, label: int,
    slits: tuple[int, int, int] | None = None,
) -> None:
    dx, dy = side * math.sin(theta), math.cos(theta)
    sx, sy = shoulder
    ex, ey = sx + 230 * k * dx, sy + 230 * k * dy
    px, py = -dy, dx
    hw = 28 * k
    d.polygon(
        [(sx + px * hw, sy + py * hw), (ex + px * hw, ey + py * hw), (ex - px * hw, ey - py * hw), (sx - px * hw, sy - py * hw)],
        fill=label,
    )
    r = 38 * k
    d.ellipse((ex - r, ey - r, ex + r, ey + r), fill=label)
    if slits is not None:
        _fingers(d, (ex, ey), (dx, dy), k, label, slits)


def _fingers(
    d: ImageDraw.ImageDraw, hand: tuple[float, float], direction: tuple[float, float], k: float, label: int,
    slits: tuple[int, int, int],
) -> None:
    """Four fingers side by side. The slit between two fingers is background, ``slits[i]`` px wide."""
    ex, ey = hand
    dx, dy = direction
    px, py = -dy, dx
    fw = 15 * k
    r = 38 * k
    total = 4 * fw + sum(slits)
    lengths = (0.85, 1.0, 1.0, 0.8)
    off = -total / 2
    for i in range(4):
        a, b = off, off + fw
        edge = b - 1  # PIL fills a polygon's edge pixels too: drawn to b the finger would be a pixel wider and the slit a pixel narrower
        near, far = 0.5 * r, r + 62 * k * lengths[i]
        d.polygon(
            [(ex + dx * near + px * a, ey + dy * near + py * a), (ex + dx * far + px * a, ey + dy * far + py * a),
             (ex + dx * far + px * edge, ey + dy * far + py * edge), (ex + dx * near + px * edge, ey + dy * near + py * edge)],
            fill=label,
        )
        off = b + (slits[i] if i < 3 else 0)


def _strand(d: ImageDraw.ImageDraw, root: tuple[float, float], angle: float, length: float, sway: float, k: float, label: int) -> tuple[float, float]:
    """A tapered hair strand from ``root`` hanging at ``angle`` from vertical. Returns the tip."""
    n = 16
    dx, dy = math.sin(angle), math.cos(angle)
    px, py = -dy, dx
    left, right = [], []
    for j in range(n + 1):
        t = j / n
        cx = root[0] + dx * length * t + px * sway * math.sin(math.pi * t)
        cy = root[1] + dy * length * t + py * sway * math.sin(math.pi * t)
        half = max(1.4, 8 * k * (1 - t) ** 0.8)
        left.append((cx + px * half, cy + py * half))
        right.append((cx - px * half, cy - py * half))
    d.polygon(left + right[::-1], fill=label)
    return (left[-1][0] + right[-1][0]) / 2, (left[-1][1] + right[-1][1]) / 2


class _Extras(BaseModel):
    """Line-layer details that are not boundaries of the label map."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    tips: list[tuple[float, float]] = Field(default_factory=list)  # open ends: the strand's own outline is erased around them
    strokes: list[list[tuple[float, float]]] = Field(default_factory=list)  # free-floating ink strokes
    base: np.ndarray | None = None  # the labels before the strands were drawn: what the lines under a tip look like
    solos: list[np.ndarray] = Field(default_factory=list)  # one boolean mask per strand, parallel to ``tips``


def _character_labels(
    p: GenerateParams, g: _Geometry, i: int, features: frozenset[str] = frozenset(), extras: _Extras | None = None,
) -> np.ndarray:
    k = p.height / 1080
    t = i / p.drawings
    cx = p.width * 0.36 + g.sway * k * math.sin(math.tau * t + g.ph_bob)
    cy = p.height * 0.38 + 18 * k * math.sin(2 * math.tau * t + g.ph_bob)
    img = Image.new("L", (p.width, p.height), 0)
    d = ImageDraw.Draw(img)
    bw = 100 * k * g.body
    hr = 120 * k * g.head
    shoulder_y = cy + 150 * k
    swing = 0.45 + 0.30 * math.sin(math.tau * t + g.ph_arm)
    swing2 = 0.45 + 0.30 * math.sin(math.tau * t + g.ph_arm + math.pi)
    rng = np.random.default_rng([p.seed, i, 17])  # preset details only; never touches the base geometry
    slit = lambda: tuple(int(rng.choice(SLIT_WIDTHS_PX)) for _ in range(3)) if "finger_slits" in features else None  # noqa: E731
    _arm(d, (cx - (bw - 5 * k), shoulder_y), swing, -1, k, 1, slit())  # back arm
    d.rounded_rectangle((cx - bw, cy + 90 * k, cx + bw, cy + 420 * k), radius=int(40 * k), fill=2)  # body
    if "close_colors" in features:
        d.rounded_rectangle((cx - bw, cy + 90 * k, cx + bw, cy + 160 * k), radius=int(30 * k), fill=LABELS_COLLAR)
    _arm(d, (cx + (bw - 5 * k), shoulder_y), swing2, +1, k, 3, slit())  # front arm
    d.ellipse((cx - hr, cy - hr, cx + hr, cy + hr), fill=4)  # head
    hh = hr * 0.55
    d.ellipse((cx - hr, cy - hh - hr, cx + hr, cy - hh + hr), fill=5)  # hair
    if "hair_strands" in features and extras is not None:
        extras.base = np.asarray(img).copy()
        for side in (-1, 1):
            for j in range(2):
                root = (cx + side * hr * (0.80 - 0.18 * j), cy - hh + hr * (0.60 + 0.12 * j))
                ang = side * float(rng.uniform(0.10, 0.35))
                length = float(rng.uniform(110, 170)) * k
                sway = side * float(rng.uniform(8, 22)) * k
                solo = Image.new("L", img.size, 0)
                _strand(ImageDraw.Draw(solo), root, ang, length, sway, k, LABEL_HAIR)
                extras.solos.append(np.asarray(solo) > 0)
                extras.tips.append(_strand(d, root, ang, length, sway, k, LABEL_HAIR))
        for _ in range(3):  # free ink strokes on arcs well clear of the head and hair
            for _try in range(STROKE_TRIES):
                a0 = float(rng.uniform(-math.pi * 0.95, -math.pi * 0.15))
                span = float(rng.uniform(0.25, 0.45))
                rad = hr + 45 * k
                pts = [(cx + rad * math.cos(a0 + span * u), cy - hh + rad * math.sin(a0 + span * u)) for u in np.linspace(0, 1, 10)]
                if _clear_of(pts, extras.strokes, STROKE_CLEARANCE_PX * k):
                    extras.strokes.append(pts)
                    break  # no clear slot after STROKE_TRIES: that stroke is left out rather than placed on top of another
    return np.asarray(img).copy()


def _scarf_labels(p: GenerateParams, g: _Geometry, j: int, n: int) -> np.ndarray:
    """Layer C: a wavy band that crosses the character's body and the ball's path."""
    k = p.height / 1080
    u = j / max(n, 1)  # one full cycle over n drawings: the last must not repeat the first (u = j / (n - 1) did)
    img = Image.new("L", (p.width, p.height), 0)
    d = ImageDraw.Draw(img)
    xs = np.linspace(p.width * 0.08, p.width * 0.92, 40)
    ph = g.ph_arm + math.tau * u
    mid = p.height * 0.66 + 55 * k * np.sin(xs / (p.width * 0.11) + ph)
    half = 42 * k
    d.polygon([(float(x), float(m - half)) for x, m in zip(xs, mid)] + [(float(x), float(m + half)) for x, m in zip(xs[::-1], mid[::-1])], fill=1)
    return np.asarray(img).copy()


def _ball_labels(p: GenerateParams, g: _Geometry, j: int, n: int) -> np.ndarray:
    k = p.height / 1080
    u = j / max(n - 1, 1)
    r = 60 * k * g.ball
    x = p.width * (0.12 + 0.76 * u)
    y = p.height * 0.88 - r - 260 * k * abs(math.sin(math.pi * (2 * u + g.ph_ball)))
    img = Image.new("L", (p.width, p.height), 0)
    ImageDraw.Draw(img).ellipse((x - r, y - r, x + r, y + r), fill=1)
    return np.asarray(img).copy()


CROWD_COLS, CROWD_ROWS = 12, 6  # crowd: figures per row and column (72 small characters)


def _crowd_labels(p: GenerateParams, i: int) -> np.ndarray:
    """``crowd``: layer A is a grid of small characters, each drawn by the ordinary character builder in its own small cell with its own
    phase, so the cut is clean by construction like every other label map. Cells are independent; a figure clipped by its cell's edge is
    just a shape cut off there."""
    sw, sh = p.width // CROWD_COLS, p.height // CROWD_ROWS
    out = np.zeros((p.height, p.width), np.uint8)
    for r in range(CROWD_ROWS):
        for c in range(CROWD_COLS):
            n = r * CROWD_COLS + c
            sub = p.model_copy(update={"width": sw, "height": sh})
            cell = _character_labels(sub, _geometry(p.seed * 1000 + n), i + n % p.drawings)
            out[r * sh : (r + 1) * sh, c * sw : (c + 1) * sw] = cell[:sh, :sw]
    return out


def _clean_labels(labels: np.ndarray, min_px: int = MIN_REGION_PX) -> np.ndarray:
    """Merge tiny fragments and enclosed background pockets into the neighbouring region."""
    out = labels.copy()
    h, w = out.shape
    for lab in np.unique(labels).tolist():
        mask = (labels == lab).astype(np.uint8)
        n, cc, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
        for c in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[c])
            touches = x == 0 or y == 0 or x + bw == w or y + bh == h
            if not (area < min_px or (lab == 0 and not touches)):
                continue
            if lab == 0 and touches:
                continue
            x0, y0, x1, y1 = max(x - 2, 0), max(y - 2, 0), min(x + bw + 2, w), min(y + bh + 2, h)
            comp = (cc[y0:y1, x0:x1] == c).astype(np.uint8)
            ring = cv2.dilate(comp, np.ones((3, 3), np.uint8)).astype(bool) & ~comp.astype(bool)
            neigh = out[y0:y1, x0:x1][ring]
            neigh = neigh[neigh != lab]
            if neigh.size == 0:
                continue
            out[y0:y1, x0:x1][comp.astype(bool)] = np.bincount(neigh).argmax()
    return out


# ---------------------------------------------------------------- rendering

def _pockets(labels: np.ndarray, line_alpha: np.ndarray) -> np.ndarray:
    """Background the line art encloses: the cel is transparent there on purpose (SPEC 4, transparent masks).

    A pocket is a label-0 area inside a region of the page that the lines surround completely (it does not touch the
    border). It is judged on the drawn lines, as an inspector sees it, not on the label map: a thick outline closes a
    channel that the labels leave open. Grown by ``POCKET_GROW_PX`` to cover the anti-aliased rim along the lines.
    """
    n, comp, stats, _ = cv2.connectedComponentsWithStats((line_alpha <= 128).astype(np.uint8), connectivity=4)
    h, w = labels.shape
    out = np.zeros(labels.shape, np.uint8)
    for i in range(1, n):
        x, y, bw, bh, _area = (int(v) for v in stats[i])
        if x > 0 and y > 0 and x + bw < w and y + bh < h:  # does not touch the border: enclosed
            hole = (comp == i) & (labels == 0)
            if hole.sum() >= POCKET_MIN_PX:
                out[hole] = 255
    if out.any():
        out = cv2.dilate(out, np.ones((2 * POCKET_GROW_PX + 1,) * 2, np.uint8))
    return out


def _boundary(labels: np.ndarray, only_outer: bool | None) -> np.ndarray:
    """Pixels on both sides of every label change (``only_outer``: just changes against background / just the others)."""
    core = np.zeros(labels.shape, bool)
    for a, b, sl_a, sl_b in (
        (labels[:, 1:], labels[:, :-1], (slice(None), slice(1, None)), (slice(None), slice(None, -1))),
        (labels[1:, :], labels[:-1, :], (slice(1, None), slice(None)), (slice(None, -1), slice(None))),
    ):
        diff = a != b
        if only_outer is True:
            diff &= (a == 0) | (b == 0)
        elif only_outer is False:
            diff &= (a != 0) & (b != 0)
        core[sl_a] |= diff
        core[sl_b] |= diff
    return core


def _one_sided(labels: np.ndarray, outer: bool | None) -> np.ndarray:
    """Pixels whose label differs from the one to their left or above: a 1 px line."""
    core = np.zeros(labels.shape, bool)
    for a, b, sl in ((labels[:, 1:], labels[:, :-1], (slice(None), slice(1, None))), (labels[1:, :], labels[:-1, :], (slice(1, None), slice(None)))):
        diff = a != b
        if outer is False:
            diff &= (a != 0) & (b != 0)
        core[sl] |= diff
    return core


def _alpha(core: np.ndarray, line_width: int, soft: float = 1.0) -> np.ndarray:
    """Line alpha from the distance to the core. The edge ramps from opaque to clear over ``soft`` px around the same edge
    position as before; 1.0 is the original one-pixel fringe (and gives exactly the old values)."""
    src = np.where(core, 0, 255).astype(np.uint8)
    dist = cv2.distanceTransform(src, cv2.DIST_L2, 5)
    half = line_width / 2 if line_width >= 3 else (line_width + 1) / 2  # 1 px: exactly the core pixels
    if soft == 1.0:
        return np.round(np.clip(half - dist, 0, 1) * 255).astype(np.uint8)
    return np.round(np.clip((half - 0.5 + soft / 2 - dist) / soft, 0, 1) * 255).astype(np.uint8)


def _line_alpha(labels: np.ndarray, line_width: int, mix: bool = False, soft: float = 1.0) -> np.ndarray:
    """Anti-aliased line art along every region boundary, ``line_width`` px wide.

    1 px lines are the single pixel row/column on one side of the boundary (diagonals come out 8-connected,
    as pencil lines do). ``mix``: 6 px along the outer contour, 1 px between painted regions.
    """
    if mix:
        return np.maximum(_alpha(_boundary(labels, True), THICK_PX, soft), _alpha(_one_sided(labels, False), THIN_PX, soft))
    core = _boundary(labels, None) if line_width >= 3 else _one_sided(labels, None)
    return _alpha(core, line_width, soft)


def _clear_of(pts: list[tuple[float, float]], others: list[list[tuple[float, float]]], gap: float) -> bool:
    """True when no point of ``pts`` is within ``gap`` px of any point of the other strokes."""
    return all(math.hypot(x - a, y - b) >= gap for o in others for a, b in o for x, y in pts)


def _tip_unders(extras: _Extras, width: int, mix: bool, soft: float = 1.0) -> list[np.ndarray]:
    """For each strand tip, the line layer with only that strand missing: the base art plus every other strand."""
    assert extras.base is not None
    unders = []
    for i in range(len(extras.tips)):
        labels = extras.base.copy()
        for j, solo in enumerate(extras.solos):
            if j != i:
                labels[solo] = LABEL_HAIR
        unders.append(_line_alpha(_clean_labels(labels), width, mix=mix, soft=soft))
    return unders


def _open_tips(alpha: np.ndarray, unders: list[np.ndarray], tips: list[tuple[float, float]], radius: float) -> None:
    """Open the strand tips: the paint runs to the end of the strand, its outline does not.

    Inside a disc around a tip, the pixels that exist only because of that strand (they are in ``alpha`` but not in that
    tip's ``under``, the art without this one strand) are erased, and the lines of ``under`` that the strand covers are drawn.
    So the strand's own outline vanishes while a body outline or another strand passing under the tip is not cut. All erasures
    are decided from the original lines first and win over every restore: otherwise one tip's disc could re-draw a piece of
    outline that a neighbouring tip had just erased, leaving a speck. In a thin ring just outside the disc nothing is erased
    and the lines of ``under`` are added: a hard switch between two line sources that differ by a pixel leaves a 1 px hole in
    a 1 px line.
    """
    original = alpha.copy()
    discs: list[tuple[np.ndarray, np.ndarray]] = []
    erased = np.zeros(alpha.shape, bool)
    for (x, y), under in zip(tips, unders):
        c = (int(round(x)), int(round(y)))
        inner = np.zeros(alpha.shape, np.uint8)
        outer = np.zeros(alpha.shape, np.uint8)
        cv2.circle(inner, c, int(round(radius)), 1, -1)
        cv2.circle(outer, c, int(round(radius)) + TIP_RING_PX, 1, -1)
        inner_b, outer_b = inner.astype(bool), outer.astype(bool)
        erased |= inner_b & (original > 0) & (under == 0)
        discs.append((outer_b, under > 0))
    alpha[erased] = 0
    for (outer_b, _), under in zip(discs, unders):
        restore = outer_b & (under > 0) & ~erased
        alpha[restore] = np.maximum(alpha, under)[restore]
    # Opening a tip must not leave a speck of its own making: a tiny piece of line inside a disc is debris, not drawing.
    n, comp, stats, _ = cv2.connectedComponentsWithStats((alpha > 128).astype(np.uint8), connectivity=8)  # as DUST judges
    near_disc = np.zeros(alpha.shape, bool)
    for outer_b, _ in discs:
        near_disc |= outer_b
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < TIP_SPECK_PX and near_disc[comp == i].any():
            alpha[cv2.dilate((comp == i).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)] = 0  # with its faint rim


def _draw_strokes(alpha: np.ndarray, strokes: list[list[tuple[float, float]]], width: int) -> None:
    for pts in strokes:
        arr = (np.array(pts) * 16).astype(np.int32).reshape(-1, 1, 2)
        layer = np.zeros_like(alpha)
        cv2.polylines(layer, [arr], False, 255, thickness=max(1, width), lineType=cv2.LINE_AA, shift=4)
        np.maximum(alpha, layer, out=alpha)


def _shift_up_left(mask: np.ndarray, s: int) -> np.ndarray:
    out = np.zeros_like(mask)
    out[:-s, :-s] = mask[s:, s:]
    return out


def _shadow_labels(labels: np.ndarray, label_parts: dict[int, str], shift: int) -> np.ndarray:
    """Crescent along the lower-right edge of each region (light from upper left)."""
    shadow = np.zeros_like(labels)
    for lab in label_parts:
        m = labels == lab
        crescent = (m & ~_shift_up_left(m, shift)).astype(np.uint8)
        n, cc, stats, _ = cv2.connectedComponentsWithStats(crescent, connectivity=8)
        for c in range(1, n):
            if stats[c, cv2.CC_STAT_AREA] >= MIN_SHADOW_PX:
                shadow[cc == c] = lab
    return shadow


def _colorize(labels: np.ndarray, lut: np.ndarray) -> np.ndarray:
    rgba = np.zeros((*labels.shape, 4), np.uint8)
    rgba[..., :3] = lut[labels]
    rgba[..., 3] = np.where(labels > 0, 255, 0)
    return rgba


def _blend(paint: np.ndarray, where: np.ndarray, t: np.ndarray, a: tuple[int, int, int], b: tuple[int, int, int]) -> None:
    """Paint ``where`` with the colour a fraction ``t`` (an array over the frame) of the way from ``a`` to ``b``."""
    pa, pb = np.array(a, float), np.array(b, float)
    rgb = np.rint(pa + t[..., None] * (pb - pa)).astype(np.uint8)
    paint[..., :3][where] = rgb[where]


def _spot(shape: tuple[int, int], cx: float, cy: float, sigma: float) -> np.ndarray:
    yy, xx = np.mgrid[0 : shape[0], 0 : shape[1]]
    return np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma**2))


def _paint_gradients(paint: np.ndarray, labels: np.ndarray, palette: Palette, k: float) -> None:
    """The ``gradients`` preset on layer A, in place: colours only ever blend between two palette colours; every region keeps its edge."""
    c = palette.colour_names()
    h, w = labels.shape

    def box(label: int) -> tuple[np.ndarray, int, int, int, int] | None:
        m = labels == label
        if not m.any():
            return None
        ys, xs = np.nonzero(m)
        return m, int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())

    if (b := box(2)) is not None:  # linear gradient across the shirt, top-left to bottom-right
        m, x0, x1, y0, y1 = b
        yy, xx = np.mgrid[0:h, 0:w]
        u = ((xx - x0) / max(x1 - x0, 1) + (yy - y0) / max(y1 - y0, 1)) / 2
        _blend(paint, m, np.clip(u, 0, 1), c["shirt"], c["shirt_shadow"])
    if (b := box(4)) is not None:  # radial gradient on the head, light in the middle
        m, x0, x1, y0, y1 = b
        yy, xx = np.mgrid[0:h, 0:w]
        r = np.hypot(xx - (x0 + x1) / 2, yy - (y0 + y1) / 2) / (0.6 * max(x1 - x0, y1 - y0, 1))
        _blend(paint, m, np.clip(r, 0, 1) * 0.9, c["skin"], c["skin_shadow"])
    for label in (1, 3):  # airbrush blush on the arms: a soft spot of the shirt red into the skin
        if (b := box(label)) is not None:
            m, x0, x1, y0, y1 = b
            sigma = max(x1 - x0, y1 - y0) * 0.22
            _blend(paint, m, _spot((h, w), (x0 + x1) / 2, (y0 + y1) / 2, sigma) * 0.4, c["skin"], c["shirt"])
    if (b := box(5)) is not None:  # airbrush glow on the hair
        m, x0, x1, y0, y1 = b
        _blend(paint, m, _spot((h, w), (x0 + x1) / 2, y0 + (y1 - y0) * 0.25, max(x1 - x0, 1) * 0.18) * 0.85, c["hair"], c["hair_highlight"])
    # a soft glow of its own, outside the outline (a sparkle): opaque in the middle, fading out
    sigma = max(3.0 * k, 1.5)
    soft = _spot((h, w), 0.06 * w, 0.08 * h, sigma)
    free = (labels == 0) & (soft > 0.02)
    paint[..., :3][free] = c["hair_highlight"]
    paint[..., 3][free] = np.rint(255 * soft[free]).astype(np.uint8)


def _soften_paint_edges(paint: np.ndarray, line_alpha: np.ndarray, line_rgb: np.ndarray) -> None:
    """``aa_lines``, in place: where the line's soft edge lies over paint, the paint pixel carries that blend of line colour into
    paint colour. The line's solid core and everything away from a line stay flat palette colours. The paint's own outer edge
    fades out over about a pixel instead of ending hard."""
    edge = (line_alpha > 0) & (line_alpha < 255) & (paint[..., 3] > 0)
    a = line_alpha[edge, None].astype(np.float64) / 255.0
    paint[..., :3][edge] = np.rint(paint[..., :3][edge] * (1 - a) + line_rgb * a).astype(np.uint8)
    soft = cv2.GaussianBlur((paint[..., 3] > 0).astype(np.float32), (0, 0), 0.8)
    paint[..., 3] = np.where(paint[..., 3] > 0, np.rint(255 * np.clip(soft * 1.25, 0, 1)), 0).astype(np.uint8)


def _resize_back(path: Path, scale: float) -> None:
    """``resized``: one image scaled by ``scale`` and back up to its size, both with bilinear filtering."""
    with Image.open(path) as im:
        im.load()
        size, mode = im.size, im.mode
        small = im.resize((max(round(size[0] * scale), 1), max(round(size[1] * scale), 1)), Image.Resampling.BILINEAR)
        back = small.resize(size, Image.Resampling.BILINEAR)
    if mode == "L":  # a transparent-region mask stays a mask: no grey edge
        back = back.point(lambda v: 255 if v > 127 else 0)
    back.save(path, compress_level=3)


def _save(rgba: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, "RGBA").save(path, compress_level=3)


def _luts(label_parts: dict[int, str], palette: Palette) -> tuple[np.ndarray, np.ndarray]:
    by_name = {part.name: part for part in palette.parts}
    size = max(label_parts) + 1
    normal = np.zeros((size, 3), np.uint8)
    shadow = np.zeros((size, 3), np.uint8)
    for lab, name in label_parts.items():
        part = by_name[name]
        normal[lab] = part.normal
        shadow[lab] = part.shadow if part.shadow is not None else part.normal
    return normal, shadow


# ---------------------------------------------------------------- public API

def _hold_lists(p: GenerateParams, features: frozenset[str]) -> dict[str, list[int]]:
    """Frames each drawing is held, per layer. Default: A on 2s, B on 3s. All layers cover the same frames."""
    if "mixed_holds" not in features:
        frames = p.drawings * HOLD_A
        out = {"A": [HOLD_A] * p.drawings, "B": [HOLD_B] * math.ceil(frames / HOLD_B)}
        if "overlap_abc" in features:
            out["C"] = [HOLD_A] * math.ceil(frames / HOLD_A)
        return out
    rng = np.random.default_rng([p.seed, 29])
    a = [int(rng.choice(HOLDS)) for _ in range(p.drawings)]
    frames = sum(a)
    out = {"A": a}
    for layer in ("B", "C") if "overlap_abc" in features else ("B",):
        holds: list[int] = []
        while sum(holds) < frames:
            holds.append(int(rng.choice(HOLDS)))
        out[layer] = holds
    return out


def generate_cut(out_dir: str | Path, params: GenerateParams | None = None) -> Path:
    """Write a clean cut folder to ``out_dir`` (must not already contain files)."""
    p = params or GenerateParams()
    if "production" in p.presets:
        from animecheck.synthetic.production import generate_production

        return generate_production(out_dir, p.seed, p.width, p.height, p.cut_id, p.frames, p.characters)
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} already exists and is not empty; refusing to overwrite")
    out.mkdir(parents=True, exist_ok=True)

    features = expand_presets(p.presets)
    width = p.line_width
    if "crowd" in features:
        width = 2  # small figures: a thinner line
    if "thin_lines" in features:
        width = THIN_PX
    elif "thick_lines" in features:
        width = THICK_PX
    palette = build_palette(features, p.declare_gradients)
    geo = _geometry(p.seed)
    holds = _hold_lists(p, features)
    frames = sum(holds["A"])
    shift = max(4, round(22 * p.height / 1080))
    line_rgb = np.array(palette.line_color, np.uint8)
    k = p.height / 1080
    labels_a = {**LABELS_A, LABELS_COLLAR: "collar"} if "close_colors" in features else LABELS_A
    if "cel" in features:
        labels_a = CEL_LABELS
    layer_labels = {"A": labels_a, "B": LABELS_B, "C": LABELS_C}

    masks_written = False
    for layer, hold_list in holds.items():
        count, label_parts = len(hold_list), layer_labels[layer]
        normal_lut, shadow_lut = _luts(label_parts, palette)
        for i in range(count):
            name = f"{layer}_{i + 1:04d}.png"
            extras = _Extras()
            if layer == "A" and "cel" in features:
                raw, extras.strokes = cel_labels(p.width, p.height, i, count, geo.sway, geo.ph_bob, geo.ph_arm, geo.head, geo.body)
            elif layer == "A" and "crowd" in features:
                raw = _crowd_labels(p, i)
            elif layer == "A":
                raw = _character_labels(p, geo, i, features, extras)
            elif layer == "B":
                raw = _ball_labels(p, geo, i, count)
            else:
                raw = _scarf_labels(p, geo, i, count)
            labels = _clean_labels(raw)

            soft = AA_SOFT_PX if "aa_lines" in features else 1.0
            alpha = _line_alpha(labels, width, mix="line_mix" in features, soft=soft)
            if extras.tips and extras.base is not None:
                _open_tips(alpha, _tip_unders(extras, width, "line_mix" in features, soft), extras.tips, 6 * k + width)
            _draw_strokes(alpha, extras.strokes, width)
            line = np.zeros((*labels.shape, 4), np.uint8)
            line[..., :3] = line_rgb
            line[..., 3] = alpha
            pocket = _pockets(labels, alpha)
            if pocket.any():
                (out / "transparent").mkdir(exist_ok=True)
                Image.fromarray(pocket, "L").save(out / "transparent" / name)
                masks_written = True
            _save(line, out / "line" / name)

            paint = _colorize(labels, normal_lut)
            if layer == "A" and "gradients" in features:
                _paint_gradients(paint, labels, palette, k)
            if "aa_lines" in features:
                _soften_paint_edges(paint, alpha, line_rgb)
            shadow = _colorize(_shadow_labels(labels, label_parts, shift), shadow_lut)
            if p.shadow_layer:
                _save(shadow, out / "shadow" / name)
            else:
                on = shadow[..., 3] > 0
                paint[on] = shadow[on]
            _save(paint, out / "paint" / name)

    layers = list(holds)
    meta = CutMeta(
        cut_id=p.cut_id,
        width=p.width,
        height=p.height,
        fps=24,
        layers=layers,
        shadow_on_paint_layer=not p.shadow_layer,
        transparent_dir="transparent" if masks_written else None,
    )
    (out / "cut.json").write_text(json.dumps(meta.model_dump()), encoding="utf-8")
    palette_json = palette.model_dump(mode="json")
    for part_json in palette_json["parts"]:
        if part_json.get("shadow2") is None:
            part_json.pop("shadow2", None)  # no second shadow level: the file is what it was before the key existed
    if not palette_json.get("line_colors"):
        palette_json.pop("line_colors", None)  # only a palette that declares coloured lines writes the key
    if not palette_json["gradients"]:
        del palette_json["gradients"]  # no declared pairs: the file is what it was before the key existed
    (out / "palette.json").write_text(json.dumps(palette_json, ensure_ascii=False, indent=2), encoding="utf-8")
    column: dict[str, list[str]] = {}
    for layer, hold_list in holds.items():
        column[layer] = [f"{d + 1:04d}" for d, h in enumerate(hold_list) for _ in range(h)][:frames]
    with (out / "timesheet.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["frame", *layers])
        for fr in range(frames):
            w.writerow([fr + 1, *[column[layer][fr] for layer in layers]])
    if "resized" in features:
        for plane in ("line", "paint", "shadow", "transparent"):
            for path in sorted((out / plane).glob("*.png")) if (out / plane).is_dir() else []:
                _resize_back(path, RESIZE_SCALE)
    if "textured" in features or "bg_animation" in features or "cg_mixed" in features:
        from animecheck.synthetic import materials

        if "textured" in features:
            materials.apply_texture(out, p.seed)
        if "bg_animation" in features:
            materials.add_background_layer(out, p.seed, p.width, p.height)
        if "cg_mixed" in features:
            materials.add_cg_layer(out, p.seed, p.width, p.height)
    write_truth(Truth(cut_id=p.cut_id, errors=[]), out / "truth.json")
    return out


def default_cut_id(out_dir: str | Path) -> str:
    """'synthetic/cut_007' -> '007'; anything else -> '001'."""
    m = re.fullmatch(r"cut_(\w+?)(?:_broken)?", Path(out_dir).name)
    return m.group(1) if m else "001"
