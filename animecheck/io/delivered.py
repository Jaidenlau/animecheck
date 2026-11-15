"""The delivered frames of a cut (SPEC 7.22): a video file or a folder of numbered frame images, read as small grey thumbnails.

``cut.json`` ``delivered`` names it, relative to the cut folder. The files are only read. A video is read with OpenCV (H.264 / MPEG-4); images with Pillow (PNG, TIFF, TGA, JPEG, BMP).
Only a picture's change from the one before matters to the timing check, so a 96x54 grey thumbnail per frame is all that is kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from animecheck import config
from animecheck.schemas import Cut

IMAGE_EXT = (".png", ".tif", ".tiff", ".tga", ".jpg", ".jpeg", ".bmp")
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".avi", ".mkv")
_NUMBER = re.compile(r"(\d+)(?!.*\d)")


class DeliveredError(ValueError):
    """The delivered frames cannot be read; the message is bilingual (Japanese first)."""


@dataclass
class Delivered:
    thumbs: np.ndarray  # (n, h, w) float32 grey, one per delivered frame, in order
    source: str

    @property
    def count(self) -> int:
        return int(self.thumbs.shape[0])


def thumb(gray_or_rgb: np.ndarray) -> np.ndarray:
    """A 96x54 grey thumbnail (area-averaged, so compression noise mostly cancels)."""
    g = gray_or_rgb if gray_or_rgb.ndim == 2 else cv2.cvtColor(gray_or_rgb, cv2.COLOR_RGB2GRAY)
    w, h = config.TIMING_THUMB
    return cv2.resize(g, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32)


def _from_video(path: Path) -> Delivered:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise DeliveredError(f"動画を開けません: {path.name} / Cannot open the video: {path.name}")
    out: list[np.ndarray] = []
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            out.append(thumb(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)))
    finally:
        cap.release()
    if len(out) < 2:
        raise DeliveredError(f"動画が短すぎます（{len(out)}コマ）: {path.name} / The video is too short ({len(out)} frames): {path.name}")
    return Delivered(np.stack(out), path.name)


def _from_images(folder: Path) -> Delivered:
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT and not p.name.startswith(".")]
    if len(files) < 2:
        raise DeliveredError(f"フレーム画像が2枚以上ありません: {folder.name} / Fewer than two frame images in {folder.name}")

    def key(p: Path) -> tuple[int, str]:
        m = _NUMBER.search(p.stem)
        return (int(m.group(1)) if m else -1, p.name)

    out: list[np.ndarray] = []
    for p in sorted(files, key=key):
        try:
            with Image.open(p) as im:
                out.append(thumb(np.asarray(im.convert("L"))))
        except (OSError, ValueError) as e:
            raise DeliveredError(f"{p.name} を読めません / Cannot read {p.name}: {e}") from e
    return Delivered(np.stack(out), folder.name)


def load_delivered(cut: Cut) -> Delivered | None:
    """The cut's delivered frames, or None when cut.json names none."""
    if not cut.meta.delivered:
        return None
    path = cut.root / cut.meta.delivered
    if path.is_dir():
        return _from_images(path)
    if path.suffix.lower() in VIDEO_EXT:
        return _from_video(path)
    raise DeliveredError(f"{path.name} は動画でもフレーム画像のフォルダでもありません / {path.name} is neither a video nor a folder of frame images")
