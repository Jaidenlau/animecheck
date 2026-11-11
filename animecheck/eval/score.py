"""Precision and recall per check against truth.json (SPEC section 10).

truth.json boxes are corner format ``[x0, y0, x1, y1]`` (SPEC 6 example); Flag boxes are
``(x, y, w, h)``. A flag is a hit when its code, layer and drawing match and, if both have boxes,
they overlap by at least ``EVAL_MIN_OVERLAP`` of the smaller box. A truth error with no box is
frame-level: a matching drawing is enough.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from animecheck import config
from animecheck.schemas import Flag


class TruthError(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str
    layer: str | None = None
    drawing: str | None = None
    bbox: tuple[int, int, int, int] | None = None  # x0, y0, x1, y1


class Truth(BaseModel):
    cut_id: str
    errors: list[TruthError]


class CodeScore(BaseModel):
    model_config = ConfigDict(frozen=True)

    injected: int = 0
    found: int = 0  # truth errors hit by at least one flag
    flags: int = 0  # flags considered
    true_flags: int = 0  # flags that hit some truth error
    false_alarms: int = 0

    @property
    def missed(self) -> int:
        return self.injected - self.found

    @property
    def precision(self) -> float | None:
        return self.true_flags / self.flags if self.flags else None

    @property
    def recall(self) -> float | None:
        return self.found / self.injected if self.injected else None


def load_truth(path: str | Path) -> Truth:
    return Truth.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


def _overlap(flag_box: tuple[int, int, int, int], truth_box: tuple[int, int, int, int]) -> float:
    fx, fy, fw, fh = flag_box
    tx0, ty0, tx1, ty1 = truth_box
    iw = min(fx + fw, tx1) - max(fx, tx0)
    ih = min(fy + fh, ty1) - max(fy, ty0)
    if iw <= 0 or ih <= 0:
        return 0.0
    smaller = min(fw * fh, (tx1 - tx0) * (ty1 - ty0))
    return iw * ih / smaller if smaller > 0 else 0.0


def _hits(flag: Flag, truth: TruthError) -> bool:
    if flag.code != truth.code:
        return False
    if truth.layer is not None and flag.layer != truth.layer:
        return False
    if truth.drawing is not None and flag.drawing != truth.drawing:
        return False
    if truth.bbox is None or flag.bbox is None:
        return True
    return _overlap(flag.bbox, truth.bbox) >= config.EVAL_MIN_OVERLAP


def score_cut(
    truth: Truth, flags: Iterable[Flag], min_confidence: float = config.REPORT_MIN_CONFIDENCE
) -> dict[str, CodeScore]:
    considered = [f for f in flags if f.confidence >= min_confidence]
    tally: dict[str, dict[str, int]] = {}

    def row(code: str) -> dict[str, int]:
        return tally.setdefault(code, dict(injected=0, found=0, flags=0, true_flags=0, false_alarms=0))

    for t in truth.errors:
        r = row(t.code)
        r["injected"] += 1
        r["found"] += any(_hits(f, t) for f in considered)
    for f in considered:
        r = row(f.code)
        r["flags"] += 1
        if any(_hits(f, t) for t in truth.errors):
            r["true_flags"] += 1
        else:
            r["false_alarms"] += 1
    return {code: CodeScore(**v) for code, v in tally.items()}


def false_alarm_flags(
    truth: Truth, flags: Iterable[Flag], min_confidence: float = config.REPORT_MIN_CONFIDENCE
) -> list[Flag]:
    """The reported flags that hit no injected error. On a clean cut (no errors) that is every flag."""
    return [f for f in flags if f.confidence >= min_confidence and not any(_hits(f, t) for t in truth.errors)]


def merge(scores: Iterable[dict[str, CodeScore]]) -> dict[str, CodeScore]:
    total: dict[str, dict[str, int]] = {}
    for per_cut in scores:
        for code, s in per_cut.items():
            t = total.setdefault(code, dict.fromkeys(CodeScore.model_fields, 0))
            for k in t:
                t[k] += getattr(s, k)
    return {code: CodeScore(**v) for code, v in total.items()}


def score_folders(
    root: str | Path,
    run_checks: Callable[[Path], list[Flag]],
    min_confidence: float = config.REPORT_MIN_CONFIDENCE,
) -> dict[str, CodeScore]:
    """Score every ``*_broken`` folder under ``root`` that has a truth.json."""
    per_cut: list[dict[str, CodeScore]] = []
    for folder in sorted(Path(root).glob("*_broken")):
        if (folder / "truth.json").is_file():
            per_cut.append(score_cut(load_truth(folder / "truth.json"), run_checks(folder), min_confidence))
    return merge(per_cut)


def format_table(scores: dict[str, CodeScore]) -> str:
    ordered = [c for c in config.CODES if c in scores] + sorted(c for c in scores if c not in config.CODES)
    ratio = lambda v: "-" if v is None else f"{v:.2f}"  # noqa: E731
    header = ["code", "injected", "found", "missed", "false_alarms", "precision", "recall"]
    body = [
        [c, s.injected, s.found, s.missed, s.false_alarms, ratio(s.precision), ratio(s.recall)]
        for c in ordered
        for s in [scores[c]]
    ]
    widths = [max(len(str(r[i])) for r in [header, *body]) for i in range(len(header))]
    fmt = lambda r: "  ".join(str(v).ljust(widths[0]) if i == 0 else str(v).rjust(widths[i]) for i, v in enumerate(r))  # noqa: E731
    return "\n".join(fmt(r) for r in [header, *body])
