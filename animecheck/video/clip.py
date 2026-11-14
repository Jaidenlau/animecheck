"""Reading a clip (SPEC 15.1 to 15.2): every frame decoded once into a small BGR store, shots found from colour histograms.

The store is a file in a private temporary folder (a 24-minute episode at the analysis size is a few GB, which does not belong in RAM);
it is removed on ``close()``. The source file is only ever opened for reading.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from animecheck import config
from animecheck.video.schemas import Shot, VideoInfo
from animecheck.video.timecode import timecode


class VideoError(ValueError):
    """The clip cannot be used; the message is bilingual."""


def analysis_size(width: int, height: int) -> tuple[int, int]:
    w = min(config.VIDEO_ANALYSIS_WIDTH, width)
    return w, max(8, round(height * w / width))


def _hist(small: np.ndarray) -> np.ndarray:
    tiny = cv2.resize(small, (160, max(8, round(small.shape[0] * 160 / small.shape[1]))), interpolation=cv2.INTER_AREA)
    h = cv2.calcHist([cv2.cvtColor(tiny, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [8, 8, 8], [0, 180, 0, 256, 0, 256]).ravel()
    return (h / max(1.0, float(h.sum()))).astype(np.float32)


def hist_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Bhattacharyya distance of two normalised histograms (0 same, 1 disjoint)."""
    return float(np.sqrt(max(0.0, 1.0 - float(np.sqrt(a * b).sum()))))


def detect_shots(hist: np.ndarray, fps: float) -> list[Shot]:
    """SPEC 15.2. A cut at frame c: the distance to c-1 is large and at least CUT_RATIO times the recent median, c is also far from c-2
    (so a single odd frame is not a cut), and c+1 is close to c (the new picture persists)."""
    n = len(hist)
    d1 = np.zeros(n)
    for i in range(1, n):
        d1[i] = hist_distance(hist[i - 1], hist[i])
    cuts: list[int] = []
    for c in range(2, n - 1):
        if d1[c] < config.VIDEO_CUT_HIST:
            continue
        recent = d1[max(1, c - config.VIDEO_CUT_HISTORY) : c]
        if d1[c] < config.VIDEO_CUT_RATIO * max(float(np.median(recent)) if len(recent) else 0.0, 0.02):
            continue
        if hist_distance(hist[c - 2], hist[c]) < config.VIDEO_CUT_HIST or d1[c + 1] >= config.VIDEO_CUT_HIST:
            continue
        if any(c - k >= 0 and hist_distance(hist[c - k], hist[c]) < config.VIDEO_CUT_HIST for k in (2, 3)):
            continue  # the picture before the odd frames is this one again: an effect in the middle of a shot
        if any(c + k < n and hist_distance(hist[c], hist[c + k]) >= config.VIDEO_CUT_HIST for k in (2, 3)):
            continue  # the new picture does not last: a flash of two or three frames, not a new shot
        cuts.append(c)
    starts = [0]
    for c in cuts:
        if c - starts[-1] >= config.VIDEO_MIN_SHOT_FRAMES:
            starts.append(c)  # a shot shorter than 3 frames is merged into the one before it
    ends = [s - 1 for s in starts[1:]] + [n - 1]
    return [Shot(index=i, start=s, end=e, start_tc=timecode(s, fps), end_tc=timecode(e, fps)) for i, (s, e) in enumerate(zip(starts, ends))]


@dataclass
class Picture:
    """A run of frames showing the same picture (a drawing held for two or three frames)."""

    first: int
    last: int

    @property
    def frames(self) -> list[int]:
        return list(range(self.first, self.last + 1))


class Clip:
    def __init__(self, path: str | Path, progress=None) -> None:  # type: ignore[no-untyped-def]
        self.path = Path(path)
        if not self.path.is_file():
            raise VideoError(f"ファイルが見つかりません: {self.path} / File not found: {self.path}")
        cap = cv2.VideoCapture(str(self.path))
        if not cap.isOpened():
            raise VideoError(f"動画を開けません（mp4またはmovのH.264/MPEG-4のみ）: {self.path.name} / Cannot open the video (mp4 or mov, H.264 or MPEG-4): {self.path.name}")
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS)) or 24.0
        self.aw, self.ah = analysis_size(w, h)
        self._gray: dict[int, np.ndarray] = {}
        self._tmp = Path(tempfile.mkdtemp(prefix="animecheck_video_"))
        raw = self._tmp / "frames.bin"
        hists: list[np.ndarray] = []
        count = 0
        expected = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        with raw.open("wb") as out:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                small = cv2.resize(frame, (self.aw, self.ah), interpolation=cv2.INTER_AREA)
                out.write(np.ascontiguousarray(small).tobytes())
                hists.append(_hist(small))
                count += 1
                if progress is not None and count % 30 == 0:
                    progress("decode", count, max(expected, count))
        cap.release()
        if progress is not None:
            progress("decode", count, count)
        if count < 3:
            self.close()
            raise VideoError(f"動画が短すぎます（{count}コマ）。3コマ以上が必要です / The video is too short ({count} frames); at least 3 are needed")
        self.info = VideoInfo(name=self.path.name, width=w, height=h, fps=fps, frame_count=count)
        self.store = np.memmap(raw, dtype=np.uint8, mode="r", shape=(count, self.ah, self.aw, 3))
        self.hist = np.stack(hists)
        self.shots = detect_shots(self.hist, fps)
        self._diff: np.ndarray | None = None
        self._stats: tuple[np.ndarray, np.ndarray] | None = None

    # -- access ---------------------------------------------------------------------------------------------
    def close(self) -> None:
        store = getattr(self, "store", None)
        if store is not None:
            mm = getattr(store, "_mmap", None)
            del self.store
            del store
            if mm is not None:
                mm.close()  # Windows cannot delete a file that is still mapped
        self._gray.clear()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def __enter__(self) -> Clip:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def count(self) -> int:
        return self.info.frame_count

    @property
    def scale(self) -> float:
        """File pixels per analysis pixel."""
        return self.info.width / self.aw

    def bgr(self, i: int) -> np.ndarray:
        return np.asarray(self.store[i])

    def gray(self, i: int) -> np.ndarray:
        g = self._gray.get(i)
        if g is None:
            if len(self._gray) > 64:
                self._gray.pop(next(iter(self._gray)))
            g = self._gray[i] = cv2.cvtColor(self.bgr(i), cv2.COLOR_BGR2GRAY)
        return g

    def tc(self, frame: int) -> str:
        return timecode(frame, self.info.fps)

    def shot_of(self, frame: int) -> int:
        for s in self.shots:
            if s.start <= frame <= s.end:
                return s.index
        return self.shots[-1].index

    @property
    def diff(self) -> np.ndarray:
        """diff[i]: mean absolute grey difference (of 255) between frame i-1 and frame i; diff[0] is 0."""
        if self._diff is None:
            d = np.zeros(self.count)
            prev = self.gray(0).astype(np.int16)
            for i in range(1, self.count):
                cur = self.gray(i).astype(np.int16)
                d[i] = float(np.abs(cur - prev).mean())
                prev = cur
            self._diff = d
        return self._diff

    @property
    def stats(self) -> tuple[np.ndarray, np.ndarray]:
        """(mean, standard deviation) of the grey picture of every frame."""
        if self._stats is None:
            m, s = np.zeros(self.count), np.zeros(self.count)
            for i in range(self.count):
                g = self.gray(i)
                m[i], s[i] = float(g.mean()), float(g.std())
            self._stats = (m, s)
        return self._stats

    def pictures(self, shot: Shot) -> list[Picture]:
        """Runs of identical frames inside a shot (SPEC 15.3: a drawing held on twos is one picture)."""
        out = [Picture(shot.start, shot.start)]
        for i in range(shot.start + 1, shot.end + 1):
            if self.diff[i] < config.VIDEO_SAME_PICTURE_MAD:
                out[-1].last = i
            else:
                out.append(Picture(i, i))
        return out

    def full_frame(self, i: int) -> np.ndarray | None:
        """Frame ``i`` at the file's own size (re-read from the file), or None when it cannot be read back."""
        cap = cv2.VideoCapture(str(self.path))
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, frame = cap.read()
            if ok:
                small = cv2.resize(frame, (self.aw, self.ah), interpolation=cv2.INTER_AREA)
                if float(np.abs(small.astype(np.int16) - self.bgr(i).astype(np.int16)).mean()) < 6.0:
                    return frame
            cap.release()
            cap = cv2.VideoCapture(str(self.path))  # seeking was not exact: read from the start
            for _ in range(i):
                if not cap.grab():
                    return None
            ok, frame = cap.read()
            return frame if ok else None
        finally:
            cap.release()
