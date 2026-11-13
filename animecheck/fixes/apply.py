"""fix_cut: apply the two deterministic fixes to a copy of a cut. Originals are never written."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from PIL import Image

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.dust import DustCheck
from animecheck.checks.missed_paint import MissedPaintCheck, painted_mask
from animecheck.fixes.dust_remove import remove_dust
from animecheck.fixes.fill_missed import fill_missed
from animecheck.fixes.log import Fix, FixLog, Unfixed, pixel_hash
from animecheck.io.cut_folder import load_cut
from animecheck.schemas import Flag


def _check_destination(src: Path, out: Path) -> None:
    s, o = src.resolve(), out.resolve()
    if o == s or s in o.parents or o in s.parents:
        raise ValueError(f"output folder {out} must be separate from the original {src}")
    if o.exists() and any(o.iterdir()):
        raise ValueError(f"output folder {out} already exists and is not empty")


def _save(path: Path, arr) -> None:  # type: ignore[no-untyped-def]
    Image.fromarray(arr, "RGBA").save(path)


UNDO_DIR = "fixes_undo"


def _seal(out: Path, fixes: list[Fix], original, fixed, rel: str, ids: list[str]) -> None:  # type: ignore[no-untyped-def]
    """Fill in each fix's undo data: its file, the hashes of its rectangle before and after, and a PNG of the original rectangle."""
    for fx in fixes:
        assert fx.region is not None
        x, y, w, h = fx.region
        before = original[y : y + h, x : x + w]
        fx.file = rel
        fx.before_hash, fx.after_hash = pixel_hash(before), pixel_hash(fixed[y : y + h, x : x + w])
        fx.id = f"fix-{len(ids) + 1:03d}"
        ids.append(fx.id)
        fx.undo_file = f"{UNDO_DIR}/{fx.id}.png"
        (out / UNDO_DIR).mkdir(exist_ok=True)
        Image.fromarray(before, "RGBA").save(out / fx.undo_file)


def fix_cut(src: str | Path, out: str | Path) -> FixLog:
    src, out = Path(src), Path(out)
    _check_destination(src, out)
    cut = load_cut(src)
    dust = DustCheck().run(cut)
    missed = MissedPaintCheck().run(cut)
    shutil.copytree(src, out, dirs_exist_ok=True)

    log = FixLog(cut_id=cut.meta.cut_id, source=str(src), fixes=[], unfixed=[])
    ids: list[str] = []  # fix ids handed out so far, in application order

    def for_drawing(flags: list[Flag], layer: str, drawing: str) -> list[Flag]:
        return [f for f in flags if (f.layer, f.drawing) == (layer, drawing)]

    for layer, drawing in rg.iter_drawings(cut, "line"):
        line = rg.load(cut, "line", layer, drawing)
        assert line is not None
        d_flags = for_drawing(dust, layer, drawing)
        if d_flags:
            fixed_line, fixes = remove_dust(line, d_flags)
            if fixes:
                _save(out / "line" / f"{layer}_{drawing}.png", fixed_line)
                _seal(out, fixes, line, fixed_line, f"line/{layer}_{drawing}.png", ids)
            log.fixes += fixes
            done = {f.bbox for f in fixes}
            log.unfixed += [
                Unfixed(code="DUST", layer=f.layer, drawing=f.drawing, bbox=f.bbox,
                        reason=f"confidence {f.confidence:.2f} is below {config.FIX_DUST_MIN_CONFIDENCE}")
                for f in d_flags if f.bbox not in done
            ]
        m_flags = for_drawing(missed, layer, drawing)
        paint = rg.load(cut, "paint", layer, drawing)
        if m_flags and paint is not None:
            covered = painted_mask(cut, layer, drawing, line.shape[:2])
            fixed_paint, fixes, unfixed = fill_missed(paint, line, covered, cut.palette, m_flags)
            if fixes:
                _save(out / "paint" / f"{layer}_{drawing}.png", fixed_paint)
                _seal(out, fixes, paint, fixed_paint, f"paint/{layer}_{drawing}.png", ids)
            log.fixes += fixes
            log.unfixed += unfixed
            handled = {f.bbox for f in fixes} | {u.bbox for u in unfixed}
            log.unfixed += [
                Unfixed(code="MISSED_PAINT", layer=f.layer, drawing=f.drawing, bbox=f.bbox, reason="not eligible for an automatic fill")
                for f in m_flags if f.bbox not in handled
            ]
    (out / "fixes.json").write_text(log.model_dump_json(indent=2), encoding="utf-8")
    logging.getLogger("animecheck").info("fixed cut=%s fixes=%d unfixed=%d", src.resolve().name, len(log.fixes), len(log.unfixed))
    return log
