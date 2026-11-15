"""Colour variants for synthetic cuts (SPEC 7.17): give a clean cut a set of variants and repaint chosen drawings in one of them.

This moves no shape and draws nothing: every pixel whose colour is a colour of the base palette is replaced by the same part's colour in
the chosen variant (an exact match, so it is meant for the flat presets; soft edges and gradients are left as they are). Used to build the
test cuts of the wrong-variant check and nothing else. The source is copied, never modified.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from animecheck.io.cut_folder import load_cut
from animecheck.schemas import DEFAULT_VARIANT, RGB, Palette

PLANES = ("paint", "shadow", "shadow2", "highlight")
FIELDS = ("normal", "shadow", "shadow2", "highlight")

VariantSpec = dict[str, dict[str, dict[str, RGB]]]  # variant -> part -> colour field -> RGB


def _mapping(palette: Palette, variant: str) -> dict[RGB, RGB]:
    """Base colour -> the same part's colour in ``variant``, for every colour that differs."""
    resolved = palette.resolve(variant)
    out: dict[RGB, RGB] = {}
    for a, b in zip(palette.parts, resolved.parts):
        for field in FIELDS:
            old, new = getattr(a, field), getattr(b, field)
            if old is not None and new is not None and tuple(old) != tuple(new):
                out[tuple(old)] = tuple(new)  # type: ignore[assignment]
    return out


def recolour(img: np.ndarray, mapping: dict[RGB, RGB]) -> np.ndarray:
    out = img.copy()
    rgb = img[..., :3].astype(np.int32)
    key = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    for old, new in mapping.items():
        hit = (key == ((old[0] << 16) | (old[1] << 8) | old[2])) & (img[..., 3] > 0)
        out[hit, :3] = new
    return out


def add_variants(
    src: str | Path, out: str | Path, variants: VariantSpec, *, declared: str | None,
    painted: str | dict[tuple[str, str], str] | None = None,
) -> Path:
    """Copy the cut ``src`` to ``out`` with ``variants`` added to its palette and ``declared`` as the cut's variant.

    ``painted`` says which variant each drawing is repainted in: one name for every drawing, or ``{(layer, drawing): name}`` for some
    (the others stay in the base colours). ``None`` leaves every drawing in the base colours.
    """
    src, out = Path(src), Path(out)
    if out.exists():
        raise FileExistsError(out)
    shutil.copytree(src, out)
    pal_path, cut_path = out / "palette.json", out / "cut.json"
    palette = Palette(**{**json.loads(pal_path.read_text(encoding="utf-8")), "variants": variants})
    pal_path.write_text(palette.model_dump_json(indent=2), encoding="utf-8")
    meta = json.loads(cut_path.read_text(encoding="utf-8"))
    if declared is not None:
        meta["variant"] = declared
    cut_path.write_text(json.dumps(meta), encoding="utf-8")
    cut = load_cut(out)
    for plane in PLANES:
        for layer, drawings in cut.files.get(plane, {}).items():
            for drawing, path in drawings.items():
                name = painted if isinstance(painted, str) else (painted or {}).get((layer, drawing))
                if name is None or name == DEFAULT_VARIANT:
                    continue
                img = np.asarray(Image.open(path).convert("RGBA"))
                Image.fromarray(recolour(img, _mapping(palette, name)), "RGBA").save(path)
    return out
