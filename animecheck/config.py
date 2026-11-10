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


# ---------------------------------------------------------------------------
# Check thresholds. SPEC section 7 is the source; each comment says why.
# ---------------------------------------------------------------------------

# Line art counts as "line" above this alpha; anti-aliased fringes below it are ignored. SPEC 7.2.
LINE_ALPHA_MIN: int = 128

# 7.1 palette: only fully opaque paint is judged, so anti-aliased edges never produce flags.
PALETTE_ALPHA_MIN: int = 250
# Erode the opaque mask by this many px (5x5 kernel) so edge pixels are ignored.
PALETTE_ERODE_PX: int = 2
# Ignore pixels this close to a line: paint tucked under the line fringe is not a colour error.
PALETTE_LINE_MARGIN_PX: int = 2
# Smaller regions are dust's job, not the colour model's.
PALETTE_MIN_REGION_PX: int = 20
# Between tolerance and this: "near but off" (0.7). Above: wrong colour (0.95).
PALETTE_NEAR_MAX_DELTA_E: float = 6.0
PALETTE_NEAR_CONFIDENCE: float = 0.7
PALETTE_FAR_CONFIDENCE: float = 0.95

# 7.2 missed paint
# Closing kernel: a gap of up to 3 px must not make the inside of a figure read as outside.
MISSED_CLOSE_PX: int = 5
MISSED_MIN_AREA_PX: int = 30
# Fraction of an enclosed area that must be unpainted before it is flagged.
MISSED_MIN_FRACTION: float = 0.5
# Painted means alpha at or above this on the paint, shadow or highlight layer.
MISSED_PAINTED_ALPHA_MIN: int = 128
MISSED_FULL_CONFIDENCE: float = 0.95
MISSED_PARTIAL_CONFIDENCE: float = 0.75
# Unpainted area over this is a retake (high severity); under it is low.
MISSED_HIGH_SEVERITY_PX: int = 200

# 7.3 dust
DUST_MAX_AREA_PX: int = 12  # components below this are specks
DUST_REAL_LINE_MIN_PX: int = 100  # components above this are real line art
DUST_LINE_MARGIN_PX: float = 6.0  # real art has small marks (eyelashes); keep clear of it
DUST_LINE_CONFIDENCE: float = 0.9
DUST_PAINT_CONFIDENCE: float = 0.85
DUST_PAINT_ALPHA_MIN: int = 250

# 7.6 frame order
FRAME_ORDER_MISSING_CONFIDENCE: float = 1.0
FRAME_ORDER_UNREFERENCED_CONFIDENCE: float = 0.9
# Some studios skip numbers on purpose, so a numbering gap is only a weak hint.
FRAME_ORDER_GAP_CONFIDENCE: float = 0.6
FRAME_ORDER_DUPLICATE_CONFIDENCE: float = 1.0
FRAME_ORDER_IDENTICAL_CONFIDENCE: float = 0.8

# 7.8 flicker
# Regions in neighbouring drawings are "the same region" above this overlap (IoU). SPEC 7.8.
FLICKER_MATCH_IOU: float = 0.5
# A colour that flips and returns within this many drawings is flicker ("one or two frames").
FLICKER_MAX_RUN: int = 2
FLICKER_CONFIDENCE: float = 0.85
FLICKER_STAYED_CONFIDENCE: float = 0.5  # below REPORT_MIN_CONFIDENCE: low-confidence section only
