"""What fix_cut did, written to fixes.json."""

from __future__ import annotations

from pydantic import BaseModel

from animecheck.schemas import RGB


class Fix(BaseModel):
    code: str
    layer: str
    drawing: str
    kind: str  # which image was edited: "line" or "paint"
    action: str
    bbox: tuple[int, int, int, int]
    pixels: int
    color: RGB | None = None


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
