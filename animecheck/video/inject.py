"""Video error injector (SPEC 15.9): plants known mistakes in a clean clip and writes the answer key next to it.

Errors sit on whole pictures (a drawing held for one to three frames), at least 12 frames apart and never on the first two or last two
pictures of a shot. The source clip is only read; the damaged copy is a new file.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

from animecheck.video.clip import Clip
from animecheck.video.frames import open_writer
from animecheck.video.schemas import VideoCode

CODES: tuple[str, ...] = ("COLOR_POP", "ELEMENT_DROP", "JITTER", "FRAME_DUP_DROP", "BLANK_FRAME")
MIN_GAP = 12


class VideoTruthError(BaseModel):
    code: VideoCode
    frames: list[int]  # frames of the damaged clip that carry the error
    bbox: tuple[int, int, int, int] | None = None  # x, y, w, h in file pixels
    note: str = ""


class VideoTruth(BaseModel):
    source: str
    errors: list[VideoTruthError] = Field(default_factory=list)


class VideoInjectionError(ValueError):
    pass


def _hue_shift(roi: np.ndarray, angle: int) -> np.ndarray:
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    hsv[..., 0] = (hsv[..., 0].astype(np.int16) + angle) % 180
    out = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    lab = lambda a: cv2.cvtColor(a.astype(np.float32) / 255.0, cv2.COLOR_BGR2Lab).reshape(-1, 3).mean(axis=0)  # noqa: E731
    return out if float(np.linalg.norm(lab(out) - lab(roi))) > 20 else 255 - roi  # a grey region has no hue to shift: invert it


def _rect(rng: np.random.Generator, w: int, h: int, fw: tuple[float, float], fh: tuple[float, float], margin: float = 0.08) -> tuple[int, int, int, int]:
    rw, rh = int(w * rng.uniform(*fw)), int(h * rng.uniform(*fh))
    x = int(rng.integers(int(w * margin), max(int(w * margin) + 1, w - rw - int(w * margin))))
    y = int(rng.integers(int(h * margin), max(int(h * margin) + 1, h - rh - int(h * margin))))
    return x, y, rw, rh


def _busy_rect(frame: np.ndarray, rng: np.random.Generator) -> tuple[int, int, int, int]:
    """Of a few random rectangles, the one with the most edges (so there is something to drop)."""
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(g, 80, 160)
    best, score = None, -1.0
    for _ in range(40):
        r = _rect(rng, frame.shape[1], frame.shape[0], (0.14, 0.20), (0.18, 0.25))
        x, y, w, h = r
        s = float(edges[y : y + h, x : x + w].mean())
        if s > score:
            best, score = r, s
    assert best is not None
    return best


def _apply(code: str, frames: list[np.ndarray], rng: np.random.Generator, whole: bool) -> tuple[list[np.ndarray], tuple[int, int, int, int] | None, str]:
    h, w = frames[0].shape[:2]
    if code == "COLOR_POP":
        x, y, rw, rh = _rect(rng, w, h, (0.14, 0.22), (0.18, 0.26))
        angle = int(rng.integers(50, 100))  # one shift for the whole picture: the same wrong colour on every frame of it
        out = []
        for f in frames:
            g = f.copy()
            g[y : y + rh, x : x + rw] = _hue_shift(f[y : y + rh, x : x + rw], angle)
            out.append(g)
        return out, (x, y, rw, rh), "region hue-shifted"
    if code == "ELEMENT_DROP":
        x, y, rw, rh = _busy_rect(frames[0], rng)
        out = []
        for f in frames:
            mask = np.zeros(f.shape[:2], np.uint8)
            mask[y : y + rh, x : x + rw] = 255
            out.append(cv2.inpaint(f, mask, 7, cv2.INPAINT_TELEA))
        return out, (x, y, rw, rh), "region filled from its surroundings"
    if code == "JITTER":
        mag = int(w * rng.uniform(0.03, 0.05))
        ang = float(rng.uniform(0, 2 * np.pi))
        dx, dy = round(mag * np.cos(ang)), round(mag * np.sin(ang))
        out = []
        if whole:
            m = np.float32([[1, 0, dx], [0, 1, dy]])
            return [cv2.warpAffine(f, m, (w, h), borderMode=cv2.BORDER_REPLICATE) for f in frames], None, f"whole frame moved ({dx},{dy}) px"
        rw, rh = int(w * rng.uniform(0.28, 0.4)), int(h * rng.uniform(0.35, 0.5))
        x = int(rng.integers(abs(dx) + 4, max(abs(dx) + 5, w - rw - abs(dx) - 4)))
        y = int(rng.integers(abs(dy) + 4, max(abs(dy) + 5, h - rh - abs(dy) - 4)))
        for f in frames:
            g = f.copy()
            g[y : y + rh, x : x + rw] = f[y - dy : y - dy + rh, x - dx : x - dx + rw]
            out.append(g)
        return out, (x, y, rw, rh), f"region moved ({dx},{dy}) px"
    if code == "BLANK_FRAME":
        colour = (0, 0, 0) if rng.random() < 0.6 else tuple(int(v) for v in rng.integers(60, 200, 3))
        return [np.full_like(f, colour) for f in frames], None, "black frame" if colour == (0, 0, 0) else f"flat colour {colour}"
    raise ValueError(code)


def _plan(clip: Clip, errors: int, rng: np.random.Generator) -> list[dict]:  # type: ignore[type-arg]
    """Pictures to damage: {code, shot, first, last, mode, variant}."""
    shots = []
    for shot in clip.shots:
        pics = clip.pictures(shot)
        if len(pics) < 8:
            continue
        lengths = [len(p.frames) for p in pics[1:-1]]
        mode, count = Counter(lengths).most_common(1)[0]
        if count < 0.8 * len(lengths):
            continue
        shots.append((shot, pics, mode))
    if not shots:
        raise VideoInjectionError("no shot has a regular enough cadence to plant errors in / ショットのコマ打ちが不規則で、エラーを入れられません")
    codes = [CODES[i % len(CODES)] for i in range(errors)]
    rng.shuffle(codes)  # type: ignore[arg-type]
    plan: list[dict] = []  # type: ignore[type-arg]
    taken: list[int] = []
    variants = {"FRAME_DUP_DROP": 0, "JITTER": 0}
    for code in codes:
        for _ in range(400):
            shot, pics, mode = shots[int(rng.integers(len(shots)))]
            k = int(rng.integers(2, len(pics) - 2))
            pic = pics[k]
            if len(pic.frames) != mode or any(abs(pic.first - t) < MIN_GAP for t in taken):
                continue
            taken.append(pic.first)
            plan.append(dict(code=code, first=pic.first, last=pic.last, mode=mode, variant=variants.get(code, 0)))
            if code in variants:
                variants[code] += 1
            break
        else:
            raise VideoInjectionError(f"could not place {code} error {len(plan) + 1} (the clip is too short or too irregular)")
    return sorted(plan, key=lambda p: p["first"])


def inject_video(src: str | Path, out: str | Path, errors: int = 20, seed: int = 7, codec: str | None = None) -> VideoTruth:
    """Write a damaged copy of ``src`` to ``out`` and ``out``.truth.json; the source is only read."""
    src_p, out_p = Path(src), Path(out)
    if out_p.exists():
        raise FileExistsError(f"{out_p} already exists; refusing to overwrite")
    rng = np.random.default_rng(seed)
    with Clip(src_p) as clip:
        plan = _plan(clip, errors, rng)
        info = clip.info
    by_first = {p["first"]: p for p in plan}
    cap = cv2.VideoCapture(str(src_p))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    writer = open_writer(out_p, info.fps, (info.width, info.height), codec)
    truth = VideoTruth(source=src_p.name)
    written = 0

    def read_picture(first: int, last: int) -> list[np.ndarray]:
        frames = []
        for _ in range(first, last + 1):
            ok, f = cap.read()
            if not ok:
                raise RuntimeError("the clip ended early while injecting")
            frames.append(f)
        return frames

    i = 0
    try:
        while i < info.frame_count:
            p = by_first.get(i)
            if p is None:
                ok, f = cap.read()
                if not ok:
                    break
                writer.write(f)
                written += 1
                i += 1
                continue
            frames = read_picture(p["first"], p["last"])
            code, note, box = p["code"], "", None
            if code == "FRAME_DUP_DROP":
                if p["variant"] % 2 == 0:  # a frame held one frame too long
                    frames = frames + [frames[-1]]
                    note, indices = "duplicated frame", list(range(written, written + len(frames)))
                else:  # a frame removed
                    if p["mode"] == 1:
                        note, indices = "skipped frame", [written]  # the frame after the gap
                        frames = []
                    else:
                        frames = frames[:-1]
                        note, indices = "dropped frame", list(range(written, written + len(frames)))
            else:
                n = min(len(frames), 2) if code == "BLANK_FRAME" else len(frames)
                done, box, note = _apply(code, frames[:n], rng, whole=(code == "JITTER" and p["variant"] % 2 == 1))
                frames = done + frames[n:]
                indices = list(range(written, written + n))
            for f in frames:
                writer.write(f)
            written += len(frames)
            truth.errors.append(VideoTruthError(code=code, frames=indices, bbox=box, note=note))
            i = p["last"] + 1
    finally:
        cap.release()
        writer.release()
    out_p.with_name(out_p.name + ".truth.json").write_text(json.dumps(truth.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    return truth
