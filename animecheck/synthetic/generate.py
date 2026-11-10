"""Synthetic cut generator (SPEC.md Section 5).

Draws a simple animated character (layer A) and a bouncing ball (layer B) with code and
writes a complete, valid v0 cut folder plus an empty ``truth.json``.

Construction: each drawing is first built as a *label map* (one integer per region, painter's
order). The line art is the boundary of that map, so every region is enclosed by lines and a
clean cut has no missed paint by construction. Paint is the label map in exact palette colours
with no anti-aliasing; shadows are a crescent clipped inside each region.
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
from pydantic import BaseModel, Field

from animecheck.schemas import CutMeta, Palette, PalettePart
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


class GenerateParams(BaseModel):
    seed: int = 1
    width: int = Field(1920, ge=160)
    height: int = Field(1080, ge=90)
    drawings: int = Field(12, ge=2, description="number of drawings on layer A")
    line_width: int = Field(3, ge=3, le=12)
    shadow_layer: bool = True
    cut_id: str = "001"


class _Geometry(BaseModel):
    sway: float
    ph_bob: float
    ph_arm: float
    ph_ball: float
    head: float
    body: float
    ball: float


def build_palette() -> Palette:
    return Palette(
        character="Hero A",
        parts=[
            PalettePart(name="skin", name_ja="肌", normal=(255, 220, 190), shadow=(230, 180, 150)),
            PalettePart(
                name="hair", name_ja="髪", normal=(40, 40, 60), shadow=(20, 20, 35), highlight=(90, 90, 120)
            ),
            PalettePart(name="shirt", name_ja="シャツ", normal=(200, 40, 40), shadow=(140, 20, 20)),
            PalettePart(name="ball", name_ja="ボール", normal=(235, 190, 50), shadow=(190, 140, 30)),
        ],
        line_color=(20, 15, 15),
        trace_colors={"red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0)},
        tolerance_delta_e=2.0,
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

def _arm(d: ImageDraw.ImageDraw, shoulder: tuple[float, float], theta: float, side: int, k: float, label: int) -> None:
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


def _character_labels(p: GenerateParams, g: _Geometry, i: int) -> np.ndarray:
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
    _arm(d, (cx - (bw - 5 * k), shoulder_y), swing, -1, k, 1)  # back arm
    d.rounded_rectangle((cx - bw, cy + 90 * k, cx + bw, cy + 420 * k), radius=int(40 * k), fill=2)  # body
    _arm(d, (cx + (bw - 5 * k), shoulder_y), swing2, +1, k, 3)  # front arm
    d.ellipse((cx - hr, cy - hr, cx + hr, cy + hr), fill=4)  # head
    hh = hr * 0.55
    d.ellipse((cx - hr, cy - hh - hr, cx + hr, cy - hh + hr), fill=5)  # hair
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

def _line_alpha(labels: np.ndarray, line_width: int) -> np.ndarray:
    """Anti-aliased line art along every region boundary, ``line_width`` px wide."""
    core = np.zeros(labels.shape, bool)
    dh = labels[:, 1:] != labels[:, :-1]
    core[:, 1:] |= dh
    core[:, :-1] |= dh
    dv = labels[1:, :] != labels[:-1, :]
    core[1:, :] |= dv
    core[:-1, :] |= dv
    src = np.where(core, 0, 255).astype(np.uint8)
    dist = cv2.distanceTransform(src, cv2.DIST_L2, 5)
    return np.round(np.clip(line_width / 2 - dist, 0, 1) * 255).astype(np.uint8)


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

def generate_cut(out_dir: str | Path, params: GenerateParams | None = None) -> Path:
    """Write a clean cut folder to ``out_dir`` (must not already contain files)."""
    p = params or GenerateParams()
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} already exists and is not empty; refusing to overwrite")
    out.mkdir(parents=True, exist_ok=True)

    palette = build_palette()
    geo = _geometry(p.seed)
    frames = p.drawings * HOLD_A
    n_b = math.ceil(frames / HOLD_B)
    shift = max(4, round(22 * p.height / 1080))
    line_rgb = np.array(palette.line_color, np.uint8)

    for layer, count, label_parts in (("A", p.drawings, LABELS_A), ("B", n_b, LABELS_B)):
        normal_lut, shadow_lut = _luts(label_parts, palette)
        for i in range(count):
            name = f"{layer}_{i + 1:04d}.png"
            raw = _character_labels(p, geo, i) if layer == "A" else _ball_labels(p, geo, i, count)
            labels = _clean_labels(raw)

            line = np.zeros((*labels.shape, 4), np.uint8)
            line[..., :3] = line_rgb
            line[..., 3] = _line_alpha(labels, p.line_width)
            _save(line, out / "line" / name)

            paint = _colorize(labels, normal_lut)
            shadow = _colorize(_shadow_labels(labels, label_parts, shift), shadow_lut)
            if p.shadow_layer:
                _save(shadow, out / "shadow" / name)
            else:
                on = shadow[..., 3] > 0
                paint[on] = shadow[on]
            _save(paint, out / "paint" / name)

    meta = CutMeta(
        cut_id=p.cut_id,
        width=p.width,
        height=p.height,
        fps=24,
        layers=["A", "B"],
        shadow_on_paint_layer=not p.shadow_layer,
    )
    (out / "cut.json").write_text(json.dumps(meta.model_dump()), encoding="utf-8")
    (out / "palette.json").write_text(
        json.dumps(palette.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (out / "timesheet.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["frame", "A", "B"])
        for fr in range(1, frames + 1):
            w.writerow([fr, f"{(fr - 1) // HOLD_A + 1:04d}", f"{(fr - 1) // HOLD_B + 1:04d}"])
    write_truth(Truth(cut_id=p.cut_id, errors=[]), out / "truth.json")
    return out


def default_cut_id(out_dir: str | Path) -> str:
    """'synthetic/cut_007' -> '007'; anything else -> '001'."""
    m = re.fullmatch(r"cut_(\w+?)(?:_broken)?", Path(out_dir).name)
    return m.group(1) if m else "001"
