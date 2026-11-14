"""Subtle, realistic video mistakes for the plant-and-catch demo on real footage (SPEC 15.9, profile "subtle").

Five kinds, each lasting one to three frames and spread evenly over the clip: a small wrong-colour region, a tiny unpainted gap (a short piece of a
line or edge painted over with its surroundings), a few pixels of dust, a small highlight or accessory missing, a 1 to 3 px shift of part of the
picture for one frame. They are deliberately small: most are below what the video checks are built to flag (SPEC 15.4 asks for regions of 1.5% of the
frame and a shift of about 1.6% of its width), and the demo reports that honestly. Truth codes: small colour and dust are COLOR_POP, a gap or a missing
element is ELEMENT_DROP, a shift is JITTER (the nearest video check for each). The source is only read.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from animecheck.video.clip import Clip
from animecheck.video.context import find_transitions, thumbs
from animecheck.video.frames import open_writer
from animecheck.video.inject import VideoInjectionError, VideoTruth, VideoTruthError

KINDS = ("small_color", "tiny_gap", "dust", "missing_small", "shift_small")
CODE_OF = {"small_color": "COLOR_POP", "tiny_gap": "ELEMENT_DROP", "dust": "COLOR_POP", "missing_small": "ELEMENT_DROP", "shift_small": "JITTER"}
MIN_GAP = 12


def _busy_point(frame: np.ndarray, rng: np.random.Generator, margin: int) -> tuple[int, int]:
    """A point on a detailed spot (strong edges), away from the border: that is where a real mistake would show."""
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(g, 80, 160).astype(np.float32)
    h, w = g.shape
    margin = max(14, min(margin, min(w, h) // 4))  # a small frame has no room for a big margin
    best, score = (w // 2, h // 2), -1.0
    for _ in range(60):
        x, y = int(rng.integers(margin, w - margin)), int(rng.integers(margin, h - margin))
        s = float(edges[y - 12 : y + 12, x - 12 : x + 12].mean())
        if s > score:
            best, score = (x, y), s
    return best


def _fit(x: int, y: int, rw: int, rh: int, w: int, h: int) -> tuple[int, int, int, int]:
    """The box moved inside the frame (and shrunk if the frame is smaller than it)."""
    rw, rh = min(rw, w - 8), min(rh, h - 8)
    return min(max(x, 4), w - rw - 4), min(max(y, 4), h - rh - 4), rw, rh


def _apply(kind: str, frames: list[np.ndarray], rng: np.random.Generator) -> tuple[list[np.ndarray], tuple[int, int, int, int], str]:
    h, w = frames[0].shape[:2]
    cx, cy = _busy_point(frames[0], rng, margin=max(60, w // 12))
    if kind == "small_color":
        rw, rh = max(6, int(w * rng.uniform(0.02, 0.035))), max(6, int(h * rng.uniform(0.03, 0.05)))
        x, y, rw, rh = _fit(cx - rw // 2, cy - rh // 2, rw, rh, w, h)
        angle = int(rng.integers(35, 75))
        out = []
        for f in frames:
            g = f.copy()
            hsv = cv2.cvtColor(g[y : y + rh, x : x + rw], cv2.COLOR_BGR2HSV)
            hsv[..., 0] = (hsv[..., 0].astype(np.int16) + angle) % 180
            g[y : y + rh, x : x + rw] = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
            out.append(g)
        return out, (x, y, rw, rh), f"small wrong colour {rw}x{rh} px"
    if kind == "tiny_gap":
        length, thick = int(rng.integers(24, 61)), int(rng.integers(3, 7))
        x, y, length, thick = _fit(cx - length // 2, cy - thick // 2, length, thick, w, h)
        y = max(y, 8)
        out = []
        for f in frames:
            g = f.copy()
            ring = np.concatenate([f[max(0, y - 6) : y - 1, x : x + length].reshape(-1, 3), f[y + thick + 1 : y + thick + 6, x : x + length].reshape(-1, 3)])
            g[y : y + thick, x : x + length] = np.median(ring, axis=0).astype(np.uint8)
            out.append(g)
        return out, (x, y, length, thick), f"tiny gap {length}x{thick} px"
    if kind == "dust":
        n = int(rng.integers(3, 7))
        pts = [(min(max(cx + int(rng.integers(-60, 61)), 6), w - 7), min(max(cy + int(rng.integers(-40, 41)), 6), h - 7), int(rng.integers(1, 3)), int(rng.integers(0, 2))) for _ in range(n)]
        out = []
        for f in frames:
            g = f.copy()
            for px, py, r, light in pts:
                cv2.circle(g, (px, py), r, (235, 235, 235) if light else (25, 25, 25), -1)
            out.append(g)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return out, (min(xs) - 3, min(ys) - 3, max(xs) - min(xs) + 7, max(ys) - min(ys) + 7), f"{n} specks of dust, 2-4 px"
    if kind == "missing_small":
        side = int(rng.integers(28, 61))
        x, y, side, _ = _fit(cx - side // 2, cy - side // 2, side, side, w, h)
        out = []
        for f in frames:
            mask = np.zeros(f.shape[:2], np.uint8)
            mask[y : y + side, x : x + side] = 255
            out.append(cv2.inpaint(f, mask, 5, cv2.INPAINT_TELEA))
        return out, (x, y, side, side), f"small element missing {side}x{side} px"
    if kind == "shift_small":
        dx, dy = int(rng.integers(-3, 4)), int(rng.integers(-3, 4))
        if dx == 0 and dy == 0:
            dx = 2
        rw, rh = int(w * 0.2), int(h * 0.25)
        x, y, rw, rh = _fit(cx - rw // 2, cy - rh // 2, rw, rh, w, h)
        out = []
        for f in frames:
            g = f.copy()
            g[y : y + rh, x : x + rw] = f[y - dy : y - dy + rh, x - dx : x - dx + rw]
            out.append(g)
        return out, (x, y, rw, rh), f"part of the picture shifted ({dx},{dy}) px"
    raise ValueError(kind)


def inject_subtle(src: str | Path, out: str | Path, errors: int = 10, seed: int = 7, codec: str | None = None) -> VideoTruth:
    src_p, out_p = Path(src), Path(out)
    if out_p.exists():
        raise FileExistsError(f"{out_p} already exists; refusing to overwrite")
    rng = np.random.default_rng(seed)
    with Clip(src_p) as clip:
        info = clip.info
        trans = find_transitions(thumbs(clip))
        shot_of = [clip.shot_of(i) for i in range(clip.count)]
    plan: list[tuple[str, int, int]] = []
    kinds = [KINDS[i % len(KINDS)] for i in range(errors)]
    rng.shuffle(kinds)  # type: ignore[arg-type]
    slot = info.frame_count / errors
    taken: list[int] = []
    for i, kind in enumerate(kinds):
        k = 1 if kind == "shift_small" else int(rng.integers(1, 4 if kind != "missing_small" else 3))
        for _ in range(200):
            f = int((i + rng.uniform(0.15, 0.85)) * slot)
            f0, f1 = f, f + k
            if f0 < 3 or f1 + 3 >= info.frame_count or len({shot_of[j] for j in range(f0 - 3, f1 + 3)}) != 1 or trans[f0 - 1 : f1 + 1].any():
                continue
            if any(abs(f0 - t) < MIN_GAP for t in taken):
                continue
            taken.append(f0)
            plan.append((kind, f0, k))
            break
        else:
            raise VideoInjectionError(f"could not place mistake {i + 1} ({kind}); the clip is too short or too full of cuts and fades")
    by_first = {f0: (kind, k) for kind, f0, k in plan}
    cap = cv2.VideoCapture(str(src_p))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    writer = open_writer(out_p, info.fps, (info.width, info.height), codec)
    truth = VideoTruth(source=src_p.name)
    try:
        i = 0
        while i < info.frame_count:
            if i in by_first:
                kind, k = by_first[i]
                frames = []
                for _ in range(k):
                    ok, f = cap.read()
                    if not ok:
                        raise RuntimeError("the clip ended early while planting")
                    frames.append(f)
                done, box, note = _apply(kind, frames, rng)
                for f in done:
                    writer.write(f)
                truth.errors.append(VideoTruthError(code=CODE_OF[kind], frames=list(range(i, i + k)), bbox=box, note=f"{kind}: {note}"))  # type: ignore[arg-type]
                i += k
                continue
            ok, f = cap.read()
            if not ok:
                break
            writer.write(f)
            i += 1
    finally:
        cap.release()
        writer.release()
    out_p.with_name(out_p.name + ".truth.json").write_text(json.dumps(truth.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    return truth
