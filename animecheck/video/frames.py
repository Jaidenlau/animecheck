"""Reading frames back out of a clip for the player and writing clips (SPEC 15.7). Only ever opens the source for reading."""

from __future__ import annotations

import threading
from pathlib import Path

import cv2
import numpy as np

CODEC_ORDER: tuple[str, ...] = ("avc1", "mp4v")  # H.264 where OpenCV has an encoder for it (macOS), else MPEG-4 part 2 (every build)
_lock = threading.Lock()


def open_writer(path: str | Path, fps: float, size: tuple[int, int], codec: str | None = None) -> cv2.VideoWriter:
    """A VideoWriter for ``path``; tries H.264, then MPEG-4. Raises RuntimeError when neither opens (the message says what to install)."""
    for fourcc in ((codec,) if codec else CODEC_ORDER):
        w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), fps, size)
        if w.isOpened():
            return w
        w.release()
        Path(path).unlink(missing_ok=True)
    raise RuntimeError(f"OpenCV cannot write video to {path} (tried {', '.join((codec,) if codec else CODEC_ORDER)}) / OpenCVでこの形式の動画を書き出せません")


def read_jpegs(path: str | Path, indices: list[int], width: int = 640, quality: int = 82) -> list[bytes]:
    """JPEG bytes of the given frames (0-based), scaled to ``width``. Consecutive indices are decoded in one pass; a gap seeks."""
    out: dict[int, bytes] = {}
    with _lock:
        cap = cv2.VideoCapture(str(path))
        try:
            pos = -2
            for i in sorted(set(indices)):
                if i != pos + 1:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, i)
                ok, frame = cap.read()
                pos = i
                if not ok:
                    continue
                h = max(1, round(frame.shape[0] * width / frame.shape[1]))
                small = cv2.resize(frame, (width, h), interpolation=cv2.INTER_AREA) if frame.shape[1] > width else frame
                ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])
                if ok:
                    out[i] = np.asarray(buf).tobytes()
        finally:
            cap.release()
    return [out.get(i, b"") for i in indices]
