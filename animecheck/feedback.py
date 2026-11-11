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
