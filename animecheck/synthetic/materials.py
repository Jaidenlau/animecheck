"""Hard materials for the synthetic generator (SPEC 7.21): textured cels, background animation, 3D CG layers.

These are post-processing steps on a finished clean cut, so every other preset stays byte-for-byte what it was. They add what
a cel checker meets in real deliveries and a clean flat cel never has:

* ``textured``       brush and pencil texture: the flat paint carries a few levels of grain and soft mottling, the line art a
                     pencil's uneven alpha with graphite speckle near the strokes;
* ``bg_animation``   a background animation layer (背景動画, layer ``D``): a full-frame painterly picture, new on every drawing, panning;
* ``cg_mixed``       a 3D CG layer (layer ``F``): smooth-shaded solids with no outline, moving over transparency.

The extra layers get letters with no studio name, so only their pixels can tell what they are. Nothing here is a model of the real
thing, only the property each real thing has that makes cel checks unreliable. Deterministic from the seed.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

BG_LAYER = "D"
CG_LAYER = "F"


def _read(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGBA")).copy()


def _write(arr: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, "RGBA").save(path, compress_level=3)


# ------------------------------------------------------------------ textured

def apply_texture(out: Path, seed: int) -> None:
    """Grain on the flat paint (brush), uneven alpha and speckle on the line art (pencil). Edits the cut in ``out`` in place."""
    rng = np.random.default_rng([seed, 4242])
    for plane in ("paint", "shadow"):
        for path in sorted((out / plane).glob("*.png")) if (out / plane).is_dir() else []:
            img = _read(path)
            h, w = img.shape[:2]
            grain = rng.normal(0, 1, (h, w)).astype(np.float32)
            fine = cv2.GaussianBlur(grain, (0, 0), 0.8)
            mottle = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 14.0)
            delta = 7.0 * fine / max(float(fine.std()), 1e-6) + 5.0 * mottle / max(float(mottle.std()), 1e-6)
            on = img[..., 3] > 0
            for c in range(3):
                img[..., c] = np.where(on, np.clip(img[..., c].astype(np.float32) + delta, 0, 255), img[..., c]).astype(np.uint8)
            _write(img, path)
    for path in sorted((out / "line").glob("*.png")) if (out / "line").is_dir() else []:
        img = _read(path)
        h, w = img.shape[:2]
        a = img[..., 3].astype(np.float32)
        core = a > 128
        wobble = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 1.2)
        wobble /= max(float(wobble.std()), 1e-6)
        a = np.where(core, np.clip(a - 110.0 * np.abs(wobble) * (a / 255.0), 40, 255), a)  # pencil: the stroke thins and breaks in places
        near = cv2.dilate(core.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool) & ~core
        speckle = near & (rng.random((h, w)) < 0.12)  # graphite grain next to the stroke
        a = np.where(speckle, np.maximum(a, rng.uniform(60, 230, (h, w))), a)
        img[..., 3] = np.clip(a, 0, 255).astype(np.uint8)
        _write(img, path)


# ------------------------------------------------------------------ extra layers

def _frames(out: Path) -> tuple[list[dict[str, str]], list[str]]:
    with (out / "timesheet.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])


def _add_column(out: Path, layer: str, drawing_on_frame: list[int]) -> None:
    rows, header = _frames(out)
    with (out / "timesheet.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow([*header, layer])
        for row, d in zip(rows, drawing_on_frame):
            w.writerow([*[row[h] for h in header], f"{d:04d}"])
    meta = json.loads((out / "cut.json").read_text(encoding="utf-8"))
    meta["layers"] = [*meta["layers"], layer]
    (out / "cut.json").write_text(json.dumps(meta), encoding="utf-8")


def _held(out: Path, hold: int = 2) -> tuple[list[int], int]:
    rows, _ = _frames(out)
    frames = len(rows)
    per = [i // hold + 1 for i in range(frames)]
    return per, per[-1]


def add_background_layer(out: Path, seed: int, width: int, height: int) -> None:
    """Layer ``D``: an opaque, full-frame painterly picture (sky, hills, texture, soft blotches) that pans a little on every drawing."""
    rng = np.random.default_rng([seed, 5151])
    per, count = _held(out)
    pad = 40 * count
    big_w = width + pad
    ys = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    sky = np.stack([120 + 90 * ys, 170 + 60 * ys, 235 - 80 * ys], axis=-1) * np.ones((1, big_w, 1), np.float32)
    blot = cv2.GaussianBlur(rng.normal(0, 1, (height, big_w)).astype(np.float32), (0, 0), 25.0)
    blot = 38 * blot / max(float(blot.std()), 1e-6)
    hills = (np.sin(np.arange(big_w, dtype=np.float32) / 170.0)[None, :] * 0.06 * height + 0.62 * height) < np.arange(height, dtype=np.float32)[:, None]
    ground = np.stack([70 + 30 * ys, 120 + 20 * ys, 60 + 0 * ys], axis=-1) * np.ones((1, big_w, 1), np.float32)
    scene = np.where(hills[..., None], ground, sky) + blot[..., None]
    scene += cv2.GaussianBlur(rng.normal(0, 1, (height, big_w)).astype(np.float32), (0, 0), 0.9)[..., None] * 6.0
    scene = np.clip(scene, 0, 255).astype(np.uint8)
    for d in range(1, count + 1):
        x0 = (d - 1) * 40
        crop = scene[:, x0 : x0 + width]
        _write(np.dstack([crop, np.full((height, width), 255, np.uint8)]), out / "paint" / f"{BG_LAYER}_{d:04d}.png")
    _add_column(out, BG_LAYER, per)


def add_cg_layer(out: Path, seed: int, width: int, height: int) -> None:
    """Layer ``F``: shaded 3D-looking solids (a sphere and a cylinder, Lambert shading with a specular, anti-aliased, no outline)."""
    rng = np.random.default_rng([seed, 6262])
    per, count = _held(out)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    light = np.array([-0.5, -0.6, 0.62], np.float32)
    light /= np.linalg.norm(light)
    base_a = np.array([60, 170, 140], np.float32)
    base_b = np.array([200, 120, 60], np.float32)
    phase = float(rng.uniform(0, 6.28))
    for d in range(1, count + 1):
        t = (d - 1) / count
        img = np.zeros((height, width, 4), np.float32)
        r = height * 0.16
        cx = width * (0.55 + 0.12 * np.sin(6.28 * t + phase))
        cy = height * (0.62 + 0.04 * np.cos(12.56 * t + phase))
        dx, dy = (xx - cx) / r, (yy - cy) / r
        rr = dx * dx + dy * dy
        inside = rr < 1
        nz = np.sqrt(np.clip(1 - rr, 0, 1))
        lam = np.clip(dx * light[0] + dy * light[1] + nz * light[2], 0, 1)
        spec = np.clip(2 * lam * nz - light[2], 0, 1) ** 24
        sphere = (base_a[None, None, :] * (0.25 + 0.75 * lam[..., None])) + 90 * spec[..., None]
        edge = np.clip((1 - np.sqrt(rr)) * r, 0, 1)  # anti-aliased silhouette
        img[inside, :3] = sphere[inside]
        img[..., 3] = np.where(inside, 255 * edge, 0)
        cw = height * 0.10
        cyl_cx = width * (0.30 - 0.05 * np.sin(6.28 * t + phase))
        u = (xx - cyl_cx) / cw
        body = (np.abs(u) < 1) & (yy > height * 0.45) & (yy < height * 0.80)
        nx = u
        nzc = np.sqrt(np.clip(1 - nx * nx, 0, 1))
        lamc = np.clip(nx * light[0] + nzc * light[2], 0, 1)
        cyl = base_b[None, None, :] * (0.25 + 0.75 * lamc[..., None])
        edge_c = np.clip((1 - np.abs(u)) * cw, 0, 1)
        img[body, :3] = cyl[body]
        img[..., 3] = np.where(body, np.maximum(img[..., 3], 255 * edge_c), img[..., 3])
        _write(np.clip(img, 0, 255).astype(np.uint8), out / "paint" / f"{CG_LAYER}_{d:04d}.png")
    _add_column(out, CG_LAYER, per)
