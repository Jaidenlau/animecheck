"""Pydantic data shapes shared by every module."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from animecheck.config import DEFAULT_TOLERANCE_DELTA_E

RGB = tuple[int, int, int]
Severity = Literal["high", "medium", "low"]
Code = Literal[
    "WRONG_COLOR",
    "MISSED_PAINT",
    "DUST",
    "LINE_GAP",
    "WRONG_LAYER",
    "FRAME_ORDER",
    "REGISTRATION",
    "FLICKER",
    "TRACE_LEFT",
]


def _check_rgb(v: RGB | None) -> RGB | None:
    if v is not None and not all(0 <= c <= 255 for c in v):
        raise ValueError(f"RGB values must be 0-255, got {v}")
    return v


class PalettePart(BaseModel):
    name: str
    name_ja: str
    normal: RGB
    shadow: RGB | None = None
    highlight: RGB | None = None
    shadow2: RGB | None = None  # the second, deeper shadow level (影2); its own layer, 影1 is ``shadow``

    @field_validator("normal", "shadow", "highlight", "shadow2")
    @classmethod
    def _rgb_range(cls, v: RGB | None) -> RGB | None:
        return _check_rgb(v)


class Palette(BaseModel):
    """The colour model (palette.json)."""

    character: str
    parts: list[PalettePart]
    line_color: RGB
    trace_colors: dict[str, RGB] = Field(default_factory=dict)
    tolerance_delta_e: float = DEFAULT_TOLERANCE_DELTA_E
    gradients: list[tuple[str, str]] = Field(
        default_factory=list,
        description='Allowed gradient (グラデーション) pairs of colour names, e.g. [["skin", "skin_shadow"]]. A name is a part name '
        "(its normal colour) or part_shadow / part_highlight.",
    )

    def colour_names(self) -> dict[str, RGB]:
        """Every palette colour by the name a ``gradients`` pair uses: ``skin``, ``skin_shadow``, ``skin_highlight``."""
        out: dict[str, RGB] = {}
        for part in self.parts:
            out[part.name] = part.normal
            if part.shadow is not None:
                out[f"{part.name}_shadow"] = part.shadow
            if part.highlight is not None:
                out[f"{part.name}_highlight"] = part.highlight
            if part.shadow2 is not None:
                out[f"{part.name}_shadow2"] = part.shadow2
        return out

    @model_validator(mode="after")
    def _known_gradient_names(self) -> "Palette":
        known = self.colour_names()
        for pair in self.gradients:
            for name in pair:
                if name not in known:
                    raise ValueError(f"gradients: unknown colour {name!r}; choose from {', '.join(sorted(known))}")
        return self

    @field_validator("line_color")
    @classmethod
    def _rgb_range(cls, v: RGB) -> RGB:
        return _check_rgb(v)  # type: ignore[return-value]


class SkipNote(BaseModel):
    """A layer an adapter left out because its name is on the not-checked list (it is not in the cut's files)."""

    name: str
    pattern: str


class SkippedLayer(BaseModel):
    """A layer that is not checked, and why (SPEC 4). ``layer`` is its letter when it is a cel layer of the cut; None for one an
    adapter left out of the import."""

    layer: str | None = None
    name: str
    pattern: str
    source: Literal["cut", "import"] = "cut"
    reason_ja: str
    reason_en: str


class CutMeta(BaseModel):
    """cut.json."""

    cut_id: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps: int = Field(gt=0)
    layers: list[str]
    shadow_on_paint_layer: bool = False
    layer_names: dict[str, str] = Field(default_factory=dict)  # layer letter -> the studio's name for it, e.g. {"C": "特効"}
    skip_layers: list[str] | None = None  # names not checked as paint; None = the default list in config.py, [] = none
    skipped_layers: list[SkipNote] = Field(default_factory=list)  # layers an adapter left out of the import (listed in the report)
    transparent_dir: str | None = None  # folder of transparent-region masks, one PNG per drawing (SPEC 4); absent = none known


class TimeSheet(BaseModel):
    """timesheet.csv: for each layer, the drawing number shown on each frame.

    ``rows[frame][layer]`` is a 4-digit drawing number string, or None when the layer
    is not visible on that frame.
    """

    layers: list[str]
    rows: dict[int, dict[str, str | None]]

    @property
    def frames(self) -> list[int]:
        return sorted(self.rows)

    def drawings(self, layer: str) -> list[str]:
        """Distinct drawing numbers referenced for a layer, in order of first appearance."""
        seen: list[str] = []
        for frame in self.frames:
            d = self.rows[frame].get(layer)
            if d is not None and d not in seen:
                seen.append(d)
        return seen

    def frames_showing(self, layer: str, drawing: str) -> list[int]:
        return [f for f in self.frames if self.rows[f].get(layer) == drawing]


class Cut(BaseModel):
    """A loaded cut. Holds metadata and file paths; pixels are read on demand."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    root: Path
    meta: CutMeta
    palette: Palette
    timesheet: TimeSheet
    # kind ("line", "paint", "shadow", "highlight", "key") -> layer letter -> drawing -> path
    files: dict[str, dict[str, dict[str, Path]]] = Field(default_factory=dict)
    skipped: dict[str, SkippedLayer] = Field(default_factory=dict)  # layer letter -> why it is not checked as paint

    def is_skipped(self, layer: str) -> bool:
        return layer in self.skipped

    def path_for(self, kind: str, layer: str, drawing: str) -> Path | None:
        return self.files.get(kind, {}).get(layer, {}).get(drawing)

    def drawings_on_disk(self, kind: str, layer: str) -> list[str]:
        return sorted(self.files.get(kind, {}).get(layer, {}))


class Flag(BaseModel):
    """One problem found by a check. Every flag explains itself (SPEC 2.6)."""

    code: Code
    layer: str
    drawing: str
    frames: list[int]
    bbox: tuple[int, int, int, int] | None = None  # x, y, w, h; None for frame-level flags
    confidence: float = Field(ge=0.0, le=1.0)
    severity: Severity
    message_ja: str
    message_en: str
    expected: str
    found: str


class Report(BaseModel):
    cut_id: str
    version: str
    created: str  # ISO date
    seconds: float
    frame_count: int
    drawing_count: int
    flags: list[Flag]
    skipped_layers: list[SkippedLayer] = Field(default_factory=list)  # 未検査レイヤー / Not checked
