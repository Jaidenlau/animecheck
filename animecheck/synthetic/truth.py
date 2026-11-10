"""Ground truth written next to every synthetic cut (SPEC.md Section 6).

``bbox`` uses the corner format of the SPEC example, [x0, y0, x1, y1] with x1/y1 exclusive.
Note: ``Flag.bbox`` in schemas.py is (x, y, w, h); the evaluator must convert.

Fields beyond the SPEC example are additive and omitted from the JSON when empty:
``plane`` (line/paint/shadow, where the damage is), ``frames`` (timesheet frames affected),
``drawings`` (all drawings involved, e.g. both halves of a swap) and ``boxes`` (one box per
individual speck for DUST, since ``bbox`` is their union).
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from animecheck.schemas import Code

Box = tuple[int, int, int, int]


class TruthError(BaseModel):
    code: Code
    layer: str
    drawing: str
    bbox: Box | None = None
    part: str | None = None
    note: str = ""
    plane: str | None = None
    frames: list[int] = Field(default_factory=list)
    drawings: list[str] = Field(default_factory=list)
    boxes: list[Box] = Field(default_factory=list)


class Truth(BaseModel):
    cut_id: str
    errors: list[TruthError]


def write_truth(truth: Truth, path: str | Path) -> None:
    data = truth.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    data.setdefault("errors", [])
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_truth(path: str | Path) -> Truth:
    return Truth(**json.loads(Path(path).read_text(encoding="utf-8")))
