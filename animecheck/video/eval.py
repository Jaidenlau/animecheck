"""Score video flags against an injector's answer key (SPEC 15.8): recall and precision per code."""

from __future__ import annotations

from pydantic import BaseModel

from animecheck import config
from animecheck.video.inject import VideoTruth, VideoTruthError
from animecheck.video.schemas import VideoFlag

MIN_OVERLAP = 0.3


class Score(BaseModel):
    injected: int = 0
    found: int = 0
    flags: int = 0
    true_flags: int = 0

    @property
    def false_alarms(self) -> int:
        return self.flags - self.true_flags

    @property
    def recall(self) -> float | None:
        return self.found / self.injected if self.injected else None

    @property
    def precision(self) -> float | None:
        return self.true_flags / self.flags if self.flags else None


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    iw = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    ih = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    return iw * ih / max(1, min(a[2] * a[3], b[2] * b[3]))


def hits(flag: VideoFlag, t: VideoTruthError) -> bool:
    if flag.code != t.code or not set(flag.frames) & set(t.frames):
        return False
    return flag.bbox is None or t.bbox is None or _overlap(flag.bbox, t.bbox) >= MIN_OVERLAP


def score(truth: VideoTruth, flags: list[VideoFlag], min_confidence: float = config.REPORT_MIN_CONFIDENCE) -> dict[str, Score]:
    shown = [f for f in flags if f.confidence >= min_confidence]
    rows: dict[str, Score] = {c: Score() for c in config.VIDEO_CODES}
    for t in truth.errors:
        rows[t.code].injected += 1
        rows[t.code].found += any(hits(f, t) for f in shown)
    for f in shown:
        rows[f.code].flags += 1
        rows[f.code].true_flags += any(hits(f, t) for t in truth.errors)
    return rows


def merge(parts: list[dict[str, Score]]) -> dict[str, Score]:
    total = {c: Score() for c in config.VIDEO_CODES}
    for part in parts:
        for c, s in part.items():
            for k in ("injected", "found", "flags", "true_flags"):
                setattr(total[c], k, getattr(total[c], k) + getattr(s, k))
    return total


def format_table(scores: dict[str, Score]) -> str:
    r = lambda v: "-" if v is None else f"{v:.2f}"  # noqa: E731
    rows = [["code", "injected", "found", "flags", "false_alarms", "recall", "precision"]]
    for c in config.VIDEO_CODES:
        s = scores[c]
        rows.append([c, str(s.injected), str(s.found), str(s.flags), str(s.false_alarms), r(s.recall), r(s.precision)])
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join("  ".join(v.ljust(widths[0]) if i == 0 else v.rjust(widths[i]) for i, v in enumerate(row)) for row in rows)
