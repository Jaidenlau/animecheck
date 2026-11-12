"""report.html: one self-contained file, inline base64 images, JA default with an EN toggle."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

import jinja2
from markupsafe import Markup
from PIL import Image

from animecheck import config
from animecheck.feedback import key_of
from animecheck.report.overlay import render_drawing, thumbnail
from animecheck.report.template import MACROS, TEMPLATE
from animecheck.schemas import Cut, Flag, Report
from animecheck.util import frame_ranges

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_NO_FRAME = 10**9


def _png_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _pair(table: dict[str, dict[str, str]], key: str) -> tuple[str, str]:
    return table["ja"][key], table["en"][key]


def _sort_key(f: Flag) -> tuple[int, int, str, str]:
    return _SEVERITY_ORDER[f.severity], f.frames[0] if f.frames else _NO_FRAME, f.layer, f.drawing


def _box(f: Flag, width: int, height: int) -> dict[str, str] | None:
    if f.bbox is None:
        return None
    x, y, w, h = f.bbox
    pct = lambda v, total: f"{max(0.0, v) / total * 100:.3f}%"  # noqa: E731
    return {"left": pct(x, width), "top": pct(y, height), "width": pct(w, width), "height": pct(h, height)}


def _row(f: Flag, thumb: str, width: int, height: int, verdict: str | None = None) -> dict[str, Any]:
    ui = config.UI_LABELS
    frames = (
        (frame_ranges(f.frames, "〜") + ui["ja"]["frame_unit"], f"{ui['en']['frame_unit']} {frame_ranges(f.frames)}")
        if f.frames
        else _pair(ui, "no_frame")
    )
    return {
        "code": f.code,
        "layer": f.layer,
        "drawing": f.drawing,
        "severity": f.severity,
        "severity_word": _pair(config.SEVERITY_LABELS, f.severity),
        "code_label": _pair(config.CODE_LABELS, f.code),
        "frames_text": frames,
        "message": (f.message_ja, f.message_en),
        "found": f.found,
        "expected": f.expected,
        "confidence": f.confidence,
        "conf_word": (config.confidence_word(f.confidence, "ja"), config.confidence_word(f.confidence, "en")),
        "thumb": thumb,
        "box": _box(f, width, height),
        "key": key_of(f),
        "bbox_text": ",".join(str(v) for v in f.bbox) if f.bbox else "",
        "verdict": verdict,
    }


def render_html(cut: Cut, report: Report, feedback: bool = False, verdicts: dict[str, str] | None = None) -> str:
    """The report page. ``feedback`` adds the 正しい / 誤検出 buttons (only the web UI can save them); ``verdicts`` pre-marks saved ones."""
    verdicts = verdicts or {}
    width, height = cut.meta.width, cut.meta.height
    flags = sorted(report.flags, key=_sort_key)
    images: dict[tuple[str, str], Image.Image] = {}
    rows: list[dict[str, Any]] = []
    for f in flags:
        key = (f.layer, f.drawing)
        if key not in images:
            images[key] = render_drawing(cut, f.layer, f.drawing)
        rows.append((f, _row(f, _png_uri(thumbnail(images[key], f.bbox)), width, height, verdicts.get(key_of(f)))))  # type: ignore[arg-type]
    main = [r for f, r in rows if f.confidence >= config.REPORT_MIN_CONFIDENCE]  # type: ignore[misc]
    low = [r for f, r in rows if f.confidence < config.REPORT_MIN_CONFIDENCE]  # type: ignore[misc]

    counts = {s: sum(1 for r in main if r["severity"] == s) for s in _SEVERITY_ORDER}
    minutes = sum(config.FIX_MINUTES[s] * n for s, n in counts.items())
    if main:
        fill = dict(n=len(main), minutes=minutes, **counts)
        summary = tuple(config.SUMMARY_TEMPLATES[lang].format(**fill) for lang in ("ja", "en"))
    else:
        summary = _pair(config.UI_LABELS, "none")
    if low:
        summary = tuple(s + config.LOW_CONFIDENCE_NOTE[lang].format(n=len(low)) for s, lang in zip(summary, ("ja", "en")))

    image_css = Markup(
        "".join(
            f".full-{layer}-{drawing}{{background-image:url({_png_uri(img)})}}\n"
            for (layer, drawing), img in images.items()
        )
    )
    env = jinja2.Environment(autoescape=True, undefined=jinja2.StrictUndefined)
    template = env.from_string(MACROS + TEMPLATE)
    ui = {k: _pair(config.UI_LABELS, k) for k in config.UI_LABELS["ja"]}
    out = template.render(
        report=report, ui=ui, summary=summary, rows=main, low_rows=low, image_css=image_css, width=width, height=height,
        feedback=feedback, skipped=report.skipped_layers
    )
    return out.lstrip()


def write_html(path: str | Path, cut: Cut, report: Report) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(cut, report), encoding="utf-8")
    return out
