"""Footage context (SPEC 15.5): what the footage itself explains. Built once per clip; the runner drops or caps flags that fall in it.

Everything here works on small thumbnails and per-frame statistics, so it is cheap next to the optical flow, and it never sees more than the
decoded analysis frames. Nothing is drawn, nothing is written.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from animecheck import config
from animecheck.video.clip import Clip, Picture
from animecheck.video.schemas import Shot, VideoFlag


@dataclass
class Cadence:
    mode: int
    coverage: float
    interior: int
    irregular: int  # interior pictures not held for ``mode`` frames


@dataclass
class Context:
    transition: np.ndarray
    effect: np.ndarray  # True within one frame of an effect frame
    effect_kind: dict[int, str]
    violent: np.ndarray
    overlays: dict[int, list[tuple[int, int, int, int]]]  # shot index -> boxes (x0, y0, x1, y1) in analysis pixels
    ignore: list[tuple[int, int, int, int, int, int]]  # x0, y0, x1, y1 (analysis px), from_frame, to_frame
    pulldown: set[int]
    notes: list[str] = field(default_factory=list)
    spec: dict[str, float] = field(default_factory=dict)  # video.width / height / fps of the studio profile (VIDEO_SPEC); empty = no spec given

    # -- cadence ---------------------------------------------------------------------------------------------
    def length(self, pic: Picture) -> int:
        """Frames the picture is held, with the extra frame that a 3:2 pulldown added taken off."""
        return len(pic.frames) - sum(f in self.pulldown for f in pic.frames)

    def cadence(self, clip: Clip, shot: Shot, pics: list[Picture] | None = None) -> Cadence | None:
        pics = pics or clip.pictures(shot)
        inner = [self.length(p) for p in pics[1:-1]]
        if not inner:
            return None
        mode, count = Counter(inner).most_common(1)[0]
        return Cadence(mode, count / len(inner), len(inner), len(inner) - count)

    # -- applying it -----------------------------------------------------------------------------------------
    def apply(self, flags: list[VideoFlag], clip: Clip) -> list[VideoFlag]:
        out: list[VideoFlag] = []
        s = clip.scale
        for f in flags:
            if f.code != "VIDEO_SPEC" and any(self.transition[i] for i in f.frames if 0 <= i < len(self.transition)):
                continue  # a fade or dissolve explains it (not a wrong size or frame rate: that is the whole file)
            if f.bbox is not None and self._in_overlay_or_ignore(f, s):
                continue
            if f.code in ("COLOR_POP", "ELEMENT_DROP", "JITTER") and any(self.effect[i] or (self.violent[i] and f.code != "JITTER") for i in f.frames if 0 <= i < len(self.effect)):
                kind = next((self.effect_kind.get(i) for i in f.frames if i in self.effect_kind), None) or "violent change"
                f = _capped(f, f"演出の可能性（{_KIND_JA.get(kind, kind)}）", f"possibly an effect ({kind})")
            out.append(f)
        return self._shake(out)

    def _in_overlay_or_ignore(self, f: VideoFlag, s: float) -> bool:
        x, y, w, h = f.bbox  # type: ignore[misc]
        box = (x / s, y / s, (x + w) / s, (y + h) / s)
        area = max(1e-6, (box[2] - box[0]) * (box[3] - box[1]))
        zones = list(self.overlays.get(f.shot, []))
        zones += [(a, b, c, d) for a, b, c, d, f0, f1 in self.ignore if f0 <= f.frame <= f1]
        for zx0, zy0, zx1, zy1 in zones:
            iw, ih = min(box[2], zx1) - max(box[0], zx0), min(box[3], zy1) - max(box[1], zy0)
            if iw > 0 and ih > 0 and iw * ih / area >= config.VIDEO_OVERLAY_INSIDE:
                return True
        return False

    @staticmethod
    def _shake(flags: list[VideoFlag]) -> list[VideoFlag]:
        """Three or more JITTER flags within 24 frames are a camera shake: intentional, so none of them stays at display confidence."""
        jit = sorted((f for f in flags if f.code == "JITTER" and f.confidence >= config.REPORT_MIN_CONFIDENCE), key=lambda f: f.frame)
        shaky: set[int] = set()
        for i, f in enumerate(jit):
            near = [g for g in jit if abs(g.frame - f.frame) <= config.VIDEO_SHAKE_WINDOW]
            if len(near) >= config.VIDEO_SHAKE_COUNT:
                shaky.update(id(g) for g in near)
        return [_capped(f, "演出の可能性（カメラのブレ）", "possibly an effect (camera shake)") if id(f) in shaky else f for f in flags]


_KIND_JA = {"flash": "フラッシュ", "impact": "インパクト", "smear": "スミア", "strobe": "ストロボ", "violent change": "急な変化", "light": "光の演出"}


def _capped(f: VideoFlag, ja: str, en: str) -> VideoFlag:
    return f.model_copy(update={"confidence": min(f.confidence, config.VIDEO_EFFECT_CAP), "severity": "low",
                                "message_ja": f.message_ja + f" ※{ja}", "message_en": f.message_en + f" [{en}]"})


# -- building the context ---------------------------------------------------------------------------------------
def thumbs(clip: Clip) -> np.ndarray:
    w, h = config.VIDEO_THUMB
    return np.stack([cv2.resize(clip.gray(i), (w, h), interpolation=cv2.INTER_AREA) for i in range(clip.count)]).astype(np.float32)


def frame_stats(clip: Clip) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(share of near-white pixels, edge strength, mean grey) per frame."""
    sat, edge = np.zeros(clip.count), np.zeros(clip.count)
    for i in range(clip.count):
        g = clip.gray(i)
        sat[i] = float((g >= 235).mean())
        gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
        edge[i] = float(np.hypot(gx, gy).mean())
    return sat, edge, clip.stats[0]


def find_transitions(th: np.ndarray) -> np.ndarray:
    """Frames that are a straight blend of the frames k before and k after (a crossfade, dissolve, or a fade to or from black or white)."""
    n = len(th)
    out = np.zeros(n, bool)
    lo, hi = config.VIDEO_TRANSITION_T
    for k in config.VIDEO_TRANSITION_WINDOWS:
        if n <= 2 * k:
            continue
        for i in range(k, n - k):
            a, b, m = th[i - k], th[i + k], th[i]
            d = b - a
            den = float((d * d).sum())
            if float(np.abs(d).mean()) < config.VIDEO_TRANSITION_ENDS_DIFF or den <= 0:
                continue
            t = float(((m - a) * d).sum()) / den
            if lo < t < hi and float(np.abs(m - (a + t * d)).mean()) < config.VIDEO_TRANSITION_RESIDUAL:
                out[i] = True
    # a transition is a run: fill single gaps and stretch one frame each way
    grown = out.copy()
    grown[1:] |= out[:-1]
    grown[:-1] |= out[1:]
    return grown


def find_effects(clip: Clip, mean: np.ndarray, sat: np.ndarray, edge: np.ndarray) -> tuple[np.ndarray, dict[int, str]]:
    """Frames that are an effect: flash/impact (a short run unlike both sides, which agree), strobe, smear."""
    n = clip.count
    mark = np.zeros(n, bool)
    kind: dict[int, str] = {}

    def tag(i: int, what: str) -> None:
        for j in (i - 1, i, i + 1):
            if 0 <= j < n:
                mark[j] = True
                kind.setdefault(j, what)

    for series, jump, what in ((mean, config.VIDEO_EFFECT_LUMA_JUMP, "flash"), (sat, config.VIDEO_EFFECT_SAT_JUMP, "impact")):
        for r in (1, 2, 3):
            for i in range(1, n - r):
                before, after = series[i - 1], series[i + r]
                run = series[i : i + r]
                if abs(before - after) < config.VIDEO_EFFECT_SIDES_AGREE * jump and bool((np.abs(run - before) > jump).all()):
                    for j in range(i, i + r):
                        tag(j, what)
    th = thumbs(clip)
    for r in (1, 2, 3):  # an odd run of frames unlike both sides, which agree with each other: an inverted or white impact frame, a flash
        for i in range(1, n - r):
            side = float(np.abs(th[i - 1] - th[i + r]).mean())
            if side < config.VIDEO_EFFECT_PICTURE_JUMP / 2 and all(float(np.abs(th[j] - th[i - 1]).mean()) > config.VIDEO_EFFECT_PICTURE_JUMP and float(np.abs(th[j] - th[i + r]).mean()) > config.VIDEO_EFFECT_PICTURE_JUMP for j in range(i, i + r)):
                for j in range(i, i + r):
                    tag(j, "impact")
    d = np.diff(mean, prepend=mean[0])
    for i in range(3, n):
        w = d[i - 2 : i + 1]
        if (np.abs(w) > config.VIDEO_EFFECT_STROBE_JUMP).all() and w[0] * w[1] < 0 and w[1] * w[2] < 0:
            for j in range(i - 3, i + 1):
                if 0 <= j < n:
                    mark[j] = True
                    kind.setdefault(j, "strobe")
    diff = clip.diff
    for i in range(1, n - 1):
        lo = min(edge[i - 1], edge[i + 1])
        if lo > 2.0 and edge[i] < config.VIDEO_EFFECT_SMEAR * lo and diff[i] > 3.0:
            tag(i, "smear")
    return mark, kind


def find_violent(clip: Clip) -> np.ndarray:
    """Frames whose own change from the previous frame is more than 4 times the shot's median change."""
    out = np.zeros(clip.count, bool)
    for shot in clip.shots:
        d = clip.diff[shot.start : shot.end + 1]
        med = float(np.median(d[d >= config.VIDEO_SAME_PICTURE_MAD])) if (d >= config.VIDEO_SAME_PICTURE_MAD).any() else 0.0
        if med <= 0:
            continue
        for i in range(shot.start + 1, shot.end + 1):
            if clip.diff[i] > config.VIDEO_VIOLENT_RATIO * med and clip.diff[i] > 6.0:
                out[i] = True
    return out


def find_overlays(clip: Clip) -> dict[int, list[tuple[int, int, int, int]]]:
    """Static overlays (logos, subtitles, credits): blocks that hardly change over a shot while the rest of the picture does."""
    b = config.VIDEO_BLOCK_PX
    zones: dict[int, list[tuple[int, int, int, int]]] = {}
    for shot in clip.shots:
        if shot.end - shot.start + 1 < config.VIDEO_OVERLAY_MIN_FRAMES:
            continue
        idx = np.linspace(shot.start, shot.end, min(24, shot.end - shot.start + 1)).astype(int)
        stack = np.stack([clip.gray(int(i)).astype(np.float32) for i in idx])
        gh, gw = stack.shape[1] // b, stack.shape[2] // b
        q25, q75 = np.percentile(stack, [25, 75], axis=0)  # robust spread: a few flash or fade frames must not hide a static overlay
        rsd = (q75 - q25) / 1.35
        block_sd = rsd[: gh * b, : gw * b].reshape(gh, b, gw, b).mean(axis=(1, 3))
        if float(np.median(block_sd)) < config.VIDEO_OVERLAY_OTHER_STD:
            continue  # the whole picture is calm: a hold, not an overlay on a moving picture
        med = np.median(stack, axis=0).astype(np.uint8)
        gx, gy = cv2.Sobel(med, cv2.CV_32F, 1, 0), cv2.Sobel(med, cv2.CV_32F, 0, 1)
        # pixels that sit on a strong edge and do not change over the shot: the strokes of text and logos (a moving picture has none)
        stroke = ((np.hypot(gx, gy) > 120) & (rsd < config.VIDEO_OVERLAY_STD)).astype(np.float32)
        share = stroke[: gh * b, : gw * b].reshape(gh, b, gw, b).mean(axis=(1, 3))
        mask = (share >= config.VIDEO_OVERLAY_STROKE_SHARE).astype(np.uint8)
        mask = cv2.dilate(mask, np.ones((3, 5), np.uint8))  # letters and words are many small blocks: join them into a line
        n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        boxes = []
        for i in range(1, n):
            x, y, w, h, a = (int(v) for v in stats[i])
            if a >= 4:
                boxes.append((x * b, y * b, (x + w) * b, (y + h) * b))
        if boxes:
            zones[shot.index] = boxes
    return zones


def find_pulldown(clip: Clip) -> set[int]:
    """3:2 pulldown at 29.97 / 30 fps: a repeated picture with period 5 and a fixed phase. Returns the repeated frames."""
    lo, hi = config.VIDEO_PULLDOWN_FPS
    if not lo <= clip.info.fps <= hi:
        return set()
    dups = [i for i in range(1, clip.count) if clip.diff[i] < config.VIDEO_SAME_PICTURE_MAD]
    if len(dups) < 8:
        return set()
    phase, count = Counter(i % 5 for i in dups).most_common(1)[0]
    windows = clip.count // 5
    if count < config.VIDEO_PULLDOWN_COVER * windows * 0.8 or count / len(dups) < config.VIDEO_PULLDOWN_COVER:
        return set()
    return {i for i in dups if i % 5 == phase}


def load_ignore_boxes(profile: str | Path | None, clip: Clip) -> list[tuple[int, int, int, int, int, int]]:
    """``video.ignore_boxes`` of a studio_profile.json, converted to analysis pixels."""
    if profile is None:
        return []
    data = json.loads(Path(profile).read_text(encoding="utf-8"))
    out = []
    for box in (data.get("video") or {}).get("ignore_boxes", []):
        x, y, w, h = (float(box[k]) for k in ("x", "y", "w", "h"))
        s = clip.scale
        out.append((int(x / s), int(y / s), int(np.ceil((x + w) / s)), int(np.ceil((y + h) / s)), int(box.get("from_frame", 0)), int(box.get("to_frame", clip.count))))
    return out


def load_video_spec(profile: str | Path | None, notes: list[str] | None = None) -> dict[str, float]:
    """``video.width``, ``video.height`` and ``video.fps`` of a studio_profile.json: the studio's spec. A value that is not a positive number is left out and said in ``notes``."""
    if profile is None:
        return {}
    data = json.loads(Path(profile).read_text(encoding="utf-8"))
    raw = (data.get("video") or {}) if isinstance(data, dict) else {}
    out: dict[str, float] = {}
    for key in ("width", "height", "fps"):
        if key not in raw:
            continue
        v = raw[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            if notes is not None:
                notes.append(f"studio profile: video.{key} is not a positive number ({v!r}); left out")
            continue
        out[key] = float(v) if key == "fps" else int(v)
    return out


def build_context(clip: Clip, profile: str | Path | None = None, progress=None) -> Context:  # type: ignore[no-untyped-def]
    notes: list[str] = []
    step = (lambda i: progress("context", i, 4)) if progress is not None else (lambda i: None)
    th = thumbs(clip)
    step(1)
    sat, edge, mean = frame_stats(clip)
    step(2)
    effect, kind = find_effects(clip, mean, sat, edge)
    step(3)
    return Context(
        transition=find_transitions(th), effect=effect, effect_kind=kind, violent=find_violent(clip), overlays=find_overlays(clip),
        ignore=load_ignore_boxes(profile, clip), pulldown=find_pulldown(clip), notes=notes, spec=load_video_spec(profile, notes),
    )
