"""What fix_cut did, written to fixes.json."""

from __future__ import annotations

import hashlib

import numpy as np
from pydantic import BaseModel

from animecheck.schemas import RGB


def pixel_hash(region: np.ndarray) -> str:
    """SHA-256 of an RGBA pixel block (shape and bytes). The hash is all fixes.json keeps of the pixels' content."""
    a = np.ascontiguousarray(region, dtype=np.uint8)
    return hashlib.sha256(str(a.shape).encode() + a.tobytes()).hexdigest()


class Fix(BaseModel):
    id: str = ""  # fix-001, fix-002, ... set by fix_cut; --fix takes it
    code: str
    layer: str
    drawing: str
    kind: str  # which image was edited: "line" or "paint"
    action: str
    bbox: tuple[int, int, int, int]
    pixels: int
    color: RGB | None = None
    # Undo data (set by fix_cut). ``region`` is the rectangle (x, y, w, h) the fix may have changed; the hashes are over that
    # rectangle's RGBA pixels in the original and in the fixed file; ``file`` is the image inside the output folder and
    # ``undo_file`` the PNG of the original rectangle kept in the output folder (never image data in a log).
    region: tuple[int, int, int, int] | None = None
    file: str = ""
    before_hash: str = ""
    after_hash: str = ""
    undo_file: str = ""


class Unfixed(BaseModel):
    code: str
    layer: str
    drawing: str
    bbox: tuple[int, int, int, int] | None
    reason: str


class FixLog(BaseModel):
    cut_id: str
    source: str
    fixes: list[Fix]
    unfixed: list[Unfixed]
    reverted: list[Fix] = []  # fixes taken back by ``undo-fix``; they are no longer applied in this folder
