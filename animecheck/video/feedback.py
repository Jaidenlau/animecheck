"""正しい / 誤検出 on video flags (SPEC 15.5 Output): saved next to the report, never sent anywhere, exported with crops for ``export-feedback``."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from animecheck import config
from animecheck.video.schemas import VideoCode, VideoReport

FILE_NAME = "video_feedback.json"
Verdict = Literal["correct", "false_alarm"]


class Entry(BaseModel):
    verdict: Verdict
    code: VideoCode
    frame: int
    time: str
    bbox: tuple[int, int, int, int] | None = None
    confidence: float = 0.0
    at: str = ""


class VideoFeedback(BaseModel):
    version: int = 1
    clip: str = ""
    flags: dict[str, Entry] = Field(default_factory=dict)


class ExportRow(BaseModel):
    kind: str = "video"
    clip: str
    code: str
    frame: int
    time: str
    bbox: tuple[int, int, int, int] | None
    confidence: float
    label: str
    crop: str | None
    app_version: str
    at: str


def flag_key(code: str, frame: int, bbox: tuple[int, int, int, int] | list[int] | None) -> str:
    where = ",".join(str(int(v)) for v in bbox) if bbox else "-"
    return f"{code}|{frame}|{where}"


def load(folder: Path) -> VideoFeedback:
    p = folder / FILE_NAME
    if not p.is_file():
        return VideoFeedback()
    try:
        return VideoFeedback.model_validate_json(p.read_text(encoding="utf-8"))
    except ValueError:
        return VideoFeedback()


def _write(folder: Path, data: VideoFeedback) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(data.model_dump_json(indent=2))
    os.replace(tmp, folder / FILE_NAME)


def save(folder: Path, report: VideoReport, code: str, frame: int, bbox: list[int] | None, verdict: str | None) -> VideoFeedback:
    """Record (or, with ``verdict`` None, clear) the decision about the flag at ``code`` / ``frame`` / ``bbox``. The flag must exist in the report."""
    match = next((f for f in report.flags if f.code == code and f.frame == frame and (list(f.bbox) if f.bbox else None) == (list(bbox) if bbox else None)), None)
    if match is None:
        raise ValueError("no such flag in this report")
    data = load(folder)
    data.clip = report.info.name
    key = flag_key(code, frame, bbox)
    if verdict is None:
        data.flags.pop(key, None)
    elif verdict in ("correct", "false_alarm"):
        data.flags[key] = Entry(verdict=verdict, code=match.code, frame=frame, time=match.time, bbox=match.bbox, confidence=match.confidence, at=datetime.now(timezone.utc).isoformat(timespec="seconds"))  # type: ignore[arg-type]
    else:
        raise ValueError("verdict must be 'correct' or 'false_alarm'")
    _write(folder, data)
    return data


def export(folder: Path, out: Path) -> tuple[int, int]:
    """Every saved decision as one JSONL line, with the flag's crop (frames n-1, n, n+1) copied beside ``out``. Returns (rows, crops)."""
    report = VideoReport.model_validate_json((folder / "video_report.json").read_text(encoding="utf-8"))
    data = load(folder)
    out = out.resolve()
    if folder.resolve() in (out.parent, *out.parents) and out.parent != folder.resolve():
        raise ValueError(f"{out} is inside the report folder; write it somewhere else")
    crops_dir = out.with_name(out.stem + "_crops")
    lines, crops = [], 0
    for key in sorted(data.flags):
        e = data.flags[key]
        crop_rel = None
        for i, f in enumerate(report.flags):
            if f.code == e.code and f.frame == e.frame and flag_key(f.code, f.frame, f.bbox) == key and str(i) in report.crops and (folder / report.crops[str(i)]).is_file():
                crops_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(folder / report.crops[str(i)], crops_dir / Path(report.crops[str(i)]).name)
                crop_rel = f"{crops_dir.name}/{Path(report.crops[str(i)]).name}"
                crops += 1
        lines.append(ExportRow(clip=data.clip, code=e.code, frame=e.frame, time=e.time, bbox=e.bbox, confidence=e.confidence, label=e.verdict, crop=crop_rel, app_version=config.VERSION, at=e.at).model_dump_json())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return len(lines), crops
