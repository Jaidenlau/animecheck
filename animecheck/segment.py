"""Find the busiest stretch of a clip and cut it out (for the plant-and-catch demo on real footage).

"Busiest" is measured, not guessed: per second of footage, the amount of detail (mean edge strength: lines, faces, crowds, effects) and the amount of
motion (mean frame-to-frame change, with hard cuts left out so a cut does not pass for action). A window of N seconds scores the sum of the two,
each standardised across all windows. Reading only; the cut-out is written as a new file.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel

from animecheck.video.frames import open_writer
from animecheck.video.timecode import timecode

CUT_DIFF = 40.0  # a frame-to-frame change above this (mean grey levels at 160 px) is a cut, not motion


class Window(BaseModel):
    start_frame: int
    end_frame: int  # exclusive
    start_tc: str
    end_tc: str
    detail: float
    motion: float
    score: float


class SegmentInfo(BaseModel):
    fps: float
    frames: int
    best: Window
    others: list[Window]  # the next best, not overlapping the best


def measure(video: str | Path) -> tuple[np.ndarray, np.ndarray, float, int]:
    """Per second: (detail, motion), the frame rate and the frame count."""
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f"動画を開けません / Cannot open the video: {video}")
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 24.0
    detail, motion, prev, n = [], [], None, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(cv2.resize(frame, (160, max(8, round(frame.shape[0] * 160 / frame.shape[1]))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
        detail.append(float(np.hypot(gx, gy).mean()))
        d = 0.0 if prev is None else float(np.abs(g.astype(np.float32) - prev).mean())
        motion.append(0.0 if d > CUT_DIFF else d)
        prev = g.astype(np.float32)
        n += 1
    cap.release()
    b = max(1, round(fps))
    bins = n // b
    if bins == 0:
        raise ValueError("動画が短すぎます / The video is too short")
    return (np.array(detail[: bins * b]).reshape(bins, b).mean(axis=1), np.array(motion[: bins * b]).reshape(bins, b).mean(axis=1), fps, n)


def busiest(video: str | Path, seconds: int = 60) -> SegmentInfo:
    detail, motion, fps, n = measure(video)
    bins = len(detail)
    w = min(seconds, bins)
    starts = np.arange(0, bins - w + 1)
    d = np.array([detail[s : s + w].mean() for s in starts])
    m = np.array([motion[s : s + w].mean() for s in starts])
    z = lambda a: (a - a.mean()) / (a.std() or 1.0)  # noqa: E731
    score = z(d) + z(m)
    b = max(1, round(fps))

    def window(s: int) -> Window:
        f0, f1 = s * b, min(n, (s + w) * b)
        return Window(start_frame=f0, end_frame=f1, start_tc=timecode(f0, fps), end_tc=timecode(f1, fps), detail=float(d[s]), motion=float(m[s]), score=float(score[s]))

    order = list(np.argsort(-score))
    best = int(order[0])
    others, taken = [], [best]
    for s in order[1:]:
        if all(abs(int(s) - t) >= w for t in taken) and len(others) < 2:
            others.append(window(int(s)))
            taken.append(int(s))
    return SegmentInfo(fps=fps, frames=n, best=window(best), others=others)


def write_segment(video: str | Path, start_frame: int, end_frame: int, out: str | Path) -> Path:
    """Cut frames [start_frame, end_frame) into a new file at the original size and frame rate."""
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"{out} already exists; refusing to overwrite")
    cap = cv2.VideoCapture(str(video))
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 24.0
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
    out.parent.mkdir(parents=True, exist_ok=True)
    writer = open_writer(out, fps, (w, h))
    try:
        for _ in range(start_frame, end_frame):
            ok, f = cap.read()
            if not ok:
                break
            writer.write(f)
    finally:
        writer.release()
        cap.release()
    return out
