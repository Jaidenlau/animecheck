"""PSD adapter: one finished drawing in a PSD -> our v0 line / paint / shadow / highlight PNGs.

Needs the optional ``psd`` extra (``pip install -e ".[psd]"``, which adds psd-tools).

Every studio names its layers differently, so the mapping lives in a per-studio ``studio_profile.json``
(see ``examples/studio_profile.json``) that you write once per studio.

Assumptions (made because we have no real studio PSDs; each is checked or reported, none is silent)
---------------------------------------------------------------------------------------------------
* One PSD is one drawing. The file name gives the drawing number and usually the cel letter
  (``A_0001.psd``, ``A0001.psd``, ``B-12.psd``), through the profile's ``file_pattern``. The pattern
  must have a ``(?P<number>...)`` group and may have ``(?P<cel>...)``. The cel letter is upper-cased.
* Layers are told apart by name only. Each rule is a regular expression (case-insensitive, searched
  anywhere in the text) tried in order; the first match gives the kind: line, paint, shadow or
  highlight. ``match_on`` chooses the text: ``"name"`` (the layer's own name) or ``"path"`` (group
  names and layer name joined with ``/``, for studios that keep one group per cel layer: a rule can then
  capture the cel with ``(?P<cel>[A-Z])`` and that beats the file name).
* Layers are searched inside groups. Only pixel layers are read. Text, shape, smart-object and
  adjustment layers are skipped with a note.
* Hidden layers (and everything inside a hidden group) are skipped, because a hidden layer is
  guidance, not art. Set ``"skip_hidden": false`` to read them.
* Layers matching an ``ignore`` pattern are skipped. A visible layer matching no rule is skipped and
  listed in the notes, so a wrong profile is easy to see.
* A visible pixel layer whose name (or path, with ``match_on: "path"``) is on the not-checked list is not
  imported: effect, camera and background layers are not checked as paint (SPEC 4). The list is the profile's
  ``skip_layers``, or ``config.SKIP_LAYER_NAMES`` when the profile has none. Each such layer is recorded
  (``PsdDrawing.skipped``, then cut.json ``skipped_layers``) so the report lists it under 未検査レイヤー / Not checked.
  The ``ignore`` patterns are tried first.
* Several layers mapped to the same cel and kind are merged, bottom to top, with normal alpha-over.
* Pixels are read raw. Layer opacity, blend mode, layer masks and clipping are NOT applied, because
  flat paint must keep its exact RGB for the checks. Each one found on a read layer is reported in
  the notes, since the PSD would look different in Photoshop than the PNG does.
* RGB colour, 8 bits per channel only. CMYK, grayscale, indexed and 16/32-bit are refused. No ICC
  colour conversion is applied.
* A PSD that maps no layer at all is refused: the profile is almost certainly wrong.

The PSD is only ever read. PNGs are written to a new location and existing files are never overwritten.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from animecheck import config
from animecheck.layers import match_skip

try:
    from psd_tools import PSDImage
    from psd_tools.constants import BlendMode, ColorMode
except ImportError as e:  # pragma: no cover - exercised only without the extra
    raise ImportError('the PSD adapter needs psd-tools: pip install -e ".[psd]"') from e

Kind = Literal["line", "paint", "shadow", "highlight"]
KINDS: tuple[str, ...] = ("line", "paint", "shadow", "highlight")
DEFAULT_FILE_PATTERN = r"^(?P<cel>[A-Za-z])[_-]?(?P<number>\d{1,4})$"
MAX_DRAWING = 9999


class PsdImportError(ValueError):
    """The PSD or the studio profile cannot be used."""


class Rule(BaseModel):
    match: str
    kind: Kind


class StudioProfile(BaseModel):
    """studio_profile.json: how one studio's layer names map to our kinds."""

    studio: str = ""
    file_pattern: str = DEFAULT_FILE_PATTERN
    match_on: Literal["name", "path"] = "name"
    rules: list[Rule]
    ignore: list[str] = Field(default_factory=list)
    skip_hidden: bool = True
    skip_layers: list[str] | None = None  # layer names not checked as paint; None = config.SKIP_LAYER_NAMES, [] = none

    @model_validator(mode="after")
    def _check(self) -> StudioProfile:
        if not self.rules:
            raise ValueError("a studio profile needs at least one rule")
        try:
            pattern = re.compile(self.file_pattern)
            for text in [r.match for r in self.rules] + self.ignore:
                re.compile(text)
        except re.error as e:
            raise ValueError(f"bad regular expression: {e}") from e
        if "number" not in pattern.groupindex:
            raise ValueError("file_pattern needs a (?P<number>...) group")
        return self


def load_profile(path: str | Path) -> StudioProfile:
    try:
        return StudioProfile(**json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        if isinstance(e, ValidationError):
            first = e.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            detail = f"{where}: {first['msg']}" if where else first["msg"]
        else:
            detail = str(e)
        raise PsdImportError(f"cannot use the studio profile {path}: {detail}") from e


class PsdDrawing(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    source: Path
    number: str  # four digits
    size: tuple[int, int]  # width, height
    planes: dict[str, dict[str, np.ndarray]]  # cel letter -> kind -> canvas-sized RGBA
    notes: list[str] = Field(default_factory=list)
    skipped: list[tuple[str, str]] = Field(default_factory=list)  # (layer name or path, the skip-list entry it matched): not imported


class PsdConversion(BaseModel):
    drawings: list[tuple[str, str]]  # (cel, number) written
    files: list[Path]
    size: tuple[int, int]
    notes: list[str]
    skipped_layers: list[tuple[str, str]] = Field(default_factory=list)  # (name, entry), every layer left out as not-checked, once each


def _rx(text: str) -> re.Pattern[str]:
    return re.compile(text, re.IGNORECASE)


def _walk(parent, path: list[str], hidden: bool):  # type: ignore[no-untyped-def]
    """Leaf layers with their group path and whether they are hidden by themselves or a group."""
    for layer in parent:
        now_hidden = hidden or not layer.visible
        if layer.is_group():
            yield from _walk(layer, path + [layer.name], now_hidden)
        else:
            yield layer, path, now_hidden


def _place(layer, width: int, height: int) -> np.ndarray | None:  # type: ignore[no-untyped-def]
    """The layer's raw pixels on a canvas-sized RGBA array, or None when it has no pixels."""
    try:
        try:
            im = layer.topil(apply_icc=False)
        except TypeError:
            im = layer.topil()
    except Exception as e:  # psd-tools raises a variety of errors on broken data
        raise PsdImportError(f"cannot read the pixels of layer {layer.name!r}: {e}") from e
    if im is None:
        return None
    arr = np.asarray(im.convert("RGBA"))
    left, top = layer.offset
    out = np.zeros((height, width, 4), np.uint8)
    x0, y0 = max(left, 0), max(top, 0)
    x1, y1 = min(left + arr.shape[1], width), min(top + arr.shape[0], height)
    if x1 <= x0 or y1 <= y0:
        return None
    out[y0:y1, x0:x1] = arr[y0 - top : y1 - top, x0 - left : x1 - left]
    return out


def _layer_notes(layer) -> list[str]:  # type: ignore[no-untyped-def]
    notes: list[str] = []
    if layer.opacity != 255:
        notes.append(f"layer {layer.name!r}: opacity {layer.opacity}/255 not applied (raw pixels used)")
    if layer.blend_mode != BlendMode.NORMAL:
        notes.append(f"layer {layer.name!r}: blend mode {layer.blend_mode.name} not applied (raw pixels used)")
    if layer.has_mask():
        notes.append(f"layer {layer.name!r}: layer mask not applied")
    if layer.clipping_layer:
        notes.append(f"layer {layer.name!r}: clipping not applied")
    return notes


def read_psd(path: str | Path, profile: StudioProfile) -> PsdDrawing:
    """Read one PSD (one drawing) into canvas-sized RGBA planes, by cel letter and kind."""
    path = Path(path)
    try:
        psd = PSDImage.open(path)
    except Exception as e:
        raise PsdImportError(f"cannot read {path.name} as a PSD: {e}") from e
    if psd.color_mode != ColorMode.RGB or psd.depth != 8:
        raise PsdImportError(
            f"{path.name}: {psd.color_mode.name} at {psd.depth} bits per channel is not supported "
            "(RGB, 8 bits only); convert it in Photoshop first"
        )
    width, height = psd.width, psd.height

    m = re.match(profile.file_pattern, path.stem)
    if not m:
        raise PsdImportError(f"{path.name}: the file name does not match the profile's file_pattern {profile.file_pattern!r}")
    number_n = int(m.group("number"))
    if number_n > MAX_DRAWING:
        raise PsdImportError(f"{path.name}: drawing number {number_n} does not fit four digits")
    number = f"{number_n:04d}"
    file_cel = (m.groupdict().get("cel") or "").upper() or None

    rules = [(_rx(r.match), r.kind) for r in profile.rules]
    ignores = [_rx(p) for p in profile.ignore]
    notes: list[str] = []
    skipped: list[tuple[str, str]] = []
    skip_list = config.SKIP_LAYER_NAMES if profile.skip_layers is None else profile.skip_layers
    stacks: dict[tuple[str, str], list[np.ndarray]] = {}

    for layer, group_path, hidden in _walk(psd, [], False):
        subject = layer.name if profile.match_on == "name" else "/".join([*group_path, layer.name])
        if any(p.search(subject) for p in ignores):
            notes.append(f"layer {subject!r}: ignored by the profile")
            continue
        if layer.kind != "pixel":
            notes.append(f"layer {subject!r}: a {layer.kind} layer, not read (only pixel layers are)")
            continue
        if hidden and profile.skip_hidden:
            notes.append(f"layer {subject!r}: hidden, skipped")
            continue
        listed = match_skip(subject, skip_list)
        if listed is not None:
            skipped.append((subject, listed))
            notes.append(f"layer {subject!r}: not checked, on the skip list ({listed!r}); not imported")
            continue
        hit = next(((rx.search(subject), kind) for rx, kind in rules if rx.search(subject)), None)
        if hit is None:
            notes.append(f"layer {subject!r}: matches no rule, skipped")
            continue
        match, kind = hit
        cel = (match.groupdict().get("cel") or "").upper() or file_cel
        if not cel or not re.fullmatch(r"[A-Z]", cel):
            raise PsdImportError(
                f"{path.name}: cannot tell which cel layer {subject!r} belongs to; the file name and the rule "
                "both lack a single-letter (?P<cel>...)"
            )
        pixels = _place(layer, width, height)
        notes += _layer_notes(layer)
        if pixels is None:
            notes.append(f"layer {subject!r}: no pixels inside the canvas, skipped")
            continue
        stacks.setdefault((cel, kind), []).append(pixels)

    if not stacks:
        raise PsdImportError(f"{path.name}: no layer matched any rule of the profile; check the layer names and the rules")

    planes: dict[str, dict[str, np.ndarray]] = {}
    for (cel, kind), layers in sorted(stacks.items()):  # layers are bottom to top
        merged = Image.fromarray(layers[0], "RGBA")
        for upper in layers[1:]:
            merged = Image.alpha_composite(merged, Image.fromarray(upper, "RGBA"))
        if len(layers) > 1:
            notes.append(f"cel {cel} {kind}: {len(layers)} layers merged bottom to top")
        planes.setdefault(cel, {})[kind] = np.asarray(merged).copy()
    for cel, have in planes.items():
        for kind in ("line", "paint"):
            if kind not in have:
                notes.append(f"cel {cel}: no {kind} layer found")
    return PsdDrawing(source=path, number=number, size=(width, height), planes=planes, notes=notes, skipped=skipped)


def drawing_files(drawing: PsdDrawing, out_dir: str | Path) -> list[Path]:
    """Where ``write_drawing`` would put each PNG: ``<out>/<kind>/<cel>_<number>.png``."""
    out = Path(out_dir)
    return [out / kind / f"{cel}_{drawing.number}.png" for cel in sorted(drawing.planes) for kind in KINDS if kind in drawing.planes[cel]]


def write_drawing(drawing: PsdDrawing, out_dir: str | Path) -> list[Path]:
    """Write the PNGs. Refuses, before writing anything, if any file already exists."""
    targets = drawing_files(drawing, out_dir)
    clash = [p for p in targets if p.exists()]
    if clash:
        raise PsdImportError(f"refusing to overwrite {clash[0]}")
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        cel, kind = target.stem.split("_")[0], target.parent.name
        Image.fromarray(drawing.planes[cel][kind], "RGBA").save(target)
    return targets


def convert_psds(paths: list[str | Path], profile: StudioProfile, out_dir: str | Path) -> PsdConversion:
    """Convert several PSDs (all the drawings of a cut) into one cut folder's line/paint/... folders.

    Everything is read and checked first; nothing is written unless every file is usable, every
    canvas has the same size, and no two files give the same cel and number.
    """
    drawings = [read_psd(p, profile) for p in paths]
    if not drawings:
        raise PsdImportError("no PSD files given")
    sizes = {d.size for d in drawings}
    if len(sizes) > 1:
        raise PsdImportError(f"the PSDs have different canvas sizes: {sorted(sizes)}")
    seen: dict[tuple[str, str], Path] = {}
    for d in drawings:
        for cel in d.planes:
            key = (cel, d.number)
            if key in seen:
                raise PsdImportError(f"{d.source.name} and {seen[key].name} are both drawing {cel}_{d.number}")
            seen[key] = d.source
    files: list[Path] = []
    for d in drawings:
        clash = [p for p in drawing_files(d, out_dir) if p.exists()]
        if clash:
            raise PsdImportError(f"refusing to overwrite {clash[0]}")
    for d in drawings:
        files += write_drawing(d, out_dir)
    notes = [f"{d.source.name}: {n}" for d in drawings for n in d.notes]
    skipped = sorted({pair for d in drawings for pair in d.skipped})
    return PsdConversion(drawings=sorted(seen), files=files, size=drawings[0].size, notes=notes, skipped_layers=skipped)
