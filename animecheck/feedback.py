"""Inspector feedback: was a flag correct or a false alarm? Saved locally, never sent anywhere.

The file is ``feedback.json`` in the folder that holds the cut folders (next to the cut, so the cut itself is never modified).
It is keyed by cut folder name, so one file covers a whole episode. ``feedback-summary`` turns it into per-check precision.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from animecheck.schemas import Code, Flag

FILE_NAME = "feedback.json"
Verdict = Literal["correct", "false_alarm"]


class Entry(BaseModel):
    """One inspector decision about one flag. Enough of the flag is kept to summarise without re-running the checks."""

    verdict: Verdict
    code: Code
    layer: str
    drawing: str
    bbox: tuple[int, int, int, int] | None = None
    confidence: float = 0.0
    at: str = ""


class CutFeedback(BaseModel):
    flags: dict[str, Entry] = Field(default_factory=dict)


class FeedbackFile(BaseModel):
    version: int = 1
    cuts: dict[str, CutFeedback] = Field(default_factory=dict)


class CheckTally(BaseModel):
    code: str
    accepted: int = 0
    rejected: int = 0

    @property
    def precision(self) -> float | None:
        total = self.accepted + self.rejected
        return self.accepted / total if total else None


def flag_key(code: str, layer: str, drawing: str, bbox: tuple[int, int, int, int] | list[int] | None) -> str:
    """Identity of a flag across re-runs of the same cut: what it is, where it is."""
    where = ",".join(str(int(v)) for v in bbox) if bbox else "-"
    return f"{code}|{layer}|{drawing}|{where}"


def key_of(flag: Flag) -> str:
    return flag_key(flag.code, flag.layer, flag.drawing, flag.bbox)


def feedback_path(cut_folder: Path) -> Path:
    """``feedback.json`` next to the cut folder (in its parent), never inside it."""
    return cut_folder.resolve().parent / FILE_NAME


def load(path: Path) -> FeedbackFile:
    if not path.is_file():
        return FeedbackFile()
    return FeedbackFile(**json.loads(path.read_text(encoding="utf-8")))


def _write(path: Path, data: FeedbackFile) -> None:
    """Write atomically: a crash or a second click never leaves half a file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".feedback-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data.model_dump_json(indent=1))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def set_verdict(cut_folder: Path, entry: Entry | None, key: str) -> FeedbackFile:
    """Record ``entry`` for the flag ``key`` of this cut, or forget the decision when ``entry`` is None."""
    path = feedback_path(cut_folder)
    data = load(path)
    cut = data.cuts.setdefault(cut_folder.resolve().name, CutFeedback())
    if entry is None:
        cut.flags.pop(key, None)
    else:
        cut.flags[key] = entry.model_copy(update={"at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    if not cut.flags:
        data.cuts.pop(cut_folder.resolve().name, None)
    _write(path, data)
    return data


def verdicts(cut_folder: Path) -> dict[str, str]:
    """The saved decisions for one cut, flag key to verdict."""
    data = load(feedback_path(cut_folder))
    cut = data.cuts.get(cut_folder.resolve().name)
    return {k: e.verdict for k, e in cut.flags.items()} if cut else {}


def summarize(data: FeedbackFile, cut_name: str | None = None) -> list[CheckTally]:
    """Per check: flags accepted and rejected, over every cut in the file or just ``cut_name``."""
    tallies: dict[str, CheckTally] = {}
    for name, cut in data.cuts.items():
        if cut_name is not None and name != cut_name:
            continue
        for e in cut.flags.values():
            t = tallies.setdefault(e.code, CheckTally(code=e.code))
            if e.verdict == "correct":
                t.accepted += 1
            else:
                t.rejected += 1
    return sorted(tallies.values(), key=lambda t: t.code)


def format_summary(tallies: list[CheckTally]) -> str:
    rows = ["code          accepted  rejected  precision"]
    for t in tallies:
        p = "n/a" if t.precision is None else f"{t.precision:.2f}"
        rows.append(f"{t.code:<13} {t.accepted:>8}  {t.rejected:>8}  {p:>9}")
    acc, rej = sum(t.accepted for t in tallies), sum(t.rejected for t in tallies)
    total = acc + rej
    rows.append(f"{'all':<13} {acc:>8}  {rej:>8}  {(f'{acc / total:.2f}' if total else 'n/a'):>9}")
    return "\n".join(rows)


# ---------------------------------------------------------------------------
# Export for training later
# ---------------------------------------------------------------------------


class ExportRow(BaseModel):
    """One line of the export: one flag an inspector judged. ``crop`` is a path relative to the JSONL file, or None."""

    schema_version: int = 1
    cut: str
    code: Code
    layer: str
    drawing: str
    bbox: tuple[int, int, int, int] | None
    confidence: float
    label: Verdict  # correct = the flag was right, false_alarm = it was not
    crop: str | None  # the problem with a little context at 1x, never a whole frame; None when the flag has no box
    cut_hash: str | None  # SHA-256 over the cut folder's files, so a row can be tied to the exact art; None if the cut is gone
    palette_hash: str | None  # SHA-256 of the palette's content
    app_version: str
    at: str


class ExportResult(BaseModel):
    rows: int
    crops: int
    missing_cuts: list[str] = Field(default_factory=list)


def cut_hash(folder: Path) -> str:
    """SHA-256 over a cut folder: every file's relative path and bytes, in sorted order."""
    import hashlib

    h = hashlib.sha256()
    for p in sorted(q for q in folder.rglob("*") if q.is_file()):
        h.update(p.relative_to(folder).as_posix().encode())
        with p.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    return h.hexdigest()


def palette_hash(palette) -> str:  # type: ignore[no-untyped-def]
    import hashlib

    return hashlib.sha256(json.dumps(palette.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


def export_feedback(folder: Path, out: Path) -> ExportResult:
    """Write every saved 正しい / 誤検出 decision under ``folder`` to ``out`` (JSONL) and copy each crop to ``<out stem>_crops/``.

    ``folder`` is the folder holding feedback.json, or one cut folder (then only that cut). Reads the cuts, writes only ``out``
    and the crops folder, and refuses to write inside a cut. Crops are the flag's box with context cut from the drawing (at most
    120 px a side), never a full frame.
    """
    from PIL import Image

    from animecheck import config
    from animecheck.io.cut_folder import CutFormatError, load_cut
    from animecheck.report.closeup import crop_window
    from animecheck.report.overlay import render_drawing

    is_cut = (folder / "cut.json").is_file()
    root = folder.resolve().parent if is_cut else folder.resolve()
    data = load(feedback_path(folder) if is_cut else folder / FILE_NAME)
    out = out.resolve()
    crops_dir = out.with_name(out.stem + "_crops")
    for name in data.cuts:
        cut_dir = root / name
        if cut_dir in (out.parent, crops_dir.parent) or cut_dir in out.parents:
            raise ValueError(f"{out} is inside the cut {cut_dir}; outputs never go into a cut")
    result = ExportResult(rows=0, crops=0)
    lines: list[str] = []
    for name in sorted(data.cuts):
        if is_cut and name != folder.resolve().name:
            continue
        cut_dir = root / name
        try:
            cut = load_cut(cut_dir)
            c_hash, p_hash = cut_hash(cut_dir), palette_hash(cut.palette)
        except (CutFormatError, OSError):
            cut, c_hash, p_hash = None, None, None
            result.missing_cuts.append(name)
        drawings: dict[tuple[str, str], Image.Image] = {}
        for key in sorted(data.cuts[name].flags):
            e = data.cuts[name].flags[key]
            crop_rel: str | None = None
            if cut is not None and e.bbox is not None:
                img = drawings.get((e.layer, e.drawing)) or drawings.setdefault((e.layer, e.drawing), render_drawing(cut, e.layer, e.drawing))
                x0, y0, w, h = crop_window(e.bbox, img.size)
                safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in f"{name}_{e.code}_{e.layer}_{e.drawing}_" + "-".join(map(str, e.bbox)))
                crops_dir.mkdir(parents=True, exist_ok=True)
                img.crop((x0, y0, x0 + w, y0 + h)).save(crops_dir / f"{safe}.png")
                crop_rel = f"{crops_dir.name}/{safe}.png"
                result.crops += 1
            row = ExportRow(cut=name, code=e.code, layer=e.layer, drawing=e.drawing, bbox=e.bbox, confidence=e.confidence,
                            label=e.verdict, crop=crop_rel, cut_hash=c_hash, palette_hash=p_hash, app_version=config.VERSION, at=e.at)
            lines.append(row.model_dump_json())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    result.rows = len(lines)
    return result
