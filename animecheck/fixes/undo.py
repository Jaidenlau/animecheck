"""undo_fix: write a NEW folder with chosen fixes of a fixed copy taken back. Nothing is overwritten and no original is read.

The fixed copy keeps, for every fix, the PNG of the rectangle as it was before (``fixes_undo/<id>.png``) and the pixel hashes
of that rectangle before and after (fixes.json). Undoing a fix checks that the rectangle still holds exactly the fixed pixels,
then puts the kept pixels back. Putting back pixels that existed before is the only thing it does; it never draws.
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from animecheck.fixes.apply import UNDO_DIR
from animecheck.fixes.log import Fix, FixLog, pixel_hash


class UndoError(ValueError):
    """The undo cannot be done safely; the message says why. Nothing has been written when this is raised."""


def load_log(folder: Path) -> FixLog:
    path = folder / "fixes.json"
    if not path.is_file():
        raise UndoError(f"{folder} has no fixes.json: it is not a fixed copy")
    try:
        return FixLog(**json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, OSError) as e:
        raise UndoError(f"cannot read {path}: {e}") from e


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _read(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.array(im.convert("RGBA"))


def undo_fix(fixed: str | Path, out: str | Path, fix_ids: list[str] | None = None) -> list[Fix]:
    """Write ``out`` = a copy of the fixed folder with ``fix_ids`` reverted (every fix when None). Returns the fixes reverted."""
    fixed, out = Path(fixed), Path(out)
    s, o = fixed.resolve(), out.resolve()
    if o == s or s in o.parents or o in s.parents:
        raise UndoError(f"output folder {out} must be separate from {fixed}")
    if o.exists() and any(o.iterdir()):
        raise UndoError(f"output folder {out} already exists and is not empty")
    log = load_log(fixed)
    by_id = {f.id: f for f in log.fixes if f.id}
    if fix_ids is None:
        chosen = [f for f in log.fixes if f.id]
    else:
        unknown = [i for i in fix_ids if i not in by_id]
        if unknown:
            raise UndoError(f"no such fix: {', '.join(unknown)} (applied fixes: {', '.join(by_id) or 'none'})")
        chosen = [by_id[i] for i in dict.fromkeys(fix_ids)]
    if not chosen:
        raise UndoError("there is no fix with undo data to take back")

    keep = [f for f in log.fixes if f not in chosen]
    images: dict[str, np.ndarray] = {}
    for fx in chosen:  # check everything first: all or nothing
        if fx.region is None or not fx.file or not fx.undo_file:
            raise UndoError(f"{fx.id} has no undo data (it was made by an older version)")
        if not (fixed / fx.file).is_file() or not (fixed / fx.undo_file).is_file():
            raise UndoError(f"{fx.id}: {fx.file} or {fx.undo_file} is missing")
        clash = [k.id for k in keep if k.file == fx.file and k.region and _overlap(k.region, fx.region)]
        if clash:
            raise UndoError(f"{fx.id} overlaps {', '.join(clash)} in {fx.file}; undo those together (or use --all)")
        img = images.setdefault(fx.file, _read(fixed / fx.file))
        x, y, w, h = fx.region
        if pixel_hash(img[y : y + h, x : x + w]) != fx.after_hash:
            raise UndoError(f"{fx.id}: {fx.file} was changed after the fix, so it is not undone")
        before = _read(fixed / fx.undo_file)
        if pixel_hash(before) != fx.before_hash:
            raise UndoError(f"{fx.id}: the saved original pixels in {fx.undo_file} do not match their hash")

    shutil.copytree(fixed, out, dirs_exist_ok=True)
    for fx in chosen:
        assert fx.region is not None
        x, y, w, h = fx.region
        images[fx.file][y : y + h, x : x + w] = _read(fixed / fx.undo_file)
    for rel, arr in images.items():
        Image.fromarray(arr, "RGBA").save(out / rel)
    for fx in chosen:
        (out / fx.undo_file).unlink(missing_ok=True)
    new = log.model_copy(update={"fixes": keep, "reverted": [*log.reverted, *chosen]})
    (out / "fixes.json").write_text(new.model_dump_json(indent=2), encoding="utf-8")
    logging.getLogger("animecheck").info("undo cut=%s reverted=%d remaining=%d", fixed.resolve().name, len(chosen), len(keep))
    return chosen
