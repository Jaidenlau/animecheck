"""The VideoCheck interface. Checks that need flow implement ``judge(triplet)`` so the runner can share one alignment between them."""

from __future__ import annotations

from abc import ABC

from animecheck import config
from animecheck.video.align import Triplet, triplets
from animecheck.video.clip import Clip
from animecheck.video.schemas import VideoFlag


class VideoCheck(ABC):
    code: str
    needs_triplets: bool = False
    context = None  # a video.context.Context, set by the runner; a check run alone builds its own when it needs one

    def judge(self, tri: Triplet) -> list[VideoFlag]:
        return []

    def run(self, clip: Clip) -> list[VideoFlag]:
        out: list[VideoFlag] = []
        for tri in triplets(clip):
            out += self.judge(tri)
        return out


def make_flag(clip: Clip, code: str, frames: list[int], confidence: float, expected: str, found: str, bbox_blocks: tuple[int, int, int, int] | None = None,
              detail_ja: str = "", detail_en: str = "") -> VideoFlag:
    """``bbox_blocks`` is (x0, y0, x1, y1) in analysis pixels (None: the whole frame); it is mapped to the file's pixels here."""
    box = None
    if bbox_blocks is not None:
        s = clip.scale
        x0, y0, x1, y1 = bbox_blocks
        box = (round(x0 * s), round(y0 * s), max(1, round((x1 - x0) * s)), max(1, round((y1 - y0) * s)))
    f0 = frames[0]
    return VideoFlag(
        code=code, frame=f0, frames=frames, time=clip.tc(f0), shot=clip.shot_of(f0), bbox=box,  # type: ignore[arg-type]
        confidence=round(confidence, 3), severity=config.VIDEO_SEVERITY[code],  # type: ignore[arg-type]
        message_ja=(config.VIDEO_CODE_MESSAGES["ja"][code] + (f"（{detail_ja}）" if detail_ja else "")),
        message_en=(config.VIDEO_CODE_MESSAGES["en"][code] + (f" ({detail_en})" if detail_en else "")),
        expected=expected, found=found,
    )
