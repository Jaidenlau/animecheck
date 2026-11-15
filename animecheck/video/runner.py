"""Run every video check on a clip and write the report (SPEC 15.1). Writes only into the output folder; the source is only read."""

from __future__ import annotations

import json
import logging
import time
from datetime import date
from pathlib import Path

import cv2
import numpy as np

from animecheck import config
from animecheck.video import align
from animecheck.video.checks.base import VideoCheck
from animecheck.video.checks.blank_frame import BlankFrameCheck
from animecheck.video.checks.color_pop import ColorPopCheck
from animecheck.video.checks.element_drop import ElementDropCheck
from animecheck.video.checks.frame_dup_drop import FrameDupDropCheck
from animecheck.video.checks.jitter import JitterCheck
from animecheck.video.checks.block_band import BlockBandCheck
from animecheck.video.checks.interlace import InterlaceCheck
from animecheck.video.checks.spec import VideoSpecCheck
from animecheck.video.checks.edge_frame import EdgeFrameCheck
from animecheck.video.clip import Clip
from animecheck.video.context import build_context
from animecheck.video.retakes import render_html, write_retake_csv
from animecheck.video.schemas import VideoFlag, VideoReport

log = logging.getLogger("animecheck")

ALL_VIDEO_CHECKS: tuple[type[VideoCheck], ...] = (ColorPopCheck, ElementDropCheck, JitterCheck, FrameDupDropCheck, BlankFrameCheck, EdgeFrameCheck, VideoSpecCheck, InterlaceCheck, BlockBandCheck)


def run_checks(clip: Clip, checks: tuple[type[VideoCheck], ...] = ALL_VIDEO_CHECKS, profile: str | Path | None = None, use_context: bool = True, progress=None, on_flag=None) -> list[VideoFlag]:  # type: ignore[no-untyped-def]
    """All checks on one clip. The flow-based checks share one alignment per picture (the expensive part), and the footage context
    (transitions, effects, overlays, pulldown; SPEC 15.5) is built once and applied to what they find."""
    ctx = build_context(clip, profile, progress) if use_context else None
    instances = [c() for c in checks]
    for c in instances:
        c.context = ctx
    flags: list[VideoFlag] = []
    flow_checks = [c for c in instances if c.needs_triplets]
    if flow_checks:
        for tri in align.triplets(clip):
            if progress is not None:
                progress("analysis", tri.n, clip.count)
            for c in flow_checks:
                found = [_calm(f, tri) for f in c.judge(tri)]
                flags += found
                if on_flag is not None:
                    for f in found:
                        on_flag(f, tri.n)
    for c in instances:
        if not c.needs_triplets:
            found = c.run(clip)
            flags += found
            if on_flag is not None:
                for f in found:
                    on_flag(f, clip.count)
    flags = _without_explained_jitter(flags)
    if ctx is not None:
        flags = ctx.apply(flags, clip)
    return sorted(flags, key=lambda f: (f.frame, f.code))


def _calm(f: VideoFlag, tri: align.Triplet) -> VideoFlag:
    """A finding that comes with a disturbed rest of the frame is an effect, not a mistake (SPEC 15.4): below the display line."""
    if f.code not in config.VIDEO_DISTURBANCE_CODES or f.bbox is None or f.confidence < config.REPORT_MIN_CONFIDENCE:
        return f
    if tri.disturbance(f.bbox) <= config.VIDEO_DISTURBANCE_MAX:  # type: ignore[attr-defined]
        return f
    return f.model_copy(update={"confidence": min(f.confidence, config.VIDEO_EFFECT_CAP), "severity": "low",
                                "message_ja": f.message_ja + " ※演出の可能性（画面の他の部分も変化）", "message_en": f.message_en + " [possibly an effect: the rest of the frame changes too]"})


def _inside(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    """Share of box ``a`` that lies inside box ``b`` (boxes are x, y, w, h)."""
    iw = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    ih = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return 0.0 if iw <= 0 or ih <= 0 else iw * ih / max(1, a[2] * a[3])


def _without_explained_jitter(flags: list[VideoFlag]) -> list[VideoFlag]:
    """A recoloured or emptied region confuses the flow and reads as a jump: when a JITTER box lies mostly inside a COLOR_POP or ELEMENT_DROP
    box on the same frames, the colour change or the missing element explains it, and only that one is reported (SPEC 15.4)."""
    def grown(b: tuple[int, int, int, int]) -> tuple[int, int, int, int]:  # the flow is also wrong a little beyond the region's edge
        m = round(0.6 * min(b[2], b[3]))
        return (b[0] - m, b[1] - m, b[2] + 2 * m, b[3] + 2 * m)

    causes = [f for f in flags if f.code in ("COLOR_POP", "ELEMENT_DROP") and f.bbox is not None]
    return [f for f in flags if not (f.code == "JITTER" and f.bbox is not None and any(set(f.frames) & set(c.frames) and _inside(f.bbox, grown(c.bbox)) >= 0.5 for c in causes))]  # type: ignore[arg-type]


def _outlined(img: np.ndarray, box: tuple[int, int, int, int] | None, colour: tuple[int, int, int]) -> np.ndarray:
    out = img.copy()
    if box is not None:
        x, y, w, h = box
        t = max(2, img.shape[1] // 400)
        cv2.rectangle(out, (x - t, y - t), (x + w + t, y + h + t), colour, t)
    return out


def write_crop(clip: Clip, flag: VideoFlag, path: Path, outline_all: bool = True) -> bool:
    """Frames n-1, n and n+1 side by side with the problem outlined (red on n). Re-reads the frames from the source; returns False if it cannot."""
    first, last = flag.frames[0], flag.frames[-1]
    ids = [max(0, first - 1), first, min(clip.count - 1, last + 1)]
    frames = [clip.full_frame(i) for i in ids]
    if any(f is None for f in frames):
        return False
    w = 640
    tiles = []
    for k, (i, f) in enumerate(zip(ids, frames)):
        marked = _outlined(f, flag.bbox, (0, 0, 255) if k == 1 else (0, 200, 0)) if (outline_all or k == 1) else f
        tile = cv2.resize(marked, (w, round(marked.shape[0] * w / marked.shape[1])), interpolation=cv2.INTER_AREA)
        cv2.putText(tile, f"{clip.tc(i)} #{i}", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
        tiles.append(tile)
    path.parent.mkdir(parents=True, exist_ok=True)
    return bool(cv2.imwrite(str(path), np.hstack(tiles)))


def check_video(source: str | Path, out_dir: str | Path, checks: tuple[type[VideoCheck], ...] = ALL_VIDEO_CHECKS, crops: bool = True, profile: str | Path | None = None, progress=None, on_flag=None) -> VideoReport:  # type: ignore[no-untyped-def]
    """Check ``source`` and write ``video_report.json`` (and crops) into ``out_dir``. The source file is never written."""
    src, out = Path(source), Path(out_dir)
    if src.resolve() == (out / "video_report.json").resolve() or out.resolve() == src.resolve():
        raise ValueError("--out must be a folder, not the video itself / --out は動画ファイルではなくフォルダにしてください")
    started = time.perf_counter()
    with Clip(src, progress) as clip:
        flags = run_checks(clip, checks, profile, progress=progress, on_flag=on_flag)
        report = VideoReport(version=_version(), created=date.today().isoformat(), seconds=0.0, info=clip.info, shots=clip.shots, flags=flags)
        out.mkdir(parents=True, exist_ok=True)
        if crops:
            for i, f in enumerate(flags):
                name = f"crops/{i:03d}_{f.code}_f{f.frame}.png"
                if write_crop(clip, f, out / name):
                    report.crops[str(i)] = name
    report.seconds = round(time.perf_counter() - started, 2)
    if progress is not None:
        progress("finish", 1, 1)
    (out / "video_report.json").write_text(json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "video_report.html").write_text(render_html(report, out), encoding="utf-8")
    write_retake_csv(report, out / "retake_list.csv")
    shown = sum(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in flags)
    log.info("video checked file=%s frames=%d shots=%d seconds=%.2f flags=%d shown=%d", src.name, clip.info.frame_count, len(clip.shots), report.seconds, len(flags), shown)
    return report


def _version() -> str:
    return config.VERSION
