"""PaintBucket-Character adapter (test data): one character's ``gt`` / ``line`` frames and ``colorbook.yml`` -> v0 cut folders.

PaintBucket-Character (the BasicPBC dataset, non-commercial, for testing only) holds 3D-rendered anime-style cels. A character folder has

* ``gt/NNNN.png``   the finished painted frame: flat aliased colours (alpha 0 or 255), the dark line colours baked in;
* ``line/NNNN.png`` the line art: black ink plus blue, green and red region-guide lines (colour lines, which a finished cel paints over);
* ``colorbook.yml`` the colour model: ``part name: [[r g b] x4]`` = highlight, normal, shadow, second shadow (``null`` when unused).

Conversion (pure Pillow and numpy; PyYAML is not a dependency, the colour book is read with a regular expression)

* **paint**: ``gt`` as it is, so the cut is a finished cel;
* **line**: only the black ink of ``line`` (the colour lines are guides, not finished line art; keeping them would make every cut a
  TRACE_LEFT case for a reason that has nothing to do with the cel);
* **palette**: every colour of the colour book as parts (highlight, normal, shadow; a second shadow becomes ``<part> (shadow 2)``), plus
  the dark line colours that appear in ``gt`` but are not in the book (the line colours of the cel, e.g. black), which the book does
  not list because they belong to the linework;
* **cut.json**: one layer ``A``, shadows are part of the paint (``shadow_on_paint_layer``);
* **clips**: ``frames_per_cut`` consecutive frames per cut, each its own drawing on its own frame.

Never modifies the source. The dataset is not shipped with this project and no frame of it is committed anywhere.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel

from animecheck.schemas import RGB, Palette, PalettePart

DARK_LINE_MAX_LUMA = 90  # a gt colour not in the colour book and darker than this is a line colour of the cel
_ENTRY = re.compile(r"\[\s*(\d+)\s+(\d+)\s+(\d+)\s*\]|null")
_LINE = re.compile(r"^(?P<name>.+?):\s*\[(?P<body>.*)\]\s*$")


class PbcError(ValueError):
    pass


class PbcConversion(BaseModel):
    cuts: list[str]
    frames: int
    size: tuple[int, int]


def parse_colorbook(text: str) -> list[tuple[str, list[RGB | None]]]:
    """``[(part name, [highlight, normal, shadow, shadow2])]``; an unused slot is None."""
    out: list[tuple[str, list[RGB | None]]] = []
    for raw in text.splitlines():
        m = _LINE.match(raw.strip())
        if m is None:
            continue
        slots: list[RGB | None] = [None if not g[0] else (int(g[0]), int(g[1]), int(g[2])) for g in _ENTRY.findall(m["body"])]
        slots += [None] * (4 - len(slots))
        out.append((m["name"].strip(), slots[:4]))
    return out


def palette_from_colorbook(book: list[tuple[str, list[RGB | None]]], extra_line_colors: list[RGB], character: str, tolerance: float = 2.0) -> Palette:
    parts: list[PalettePart] = []
    for name, (hi, normal, shadow, shadow2) in book:
        base = normal or hi or shadow
        if base is None:
            continue
        parts.append(PalettePart(name=name, name_ja=name, normal=base, shadow=shadow if shadow != base else None,
                                 highlight=hi if hi not in (None, base) else None))
        if shadow2 is not None and shadow2 not in (base, shadow):
            parts.append(PalettePart(name=f"{name} (shadow 2)", name_ja=f"{name}（影2）", normal=shadow2))
    for i, rgb in enumerate(extra_line_colors, 1):
        parts.append(PalettePart(name=f"line colour {i}", name_ja=f"線の色{i}", normal=rgb))
    return Palette(character=character, parts=parts, line_color=(0, 0, 0), tolerance_delta_e=tolerance,
                   trace_colors={"red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0)})


def _luma(c: RGB) -> float:
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _frames(char_dir: Path) -> list[str]:
    gt = {p.stem for p in (char_dir / "gt").glob("*.png")}
    line = {p.stem for p in (char_dir / "line").glob("*.png")}
    return sorted(gt & line)


def convert_character(char_dir: str | Path, out_dir: str | Path, *, frames_per_cut: int = 8, starts: list[int] | None = None,
                      max_cuts: int | None = None) -> PbcConversion:
    """Write ``out_dir/<character>_<first frame>`` cut folders from one character folder (gt/, line/, colorbook.yml)."""
    char_dir, out_dir = Path(char_dir), Path(out_dir)
    book_path = char_dir / "colorbook.yml"
    if not book_path.is_file() or not (char_dir / "gt").is_dir() or not (char_dir / "line").is_dir():
        raise PbcError(f"{char_dir} is not a PaintBucket-Character folder (needs gt/, line/ and colorbook.yml)")
    names = _frames(char_dir)
    if len(names) < frames_per_cut:
        raise PbcError(f"{char_dir} has {len(names)} frames with both gt and line, fewer than {frames_per_cut}")
    book = parse_colorbook(book_path.read_text(encoding="utf-8"))
    in_book = {c for _, slots in book for c in slots if c is not None}
    starts = starts if starts is not None else list(range(0, len(names) - frames_per_cut + 1, max(frames_per_cut, 40)))
    if max_cuts is not None:
        starts = starts[:max_cuts]
    cuts: list[str] = []
    size = (0, 0)
    for start in starts:
        chosen = names[start : start + frames_per_cut]
        if len(chosen) < frames_per_cut:
            continue
        dest = out_dir / f"{char_dir.name}_{chosen[0]}"
        if dest.exists() and any(dest.iterdir()):
            raise FileExistsError(f"{dest} already exists and is not empty")
        (dest / "line").mkdir(parents=True, exist_ok=True)
        (dest / "paint").mkdir(parents=True, exist_ok=True)
        dark: set[RGB] = set()
        for i, stem in enumerate(chosen, 1):
            with Image.open(char_dir / "gt" / f"{stem}.png") as im:
                gt = np.array(im.convert("RGBA"))
            with Image.open(char_dir / "line" / f"{stem}.png") as im:
                ln = np.array(im.convert("RGBA"))
            if gt.shape != ln.shape:
                raise PbcError(f"{stem}: gt and line differ in size")
            ink = (ln[..., 3] > 127) & (ln[..., :3].max(axis=2) < 40)  # black only: blue, green and red lines are guides
            line = np.zeros_like(ln)
            line[ink] = (0, 0, 0, 255)
            Image.fromarray(line, "RGBA").save(dest / "line" / f"A_{i:04d}.png")
            Image.fromarray(gt, "RGBA").save(dest / "paint" / f"A_{i:04d}.png")
            opaque = gt[gt[..., 3] > 0][:, :3]
            dark |= {tuple(int(v) for v in c) for c in np.unique(opaque, axis=0) if tuple(int(v) for v in c) not in in_book and _luma(tuple(c)) < DARK_LINE_MAX_LUMA}  # type: ignore[arg-type]
            size = (gt.shape[1], gt.shape[0])
        palette = palette_from_colorbook(book, sorted(dark), character=char_dir.name)
        (dest / "palette.json").write_text(palette.model_dump_json(indent=2), encoding="utf-8")
        (dest / "cut.json").write_text(json.dumps({"cut_id": dest.name, "width": size[0], "height": size[1], "fps": 24, "layers": ["A"],
                                                   "shadow_on_paint_layer": True}), encoding="utf-8")
        (dest / "timesheet.csv").write_text("frame,A\n" + "".join(f"{i},{i:04d}\n" for i in range(1, frames_per_cut + 1)), encoding="utf-8")
        cuts.append(dest.name)
    return PbcConversion(cuts=cuts, frames=len(cuts) * frames_per_cut, size=size)
