"""Pydantic data shapes shared by every module."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer, model_validator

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
    "SEMI_TRANSPARENT",
    "LINE_COLOR",
    "ALPHA_HOLE",
    "CANVAS_SPEC",
    "NAMING",
    "LAYER_COUNT",
    "SHAPE_JUMP",
    "WRONG_VARIANT",
    "REUSE_MISMATCH",
    "HOLD_BROKEN",
    "OFF_MODEL",
    "TIMING_MISMATCH",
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


DEFAULT_VARIANT = "default"  # the name of the colour set that palette.json's own ``parts`` form (SPEC 4, colour variants)


class PartColours(BaseModel):
    """One part's colours in a colour variant (色変え). A colour left out is the base palette's colour for that part."""

    normal: RGB | None = None
    shadow: RGB | None = None
    shadow2: RGB | None = None
    highlight: RGB | None = None

    @field_validator("normal", "shadow", "shadow2", "highlight")
    @classmethod
    def _rgb_range(cls, v: RGB | None) -> RGB | None:
        return _check_rgb(v)


class Palette(BaseModel):
    """The colour model (palette.json)."""

    character: str
    parts: list[PalettePart]
    line_color: RGB
    trace_colors: dict[str, RGB] = Field(default_factory=dict)
    line_colors: list[RGB] = Field(default_factory=list, description="Colours the line layer may use besides line_color (coloured lines, 色トレス); empty = only line_color.")
    tolerance_delta_e: float = DEFAULT_TOLERANCE_DELTA_E
    gradients: list[tuple[str, str]] = Field(
        default_factory=list,
        description='Allowed gradient (グラデーション) pairs of colour names, e.g. [["skin", "skin_shadow"]]. A name is a part name '
        "(its normal colour) or part_shadow / part_highlight.",
    )
    variants: dict[str, dict[str, PartColours]] = Field(
        default_factory=dict,
        description="Named colour variants (色変え: night, sunset, filtered). Each maps a part name to the colours that differ from the base "
        f"palette; a part or colour left out is the base's. The base itself is the variant {DEFAULT_VARIANT!r}. cut.json says which one a cut uses.",
    )

    @model_serializer(mode="wrap")
    def _omit_empty_variants(self, handler):  # type: ignore[no-untyped-def]
        out = handler(self)
        if not out.get("variants"):
            out.pop("variants", None)  # a palette without variants writes the same JSON as before
        return out

    def variant_names(self) -> list[str]:
        """Every colour set this palette holds, the base first (just the base when there are no variants)."""
        return [DEFAULT_VARIANT, *self.variants]

    def resolve(self, name: str | None) -> "Palette":
        """The palette of one variant as a plain palette (no ``variants``): the base with that variant's colours laid over it."""
        if name is None or name == DEFAULT_VARIANT:
            return self.model_copy(update={"variants": {}})
        if name not in self.variants:
            raise ValueError(f"unknown colour variant {name!r}; this palette has {', '.join(self.variant_names())}")
        over = self.variants[name]
        parts = []
        for part in self.parts:
            if part.name not in over:
                parts.append(part)
                continue
            patch = {k: v for k, v in over[part.name].model_dump().items() if v is not None}
            parts.append(part.model_copy(update=patch))
        return self.model_copy(update={"parts": parts, "variants": {}})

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
    def _known_variants(self) -> "Palette":
        names = {p.name for p in self.parts}
        for variant, over in self.variants.items():
            if variant == DEFAULT_VARIANT:
                raise ValueError(f"variants: {DEFAULT_VARIANT!r} is the base palette's own name; choose another")
            for part in over:
                if part not in names:
                    raise ValueError(f"variants[{variant!r}]: unknown part {part!r}; choose from {', '.join(sorted(names))}")
        return self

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


class CanvasSpec(BaseModel):
    """What a studio requires of every drawing file (studio_profile.json, ``canvas``). Every field is optional: only the ones given are checked."""

    model_config = ConfigDict(extra="ignore")

    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    dpi: float | None = Field(default=None, gt=0)
    bit_depth: int | None = Field(default=None, ge=1, le=32)


class NamingSpec(BaseModel):
    """How a studio names things (studio_profile.json, ``naming``): regular expressions for the drawing file name (without .png) and for a layer's name."""

    model_config = ConfigDict(extra="ignore")

    file_pattern: str | None = None
    layer_pattern: str | None = None


class StudioSpec(BaseModel):
    """The cut-level part of studio_profile.json. The file also carries the PSD import rules (see io/adapters/psd.py); unknown keys are ignored here."""

    model_config = ConfigDict(extra="ignore")

    studio: str = ""
    canvas: CanvasSpec | None = None
    naming: NamingSpec | None = None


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
    source: Literal["cut", "import", "auto"] = "cut"
    reason_ja: str
    reason_en: str


class ReusedCel(BaseModel):
    """A cel this cut takes from another cut (兼用, ``cut.json`` ``reused``): it must be the same picture as the original (SPEC 7.18)."""

    layer: str
    drawing: str = Field(pattern=r"^\d{4}$")
    source: str = Field(min_length=1, description="Folder of the original cut: relative to this cut's folder, or absolute.")
    source_layer: str | None = None  # the original's layer; default is ``layer``
    source_drawing: str | None = Field(default=None, pattern=r"^\d{4}$")  # the original's drawing; default is ``drawing``
    tolerance: int | None = Field(default=None, ge=0, le=255)  # levels of 255 a pixel may differ by; default config.COMPARE_PIXEL_TOLERANCE


class Hold(BaseModel):
    """A hold (止め) the timesheet declares: frames ``start`` to ``end`` (inclusive) in which the picture must not change (SPEC 7.19)."""

    layer: str | None = None  # one layer; None = every checked layer
    start: int = Field(ge=1)
    end: int = Field(ge=1)

    @model_validator(mode="after")
    def _ordered(self) -> "Hold":
        if self.end < self.start:
            raise ValueError(f"holds: end frame {self.end} is before start frame {self.start}")
        return self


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
    holds: list[Hold] = Field(default_factory=list)  # holds (止め) in which nothing may change, SPEC 7.19
    reused: list[ReusedCel] = Field(default_factory=list)  # cels taken from other cuts (兼用), SPEC 7.18
    detect_materials: bool = True  # tell background animation and 3D CG layers from cels by their pixels and skip them (SPEC 7.21); false = check every layer as a cel
    delivered: str | None = None  # the delivered frames of this cut (a video file or a folder of numbered frame images, relative to the cut folder), for the timing check (SPEC 7.22); absent = none
    variant: str | None = None  # the colour variant (色変え) this cut is meant to be painted in (palette.json ``variants``); None = the base palette

    @model_serializer(mode="wrap")
    def _omit_unset_extras(self, handler):  # type: ignore[no-untyped-def]
        out = handler(self)
        for key in ("variant", "reused", "holds", "delivered"):
            if not out.get(key):
                out.pop(key, None)
        if out.get("detect_materials", True):
            out.pop("detect_materials", None)  # a cut that does not use the newer keys writes the same JSON as before
        return out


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
    studio: StudioSpec | None = None  # studio_profile.json in the cut folder, when there is one and it can be read
    materials: dict[str, str] = Field(default_factory=dict)  # layer letter -> "background", "cg", "textured" or "crowd" (SPEC 7.21); a plain cel layer is not listed
    variants: dict[str, Palette] = Field(default_factory=dict)  # every colour variant resolved, base as "default"; empty when palette.json has none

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
