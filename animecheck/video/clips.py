"""Synthetic test footage (SPEC 15.6): clean clips made from the production cel generator, so the video checks have something honest to
run on when no real footage is at hand. Nothing here is copied from any film: a procedural background, a generated character, a camera path.

A clip has three shots with different characters and backgrounds. Each shot has one cadence (on ones, twos or threes) and its own camera
move (pan, still, diagonal pan). The character is composited over the background and the camera crops the whole scene, so the picture
changes the way finished footage does.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from animecheck.io.cut_folder import load_cut, read_rgba
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.video.frames import open_writer

PLANES = ("paint", "shadow", "shadow2", "highlight", "line")
CAMERAS = ("pan_right", "still", "pan_diagonal")


def _background(rng: np.random.Generator, w: int, h: int) -> np.ndarray:
    """A textured scene: a sky gradient, soft buildings and a ground with fine texture, so optical flow has something to follow."""
    top, bottom = rng.integers(60, 230, 3), rng.integers(60, 230, 3)
    ramp = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    img = (top * (1 - ramp) + bottom * ramp) * np.ones((h, w, 3), np.float32)
    for _ in range(int(w / 60)):
        bw, bh = int(rng.integers(40, 140)), int(rng.integers(h // 5, h // 2))
        x = int(rng.integers(0, max(1, w - bw)))
        img[h - bh - h // 6 : h - h // 6, x : x + bw] = rng.integers(40, 200, 3)
        for wy in range(h - bh - h // 6 + 8, h - h // 6 - 8, 22):  # windows: edges to track
            for wx in range(x + 8, x + bw - 14, 20):
                img[wy : wy + 10, wx : wx + 10] = np.clip(img[wy, wx] + 70, 0, 255)
    img[h - h // 6 :] = rng.integers(40, 160, 3)
    noise = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 1.2) * 22
    img += noise[..., None]
    return np.clip(img, 0, 255).astype(np.uint8)  # RGB


def _camera(kind: str, n: int, margin: int, speed: float) -> list[tuple[float, float]]:
    out = []
    for i in range(n):
        t = i / max(1, n - 1)
        if kind == "pan_right":
            out.append((margin * t, margin / 2))
        elif kind == "pan_diagonal":
            out.append((margin * (1 - t), margin * (1 - t)))
        else:
            out.append((margin / 2, margin / 2))
    return out


def _composite(cut, layer: str, drawing: str, size: tuple[int, int]) -> np.ndarray:  # type: ignore[no-untyped-def]
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    for plane in PLANES:
        p = cut.path_for(plane, layer, drawing)
        if p is not None:
            canvas.alpha_composite(Image.fromarray(read_rgba(p), "RGBA").crop((0, 0, *size)))
    return np.asarray(canvas)


def render_shot(seed: int, frames: int, cadence: int, camera: str, size: tuple[int, int], tmp: Path) -> list[np.ndarray]:
    """BGR frames of one shot."""
    w, h = size
    rng = np.random.default_rng(seed)
    cut_dir = generate_cut(tmp / f"cut_{seed}", GenerateParams(seed=seed, width=w, height=h, presets=["production"], frames=24, characters=1, cut_id=f"clip{seed}"))
    cut = load_cut(cut_dir)
    layer = cut.timesheet.layers[0]
    drawings = cut.timesheet.drawings(layer)
    figure = {d: _composite(cut, layer, d, (w, h)) for d in drawings}
    margin = max(24, w // 4)
    scene_bg = _background(rng, w + margin, h + margin)
    path = _camera(camera, frames, margin, 1.0)
    out = []
    for i in range(frames):
        d = drawings[(i // cadence) % len(drawings)]
        scene = scene_bg.copy().astype(np.float32)
        fig = figure[d].astype(np.float32)
        a = fig[..., 3:4] / 255.0
        ox, oy = margin // 2, margin // 2
        scene[oy : oy + h, ox : ox + w] = scene[oy : oy + h, ox : ox + w] * (1 - a) + fig[..., :3] * a
        cx, cy = path[i]
        m = np.float32([[1, 0, -cx], [0, 1, -cy]])
        crop = cv2.warpAffine(np.clip(scene, 0, 255).astype(np.uint8), m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        out.append(cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
    return out


def make_clip(out_path: str | Path, seed: int = 1, shots: int = 3, seconds_per_shot: float = 6.0, size: tuple[int, int] = (960, 540), fps: float = 24.0,
              codec: str | None = None, cadences: tuple[int, ...] | None = None) -> Path:
    """Write a clean synthetic clip. Cadence and camera move of each shot follow from the seed unless ``cadences`` is given."""
    out = Path(out_path)
    if out.exists():
        raise FileExistsError(f"{out} already exists; refusing to overwrite")
    out.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    tmp = Path(tempfile.mkdtemp(prefix="animecheck_clip_"))
    try:
        writer = open_writer(out, fps, size, codec)
        for s in range(shots):
            cadence = cadences[s % len(cadences)] if cadences else int(rng.choice([1, 2, 2, 3]))
            camera = CAMERAS[s % len(CAMERAS)]
            for frame in render_shot(seed * 100 + s, int(seconds_per_shot * fps), cadence, camera, size, tmp):
                writer.write(frame)
        writer.release()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out
