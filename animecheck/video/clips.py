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


# -- intentional effects, transitions, overlays, holds, telecine (SPEC 15.5): synthetic versions for the clean test ---------------------
EXTRAS_KEY = "extras.json"


def _flash(f: np.ndarray, gain: int = 90) -> np.ndarray:
    return np.clip(f.astype(np.int16) + gain, 0, 255).astype(np.uint8)


def _smear(f: np.ndarray) -> np.ndarray:
    k = max(9, f.shape[1] // 20) | 1
    return cv2.blur(f, (k, 1))


def _sparkles(f: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    g = f.copy()
    h, w = f.shape[:2]
    for _ in range(14):
        cv2.circle(g, (int(rng.integers(w // 8, w - w // 8)), int(rng.integers(h // 8, h - h // 8))), max(2, w // 160), (255, 255, 255), -1)
    return g


def _lightning(f: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    g = _flash(f, 45)
    h, w = f.shape[:2]
    pts, x = [], int(rng.integers(w // 4, 3 * w // 4))
    for y in range(0, h, max(4, h // 12)):
        pts.append((x, y))
        x += int(rng.integers(-w // 14, w // 14))
    cv2.polylines(g, [np.array(pts, np.int32)], False, (255, 255, 255), max(2, w // 160))
    return g


def _burn_overlays(frames: list[np.ndarray]) -> None:
    """A subtitle line along the bottom and a corner logo, on every frame, always at the same place."""
    for f in frames:
        h, w = f.shape[:2]
        cv2.putText(f, "This long battle may finally end tonight.", (w // 8, h - h // 14), cv2.FONT_HERSHEY_DUPLEX, max(0.5, w / 900), (0, 0, 0), max(3, w // 200) + 2, cv2.LINE_AA)
        cv2.putText(f, "This long battle may finally end tonight.", (w // 8, h - h // 14), cv2.FONT_HERSHEY_DUPLEX, max(0.5, w / 900), (255, 255, 255), max(1, w // 300), cv2.LINE_AA)
        x0, y0 = w - w // 6, h // 14
        cv2.rectangle(f, (x0, y0), (x0 + w // 8, y0 + h // 8), (30, 30, 200), -1)
        cv2.putText(f, "ABC", (x0 + w // 70, y0 + h // 11), cv2.FONT_HERSHEY_DUPLEX, max(0.5, w / 700), (255, 255, 255), max(1, w // 300), cv2.LINE_AA)


def apply_extras(shots: list[list[np.ndarray]], rng: np.random.Generator) -> tuple[list[np.ndarray], dict[str, list[int]]]:
    """Joins the shots, planting every kind of intentional effect. Returns the frames and ``{kind: [first frames]}``.

    Per shot (positions are fractions of the shot, so any clip length works): shot 0 gets a flash (2 frames), an impact frame, lightning, a
    strobe (4 frames) and sparkles; shot 1 a smear frame, a camera shake (6 frames) and a deliberate hold (12 frames); the boundary between
    shots 0 and 1 is a crossfade of 8 frames, the one between 1 and 2 a fade through black of 8 frames. Every frame carries the subtitle and logo.
    """
    marks: dict[str, list[int]] = {k: [] for k in ("flash", "impact", "lightning", "strobe", "sparkle", "smear", "shake", "hold", "crossfade", "fade")}
    shots = [[f.copy() for f in s] for s in shots]  # never touch the caller's frames
    for s in shots:
        _burn_overlays(s)
    offsets = np.cumsum([0] + [len(s) for s in shots])
    a = shots[0]
    n = len(a)
    for kind, pos in (("flash", 0.20), ("impact", 0.32), ("lightning", 0.44), ("strobe", 0.56), ("sparkle", 0.70)):
        i = int(n * pos)
        if kind == "flash":
            a[i], a[i + 1] = _flash(a[i]), _flash(a[i + 1])
        elif kind == "impact":
            a[i] = 255 - a[i]
        elif kind == "lightning":
            a[i] = _lightning(a[i], rng)
        elif kind == "strobe":
            for j in range(4):
                a[i + j] = _flash(a[i + j], 80) if j % 2 == 0 else np.clip(a[i + j].astype(np.int16) - 70, 0, 255).astype(np.uint8)
        else:
            for j in range(3):
                a[i + j] = _sparkles(a[i + j], rng)
        marks[kind].append(int(offsets[0] + i))
    b = shots[1]
    nb = len(b)
    i = int(nb * 0.25)
    b[i] = _smear(b[i])
    marks["smear"].append(int(offsets[1] + i))
    i = int(nb * 0.45)
    h, w = b[i].shape[:2]
    for j in range(6):
        m = np.float32([[1, 0, (w // 40) * (1 if j % 2 == 0 else -1)], [0, 1, (h // 40) * (1 if j % 2 == 0 else -1)]])
        b[i + j] = cv2.warpAffine(b[i + j], m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    marks["shake"].append(int(offsets[1] + i))
    i = int(nb * 0.65)
    for j in range(1, 12):
        b[i + j] = b[i].copy()
    marks["hold"].append(int(offsets[1] + i))
    k = 8
    for s_idx, kind in ((0, "crossfade"), (1, "fade")):
        if s_idx + 1 >= len(shots):
            break
        src, dst = shots[s_idx], shots[s_idx + 1]
        marks[kind].append(int(offsets[s_idx + 1]) - k)
        for j in range(k):
            t = (j + 1) / (k + 1)
            end = src[-k + j].astype(np.float32)
            if kind == "crossfade":
                src[-k + j] = np.clip(end * (1 - t) + dst[j].astype(np.float32) * t, 0, 255).astype(np.uint8)
            else:  # fade out through black, then the next shot fades in over its first frames
                src[-k + j] = (end * (1 - t)).astype(np.uint8)
                dst[j] = (dst[j].astype(np.float32) * t).astype(np.uint8)
    return [f for s in shots for f in s], marks


def telecine(frames: list[np.ndarray]) -> list[np.ndarray]:
    """3:2 pulldown on a frame basis: four film frames A B C D become five video frames A B C C D (one repeat, fixed phase). Meant for 29.97 fps."""
    out: list[np.ndarray] = []
    for i in range(0, len(frames) - 3, 4):
        a, b, c, d = frames[i : i + 4]
        out += [a, b, c, c, d]
    return out


def make_extras_clip(out_path: str | Path, seed: int = 1, size: tuple[int, int] = (480, 270), fps: float = 24.0, seconds_per_shot: float = 5.0) -> Path:
    """A clean synthetic clip that carries every intentional effect, both transitions, burned-in overlays and a deliberate hold (nothing in it is an error)."""
    out = Path(out_path)
    if out.exists():
        raise FileExistsError(f"{out} already exists; refusing to overwrite")
    out.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    tmp = Path(tempfile.mkdtemp(prefix="animecheck_clip_"))
    try:
        shots = [render_shot(seed * 100 + s, int(seconds_per_shot * fps), 2 if s != 1 else 1, CAMERAS[s % len(CAMERAS)], size, tmp) for s in range(3)]
        frames, marks = apply_extras(shots, rng)
        writer = open_writer(out, fps, size, None)
        for f in frames:
            writer.write(f)
        writer.release()
        import json as _json

        out.with_name(out.name + ".extras.json").write_text(_json.dumps(marks), encoding="utf-8")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out
