"""Practice pack helpers (SPEC Step 17): hand a cut out as plain PNGs, take the edited PNGs back as a new cut.

``export_edit_pngs`` writes what the camera sees on every frame (``render_frame``) to ``<cut>/edit/frame_NNNN.png``. A person
draws on those in any paint app (Preview's Markup is enough). ``import_edits`` compares each edited PNG with a fresh render of
the original, finds the pixels that changed and writes them into a NEW folder ``<cut>_edited`` (the original is never touched):

* white ink                     erases line and paint there (the cel is transparent over white);
* red, blue or green ink        a trace line: goes on the line layer in that colour;
* dark ink                      a line: goes on the line layer in the palette's line colour;
* any other colour              paint: goes on the paint layer, and the line under it is cleared.

Soft edges (a paint app anti-aliases a dot) are handled per mark: the mark's ink colour is the pixel that differs most from the
original, and only pixels covered at least half that much are used, so a red dot is a red dot and not a ring of pink paint.
Nothing is drawn by Passato: every changed pixel is a pixel the person drew. This is for practice and testing, not a studio feature.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pydantic import BaseModel

from animecheck.io.cut_folder import load_cut
from animecheck.report.overlay import render_frame

EDIT_DIR = "edit"
CHANGE_TOLERANCE = 24  # a pixel counts as edited when a channel differs by more than this (paint apps shift colours a little)
INK_SHARE = 0.5  # of a mark's strongest difference, a pixel needs at least this share to count (drops anti-aliasing halos)
WHITE_MIN = 235
DARK_MAX = 90
TRACE_MAX_DISTANCE = 120  # RGB distance to a palette trace colour for ink to count as a trace line


class PracticeError(ValueError):
    pass


class PracticeResult(BaseModel):
    out: str
    frames_edited: list[int]
    marks: int
    erased_px: int
    line_px: int
    trace_px: int
    paint_px: int


def edit_path(cut_dir: Path, frame: int) -> Path:
    return cut_dir / EDIT_DIR / f"frame_{frame:04d}.png"


def export_edit_pngs(cut_dir: str | Path) -> list[Path]:
    """Write every frame of the cut as ``edit/frame_NNNN.png`` (full size, no marks). Returns the files."""
    folder = Path(cut_dir)
    cut = load_cut(folder)
    out = []
    for n in cut.timesheet.frames:
        path = edit_path(folder, n)
        path.parent.mkdir(exist_ok=True)
        render_frame(cut, n).save(path, format="PNG")
        out.append(path)
    return out


def _free_folder(src: Path) -> Path:
    for n in range(1, 100):
        out = src.with_name(f"{src.name}_edited" + ("" if n == 1 else f"_{n}"))
        if not out.exists():
            return out
    raise PracticeError(f"too many {src.name}_edited folders next to the cut")


def _rgba(path: Path, size: tuple[int, int]) -> np.ndarray:
    if not path.is_file():
        return np.zeros((size[1], size[0], 4), np.uint8)
    with Image.open(path) as im:
        return np.array(im.convert("RGBA").crop((0, 0, *size)))


def _classify(ink: np.ndarray, line_rgb: tuple[int, int, int], traces: list[tuple[int, int, int]]) -> str:
    if int(ink.min()) >= WHITE_MIN:
        return "erase"
    if traces:
        d = min(float(np.linalg.norm(ink.astype(float) - np.array(t, float))) for t in traces)
        if d <= TRACE_MAX_DISTANCE and int(ink.max()) - int(ink.min()) > 120:
            return "trace"
    if int(ink.max()) < DARK_MAX:
        return "line"
    return "paint"


def import_edits(cut_dir: str | Path) -> PracticeResult:
    """Read ``edit/frame_NNNN.png`` of a cut and write the edits into a new sibling folder ``<cut>_edited``."""
    src = Path(cut_dir)
    cut = load_cut(src)
    layer = cut.meta.layers[0]
    w, h = cut.meta.width, cut.meta.height
    line_rgb = tuple(cut.palette.line_color)
    traces = [tuple(v) for v in cut.palette.trace_colors.values()]
    edits: dict[str, dict[str, np.ndarray]] = {}  # drawing -> {"line": arr, "paint": arr, ...} in memory until written
    frames_edited: list[int] = []
    totals = {"marks": 0, "erase": 0, "line": 0, "trace": 0, "paint": 0}
    for n in cut.timesheet.frames:
        path = edit_path(src, n)
        if not path.is_file():
            continue
        with Image.open(path) as im:
            if im.size != (w, h):
                raise PracticeError(f"{path.name} is {im.size[0]}x{im.size[1]}; it must stay {w}x{h} (do not resize or crop)")
            edited = np.array(im.convert("RGB")).astype(np.int16)
        before = np.array(render_frame(cut, n)).astype(np.int16)
        diff = np.abs(edited - before).max(axis=2)
        changed = (diff > CHANGE_TOLERANCE).astype(np.uint8)
        if not changed.any():
            continue
        drawing = cut.timesheet.rows[n][layer]
        slot = edits.setdefault(drawing, {})
        for plane in ("line", "paint", "shadow", "highlight"):
            if plane not in slot:
                p = cut.path_for(plane, layer, drawing)
                if p is not None:
                    slot[plane] = _rgba(p, (w, h))
        # marks are joined across small gaps so one stroke is one mark
        n_marks, comp = cv2.connectedComponents(cv2.dilate(changed, np.ones((5, 5), np.uint8)), connectivity=8)
        frames_edited.append(n)
        for m in range(1, n_marks):
            mask = (comp == m) & (changed > 0)
            if not mask.any():
                continue
            strongest = diff[mask].max()
            keep = mask & (diff >= INK_SHARE * strongest)
            ys, xs = np.nonzero(keep)
            ink = edited[ys, xs][int(np.argmax(diff[ys, xs]))].astype(np.uint8)
            kind = _classify(ink, line_rgb, traces)  # type: ignore[arg-type]
            totals["marks"] += 1
            totals[kind] += int(keep.sum())
            line, paint = slot.get("line"), slot.get("paint")
            if kind == "erase":
                for arr in slot.values():
                    arr[keep, 3] = 0
            elif kind == "paint" and paint is not None:
                paint[keep, :3] = ink
                paint[keep, 3] = 255
                if line is not None:
                    line[keep, 3] = 0
            elif line is not None:
                line[keep, :3] = ink if kind == "trace" else np.array(line_rgb, np.uint8)
                line[keep, 3] = 255
    if not frames_edited:
        raise PracticeError(f"no edits found: nothing in {src / EDIT_DIR} differs from the cut (draw on a frame_NNNN.png there and save it)")
    out = _free_folder(src)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns(EDIT_DIR, "feedback.json"))
    for drawing, planes in edits.items():
        for plane, arr in planes.items():
            Image.fromarray(arr, "RGBA").save(out / plane / f"{layer}_{drawing}.png")
    result = PracticeResult(out=str(out), frames_edited=frames_edited, marks=totals["marks"], erased_px=totals["erase"],
                            line_px=totals["line"], trace_px=totals["trace"], paint_px=totals["paint"])
    (out / "practice_import.json").write_text(json.dumps(result.model_dump(), indent=2), encoding="utf-8")
    return result


def frame_of(name: str) -> int | None:
    m = re.fullmatch(r"frame_(\d+)\.png", name)
    return int(m.group(1)) if m else None
