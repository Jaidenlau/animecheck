"""Thresholds, version and label dictionaries.

Every threshold added here must carry a comment saying why (SPEC.md Section 12, days 2-3).
"""

from __future__ import annotations

from animecheck import __version__

VERSION: str = __version__

# Default colour tolerance (CIEDE2000) when palette.json does not set one. SPEC 4 / 7.1.
DEFAULT_TOLERANCE_DELTA_E: float = 2.0

# Flags below this confidence go to the collapsed "low confidence" report section. SPEC 7.
REPORT_MIN_CONFIDENCE: float = 0.6

CODES: tuple[str, ...] = (
    "WRONG_COLOR",
    "MISSED_PAINT",
    "DUST",
    "LINE_GAP",
    "WRONG_LAYER",
    "FRAME_ORDER",
    "REGISTRATION",
    "FLICKER",
    "TRACE_LEFT",
)

# SPEC Appendix B. Japanese is the default; English is the fallback.
CODE_LABELS: dict[str, dict[str, str]] = {
    "ja": {
        "WRONG_COLOR": "色違い",
        "MISSED_PAINT": "塗り残し",
        "DUST": "ゴミ",
        "LINE_GAP": "線切れ",
        "WRONG_LAYER": "レイヤー違い",
        "FRAME_ORDER": "番号違い",
        "REGISTRATION": "ズレ",
        "FLICKER": "ちらつき",
        "TRACE_LEFT": "色トレス残り",
    },
    "en": {
        "WRONG_COLOR": "Wrong colour",
        "MISSED_PAINT": "Missed paint",
        "DUST": "Dust",
        "LINE_GAP": "Line gap",
        "WRONG_LAYER": "Wrong layer",
        "FRAME_ORDER": "Frame order",
        "REGISTRATION": "Registration shift",
        "FLICKER": "Flicker",
        "TRACE_LEFT": "Leftover trace line",
    },
}

CODE_MESSAGES: dict[str, dict[str, str]] = {
    "ja": {
        "WRONG_COLOR": "色指定と異なる色が塗られています",
        "MISSED_PAINT": "塗られていない箇所があります",
        "DUST": "不要な点が残っています",
        "LINE_GAP": "線が途切れています",
        "WRONG_LAYER": "別のレイヤーに塗られています",
        "FRAME_ORDER": "タイムシートと動画番号が一致しません",
        "REGISTRATION": "位置がずれています",
        "FLICKER": "同じカット内で色が変わっています",
        "TRACE_LEFT": "色トレス線が残っています",
    },
    "en": {
        "WRONG_COLOR": "A colour differs from the colour model",
        "MISSED_PAINT": "An enclosed area has no paint",
        "DUST": "Stray specks remain",
        "LINE_GAP": "A line is broken",
        "WRONG_LAYER": "Painted on the wrong layer",
        "FRAME_ORDER": "Drawings do not match the timing sheet",
        "REGISTRATION": "A drawing is shifted",
        "FLICKER": "A colour changes within the cut",
        "TRACE_LEFT": "A coloured trace line remains",
    },
}

SEVERITY_LABELS: dict[str, dict[str, str]] = {
    "ja": {"high": "要リテイク", "medium": "要修正", "low": "確認推奨"},
    "en": {"high": "Retake", "medium": "Fix", "low": "Review"},
}

CONFIDENCE_LABELS: dict[str, dict[str, str]] = {
    "ja": {"certain": "確実", "likely": "おそらく", "check": "要確認"},
    "en": {"certain": "Certain", "likely": "Likely", "check": "Please check"},
}


def confidence_word(confidence: float, lang: str = "ja") -> str:
    """Map a 0-1 confidence to its label. SPEC Appendix B: >=0.9, 0.7-0.9, 0.6-0.7."""
    if confidence >= 0.9:
        key = "certain"
    elif confidence >= 0.7:
        key = "likely"
    else:
        key = "check"
    return CONFIDENCE_LABELS[lang][key]
