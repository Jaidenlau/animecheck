"""Data shapes of the video report (pydantic, like the rest of the project)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

VideoCode = Literal["COLOR_POP", "ELEMENT_DROP", "JITTER", "FRAME_DUP_DROP", "BLANK_FRAME", "CUT_EDGE_FRAME", "VIDEO_SPEC", "INTERLACE_COMB", "BLOCK_BANDING"]


class VideoInfo(BaseModel):
    name: str
    width: int
    height: int
    fps: float
    frame_count: int


class Shot(BaseModel):
    index: int
    start: int  # first frame, 0-based
    end: int  # last frame, inclusive
    start_tc: str
    end_tc: str


class VideoFlag(BaseModel):
    """One problem found in a clip. ``frame`` is the first odd frame (0-based); ``frames`` lists every frame of the odd picture."""

    code: VideoCode
    frame: int
    frames: list[int]
    time: str  # HH:MM:SS:FF
    shot: int
    bbox: tuple[int, int, int, int] | None = None  # x, y, w, h in the file's own pixels; None for a whole-frame problem
    confidence: float = Field(ge=0.0, le=1.0)
    severity: Literal["high", "medium", "low"]
    message_ja: str
    message_en: str
    expected: str
    found: str


class VideoReport(BaseModel):
    version: str
    created: str
    seconds: float
    info: VideoInfo
    shots: list[Shot]
    flags: list[VideoFlag]
    crops: dict[str, str] = Field(default_factory=dict)  # flag index (as text) -> crop file name, relative to the report folder
