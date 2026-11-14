"""Hard materials (SPEC 7.21): tell a cel from a background animation, a 3D CG layer, a textured cel or a crowd by its pixels.

The cel checks assume flat, exact paint inside line art and the cut's colour model. Some layers of a real delivery are not that:
a background animation (背景動画) is a full-frame picture, a 3D CG layer is smooth-shaded with no outline, and neither is painted
from the colour model, so every colour reads as a wrong colour. This module decides what a layer is from a few cheap measurements
of one or two of its drawings; ``load_cut`` calls it for every layer that is not already on the not-checked list.

* ``background``  covers most of the frame and is not in the colour model (many colours that are not the palette's) -> not checked
* ``cg``          shaded solids: thousands of distinct smooth colours, nothing near the colour model -> not checked
* ``textured``    colours around the colour model's, but grain keeps the paint from being flat (brush, pencil)  -> noted, still checked
* ``crowd``       many separate small figures in the line art -> noted, still checked

A layer is only called ``background`` or ``cg`` when the evidence is plain; anything doubtful stays a cel and is checked as one
(precision over recall: skipping a real cel hides its mistakes). Read-only.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from animecheck import config
from animecheck.schemas import CutMeta, Palette, SkippedLayer

KINDS = ("cel", "background", "cg", "textured", "crowd")


@dataclass(frozen=True)
class Measure:
    coverage: float  # opaque share of the frame
    flat_share: float  # share of opaque pixels equal to all four neighbours
    distinct_interior: int  # distinct colours among those flat pixels
    distinct_all: int  # distinct colours among all opaque pixels
    palette_near: float  # share of opaque pixels within MATERIAL_NEAR_LEVELS of some colour of the colour model
    roughness: float  # mean step (levels) between neighbouring opaque pixels that differ by a small amount: grain is several levels, a ramp about one


def _palette_rgbs(palette: Palette) -> np.ndarray:
    cols = [palette.line_color, *palette.line_colors]
    for part in palette.parts:
        cols += [c for c in (part.normal, part.shadow, part.shadow2, part.highlight) if c is not None]
    return np.array(sorted(set(cols)), np.int16).reshape(-1, 3)


def measure(img: np.ndarray, palette_rgbs: np.ndarray) -> Measure | None:
    """Measurements of one (H, W, 4) drawing, taken on a copy decimated by two. None when almost nothing is opaque."""
    small = img[::2, ::2]
    opaque = small[..., 3] >= 250
    n = int(opaque.sum())
    if n < config.MATERIAL_MIN_OPAQUE_PX:
        return None
    rgb = small[..., :3].astype(np.int16)
    same = np.ones(opaque.shape, bool)
    same[1:, :] &= (rgb[1:] == rgb[:-1]).all(axis=2)
    same[:-1, :] &= (rgb[:-1] == rgb[1:]).all(axis=2)
    same[:, 1:] &= (rgb[:, 1:] == rgb[:, :-1]).all(axis=2)
    same[:, :-1] &= (rgb[:, :-1] == rgb[:, 1:]).all(axis=2)
    same[0, :] = same[-1, :] = same[:, 0] = same[:, -1] = False
    flat = same & opaque
    packed = (small[..., 0].astype(np.uint32) << 16) | (small[..., 1].astype(np.uint32) << 8) | small[..., 2].astype(np.uint32)
    sample = rgb[opaque][:: max(1, n // 6000)]
    near = 0.0
    if len(palette_rgbs) and len(sample):
        diff = np.abs(sample[:, None, :] - palette_rgbs[None, :, :]).max(axis=2).min(axis=1)
        near = float((diff <= config.MATERIAL_NEAR_LEVELS).mean())
    step = np.abs(rgb[:, 1:] - rgb[:, :-1]).max(axis=2)
    pair = opaque[:, 1:] & opaque[:, :-1] & (step > 0) & (step <= config.MATERIAL_GRAIN_MAX_STEP)
    rough = float(step[pair].mean()) if pair.any() else 0.0
    return Measure(
        roughness=rough, coverage=n / opaque.size, flat_share=float(flat.sum()) / n,
        distinct_interior=int(len(np.unique(packed[flat]))), distinct_all=int(len(np.unique(packed[opaque]))), palette_near=near,
    )


def crowd_size(line: np.ndarray) -> int:
    """How many separate pieces of line art of figure size the drawing has (a cel has a handful, a crowd dozens)."""
    mask = (line[::2, ::2, 3] > config.LINE_ALPHA_MIN).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((3, 3), np.uint8)), connectivity=8)
    h = mask.shape[0]
    sizes = [int(stats[i, cv2.CC_STAT_HEIGHT]) for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= config.CROWD_MIN_PIECE_PX]
    return sum(1 for s in sizes if s <= config.CROWD_MAX_HEIGHT_FRACTION * h)


def kind_of(m: Measure | None, pieces: int = 0) -> str:
    """The kind of a layer from its measurements."""
    if m is not None:
        foreign = m.palette_near < config.MATERIAL_FOREIGN_NEAR  # painted mostly in colours the colour model does not have
        if foreign and m.coverage >= config.MATERIAL_BACKGROUND_COVERAGE:
            return "background"  # a full-frame picture is not a cel, flat or not
        if foreign and m.flat_share < config.MATERIAL_CG_FLAT_SHARE and m.distinct_all >= config.MATERIAL_SHADED_COLOURS:
            return "cg"  # shaded, not flat: a cel painted wrongly would still be flat and is the colour check's to flag
        if m.flat_share < config.MATERIAL_TEXTURE_FLAT_SHARE and m.palette_near >= config.MATERIAL_TEXTURE_NEAR and m.roughness >= config.MATERIAL_GRAIN_MIN_STEP:
            return "textured"  # the colour model's colours with grain on them (a smooth gradient has no grain)
    if pieces >= config.CROWD_MIN_PIECES:
        return "crowd"
    return "cel"


def classify_layers(root: Path, meta: CutMeta, palette: Palette, files: dict[str, dict[str, dict[str, Path]]], skip: set[str]) -> dict[str, str]:
    """The kind of every cel layer of a cut that is not already on the not-checked list. Reads at most two paint drawings and one line drawing
    per layer. A layer with no paint file is a cel (nothing to judge)."""
    pal = _palette_rgbs(palette)
    out: dict[str, str] = {}
    for layer in meta.layers:
        if layer in skip:
            continue
        paints = files.get("paint", {}).get(layer, {})
        if not paints:
            continue
        names = sorted(paints)
        picks = [names[len(names) // 2]] + ([names[0]] if len(names) > 1 else [])
        kinds = []
        for d in picks:
            m = measure(_read(paints[d], meta), pal)
            kinds.append(kind_of(m))  # (a crowd is judged below from the line art)
        kind = kinds[0] if len(set(kinds)) == 1 else "cel"  # the drawings must agree
        if kind == "cel":
            lines = files.get("line", {}).get(layer, {})
            if lines:
                d = sorted(lines)[len(lines) // 2]
                if crowd_size(_read(lines[d], meta)) >= config.CROWD_MIN_PIECES:
                    kind = "crowd"
        if kind != "cel":
            out[layer] = kind
    return out


def _read(path: Path, meta: CutMeta) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"))


def skipped_note(layer: str, name: str, kind: str) -> SkippedLayer:
    """The 未検査レイヤー entry of a layer judged not to be a cel."""
    ja = {"background": "背景動画（画面全体を覆い、色指定にない色が多数）", "cg": "3DCG（滑らかな陰影で色指定にない色が多数）"}[kind]
    en = {"background": "background animation (covers the frame, many colours outside the colour model)",
          "cg": "3D CG (smooth shading, many colours outside the colour model)"}[kind]
    return SkippedLayer(
        layer=layer, name=name, pattern=kind, source="auto",
        reason_ja=f"レイヤー「{name}」は{ja}と判定したため、セルとしては検査しません",
        reason_en=f"Layer '{name}' looks like {en}, so it is not checked as a cel",
    )
