"""Frame number <-> HH:MM:SS:FF. The frame base is the rounded frame rate (23.976 -> 24); drop-frame is not used."""

from __future__ import annotations


def timecode(frame: int, fps: float) -> str:
    base = max(1, round(fps))
    seconds, ff = divmod(max(0, frame), base)
    minutes, ss = divmod(seconds, 60)
    hh, mm = divmod(minutes, 60)
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"
