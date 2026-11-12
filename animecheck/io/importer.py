"""Turn a studio delivery folder into our v0 cut folder (SPEC.md Section 4).

A delivery folder holds, anywhere under it:

* one PSD per drawing (``A_0001.psd``): read with the PSD adapter and a ``studio_profile.json``;
* one timing sheet: a single ``*.xdts`` (read with the XDTS importer), or a ``timesheet.csv`` already
  in our format;
* the colour model, handed in as a ``Palette`` (the caller reads ``palette.json`` or samples a swatch
  image; naming the parts needs a person, so it is not done here).

Nothing in the delivery folder is touched. The cut is built in a hidden sibling folder and moved to
``out`` only when every step worked and the result loads as a cut, so a failed import leaves nothing.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

from animecheck.io.adapters.psd import PsdImportError, StudioProfile, convert_psds
from animecheck.io.adapters.xdts import XdtsError, parse_xdts, timesheet_csv
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.schemas import CutMeta, Palette, SkipNote


class DeliveryError(ValueError):
    """The delivery folder cannot be turned into a cut."""


class DeliveryResult(BaseModel):
    out: Path
    cut_id: str
    drawings: int
    frames: int
    size: tuple[int, int]
    notes: list[str] = Field(default_factory=list)


def _files(src: Path, suffix: str) -> list[Path]:
    return sorted(p for p in src.rglob("*") if p.is_file() and p.suffix.lower() == suffix and not p.name.startswith("."))


def import_delivery(
    src: str | Path,
    out: str | Path,
    *,
    profile: StudioProfile,
    palette: Palette,
    layer_map: dict[str, str] | None = None,
    fps: int = 24,
    cut_id: str | None = None,
    shadow_on_paint_layer: bool | None = None,
) -> DeliveryResult:
    src, out = Path(src), Path(out)
    if not src.is_dir():
        raise DeliveryError(f"not a folder: {src}")
    if out.resolve() == src.resolve() or src.resolve() in out.resolve().parents:
        raise DeliveryError(f"the output folder {out} must be outside the delivery folder {src}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise DeliveryError(f"{out} already exists and is not empty; refusing to overwrite")

    psds = _files(src, ".psd")
    if not psds:
        raise DeliveryError(f"no .psd files under {src}")
    xdts = _files(src, ".xdts")
    csv_sheet = src / "timesheet.csv"
    if len(xdts) > 1:
        raise DeliveryError(f"{len(xdts)} .xdts files under {src} ({', '.join(p.name for p in xdts)}); keep one per cut")
    if not xdts and not csv_sheet.is_file():
        raise DeliveryError(f"no timing sheet under {src}: expected one .xdts file or a timesheet.csv")

    notes: list[str] = []
    header_cut: str | None = None
    try:
        if xdts:
            parsed = parse_xdts(xdts[0], layer_map=layer_map)
            sheet_text, sheet_layers, frames = timesheet_csv(parsed.timesheet), parsed.timesheet.layers, len(parsed.timesheet.frames)
            header_cut = parsed.cut
            notes += [f"{xdts[0].name}: {n}" for n in parsed.ignored]
        else:
            sheet_text = csv_sheet.read_text(encoding="utf-8")
            sheet_layers, frames = [], max(sheet_text.count("\n") - 1, 0)
    except (XdtsError, OSError, UnicodeDecodeError) as e:
        raise DeliveryError(str(e)) from e

    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out.name}.importing-", dir=out.parent))
    try:
        try:
            converted = convert_psds(psds, profile, work)
        except PsdImportError as e:
            raise DeliveryError(str(e)) from e
        notes += converted.notes
        cels = sorted({cel for cel, _ in converted.drawings})
        layers = sorted(set(sheet_layers) | set(cels))
        has_shadow = any(p.parent.name == "shadow" for p in converted.files)
        if shadow_on_paint_layer is None:
            shadow_on_paint_layer = not has_shadow
            if not has_shadow:
                notes.append("no shadow layer in the delivery: shadow_on_paint_layer set, so the wrong-layer check is skipped")
        meta = CutMeta(
            cut_id=cut_id or header_cut or src.resolve().name, width=converted.size[0], height=converted.size[1],
            fps=fps, layers=layers, shadow_on_paint_layer=shadow_on_paint_layer,
            skip_layers=profile.skip_layers,  # the studio's own list travels with the cut; None keeps the default in config.py
            skipped_layers=[SkipNote(name=n, pattern=p) for n, p in converted.skipped_layers],  # listed in the report, not imported
        )
        (work / "cut.json").write_text(meta.model_dump_json(), encoding="utf-8")
        (work / "palette.json").write_text(palette.model_dump_json(indent=2), encoding="utf-8")
        (work / "timesheet.csv").write_text(sheet_text, encoding="utf-8")
        try:
            cut = load_cut(work)  # the result must be a readable cut
        except (CutFormatError, ValueError) as e:
            raise DeliveryError(f"the imported cut is not valid: {e}") from e
        if out.exists():
            out.rmdir()
        work.rename(out)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return DeliveryResult(
        out=out, cut_id=meta.cut_id, drawings=len(converted.drawings), frames=len(cut.timesheet.frames),
        size=converted.size, notes=notes,
    )
