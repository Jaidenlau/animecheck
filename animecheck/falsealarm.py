"""False-alarm filter v0 (SPEC 18): a logistic regression, numpy only, that can lower the confidence of a flag that looks like a false alarm.

OFF BY DEFAULT. It is never part of ``run_all``; a person turns it on (``check --false-alarm-filter MODEL``). It only ever *lowers* a confidence (never raises
one, never adds a flag), and only for a flag that would be shown (at or above the display line): the flag moves to the low-confidence list, it is not deleted.

Features of one flag (``featurize``): its confidence; which check raised it (one-hot) and that times the confidence (a per-check calibration); whether it has a box
and the box's size and shape; and statistics of the crop around the flag as it appears in the report (the composite of the drawing on white, ``feedback`` writes the same
crop for every judged flag): brightness and its spread, how much is ink, how much is not paper, edge density, number of distinct colours, saturation, crop size.
The same function reads a row of a ``feedback.jsonl`` and a flag of a cut, so the model can learn from both.

Training (``train``): regularised logistic regression by gradient descent on standardised features, classes weighted to balance (false alarms are rare).
``choose_threshold`` picks the highest probability below which a flag is demoted such that no injected error in the training data loses all its flags: a recall loss
on the data it learned from is never accepted. ``score_rows`` measures precision and recall with the filter off and on, the numbers the recommendation is based on.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from animecheck import config
from animecheck.schemas import Flag

CODES: tuple[str, ...] = tuple(config.CODES)
CROP_FEATURES = ("lum_mean", "lum_std", "ink", "not_paper", "edges", "colours", "saturation", "crop_size")
FEATURE_NAMES: tuple[str, ...] = (
    ("confidence", "has_box", "log_w", "log_h", "log_area", "log_aspect")
    + tuple(f"code_{c}" for c in CODES) + tuple(f"code_{c}_x_conf" for c in CODES) + CROP_FEATURES
)
DEMOTED_CONFIDENCE = 0.5  # a demoted flag lands just under the display line, in the low-confidence list


def crop_stats(crop: np.ndarray | None) -> list[float]:
    """Statistics of an (H, W, 3) uint8 crop of the report's picture (drawing on white); zeros when there is no crop."""
    if crop is None or crop.size == 0:
        return [0.0] * len(CROP_FEATURES)
    rgb = crop[..., :3].astype(np.float32)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    gx = np.abs(np.diff(lum, axis=1)).mean() if lum.shape[1] > 1 else 0.0
    gy = np.abs(np.diff(lum, axis=0)).mean() if lum.shape[0] > 1 else 0.0
    q = (rgb.astype(np.uint8) >> 4).astype(np.uint16)
    colours = len(np.unique((q[..., 0] << 8) | (q[..., 1] << 4) | q[..., 2]))
    sat = (rgb.max(axis=2) - rgb.min(axis=2)) / 255.0
    return [float(lum.mean() / 255.0), float(lum.std() / 255.0), float((lum < 100).mean()), float((lum < 240).mean()),
            float((gx + gy) / 255.0), math.log1p(colours), float(sat.mean()), math.log1p(lum.size)]


def featurize(code: str, bbox: Sequence[int] | None, confidence: float, crop: np.ndarray | None) -> np.ndarray:
    """The feature vector (``FEATURE_NAMES``) of one flag."""
    has = bbox is not None
    w, h = (bbox[2], bbox[3]) if has else (0, 0)  # (x, y, w, h)
    onehot = [1.0 if code == c else 0.0 for c in CODES]
    vec = [confidence, 1.0 if has else 0.0, math.log1p(w), math.log1p(h), math.log1p(w * h), math.log((w + 1) / (h + 1))]
    vec += onehot + [o * confidence for o in onehot] + crop_stats(crop if has else None)
    return np.array(vec, np.float64)


class Model(BaseModel):
    format: int = 1
    names: list[str]
    mean: list[float]
    std: list[float]
    weights: list[float]
    bias: float
    threshold: float = 0.0  # a shown flag whose probability of being right is under this is demoted
    n_train: int = 0
    n_false: int = Field(0, description="false alarms among the training flags")

    def probability(self, x: np.ndarray) -> np.ndarray:
        z = (np.atleast_2d(x) - np.array(self.mean)) / np.array(self.std) @ np.array(self.weights) + self.bias
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Model":
        m = cls.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
        if m.names != list(FEATURE_NAMES):
            raise ValueError("this filter model was trained with a different feature list; train it again")
        return m


def train(x: np.ndarray, y: np.ndarray, *, l2: float = 1.0, iters: int = 1500, lr: float = 0.2) -> Model:
    """Logistic regression (1 = the flag was right, 0 = a false alarm). Full-batch gradient descent with momentum, L2 on the weights, balanced classes."""
    x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
    mean = x.mean(axis=0)
    std = x.std(axis=0)
    std[std < 1e-9] = 1.0
    z = (x - mean) / std
    n1, n0 = max(1.0, y.sum()), max(1.0, (1 - y).sum())
    sw = np.where(y > 0.5, 0.5 * len(y) / n1, 0.5 * len(y) / n0)
    w = np.zeros(z.shape[1])
    b = 0.0
    vw, vb = np.zeros_like(w), 0.0
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(z @ w + b, -30, 30)))
        g = (p - y) * sw
        gw = z.T @ g / len(y) + l2 * w / len(y)
        gb = float(g.mean())
        vw, vb = 0.9 * vw - lr * gw, 0.9 * vb - lr * gb
        w, b = w + vw, b + vb
    return Model(names=list(FEATURE_NAMES), mean=mean.tolist(), std=std.tolist(), weights=w.tolist(), bias=float(b), n_train=len(y), n_false=int((1 - y).sum()))


class Row(BaseModel):
    """One flag of an evaluation, with what is needed to score it: which injected errors it hits, and its features."""

    cut: str
    code: str
    confidence: float
    hits: list[int] = Field(default_factory=list)  # indices of the cut's injected errors this flag hits (empty = a false alarm)
    features: list[float]

    @property
    def right(self) -> bool:
        return bool(self.hits)


def _shown(rows: Iterable[Row]) -> list[Row]:
    return [r for r in rows if r.confidence >= config.REPORT_MIN_CONFIDENCE]


def score_rows(rows: Sequence[Row], injected: dict[str, int], demote: np.ndarray | None = None) -> dict[str, float]:
    """Precision and recall at the display line, over rows (flags) and ``injected`` (cut -> number of injected errors).
    ``demote`` is a boolean per row: True = the filter moves that flag below the line. None = filter off."""
    keep = [r for i, r in enumerate(rows) if r.confidence >= config.REPORT_MIN_CONFIDENCE and (demote is None or not demote[i])]
    found = len({(r.cut, h) for r in keep for h in r.hits})
    total = sum(injected.values())
    right = sum(r.right for r in keep)
    return {"flags": len(keep), "true_flags": right, "false_alarms": len(keep) - right, "found": found, "injected": total,
            "precision": right / len(keep) if keep else float("nan"), "recall": found / total if total else float("nan")}


def choose_threshold(model: Model, rows: Sequence[Row]) -> float:
    """The highest threshold at which no injected error of ``rows`` loses all its flags (a recall loss on the training data is never accepted)."""
    shown = [r for r in rows if r.confidence >= config.REPORT_MIN_CONFIDENCE]
    if not shown:
        return 0.0
    p = model.probability(np.array([r.features for r in shown]))
    # an error is safe at threshold t if some flag hitting it has probability >= t: its best flag's probability caps t
    best: dict[tuple[str, int], float] = {}
    for r, pi in zip(shown, p):
        for h in r.hits:
            best[(r.cut, h)] = max(best.get((r.cut, h), 0.0), float(pi))
    return min(best.values()) if best else 0.0


def demote_mask(model: Model, rows: Sequence[Row]) -> np.ndarray:
    p = model.probability(np.array([r.features for r in rows])) if rows else np.zeros(0)
    return (p < model.threshold) & (np.array([r.confidence for r in rows]) >= config.REPORT_MIN_CONFIDENCE if rows else np.zeros(0, bool))


def apply(flags: Sequence[Flag], model: Model, crop_of) -> list[Flag]:  # type: ignore[no-untyped-def]
    """The flags with every shown one that looks like a false alarm moved below the display line. ``crop_of(flag)`` returns the flag's crop (or None).
    Nothing is removed and no confidence is raised."""
    out: list[Flag] = []
    for f in flags:
        if f.confidence >= config.REPORT_MIN_CONFIDENCE:
            p = float(model.probability(featurize(f.code, f.bbox, f.confidence, crop_of(f) if f.bbox else None))[0])
            if p < model.threshold:
                out.append(f.model_copy(update={
                    "confidence": min(f.confidence, DEMOTED_CONFIDENCE), "severity": "low",
                    "message_ja": f"{f.message_ja}（誤検出の可能性が高いため、確実性を下げています）",
                    "message_en": f"{f.message_en} (looks like a false alarm, so its confidence was lowered)"}))
                continue
        out.append(f)
    return out


def crop_for_flag(cut, flag: Flag, drawings: dict | None = None) -> np.ndarray | None:  # type: ignore[no-untyped-def]
    """The (H, W, 3) crop of the report's picture around ``flag``: the same crop ``export-feedback`` writes (box plus context, never a whole frame). None without a box.
    ``drawings`` caches the rendered drawings across calls."""
    if flag.bbox is None:
        return None
    from animecheck.report.closeup import crop_window
    from animecheck.report.overlay import render_drawing

    cache = drawings if drawings is not None else {}
    key = (flag.layer, flag.drawing)
    if key not in cache:
        cache[key] = render_drawing(cut, flag.layer, flag.drawing)
    img = cache[key]
    x0, y0, w, h = crop_window(flag.bbox, img.size)
    return np.asarray(img.crop((x0, y0, x0 + w, y0 + h)).convert("RGB"))


def rows_from_feedback(jsonl: str | Path) -> list[Row]:
    """The judged flags of a ``feedback.jsonl`` (``export-feedback``) as training rows: 正しい = right, 誤検出 = a false alarm. A row is its own cut, so it
    counts as its own "injected error" when right."""
    from PIL import Image

    path = Path(jsonl)
    rows: list[Row] = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        d = json.loads(line)
        crop = None
        if d.get("crop"):
            try:
                with Image.open(path.parent / d["crop"]) as im:
                    crop = np.asarray(im.convert("RGB"))
            except OSError:
                crop = None
        bbox = tuple(d["bbox"]) if d.get("bbox") else None
        rows.append(Row(cut=f"feedback:{i}", code=d["code"], confidence=float(d["confidence"]), hits=[0] if d["label"] == "correct" else [],
                        features=featurize(d["code"], bbox, float(d["confidence"]), crop).tolist()))
    return rows


def train_rows(rows: Sequence[Row]) -> Model:
    """Train on rows (the flags at or above the display line, which is all the filter judges) and set the safe threshold."""
    shown = _shown(rows)
    if not shown:
        raise ValueError("no flag at or above the display line to learn from")
    model = train(np.array([r.features for r in shown]), np.array([1.0 if r.right else 0.0 for r in shown]))
    model.threshold = choose_threshold(model, shown)
    return model
