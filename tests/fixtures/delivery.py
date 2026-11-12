"""Build a hand-made studio delivery folder (PSDs + XDTS + colour model) from a clean synthetic cut.

This is how the import command is tested end to end: a synthetic cut goes out through PSD and XDTS
and must come back in with zero flags.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from animecheck.io.adapters.xdts import IDENTIFIER
from animecheck.io.cut_folder import load_cut, read_rgba
from animecheck.schemas import TimeSheet
from tests.fixtures.psd_builder import L, build_psd, rect

PROFILE_JSON = {
    "studio": "test studio",
    "file_pattern": r"^(?P<cel>[A-Za-z])[_-]?(?P<number>\d{1,4})$",
    "match_on": "name",
    "rules": [
        {"match": "^(線|line)$", "kind": "line"},
        {"match": "^(塗り|paint)$", "kind": "paint"},
        {"match": "^(影|shadow)$", "kind": "shadow"},
    ],
    "ignore": ["^(背景|memo)$"],
}
LAYER_NAMES = {"line": "線", "paint": "塗り", "shadow": "影"}


def xdts_text(sheet: TimeSheet, *, cut: str = "001") -> str:
    """An XDTS the way OpenToonz writes it: an entry only where the cell changes, then an end marker."""
    duration = len(sheet.frames)
    tracks = []
    for no, layer in enumerate(sheet.layers):
        frames, last = [], object()
        for f in sheet.frames:
            cell = sheet.rows[f].get(layer)
            if cell != last:
                value = "SYMBOL_NULL_CELL" if cell is None else str(int(cell))
                frames.append({"frame": f - 1, "data": [{"id": 0, "values": [value]}]})
                last = cell
        frames.append({"frame": duration, "data": [{"id": 0, "values": ["SYMBOL_NULL_CELL"]}]})
        tracks.append({"trackNo": no, "frames": frames})
    doc = {
        "version": 10,
        "header": {"cut": cut, "scene": "1"},
        "timeTables": [{
            "duration": duration,
            "name": f"C{cut}",
            "timeTableHeaders": [{"fieldId": 0, "names": list(sheet.layers)}],
            "fields": [{"fieldId": 0, "tracks": tracks}],
        }],
    }
    return IDENTIFIER + "\n" + json.dumps(doc)


def write_delivery(cut_dir: Path, dst: Path, *, palette: str = "json", extra_layers: tuple[str, ...] = ()) -> Path:
    """PSD per drawing, one .xdts, studio_profile.json, and the colour model as palette.json or model.png.

    ``extra_layers`` adds a full-canvas, visible pixel layer of each name to every PSD (an effect or a background layer, say)."""
    cut = load_cut(cut_dir)
    w, h = cut.meta.width, cut.meta.height
    dst.mkdir(parents=True, exist_ok=True)
    for line_png in sorted((cut_dir / "line").glob("*.png")):
        stem = line_png.stem
        items = [L(LAYER_NAMES[k], read_rgba(cut_dir / k / f"{stem}.png"))
                 for k in ("shadow", "paint", "line") if (cut_dir / k / f"{stem}.png").exists()]
        extras = [L(name, rect(w, h, (0, 0, w, h), (123, 77, 201))) for name in extra_layers]  # a colour no palette has
        (dst / f"{stem}.psd").write_bytes(build_psd(w, h, [*extras, L("背景", rect(w, h, (0, 0, w, h), (255, 255, 255))), *items]))
    (dst / f"C{cut.meta.cut_id}.xdts").write_text(xdts_text(cut.timesheet, cut=cut.meta.cut_id), encoding="utf-8")
    (dst / "studio_profile.json").write_text(json.dumps(PROFILE_JSON, ensure_ascii=False), encoding="utf-8")
    if palette == "json":
        shutil.copy(cut_dir / "palette.json", dst / "palette.json")
    elif palette == "image":
        write_model_png(cut, dst / "model.png")
    return dst


def write_model_png(cut, path: Path) -> None:  # type: ignore[no-untyped-def]
    """Swatches, one row per part: normal, shadow, highlight."""
    img = Image.new("RGBA", (900, 520), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    for r, part in enumerate(cut.palette.parts):
        for c, rgb in enumerate(x for x in (part.normal, part.shadow, part.highlight) if x is not None):
            x, y = 40 + c * 110, 40 + r * 70
            d.rectangle((x, y, x + 69, y + 39), fill=(*rgb, 255))
    img.save(path)
