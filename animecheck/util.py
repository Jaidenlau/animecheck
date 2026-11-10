"""Small shared helpers."""

from __future__ import annotations


def frame_ranges(frames: list[int], joiner: str = " to ") -> str:
    """[7, 8, 12] -> '7 to 8, 12'. Empty list -> ''."""
    if not frames:
        return ""
    parts: list[str] = []
    start = prev = frames[0]
    for f in [*frames[1:], None]:
        if f is not None and f == prev + 1:
            prev = f
            continue
        parts.append(str(start) if start == prev else f"{start}{joiner}{prev}")
        if f is not None:
            start = prev = f
    return ", ".join(parts)
