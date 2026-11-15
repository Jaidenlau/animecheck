"""Load the v0 cut folder format (SPEC.md Section 4) into a Cut.

Loading is lazy: the Cut holds validated metadata and file paths. Pixels are read
with ``read_rgba``. Missing or extra drawing files are NOT errors here; reporting
them is the frame-order check's job.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import ValidationError

from animecheck.layers import skipped_cel_layers
from animecheck.materials import classify_layers, skipped_note
from animecheck.schemas import Cut, CutMeta, Palette, StudioSpec, TimeSheet

KINDS = ("line", "paint", "shadow", "shadow2", "highlight", "key")
_NAME = re.compile(r"^([A-Za-z])_(\d{4})\.png$")


class CutFormatError(ValueError):
    """The folder is not a readable v0 cut."""


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise CutFormatError(f"missing required file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise CutFormatError(f"{path} is not valid JSON: {e}") from e


def _read_timesheet(path: Path, layers: list[str]) -> TimeSheet:
    if not path.is_file():
        raise CutFormatError(f"missing required file: {path}")
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        if not header or header[0] != "frame":
            raise CutFormatError(f"{path}: first column must be 'frame'")
        sheet_layers = header[1:]
        unknown = [c for c in sheet_layers if c not in layers]
        if unknown:
            raise CutFormatError(f"{path}: layers {unknown} not listed in cut.json")
        rows: dict[int, dict[str, str | None]] = {}
        for i, row in enumerate(reader, start=2):
            try:
                frame = int(row["frame"])
            except (TypeError, ValueError) as e:
                raise CutFormatError(f"{path} line {i}: bad frame number") from e
            if frame in rows:
                raise CutFormatError(f"{path} line {i}: duplicate frame {frame}")
            # Keep drawing numbers as strings so '0001' keeps its zero padding.
            rows[frame] = {c: ((row[c] or "").strip() or None) for c in sheet_layers}
    return TimeSheet(layers=sheet_layers, rows=rows)


def _scan_files(
    root: Path, folders: tuple[str, ...] = KINDS, kind_names: dict[str, str] | None = None,
) -> dict[str, dict[str, dict[str, Path]]]:
    files: dict[str, dict[str, dict[str, Path]]] = {}
    for name in folders:
        kind = (kind_names or {}).get(name, name)
        folder = root / name
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.png")):
            m = _NAME.match(p.name)
            if m:  # odd names (duplicates like 'A_0005 (1).png') are the frame-order check's concern
                files.setdefault(kind, {}).setdefault(m.group(1), {})[m.group(2)] = p
    return files


def load_cut(path: str | Path, use_masks: bool = True) -> Cut:
    """Read a cut folder. ``use_masks=False`` ignores the transparent-region masks (to see what the heuristics do alone)."""
    root = Path(path)
    if not root.is_dir():
        raise CutFormatError(f"not a folder: {root}")
    try:
        meta = CutMeta(**_read_json(root / "cut.json"))
    except ValidationError as e:
        raise CutFormatError(f"{root / 'cut.json'}: {e}") from e
    for r in meta.reused:
        if r.layer not in meta.layers:
            raise CutFormatError(f"{root / 'cut.json'}: reused cel {r.layer}_{r.drawing}: layer {r.layer} is not a layer of this cut ({', '.join(meta.layers)})")
    for h in meta.holds:
        if h.layer is not None and h.layer not in meta.layers:
            raise CutFormatError(f"{root / 'cut.json'}: holds {h.start}-{h.end}: layer {h.layer} is not a layer of this cut ({', '.join(meta.layers)})")
    if meta.delivered is not None and not (root / meta.delivered).exists():
        raise CutFormatError(f"{root / 'cut.json'}: delivered frames not found: {root / meta.delivered} / 納品フレームが見つかりません: {root / meta.delivered}")
    raw_palette = Palette(**_read_json(root / "palette.json"))
    try:
        palette = raw_palette.resolve(meta.variant)  # the colours every check judges this cut against (SPEC 4, colour variants)
    except ValueError as e:
        raise CutFormatError(f"{root / 'cut.json'}: {e}") from e
    variants = {name: raw_palette.resolve(name) for name in raw_palette.variant_names()} if raw_palette.variants else {}
    timesheet = _read_timesheet(root / "timesheet.csv", meta.layers)
    files = _scan_files(root)
    if use_masks and meta.transparent_dir:
        files.update(_scan_files(root, (meta.transparent_dir,), kind_names={meta.transparent_dir: "transparent"}))
    try:
        skipped = skipped_cel_layers(root, meta, [*meta.layers, *(la for kind in KINDS for la in files.get(kind, {}))])
    except ValueError as e:
        raise CutFormatError(str(e)) from e
    materials: dict[str, str] = {}
    if meta.detect_materials:  # a background animation or a 3D CG layer is not painted from the colour model (SPEC 7.21)
        materials = classify_layers(root, meta, palette, files, set(skipped))
        for layer, kind in materials.items():
            if kind in ("background", "cg"):
                skipped[layer] = skipped_note(layer, meta.layer_names.get(layer, layer), kind)
    return Cut(root=root, meta=meta, palette=palette, timesheet=timesheet, files=files, skipped=skipped, studio=_read_studio(root), variants=variants,
               materials=materials)


def _read_studio(root: Path) -> StudioSpec | None:
    """studio_profile.json beside the cut, if any. A file that cannot be read gives None: the checks that need it then say nothing."""
    path = root / "studio_profile.json"
    if not path.is_file():
        return None
    try:
        return StudioSpec(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def read_rgba(path: Path) -> np.ndarray:
    """Read a PNG as an (H, W, 4) uint8 array."""
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"))
