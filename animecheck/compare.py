"""Version compare (Step 40): two versions of a cut (v0 cut folders) or of a shot (video files), frame by frame, with the differences found and boxed.

Local only; both versions are only read. Used by the page ``/compare`` (side by side, overlay, blink, difference) and ``animecheck compare``. A frame of a cut is what the camera sees
(``render_frame``); a frame of a video is read back from the file. The two versions need not have the same size (the second is resized onto the first) or the same frames (frames
are compared by number; frames only one version has are listed as such)."""

from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from animecheck import config


class CompareError(ValueError):
    """Bilingual message."""


class Change(BaseModel):
    frame: int
    share: float  # share of the picture that differs
    boxes: list[tuple[float, float, float, float]] = Field(default_factory=list)  # x, y, w, h as fractions of the picture
    only_in: str | None = None  # "a" or "b": the frame exists in one version only


class Comparison(BaseModel):
    a: str
    b: str
    kind: str  # "cut" or "video"
    frames: list[int]  # every frame either version has
    changes: list[Change]
    width: int
    height: int


class Version:
    """One version: a cut folder or a video file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        if self.path.is_dir():
            from animecheck.io.cut_folder import CutFormatError, load_cut

            try:
                self.cut = load_cut(self.path)
            except CutFormatError as e:
                raise CompareError(f"カットフォルダとして読めません: {self.path.name} / Not a readable cut folder: {self.path.name} ({e})") from e
            self.kind = "cut"
            self.frames = sorted(self.cut.timesheet.rows)
            self.size = (self.cut.meta.width, self.cut.meta.height)
        elif self.path.is_file():
            cap = cv2.VideoCapture(str(self.path))
            if not cap.isOpened():
                raise CompareError(f"動画を開けません: {self.path.name} / Cannot open the video: {self.path.name}")
            self.kind = "video"
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            self.size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
            cap.release()
            self.frames = list(range(n))
        else:
            raise CompareError(f"見つかりません: {self.path} / Not found: {self.path}")
        self._cache: dict[int, np.ndarray] = {}
        self._cap: cv2.VideoCapture | None = None
        self._pos = -1

    def image(self, frame: int, max_side: int | None = None) -> np.ndarray:
        """RGB uint8 picture of one frame, shrunk so its longest side is ``max_side``."""
        if self.kind == "cut":
            from animecheck.report.overlay import render_frame

            return np.asarray(render_frame(self.cut, frame, max_side=max_side).convert("RGB"))
        if self._cap is None:
            self._cap = cv2.VideoCapture(str(self.path))
        if frame != self._pos + 1:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
        ok, bgr = self._cap.read()
        self._pos = frame
        if not ok:
            raise CompareError(f"フレーム{frame}を読めません / Cannot read frame {frame}")
        if max_side and max(bgr.shape[:2]) > max_side:
            s = max_side / max(bgr.shape[:2])
            bgr = cv2.resize(bgr, (round(bgr.shape[1] * s), round(bgr.shape[0] * s)), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def _lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32) / 255.0, cv2.COLOR_RGB2LAB)


def difference(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, list[tuple[float, float, float, float]], float]:
    """(ΔE map, boxes as fractions, share of the picture that differs). ``b`` is resized onto ``a`` when the sizes differ."""
    if b.shape[:2] != a.shape[:2]:
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
    de = np.sqrt(((_lab(a) - _lab(b)) ** 2).sum(axis=2))
    mask = (de > config.COMPARE_DE).astype(np.uint8)
    k = max(3, int(round(min(mask.shape) * 0.01)) | 1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    h, w = mask.shape
    boxes = []
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if area >= config.COMPARE_MIN_AREA_SHARE * mask.size:
            boxes.append((x / w, y / h, bw / w, bh / h))
    return de, boxes, float(mask.mean())


def compare(a: Version, b: Version, max_side: int = config.COMPARE_SCAN_PX, progress=None) -> Comparison:  # type: ignore[no-untyped-def]
    """Every frame of both versions, with the differences on the frames both have."""
    if a.kind != b.kind:
        raise CompareError("カットとカット、動画と動画を比べてください / Compare a cut with a cut, or a video with a video")
    both = sorted(set(a.frames) & set(b.frames))
    changes: list[Change] = [Change(frame=f, share=1.0, only_in="a") for f in sorted(set(a.frames) - set(b.frames))]
    changes += [Change(frame=f, share=1.0, only_in="b") for f in sorted(set(b.frames) - set(a.frames))]
    for k, f in enumerate(both):
        _, boxes, share = difference(a.image(f, max_side), b.image(f, max_side))
        if boxes:
            changes.append(Change(frame=f, share=round(share, 4), boxes=[(round(x, 4), round(y, 4), round(w, 4), round(h, 4)) for x, y, w, h in boxes]))
        if progress is not None:
            progress(k + 1, len(both))
    return Comparison(a=a.path.name, b=b.path.name, kind=a.kind, frames=sorted(set(a.frames) | set(b.frames)), changes=sorted(changes, key=lambda c: c.frame), width=a.size[0], height=a.size[1])


def _png(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


def frame_pair(a: Version, b: Version, frame: int, max_side: int = config.COMPARE_VIEW_PX) -> dict[str, bytes | None]:
    """PNG bytes of frame ``frame`` in each version and the difference picture (the first version, greyed, with the differing pixels in red); None where a version has no such frame."""
    ia = a.image(frame, max_side) if frame in a.frames else None
    ib = b.image(frame, max_side) if frame in b.frames else None
    out: dict[str, bytes | None] = {"a": _png(ia) if ia is not None else None, "b": _png(ib) if ib is not None else None, "diff": None}
    if ia is not None and ib is not None:
        de, _, _ = difference(ia, ib)
        grey = cv2.cvtColor(cv2.cvtColor(ia, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
        heat = np.clip((de - config.COMPARE_DE) / 40.0, 0, 1)[..., None]
        red = np.array([230, 40, 20], np.float32)
        out["diff"] = _png((grey.astype(np.float32) * (1 - heat) * 0.55 + 115 * (1 - heat) + red * heat).clip(0, 255).astype(np.uint8))
    return out
