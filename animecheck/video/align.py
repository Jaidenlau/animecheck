"""Alignment and block maps (SPEC 15.3). Farneback flow from the middle picture to its neighbours warps them onto it, so what is left
over after the warp is a change that motion cannot explain. All work is at the analysis size; maps are in blocks of VIDEO_BLOCK_PX."""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from animecheck import config
from animecheck.video.clip import Clip, Picture
from animecheck.video.schemas import Shot


def flow(clip: Clip, src: int, dst: int) -> np.ndarray:
    """Per-pixel displacement (H, W, 2): pixel x of frame ``src`` is found at x + flow in frame ``dst``."""
    f = config.VIDEO_FLOW
    return cv2.calcOpticalFlowFarneback(
        clip.gray(src), clip.gray(dst), None, f["pyr_scale"], int(f["levels"]), int(f["winsize"]), int(f["iterations"]), int(f["poly_n"]), f["poly_sigma"], 0
    )


def warp(img: np.ndarray, fl: np.ndarray) -> np.ndarray:
    """``img`` (the destination frame) pulled back onto the source frame's pixels by the flow."""
    h, w = fl.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(img, gx + fl[..., 0], gy + fl[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def blocks(img: np.ndarray, b: int = config.VIDEO_BLOCK_PX) -> np.ndarray:
    """Mean of every b x b block (the picture is cropped to whole blocks), as float32."""
    h, w = img.shape[:2]
    gh, gw = h // b, w // b
    return cv2.resize(img[: gh * b, : gw * b], (gw, gh), interpolation=cv2.INTER_AREA).astype(np.float32)


def lab_blocks(bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(blocks(bgr).astype(np.float32) / 255.0, cv2.COLOR_BGR2Lab)


def edge_blocks(gray: np.ndarray) -> np.ndarray:
    """Share of strong-gradient pixels in every block."""
    gx, gy = cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    return blocks((np.hypot(gx, gy) > 120.0).astype(np.float32))


def texture_blocks(gray: np.ndarray) -> np.ndarray:
    """Mean gradient magnitude per block (how much there is to track)."""
    gx, gy = cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    return blocks(np.hypot(gx, gy) / 8.0)


def delta_e(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.sqrt(((a - b) ** 2).sum(axis=-1))


def regions(mask: np.ndarray, min_share: float = config.VIDEO_MIN_REGION_SHARE) -> list[tuple[int, int, int, int, int]]:
    """Connected block regions of at least ``min_share`` of the frame: (x0, y0, x1, y1, blocks), in block units, x1 and y1 exclusive."""
    need = max(2, int(np.ceil(min_share * mask.size)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in stats[i])
        if a >= need:
            out.append((x, y, x + w, y + h, a))
    return out


@dataclass
class Triplet:
    """The picture ``pic`` of a shot with the picture before it (frame ``p``) and after it (frame ``q``)."""

    clip: Clip
    shot: Shot
    pic: Picture
    p: int
    q: int
    _cache: dict[str, np.ndarray] = field(default_factory=dict)

    @property
    def n(self) -> int:
        return self.pic.first

    def _flow(self, key: str, dst: int) -> np.ndarray:
        if key not in self._cache:
            self._cache[key] = flow(self.clip, self.n, dst)
        return self._cache[key]

    @property
    def flow_p(self) -> np.ndarray:
        return self._flow("fp", self.p)

    @property
    def flow_q(self) -> np.ndarray:
        return self._flow("fq", self.q)

    @property
    def P(self) -> np.ndarray:
        if "P" not in self._cache:
            self._cache["P"] = warp(self.clip.bgr(self.p), self.flow_p)
        return self._cache["P"]

    @property
    def Q(self) -> np.ndarray:
        if "Q" not in self._cache:
            self._cache["Q"] = warp(self.clip.bgr(self.q), self.flow_q)
        return self._cache["Q"]

    @property
    def N(self) -> np.ndarray:
        return self.clip.bgr(self.n)

    @property
    def valid(self) -> np.ndarray:
        """Blocks that still lie inside both neighbour frames after the picture's own (global) motion. Content that enters the picture (a camera
        move) has no counterpart in the neighbour and cannot be compared. The global motion is the median flow, so an error inside a region
        (a recoloured area whose local flow is garbage) cannot make that region look invalid."""
        if "valid" not in self._cache:
            h, w = self.flow_p.shape[:2]
            gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
            ok = np.ones((h, w), np.float32)
            for fl in (self.flow_p, self.flow_q):
                dx, dy = (float(np.median(fl[..., 0])), float(np.median(fl[..., 1])))
                x, y = gx + dx, gy + dy
                ok *= ((x >= 0) & (x <= w - 1) & (y >= 0) & (y <= h - 1)).astype(np.float32)
            share = blocks(ok)
            self._cache["valid"] = (cv2.erode((share >= config.VIDEO_VALID_SHARE).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
        return self._cache["valid"]  # type: ignore[return-value]

    @property
    def global_motion(self) -> float:
        """The picture's own speed (analysis px per frame): half the difference between the flows to the two neighbours, which is the speed
        of steady motion and zero for a pure jump (both neighbours then lie the same way)."""
        if "g" not in self._cache:
            mag = np.hypot(*np.moveaxis(self.flow_p - self.flow_q, -1, 0)) / 2
            tex = texture_blocks(self.clip.gray(self.n)) >= config.VIDEO_JITTER_TEXTURE
            bm = blocks(mag)
            self._cache["g"] = np.array(float(np.median(bm[tex])) if tex.any() else 0.0)
        return float(self._cache["g"])


def _disturbance(tri: "Triplet", box: tuple[int, int, int, int]) -> float:
    """How much of the rest of the frame is unlike BOTH neighbours (the 90th percentile of the smaller of the two ΔE per block outside ``box``, x y w h in the file's pixels,
    grown by a margin). A planted colour change, gap or missing element leaves the rest of the picture alone (measured 0.6 to 3.5); lightning, a flash, a speed-line burst or
    an energy glow disturbs it (8.9 to 51 on the real trailers)."""
    if "dist_map" not in tri._cache:
        d = np.minimum(delta_e(lab_blocks(tri.N), lab_blocks(tri.P)), delta_e(lab_blocks(tri.N), lab_blocks(tri.Q)))
        tri._cache["dist_map"] = d
    d = tri._cache["dist_map"]
    s, b = tri.clip.scale, config.VIDEO_BLOCK_PX
    x, y, w, h = box
    m = config.VIDEO_DISTURBANCE_MARGIN_BLOCKS
    x0, y0 = int(x / s / b) - m, int(y / s / b) - m
    x1, y1 = int(np.ceil((x + w) / s / b)) + m, int(np.ceil((y + h) / s / b)) + m
    keep = tri.valid.copy()
    keep[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
    return float(np.percentile(d[keep], 90)) if keep.sum() >= 8 else 0.0


Triplet.disturbance = _disturbance  # type: ignore[attr-defined]


def triplets(clip: Clip):  # type: ignore[no-untyped-def]
    """Every picture that has a picture on each side inside its shot."""
    for shot in clip.shots:
        pics = clip.pictures(shot)
        for k in range(1, len(pics) - 1):
            p, n, q = pics[k - 1].last, pics[k].first, pics[k + 1].first
            if any(clip.stats[1][i] < config.VIDEO_BLANK_STD for i in (p, n, q)):
                continue  # a blank frame is BLANK_FRAME's finding, and its neighbours cannot be compared with it
            yield Triplet(clip, shot, pics[k], p, q)
