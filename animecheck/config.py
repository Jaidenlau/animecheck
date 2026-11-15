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
    "SEMI_TRANSPARENT",
    "LINE_COLOR",
    "ALPHA_HOLE",
    "CANVAS_SPEC",
    "NAMING",
    "LAYER_COUNT",
    "SHAPE_JUMP",
    "WRONG_VARIANT",
    "REUSE_MISMATCH",
    "HOLD_BROKEN",
    "OFF_MODEL",
    "TIMING_MISMATCH",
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
        "SEMI_TRANSPARENT": "半透明の塗り",
        "LINE_COLOR": "線の色違い",
        "ALPHA_HOLE": "透け・はみ出し",
        "CANVAS_SPEC": "規格違い",
        "NAMING": "命名規則違反",
        "LAYER_COUNT": "レイヤー数の不一致",
        "SHAPE_JUMP": "影・ハイライトの形飛び",
        "WRONG_VARIANT": "色変え違い",
        "REUSE_MISMATCH": "兼用違い",
        "HOLD_BROKEN": "止め違い",
        "OFF_MODEL": "作画崩れの疑い",
        "TIMING_MISMATCH": "タイミング違い",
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
        "SEMI_TRANSPARENT": "Semi-transparent paint",
        "LINE_COLOR": "Wrong line colour",
        "ALPHA_HOLE": "See-through hole or spill",
        "CANVAS_SPEC": "Canvas spec mismatch",
        "NAMING": "Naming rule broken",
        "LAYER_COUNT": "Layer count mismatch",
        "SHAPE_JUMP": "Shadow or highlight shape jump",
        "WRONG_VARIANT": "Wrong colour variant",
        "REUSE_MISMATCH": "Reused cel differs",
        "HOLD_BROKEN": "Change inside a hold",
        "OFF_MODEL": "Possible off-model drawing",
        "TIMING_MISMATCH": "Timing differs from the timesheet",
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
        "SEMI_TRANSPARENT": "塗りが半透明になっています",
        "LINE_COLOR": "指定にない色の線があります",
        "ALPHA_HOLE": "塗りに透けた穴、または塗りのはみ出しがあります",
        "CANVAS_SPEC": "キャンバスが納品規格と違います",
        "NAMING": "名前が命名規則に合っていません",
        "LAYER_COUNT": "レイヤーの数がタイムシートと合っていません",
        "SHAPE_JUMP": "影やハイライトの形・位置がこの動画だけ前後と合っていません",
        "WRONG_VARIANT": "このカットの色変え（指定の色セット）と違う色セットで塗られています",
        "REUSE_MISMATCH": "兼用セルが元のカットのセルと違います",
        "HOLD_BROKEN": "止めのはずの間に絵が変わっています",
        "OFF_MODEL": "キャラクターの形がこの動画だけ前後と大きく違います（線画の他の部分は一致）",
        "TIMING_MISMATCH": "納品されたコマの絵の切り替わりが、タイムシートと合っていません",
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
        "SEMI_TRANSPARENT": "Paint is semi-transparent where it should be solid",
        "LINE_COLOR": "A line has a colour the palette does not allow",
        "ALPHA_HOLE": "Paint has a see-through hole, or paint lies outside the figure",
        "CANVAS_SPEC": "The canvas differs from the delivery spec",
        "NAMING": "A name does not follow the naming rule",
        "LAYER_COUNT": "The layers do not match the timing sheet",
        "SHAPE_JUMP": "A shadow or highlight differs in this drawing only; the drawings before and after agree",
        "WRONG_VARIANT": "Painted with a different colour variant than the cut's",
        "REUSE_MISMATCH": "A reused cel differs from the original cel",
        "HOLD_BROKEN": "The picture changes inside a hold",
        "OFF_MODEL": "The character's shape differs strongly in this drawing only; the rest of the line art matches",
        "TIMING_MISMATCH": "The delivered frames change drawing at different frames than the timesheet says",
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
PALETTE_RAMP_STEP_DE: float = 2.5  # a smooth blend changes by less than this between touching pixels of different colour (a hard edge by more)
PALETTE_RAMP_SMOOTH_SHARE: float = 0.5  # share of a region's touching paint that must change smoothly, so a hard-edged patch beside a ramp does not hide its neighbours
PALETTE_RAMP_MIN_CONTACT_PX: int = 4  # a region needs this much touching paint of another colour before it can be a ramp band
PALETTE_RAMP_DECLARED_FACTOR: float = 1.5  # a declared gradient pair allows this many tolerances off the straight blend, an undeclared ramp one
PALETTE_RAMP_END_MARGIN: float = 0.02  # blend positions this close to either end are the end colour, not a blend
PALETTE_EDGE_BAND_MAX_PX: int = 3  # a blend band at a soft edge (anti-aliased or resized art) is at most this wide
PALETTE_EDGE_MIN_TOUCH_PX: int = 3  # a colour must touch the band by this many pixels to be one of the two it blends
PALETTE_EDGE_BLEND_FACTOR: float = 1.5  # how many tolerances off the straight blend of the two colours a band may be
PALETTE_NEAR_MAX_DELTA_E: float = 6.0
PALETTE_NEAR_CONFIDENCE: float = 0.7
PALETTE_FAR_CONFIDENCE: float = 0.95

# 7.2 missed paint
# Closing kernel: a gap of up to 3 px must not make the inside of a figure read as outside.
MISSED_CLOSE_PX: int = 5
# Unpainted blobs smaller than this (after the 1 px erosion below) are ignored. SPEC 7.2.
MISSED_MIN_BLOB_PX: int = 30
# Erode the unpainted mask by this many px so slivers along line edges vanish.
MISSED_ERODE_PX: int = 1
# Painted means alpha at or above this on the paint, shadow or highlight layer.
MISSED_PAINTED_ALPHA_MIN: int = 128
# (a) areas enclosed with no closing: 0.95 when the blob is the whole area, 0.75 when it is part of one.
# Keep 0.75 below FIX_FILL_MIN_CONFIDENCE: section 8.2 must never auto-fill a hole inside a painted area.
MISSED_SOFT_SLIVER_MAX_HALF_WIDTH_PX: float = 3.0  # an unpainted sliver no wider than 2 x this, between soft line edges, is a closed-up gap between strokes
MISSED_SOFT_RING_PX: int = 2  # how far around the sliver the line edge is read
MISSED_SOFT_PLATEAU_PX: int = 16  # alpha within this of 128 is plain art's one pixel fringe, not a ramp
MISSED_SOFT_RAMP_SHARE: float = 0.4  # share of the line pixels around the sliver that must lie on a ramp
MISSED_FULL_CONFIDENCE: float = 0.95
# SPEC 7.2 step 5, without a transparent-region mask: judge an unpainted pocket by the parts that border it.
DUST_ELONGATED_RATIO: float = 3.0  # a mark this much longer than wide is a short piece of line, not a speck (an injected speck is compact)
DUST_PERSISTENT_MIN_DRAWINGS: int = 2  # a speck that has a twin within DUST_PERSISTENT_RADIUS_RATIO x frame height on this many OTHER drawings is how the cel is drawn
DUST_PERSISTENT_RADIUS_RATIO: float = 0.04
DUST_COUNTERPART_TOL_RATIO: float = 0.007  # how far (x frame height) from where it would be after the figure's own move a speck's counterpart may lie
DUST_COUNTERPART_MIN_SHARE: float = 0.4  # ...and the share of the speck's pixels that must find line art there on a neighbouring drawing
DUST_PERSISTENT_CONFIDENCE: float = 0.5  # below the display threshold: still counted as low confidence, never shown
MISSED_LINE_BOUNDED_SHARE: float = 0.5  # a PARTLY unpainted cell whose unpainted patch is edged by line between this share...
MISSED_LINE_BOUNDED_MAX_CELL_SHARE: float = 0.99  # ...and the patch is not (nearly) the whole of its cell (that is a cell left unpainted)
MISSED_LINE_BOUNDED_MAX_AREA_RATIO: float = 0.015  # ...and not larger than this share of the frame (an opening is small; a missed region is not)
MISSED_LINE_BOUNDED_MAX_SHARE: float = 0.95  # ...and this one is an opening in the silhouette that leaks past a missing piece of outline, not a hole in paint (a wholly unpainted cell is edged by line all round)
MISSED_PERSISTENT_RADIUS_RATIO: float = 0.04  # the opening may have moved this far (x frame height) with the figure and still be the same one
MISSED_PERSISTENT_MIN_DRAWINGS: int = 2  # an unpainted pocket that is also found on this many OTHER drawings of the layer is the cel's design
MISSED_PERSISTENT_MIN_OVERLAP: float = 0.5  # ...when the boxes overlap by this share of the smaller one
MISSED_POCKET_CONFIDENCE: float = 0.5  # two or more different parts: likely a background opening, below the display threshold
MISSED_BORDER_PX: int = 9  # how far around the blob to look for paint (a line is up to 6 px thick)
MISSED_BORDER_MIN_PX: int = 5  # a part needs this many pixels around the blob to count as bordering it
MISSED_BORDER_MIN_SHARE: float = 0.2  # ...and this share of all the paint around it (a hole in a shirt is not bordered by the next cell's colour)
MISSED_WHOLE_CELL_SHARE: float = 0.9  # an unpainted blob that is this share of its whole line-enclosed cell is a whole cell, not a hole in paint
MISSED_WHOLE_LINE_SHARE: float = 0.5  # ...and an opening between outlines when this share of its edge is line (a hole in paint has none): measured 0.57-0.66 on real openings, 0 on injected holes
MISSED_WHOLE_PARTS_SHARE: float = 0.05  # a whole line-bounded cell touching two or more parts (each at least this share of the paint around it) is the background showing between them
MISSED_BORDER_MAX_DE: float = 10.0  # a bordering colour further than this from every palette colour is no part
MISSED_PARTIAL_CONFIDENCE: float = 0.75
# (b) areas enclosed only by the closing, reported only when 7.4 finds a line break on their boundary.
# Below FIX_FILL_MIN_CONFIDENCE, so never auto-filled.
MISSED_SEALED_CONFIDENCE: float = 0.7
# Unpainted blob over this is a retake (high severity); under it is low.
MISSED_HIGH_SEVERITY_PX: int = 200

# 7.3 dust
# Area under 100 px (was 12): the injector's specks are 2 to 10 px wide, up to ~78 px in area.
# The paint-layer speck limits below (area and side) are for 1080p art. Below it the art is drawn smaller, so a small painted detail
# of the same relative size (a hair highlight is 136 px at 1080p, 73 at 720p, 34 at 540p) must not count as a speck: on the paint
# layer, from 540 to 1080 lines, the limits shrink with the frame height (the area limit with its square). They never grow above
# 1080p (a bigger frame keeps the 1080p limits, so no frame size flags more than before). Under DUST_MIN_HEIGHT_PX they are left as
# they are: that is not a working anime resolution (a thumbnail, a hand-made test image whose specks are sized in pixels). The line
# layer keeps the 1080p limits at every size: it has never shown the false alarm, and its marks are the stray specks dust means.
DUST_REFERENCE_HEIGHT_PX: int = 1080
DUST_MIN_HEIGHT_PX: int = 540
DUST_MAX_AREA_PX: int = 100  # components below this are specks
# ...and compact: an isolated 31x3 px strand has area 93 but is line art (a hair strand), not a speck.
# Injected specks are at most 10 px wide, so 12 leaves recall untouched.
DUST_MAX_SIDE_PX: int = 12
DUST_REAL_LINE_MIN_PX: int = 100  # components above this are real line art
DUST_LINE_MARGIN_PX: float = 12.0  # real art has small marks, broken-line fragments and eyelashes; keep clear of it. 6 px (the first
# value) flagged 187 marks on 30 clean PaintBucket-Character cuts; 12 px leaves 74 of them while every speck injected on evalset50_v8 (at
# least 14.7 px from any line) is still found.
DUST_SMALL_FRAME_MARGIN_PX: float = 6.0  # the earlier margin, kept under DUST_MIN_HEIGHT_PX lines (test images); from 540 up the margin is 12 px x the size scale
DUST_MIN_AREA_PX: int = 4  # a mark smaller than 2 x 2 px is the edge of aliased thin line art (the smallest injected speck is 2 x 2)
DUST_LINE_CONFIDENCE: float = 0.9
DUST_PAINT_CONFIDENCE: float = 0.85
LINE_GAP_SOFT_MIN_ALPHA: int = 40  # a "gap" whose faint line alpha never drops below this along the bridge is a soft edge, not a break (nothing is reported)
LINE_GAP_SOFT_DILATE_PX: int = 1  # alpha is read as the largest in a window of this size (1: exactly along the bridge; 3 also hid real 3 px gaps)
DUST_PAINT_ALPHA_MIN: int = 250
DUST_SOFT_PAD_PX: int = 4  # a speck's alpha is looked at this far around it (less than DUST_LINE_MARGIN_PX, so never real line art)
DUST_SOFT_MIN_ALPHA: int = 16  # below this a pixel is not part of the mark
DUST_SOFT_EDGE_MAX_ALPHA: int = 240  # ...and between those two it is a soft (airbrushed) pixel, not a hard one
DUST_SOFT_SHARE: float = 0.5  # a mark that is mostly soft pixels is airbrush or glow, not dust

# 7.6 frame order
FRAME_ORDER_MISSING_CONFIDENCE: float = 1.0
FRAME_ORDER_UNREFERENCED_CONFIDENCE: float = 0.9
# Some studios skip numbers on purpose, so a numbering gap is only a weak hint.
FRAME_ORDER_GAP_CONFIDENCE: float = 0.6
FRAME_ORDER_DUPLICATE_CONFIDENCE: float = 1.0
FRAME_ORDER_IDENTICAL_CONFIDENCE: float = 0.8
# Numbers going down in sheet order usually means a swap, but a looped cycle (1 2 3 1 2 3) does too.
# Low severity at the minimum reported confidence, so it asks for a look and never claims a retake.
FRAME_ORDER_NOT_ASCENDING_CONFIDENCE: float = 0.6

# 7.7 registration (jump-and-jump-back on the figure's position track)
REG_BLUR_SIGMA_PX: float = 2.0  # blur of the line alpha before phase correlation
REG_MIN_RESPONSE: float = 0.2  # weaker correlation peaks are treated as "no estimate" (clean cuts give 0.7+)
REG_MIN_DRAWINGS: int = 5  # a cubic through four neighbours needs at least five drawings
REG_REFERENCE_HEIGHT_PX: int = 1080  # the pixel limits below are for 1080 p; taller frames scale them (a 4 px residual at 2160 p is half of what it is at 1080 p)
REG_JUMP_MIN_PX: float = 3.0  # off the neighbours' trend by at least this much (SPEC: 3 px)
REG_BACK_MAX_COS: float = -0.5  # the next drawing's residual must point back against the jump
# ...and be at least this fraction of it. A real shift s echoes about 2s/3 on both sides. A step in
# position (ordinary fast animation) echoes only about 0.3 on one side and a blip at the second
# drawing about 0.3 as well, so 0.3 would let both through.
REG_BACK_MIN_RATIO: float = 0.5
# An axis is judged only if the lower quartile of its residuals is small. A smooth axis leaves
# 0.1 to 2.4 px (2.3 with several injected shifts in the track; a median would reach 33 px); the
# bouncing ball's y axis leaves 8.6 px or more. The lower quartile survives several blips in a
# track; the median does not.
REG_SMOOTH_P25_PX: float = 6.0
# The residuals within two drawings of a candidate must be almost entirely one jump and its echo.
# Swept on the evalset at jump 3 px: 0.6 gives 9 hits and 3 false alarms (neighbours of a real
# shift blamed instead); 0.85 gives 7 hits and none; 0.92 gives 4 hits. Precision comes first.
REG_MIN_EXPLAINED: float = 0.85
REG_CONFIDENCE: float = 0.85

# 7.8 flicker
# Regions in neighbouring drawings are "the same region" above this overlap (IoU). SPEC 7.8.
FLICKER_MATCH_IOU: float = 0.5
# A colour that flips and returns within this many drawings is flicker ("one or two frames").
FLICKER_MAX_RUN: int = 2
FLICKER_CONFIDENCE: float = 0.85
FLICKER_STAYED_CONFIDENCE: float = 0.5  # below REPORT_MIN_CONFIDENCE: low-confidence section only


# ---------------------------------------------------------------------------
# Report text (SPEC section 9). Japanese is the default; English is the toggle.
# ---------------------------------------------------------------------------

# Rough fix time per problem, in minutes (SPEC 9.2). Labelled "rough" in the report.
FIX_MINUTES: dict[str, int] = {"high": 5, "medium": 2, "low": 1}

# Layers that carry effects, camera work or backgrounds, not character paint (SPEC 4, "Layers that are not checked"). A layer whose
# name matches one of these is not checked as paint; the report lists it under 未検査レイヤー / Not checked, so nothing is silently
# ignored. A studio replaces the list with "skip_layers" in studio_profile.json (or cut.json). Matching: case-insensitive, full-width
# letters count as ASCII; an entry of ASCII letters and digits matches a whole word of the name, with optional trailing digits
# (BG, BG01, A_fx2, "effect layer"; not "background", not "fxcloud"); any other entry (Japanese) matches anywhere in the name.
SKIP_LAYER_NAMES: tuple[str, ...] = ("特効", "エフェクト", "effect", "fx", "撮影", "撮影処理", "BG", "背景")
SKIP_REASON: dict[str, str] = {
    "ja": "レイヤー名「{name}」が未検査リストの「{pattern}」に一致するため、塗りと線のピクセル検査は行っていません（番号の検査は行っています）。",
    "en": "The layer name '{name}' matches the not-checked list entry '{pattern}', so paint and line pixel checks were not run "
          "(numbering is still checked).",
}
SKIP_REASON_PSD: dict[str, str] = {
    "ja": "PSDのレイヤー「{name}」が未検査リストの「{pattern}」に一致するため、取り込まず、検査していません。",
    "en": "The PSD layer '{name}' matches the not-checked list entry '{pattern}', so it was not imported and is not checked.",
}

UI_LABELS: dict[str, dict[str, str]] = {
    "ja": {
        "fb_correct": "正しい",
        "fb_false": "誤検出",
        "title": "AnimeCheck 検査レポート",
        "cut": "カット",
        "frames": "コマ数",
        "drawings": "動画枚数",
        "time": "処理時間",
        "version": "バージョン",
        "date": "日付",
        "seconds": "秒",
        "summary": "概要",
        "flags": "検出一覧",
        "low_confidence": "低信頼度（任意で確認）",
        "none": "問題は見つかりませんでした。",
        "skipped": "未検査レイヤー",
        "skipped_layer": "レイヤー",
        "skipped_reason": "理由",
        "found": "検出",
        "expected": "本来",
        "frame_unit": "コマ",
        "no_frame": "タイムシートに記載なし",
        "footer": "検査のみ、描画はしません。",
        "toggle": "EN",
        "closeup_found": "問題の拡大（4倍）",
        "closeup_swatch": "本来の色と検出された色",
        "closeup_previous": "前の動画（{drawing}）の同じ位置",
        "closeup_next": "次の動画（{drawing}）の同じ位置",
        "closeup_line": "線画レイヤーの同じ位置",
        "closeup_none": "比較できる画像がありません",
        "closeup_whole": "動画全体（拡大なし）",
        "closeup_expected_swatch": "本来",
        "closeup_found_swatch": "検出",
        "save_pdf": "PDFで保存",
        "closeup_omitted": "拡大図は上限（{n}件）を超えたため省略しました。",
    },
    "en": {
        "fb_correct": "Correct",
        "fb_false": "False alarm",
        "title": "AnimeCheck report",
        "cut": "Cut",
        "frames": "Frames",
        "drawings": "Drawings",
        "time": "Time taken",
        "version": "Version",
        "date": "Date",
        "seconds": "s",
        "summary": "Summary",
        "flags": "Flags",
        "low_confidence": "Low confidence (review if you like)",
        "none": "No problems found.",
        "skipped": "Not checked",
        "skipped_layer": "Layer",
        "skipped_reason": "Reason",
        "found": "Found",
        "expected": "Expected",
        "frame_unit": "frames",
        "no_frame": "not on the timing sheet",
        "footer": "AnimeCheck checks, it never draws.",
        "toggle": "日本語",
        "closeup_found": "Problem, enlarged 4x",
        "closeup_swatch": "Expected and found colour",
        "closeup_previous": "Same spot in the previous drawing ({drawing})",
        "closeup_next": "Same spot in the next drawing ({drawing})",
        "closeup_line": "Same spot on the line layer",
        "closeup_none": "Nothing to compare with",
        "closeup_whole": "Whole drawing (not enlarged)",
        "closeup_expected_swatch": "Expected",
        "closeup_found_swatch": "Found",
        "save_pdf": "Save as PDF",
        "closeup_omitted": "Close-ups omitted past the limit of {n}.",
    },
}

# Palette colour kinds (normal / shadow / highlight) as shown on swatches.
KIND_LABELS: dict[str, dict[str, str]] = {
    "ja": {"normal": "通常", "shadow": "影", "shadow2": "影2", "highlight": "ハイライト"},
    "en": {"normal": "normal", "shadow": "shadow", "shadow2": "shadow 2", "highlight": "highlight"},
}
NOT_IN_PALETTE: tuple[str, str] = ("パレットにない色", "not a palette colour")
# Close-ups are built for the first flags in report order; a report with thousands of flags would otherwise be enormous.
MAX_CLOSEUPS: int = 300

# {n} problems, {high}/{medium}/{low} counts, {minutes} rough estimate. SPEC 9.2.
SUMMARY_TEMPLATES: dict[str, str] = {
    "ja": "{n}件の問題が見つかりました：要リテイク{high}、要修正{medium}、確認推奨{low}。修正時間の目安（概算）：{minutes}分",
    "en": "{n} problems found: {high} high, {medium} medium, {low} low. Estimated fix time (rough): {minutes} minutes.",
}
LOW_CONFIDENCE_NOTE: dict[str, str] = {
    "ja": "（別に低信頼度 {n}件）",
    "en": " (plus {n} low-confidence)",
}


# ---------------------------------------------------------------------------
# Evaluation (SPEC section 10)
# ---------------------------------------------------------------------------

# A flag hits a truth error when their boxes overlap by at least this fraction of the SMALLER box.
# SPEC 6 says "overlaps the truth box by at least 30%"; measuring against the smaller box keeps a
# tight flag inside a large truth region (or a loose flag around a speck) from being a miss.
EVAL_MIN_OVERLAP: float = 0.3

# 7.5 wrong layer
WRONG_LAYER_CONFIDENCE: float = 0.9

# 7.9 trace lines
# A line-layer colour this close to a palette trace colour is a leftover trace line. SPEC 7.9.
TRACE_DELTA_E: float = 10.0
# Components must be larger than this; shorter marks are dust's business.
TRACE_MIN_PX: int = 15
TRACE_CONFIDENCE: float = 0.9

# 7.4 line gaps (best effort in v0)
# SPEC says endpoints 3 to 10 px apart. A skeleton shrinks each stroke end by about 1 px, so the
# endpoints of a gap of g px on the mask sit about g + 2 px apart (measured: g=3 -> 5.1, g=6 -> 8.1, g=10 -> 13.0).
# The window below is the SPEC's 3-10 px gap expressed on skeleton endpoints.
LINE_GAP_MIN_END_DIST_PX: float = 4.5
LINE_GAP_MAX_END_DIST_PX: float = 13.5
LINE_GAP_END_SHRINK_PX: float = 2.0  # subtracted to report the gap size on the mask
LINE_GAP_MAX_ANGLE_DEG: float = 45.0  # each end must point at the other within this angle
LINE_GAP_DIR_STEPS: int = 5  # skeleton pixels walked back from an endpoint to get its direction
LINE_GAP_MIN_DIR_STEPS: int = 3  # fewer than this and the end is a stub: direction unreliable
# Blunt or tapering end (SPEC 7.4 step 6): line width over the last LINE_GAP_TIP_STEPS skeleton px against the width between
# steps LINE_GAP_BODY_START_STEP and LINE_GAP_BODY_END_STEP back from the end.
LINE_GAP_TIP_STEPS: int = 3
LINE_GAP_BODY_START_STEP: int = 6
LINE_GAP_BODY_END_STEP: int = 12
LINE_GAP_MIN_STROKE_PX: int = 10  # both strokes must be longer than this (skeleton px)
LINE_GAP_PAIR_CONFIDENCE: float = 0.8
# Closing test: a closing-filled bridge up to this big, next to a stroke end, that separates two regions.
LINE_GAP_BRIDGE_MAX_PX: int = 60
LINE_GAP_BRIDGE_MAX_SIDE_PX: int = 12
LINE_GAP_BRIDGE_ENDPOINT_PX: int = 3
LINE_GAP_SEAL_CONFIDENCE: float = 0.7
# Paint consequence (SPEC 7.4 step 5): a break shows at display confidence only when the paint shows it.
LINE_GAP_CONSEQUENCE_CONFIDENCE: float = 0.9  # the paint shows the break (a leak or an unpainted hole)
LINE_GAP_BLUNT_CONFIDENCE: float = 0.75  # no paint consequence, but two collinear blunt ends: one line cut cleanly in two
LINE_GAP_BLUNT_MIN_TAPER: float = 0.8  # end width over body width at or above this is blunt (measured: cut ends 1.0, tapering tips 0.3 to 0.7)
# "Collinear": both ends within this many px of the line through the other. Measured on the 50-cut evalset: injected gaps cluster
# at 0 to 1 px, but the nearest clean-art look-alike (a strand edge cut by a tip opening) sits at 0.7, so the limit is 0.5.
LINE_GAP_COLLINEAR_PX: float = 0.5
LINE_GAP_PERSISTENT_RADIUS_RATIO: float = 0.02  # the same break found this close (x frame height) on the drawing before or after is how the cel is drawn (the figure may have moved a little)
LINE_GAP_PERSISTENT_MIN_DRAWINGS: int = 1  # ...on at least this many of the neighbouring drawings
LINE_GAP_ART_CONFIDENCE: float = 0.5  # below the display threshold: counted as low confidence, never shown
LINE_GAP_NO_CONSEQUENCE_CONFIDENCE: float = 0.4  # correct, continuous paint on both sides: below the display threshold
LINE_GAP_DISC_PX: float = 1.5  # radius of the disc at the middle of the gap, for "an unpainted region results"
LINE_GAP_RING_START_PX: float = 2.0  # its ring starts this far beyond half the gap size...
LINE_GAP_RING_END_PX: float = 7.0  # ...and ends this far beyond it
LINE_GAP_REGION_MIN_PX: int = 12  # the core's paint must run this far across the line on one side (measured: leaks 19+, slivers 3 to 8)
LINE_GAP_RING_MIN_PX: int = 5  # a paint value needs this many ring pixels to count
LINE_GAP_DISC_UNIFORM: float = 0.95  # share of the disc one paint value must hold for the paint to read as run together
LINE_GAP_HOLE_DISC_SHARE: float = 0.3  # unpainted share of the disc ...
LINE_GAP_HOLE_RING_SHARE: float = 0.1  # ... against the unpainted share of the ring, for "an unpainted region results"
# Some paint layers have the line colour baked in under the strokes (a flattened export): next to a gap, those pixels are line, not
# paint, so they must not count as a second paint value (which read as "paint leaked across the gap"). Per channel, against palette.line_color.
LINE_GAP_BAKED_LINE_TOL: int = 6
# A leak means the line separates two different paints and one ran across the gap. Where the paint on both sides of the stroke ends (this
# many px off the line, at each end and in the middle) is the same colour everywhere, the line is a decoration inside one region (an
# eyelid crease drawn in dashes) and a nearby colour edge is not a leak.
LINE_GAP_SIDE_PX: float = 4.0
# Open tips (hair strands, brush ends): the two edges of a tapering tip end side by side pointing the same way. An end with
# such a partner within this distance is an intentional opening, not half of a break. Measured on the 50-cut evalset: no
# injected gap has a partner, 34 of 63 false sealed flags on clean hair art did.
LINE_GAP_TIP_PARTNER_PX: float = 20.0
LINE_GAP_TIP_PARALLEL_DOT: float = 0.8  # cosine of the angle between the two ends' directions (about 37 degrees)

# Section 8 fixes
# Only line-layer dust (confidence 0.9) is removed automatically; paint-layer dust (0.85) is left as a flag.
FIX_DUST_MIN_CONFIDENCE: float = 0.9
# Clear faint anti-aliased fringe around a removed speck. Safe because 7.3 only flags specks more than
# DUST_LINE_MARGIN_PX (6) from real line art, so this padding cannot reach it.
FIX_DUST_PAD_PX: int = 2
FIX_FILL_MIN_CONFIDENCE: float = 0.95
# How far from the hole (px) to read the surrounding paint: past the enclosing line (about 3 px wide).
FIX_FILL_REACH_PX: int = 6


# --- Step 24 checks -------------------------------------------------------------------------------------------
SEMI_ALPHA_MIN: int = 16  # paint alpha strictly between this and SEMI_ALPHA_MAX is "partial"
SEMI_ALPHA_MAX: int = 240
SEMI_MIN_AREA_PX: int = 60  # a flat partly transparent patch at least this big (at 1080 p; scaled by height^2 up to 1080 p)
SEMI_FLAT_STD: float = 6.0  # alpha std inside the patch: a soft ramp (airbrush, glow) varies, a half-opacity fill does not
SEMI_EDGE_PX: int = 3  # partial pixels this close to fully transparent ones are a soft edge, not a fill
SEMI_CONFIDENCE: float = 0.85
LINE_COLOR_MIN_DE: float = 8.0  # a line colour further than this (CIEDE2000) from every allowed colour is off the palette
LINE_COLOR_MIN_AREA_PX: int = 12
LINE_COLOR_CONFIDENCE: float = 0.85
HOLE_MAX_AREA_PX: int = 29  # a see-through pinhole smaller than a MISSED_PAINT blob (MISSED_MIN_BLOB_PX = 30); bigger ones are that check's
HOLE_MIN_AREA_PX: int = 3
HOLE_CONFIDENCE: float = 0.85
SPILL_MIN_AREA_PX: int = 400  # paint outside the outline, away from any line, at least this big (smaller is DUST's)
SPILL_LINE_MARGIN_PX: int = 8
SPILL_CONFIDENCE: float = 0.8
CANVAS_CONFIDENCE: float = 0.95
NAMING_CONFIDENCE: float = 0.9
LAYER_COUNT_CONFIDENCE: float = 0.9

# 7.22 TIMING_MISMATCH (SPEC): each drawing's duration on the timesheet against the delivered frames. Grey levels are of 96x54 thumbnails (0-255).
TIMING_THUMB: tuple[int, int] = (96, 54)
TIMING_SAME_MAD: float = 0.4  # two delivered frames closer than this are the same picture (a drawing held); video compression noise stays far below it
TIMING_CHANGE_MAD: float = 1.0  # at least this much is a change of picture; between the two is neither (not counted either way)
TIMING_MIN_SAME_SHARE: float = 0.15  # a delivery with fewer held frames than this is moving all the time (a camera move): its timing cannot be judged, nothing is flagged
TIMING_MATCH_TOLERANCE: int = 2  # a sheet change and a delivered change this many frames apart (after the running offset) are the same change, shifted (1 when sheet changes are two frames apart)
TIMING_CONFIDENCE: float = 0.8  # a boundary that moved
TIMING_MISSING_CONFIDENCE: float = 0.75  # a visible change on the sheet that the delivery lacks, or a change in the delivery that the sheet lacks
TIMING_COUNT_CONFIDENCE: float = 0.85  # the delivery has more or fewer frames than the sheet
TIMING_UNREADABLE_CONFIDENCE: float = 0.9


# SPEC 7.16 shape jump check (影・ハイライトの形飛び). Pixel limits are for a 1080-line frame and scale with the frame height.
SHAPE_PLANES: tuple[str, ...] = ("shadow", "shadow2", "highlight")
SHAPE_MAX_LINE_SHIFT_PX: float = 4.0  # the figure may not move more than this between the three drawings, or the triplet is not judged
SHAPE_LINE_COVERAGE: float = 0.85  # line pixels of one drawing within SHAPE_LINE_NEAR_PX of the other's line (after the shift)
SHAPE_LINE_NEAR_PX: int = 3
SHAPE_TOLERANCE_PX: int = 6  # how far a shadow may sit from both neighbours' and still be "the same shape"
SHAPE_MIN_AREA_PX: int = 150  # smallest changed area that counts (area scales with the square of the height ratio)
SHAPE_NEIGHBOUR_AGREE: float = 0.85  # IoU of the two neighbours' masks in the candidate's window
SHAPE_WINDOW_GROW: int = 10  # window = candidate box grown by this many tolerances
SHAPE_CONFIDENCE: float = 0.5  # below REPORT_MIN_CONFIDENCE: low-confidence section only
SHAPE_STRONG_CONFIDENCE: float = 0.7
SHAPE_STRONG_LINE_SHIFT_PX: float = 3.0
SHAPE_STRONG_COVERAGE: float = 0.9
SHAPE_STRONG_AGREE: float = 0.95
SHAPE_STRONG_AREA_FACTOR: float = 3.0


# SPEC 15 video QC (finished footage). Pixel sizes are at the analysis width (VIDEO_ANALYSIS_WIDTH); boxes are mapped back to the file.
VIDEO_CODES: tuple[str, ...] = ("COLOR_POP", "ELEMENT_DROP", "JITTER", "FRAME_DUP_DROP", "BLANK_FRAME", "CUT_EDGE_FRAME", "VIDEO_SPEC", "INTERLACE_COMB", "BLOCK_BANDING")
VIDEO_CODE_LABELS: dict[str, dict[str, str]] = {
    "ja": {"COLOR_POP": "色パカ", "ELEMENT_DROP": "素材抜け", "JITTER": "ガタつき", "FRAME_DUP_DROP": "コマ重複・コマ落ち", "BLANK_FRAME": "空白フレーム", "CUT_EDGE_FRAME": "頭尻の1コマ残り", "VIDEO_SPEC": "解像度・フレームレート違い", "INTERLACE_COMB": "インターレースの残り", "BLOCK_BANDING": "ブロックノイズ・バンディング"},
    "en": {"COLOR_POP": "Colour pop", "ELEMENT_DROP": "Element drop", "JITTER": "Jitter", "FRAME_DUP_DROP": "Duplicated or dropped frame", "BLANK_FRAME": "Blank frame", "CUT_EDGE_FRAME": "Stray frame at the head or tail", "VIDEO_SPEC": "Resolution or frame rate differs from the spec", "INTERLACE_COMB": "Interlace combing left in the frames", "BLOCK_BANDING": "Block noise or colour banding"},
}
VIDEO_CODE_MESSAGES: dict[str, dict[str, str]] = {
    "ja": {
        "COLOR_POP": "領域の色が1〜2コマだけ変わっています",
        "ELEMENT_DROP": "前後のコマにある素材がこのコマだけ消えています",
        "JITTER": "画面の一部がこのコマだけ位置ずれしています",
        "FRAME_DUP_DROP": "撮影のコマ打ちと合わないコマがあります",
        "BLANK_FRAME": "黒または無地のコマが挟まっています",
        "CUT_EDGE_FRAME": "カットの頭（または尻）に、別の絵が1コマだけ残っています",
        "VIDEO_SPEC": "動画の解像度またはフレームレートが、スタジオの規格と違います",
        "INTERLACE_COMB": "動く輪郭が櫛状にずれています（インターレースの残り）",
        "BLOCK_BANDING": "映像にブロックノイズ、または色の段差（バンディング）が見えます",
    },
    "en": {
        "COLOR_POP": "A region changes colour for one or two frames",
        "ELEMENT_DROP": "Something present before and after vanishes in this frame only",
        "JITTER": "Part of the picture is out of place in this frame only",
        "FRAME_DUP_DROP": "A frame does not fit the shot's timing",
        "BLANK_FRAME": "A black or flat frame sits between normal frames",
        "CUT_EDGE_FRAME": "A single frame of another picture is left at the head or tail of the cut",
        "VIDEO_SPEC": "The video's resolution or frame rate differs from the studio's spec",
        "INTERLACE_COMB": "Moving edges show comb-like interlace artefacts",
        "BLOCK_BANDING": "Block noise or colour banding is visible in the picture",
    },
}
VIDEO_SEVERITY: dict[str, str] = {"COLOR_POP": "medium", "ELEMENT_DROP": "high", "JITTER": "medium", "FRAME_DUP_DROP": "medium", "BLANK_FRAME": "high", "CUT_EDGE_FRAME": "high", "VIDEO_SPEC": "high", "INTERLACE_COMB": "medium", "BLOCK_BANDING": "medium"}
VIDEO_ANALYSIS_WIDTH: int = 320
VIDEO_BLOCK_PX: int = 10  # block size of the region maps, at the analysis size
VIDEO_MIN_REGION_SHARE: float = 0.015  # smallest region, as a share of the frame
VIDEO_SAME_PICTURE_MAD: float = 0.6  # mean absolute grey difference (of 255) below which two frames are the same picture
VIDEO_CUT_HIST: float = 0.45
VIDEO_CUT_RATIO: float = 4.0
VIDEO_CUT_HISTORY: int = 12
VIDEO_MIN_SHOT_FRAMES: int = 3
VIDEO_FLOW: dict[str, float] = {"pyr_scale": 0.5, "levels": 3, "winsize": 15, "iterations": 3, "poly_n": 5, "poly_sigma": 1.2}
# COLOR_POP
VIDEO_POP_DE: float = 12.0
VIDEO_POP_NEIGHBOUR_DE: float = 4.0
VIDEO_POP_EDGE_RATIO: tuple[float, float] = (0.6, 3.0)  # the region's edge strength may change by at most this factor (a hue shift moves luminance edges about)
VIDEO_POP_CONFIDENCE: float = 0.8
VIDEO_POP_WHOLE_FRAME_SHARE: float = 0.6
VIDEO_POP_WHOLE_FRAME_CONFIDENCE: float = 0.55
# ELEMENT_DROP
VIDEO_DROP_AGREE_DE: float = 6.0
VIDEO_DROP_EDGE_AGREE: float = 0.6  # the weaker neighbour has at least this share of the stronger one's edges
VIDEO_DROP_EDGE_MIN: float = 0.05
VIDEO_DROP_EDGE_LEFT: float = 0.6
VIDEO_DROP_CONFIDENCE: float = 0.8
# JITTER
VIDEO_JITTER_SUM_PX: float = 10.0  # |fp + fq| (twice the displacement): about 1.6% of the frame width
VIDEO_JITTER_AGREE: float = 0.35
VIDEO_JITTER_TEXTURE: float = 6.0  # mean gradient magnitude a block needs before its motion counts
VIDEO_JITTER_CONFIDENCE: float = 0.8
VIDEO_JITTER_RESIDUAL: float = 20.0
VIDEO_JITTER_SOLID: float = 9.0  # 10th percentile of the residual over the moved blocks: identical content moved reads low, a redrawn character does not  # after warping, a block must match both neighbours this closely (grey levels) or the flow is not a real correspondence
VIDEO_JITTER_WHOLE_SHARE: float = 0.5  # share of the trackable blocks that moved for it to count as the whole frame
VIDEO_JITTER_WHOLE_FRAME_CONFIDENCE: float = 0.6
# FRAME_DUP_DROP
VIDEO_CADENCE_CONFIDENCE: float = 0.65
VIDEO_SKIP_RATIO: tuple[float, float] = (1.7, 2.3)
VIDEO_SKIP_CONFIDENCE: float = 0.6
# BLANK_FRAME
VIDEO_BLANK_STD: float = 2.0
VIDEO_BLANK_NEIGHBOUR_STD: float = 8.0
VIDEO_BLANK_BLACK_MEAN: float = 16.0
VIDEO_BLANK_BLACK_CONFIDENCE: float = 0.9
VIDEO_BLANK_FLAT_CONFIDENCE: float = 0.8


# SPEC 15.5 footage context (Step 27). Set on the Demon Slayer trailer only.
# CUT_EDGE_FRAME
VIDEO_EDGE_MIN_FRAMES: int = 12  # a clip shorter than this is not judged
VIDEO_EDGE_REST_SAME: float = 0.25  # the three frames after the odd one must agree with each other to this histogram distance (half of a hard cut)
VIDEO_EDGE_CONFIDENCE: float = 0.75

# VIDEO_SPEC
VIDEO_SPEC_CONFIDENCE: float = 0.95  # the file's own properties against a stated spec: exact
VIDEO_SPEC_FPS_TOLERANCE: float = 0.0005  # relative: 23.976 (24000/1001) matches 23.976 and not 24; 29.97 does not match 30

# INTERLACE_COMB
VIDEO_COMB_SAMPLES: int = 240  # frames read at full size for the check
VIDEO_COMB_MOTION: float = 4.0  # a block moves when its mean grey difference to the previous frame is at least this
VIDEO_COMB_ACTIVITY: float = 6.0  # the two fields of a block differ by at least this (mean grey levels) before it can count
VIDEO_COMB_RATIO: float = 3.0  # ... and by at least this times the difference inside a field
VIDEO_COMB_MIN_BLOCKS: int = 3  # combed blocks a frame needs
VIDEO_COMB_MIN_SHARE: float = 0.2  # ... and this share of the moving blocks
VIDEO_COMB_CLUSTER_GAP: int = 12  # combed frames this close are one flag
VIDEO_COMB_CONFIDENCE: float = 0.8  # two or more combed frames
VIDEO_COMB_SINGLE_CONFIDENCE: float = 0.7  # one combed frame

# BLOCK_BANDING
VIDEO_BLOCK_SAMPLES: int = 120  # frames read at full size
VIDEO_BLOCK_MIN_WIDTH: int = 480  # narrower clips are not judged: at 128 to 320 px every encoder's own 8 to 16 px grid is a large part of the picture and scores as block noise
VIDEO_BLOCK_STEP_LO: float = 2.0  # steps between neighbouring pixels counted for block edges: at least this many grey levels (a one-level step is a plain gradient) ...
VIDEO_BLOCK_STEP_HI: float = 24.0  # ... and at most this many (larger ones are picture edges)
VIDEO_BLOCK_RATIO: float = 2.0  # the strongest block-edge phase against the rest: clear block noise only (clean footage on this Mac 1.0 to 1.2; the default mp4v encoder of the Linux and Windows OpenCV builds is blockier and must stay below it; DCT-quantised blocks 10 and up)
VIDEO_BLOCK_PEAK: float = 1.0  # and its mean step over the frame, in grey levels (a smaller step cannot be seen)
VIDEO_BLOCK_MIN_FRAMES: int = 4  # sampled frames in a run before it is flagged
VIDEO_BLOCK_CLUSTER_GAP: int = 12  # frames this close belong to one run
VIDEO_BLOCK_CONFIDENCE: float = 0.7
VIDEO_BAND_MIN_RUN: int = 10  # flat pixels between two one-level steps of a band
VIDEO_BAND_MIN_STEPS: int = 4  # steps in a row for it to be a staircase
VIDEO_BAND_SHARE: float = 0.15  # share of the sampled rows or columns that are staircases for the frame to count as banded
VIDEO_BAND_ROW_STEP: int = 2  # every second row (and column) is read

VIDEO_THUMB: tuple[int, int] = (32, 18)
VIDEO_TRANSITION_WINDOWS: tuple[int, ...] = (3, 5, 8, 12, 16)
VIDEO_TRANSITION_ENDS_DIFF: float = 15.0  # the two ends of a blend must differ at least this much (grey levels, thumbnails)
VIDEO_TRANSITION_RESIDUAL: float = 3.0
VIDEO_TRANSITION_T: tuple[float, float] = (0.08, 0.92)
VIDEO_EFFECT_LUMA_JUMP: float = 12.0  # a run of 1 to 3 frames that differs from both sides by this (grey levels) while the sides agree
VIDEO_EFFECT_SAT_JUMP: float = 0.10  # same for the share of near-white pixels
VIDEO_EFFECT_SIDES_AGREE: float = 0.5  # the sides agree when they differ by less than this share of the jump
VIDEO_EFFECT_PICTURE_JUMP: float = 25.0  # a whole picture unlike both sides by this much (mean grey difference of thumbnails)
VIDEO_EFFECT_SMEAR: float = 0.7
VIDEO_EFFECT_STROBE_JUMP: float = 8.0
VIDEO_EFFECT_CAP: float = 0.5
VIDEO_DISTURBANCE_CODES: tuple[str, ...] = ("COLOR_POP", "ELEMENT_DROP", "JITTER")
VIDEO_DISTURBANCE_MAX: float = 6.0  # a finding whose rest-of-frame disturbance (align._disturbance) is above this is an effect (lightning, flash, glow, speed lines), not a mistake: planted mistakes measured 0.6 to 3.5, effects 8.9 to 51
VIDEO_DISTURBANCE_MARGIN_BLOCKS: int = 2
TVBD_MAX_OFFSET: int = 48  # the BD version may start up to this many frames earlier or later than the TV version (TV-vs-BD harness, SPEC 15.10)
TVBD_MAX_SHIFT_PX: float = 6.0  # a shift of the BD frame onto the TV frame is corrected up to this (analysis px); more means a different crop, left alone
TVBD_DE: float = 14.0  # blocks that differ by more than this ΔE between the versions are a fix (encoding noise stays below about 6)
TVBD_MERGE_GAP_PX: int = 60  # pieces of one fix (a part moved: where it was and where it is) lie within this many pixels of the file
TVBD_MIN_REGION_SHARE: float = 0.0005  # a fix covers at least this share of the frame
COMPARE_DE: float = 10.0  # the version compare view: pixels that differ by more than this ΔE between the two versions are a difference (Step 40)
COMPARE_MIN_AREA_SHARE: float = 0.0004  # a difference smaller than this share of the picture is not boxed
COMPARE_SCAN_PX: int = 480  # frames are scanned for differences at this longest side
COMPARE_VIEW_PX: int = 1280  # frames are shown at this longest side
VIDEO_EFFECT_LIGHT_SHARE: float = 0.7  # luminance part of a colour change at or above this: light (glow, flare), not a colour error
VIDEO_VIOLENT_RATIO: float = 4.0
VIDEO_SHAKE_COUNT: int = 3
VIDEO_SHAKE_WINDOW: int = 24
VIDEO_COLOR_MAX_GLOBAL_PX: float = 4.0  # alignment is unreliable when the whole picture moves this fast
VIDEO_BRIGHTEN: float = 4.0  # a region brighter than both neighbours by this (L*) ...
VIDEO_GLOW_MAX_DE: float = 45.0  # ... but a change this large is a recolouring, not added light
VIDEO_GLOW_CHROMA: float = 6.0  # ... and gains this much chroma
VIDEO_DARK_L: float = 35.0  # ... where the neighbours are dark (L* below this): a glow, flare or sparkle, not a wrong colour
VIDEO_JITTER_MAX_GLOBAL_PX: float = 4.0  # when the whole picture moves more than this per frame a local jump cannot be told from the motion
VIDEO_VALID_SHARE: float = 0.9  # a block counts only when this share of its warped samples came from inside the neighbour frame
VIDEO_OVERLAY_STD: float = 2.5
VIDEO_OVERLAY_OTHER_STD: float = 8.0
VIDEO_OVERLAY_STROKE_SHARE: float = 0.04  # share of a block's pixels that are static strokes for it to belong to an overlay
VIDEO_OVERLAY_MIN_FRAMES: int = 12
VIDEO_OVERLAY_INSIDE: float = 0.5
VIDEO_CADENCE_MIN_PICTURES: int = 16
VIDEO_CADENCE_COVER: float = 0.95
VIDEO_DELIBERATE_HOLD: int = 5  # a picture held this many frames or more is a deliberate hold
VIDEO_SKIP_MIN_STEP_PX: float = 0.8  # a camera step shorter than this (analysis pixels) is not measured well enough to judge
VIDEO_SKIP_STEADY_CV: float = 0.2
VIDEO_PULLDOWN_FPS: tuple[float, float] = (29.9, 30.1)
VIDEO_PULLDOWN_COVER: float = 0.8

# --- Colour variants (色変え), SPEC 7.17 ---------------------------------------------------------------------------------------------------
# Two colour sets count as different at a colour only if they are at least this far apart (ΔE 6 is the palette check's "far" line). Colours
# nearer than that, or shared by two variants, say nothing about which variant a drawing was painted in and are not counted.
VARIANT_SEPARATION_DELTA_E: float = 6.0
# A drawing is painted in the wrong variant when at least this share of the painted area that tells the variants apart (the area that is one
# variant's colour and not the cut's own) is another variant's colour. A few regions in another variant's colour are WRONG_COLOR's, not this.
VARIANT_MIN_SHARE: float = 0.6
# From this share the whole drawing is in the other variant and the confidence is the higher one.
VARIANT_STRONG_SHARE: float = 0.9
VARIANT_CONFIDENCE: float = 0.9
VARIANT_PARTIAL_CONFIDENCE: float = 0.75
# The area of other-variant colour needed before the share means anything: a fraction of the frame, never under 30 px (paint regions under
# 20 px are not looked at by the palette check either).
VARIANT_MIN_AREA_FRACTION: float = 0.0002
VARIANT_MIN_AREA_PX: int = 30

# --- Pixel comparison of two drawings that should be the same: reused cels (7.18) and held frames (7.19) -----------------------------------
# A pixel differs when a channel differs by more than this many levels of 255: a re-export or a colour-managed copy moves values by a few
# levels, a real change moves them by far more.
COMPARE_PIXEL_TOLERANCE: int = 6
# Colour is compared only where one of the two pixels is visible (alpha above this); under it the RGB of a transparent pixel is noise.
COMPARE_VISIBLE_ALPHA: int = 16
# Differing pixels this close together are one change, so one patch is one flag and not a scatter of them.
COMPARE_MERGE_PX: int = 3
# A change of at least this many differing pixels is clear (0.9); from COMPARE_MIN_AREA_PX it is likely (0.7); under it 0.4, below the
# display line: a pixel or two is as likely noise from a re-export as a mistake (precision over recall).
COMPARE_STRONG_AREA_PX: int = 20
COMPARE_MIN_AREA_PX: int = 4
COMPARE_CONFIDENCE: float = 0.9
COMPARE_SMALL_CONFIDENCE: float = 0.7
COMPARE_TINY_CONFIDENCE: float = 0.4
COMPARE_MAX_FLAGS_PER_PLANE: int = 8  # a plane that differs everywhere does not become a flood of flags
# The original of a reused cel could not be read: nothing was verified, so it stays below the display line.
REUSE_UNVERIFIED_CONFIDENCE: float = 0.5

# --- Off-model drawings (作画崩れ), SPEC 7.20 -----------------------------------------------------------------------------------------------
OFF_MAX_SHIFT_PX: float = 4.0  # the figure may not move more than this (at 1080 lines) between p, n and q, or the triplet is not judged
OFF_LINE_COVERAGE: float = 0.7  # at least this share of the line art of n lies on its neighbours': the same figure, not a redraw. Lower than
# the shadow check's 0.85 because the deformed part itself is part of the line art and a large deformation uncovers a large share of it.
OFF_TOLERANCE_PX: int = 5  # how far an outline may sit from both neighbours' and still be "the same shape"
OFF_MIN_AREA_PX: int = 400  # smallest patch of changed outline that counts (scaled with the square of the height ratio)
OFF_LINE_WINDOW_GROW: int = 3  # the line art is compared in the patch's box grown by this many tolerances (the wide window would dilute it)
OFF_LINE_CHANGE_SHARE: float = 0.25  # share of the line art in the patch's window that must differ: a change of paint alone is not off-model
OFF_OUTSIDE_COVERAGE_MIN: float = 0.9  # share of n's line art outside the window that lies on the neighbours': "otherwise matches"
OFF_CONFIDENCE: float = 0.45  # below REPORT_MIN_CONFIDENCE: an intended pose, blink or smear looks the same, so only the low list
OFF_STRONG_CONFIDENCE: float = 0.65  # never higher
OFF_STRONG_SHIFT_PX: float = 3.0
OFF_STRONG_OUTSIDE_COVERAGE: float = 0.97
OFF_STRONG_AGREE: float = 0.95  # IoU of the neighbours (two on each side) in the window
OFF_STRONG_AREA_FACTOR: float = 1.5

# --- Hard materials, SPEC 7.21 -------------------------------------------------------------------------------------------------------------
# A layer is judged on a copy of one or two of its paint drawings decimated by two. All the numbers are for 8-bit art.
MATERIAL_MIN_OPAQUE_PX: int = 2000  # fewer opaque pixels (decimated) than this: nothing to judge, the layer is a cel
MATERIAL_NEAR_LEVELS: int = 24  # a pixel is "near the colour model" when every channel is within this many levels of one of its colours
MATERIAL_BACKGROUND_COVERAGE: float = 0.6  # a layer that opaquely covers this share of the frame is a full-frame picture, not a cel
MATERIAL_SHADED_COLOURS: int = 200  # a CG layer has at least this many distinct colours (a flat cel has a few dozen to a few hundred, but is flat)
MATERIAL_CG_FLAT_SHARE: float = 0.5  # CG is shaded: under this share of its pixels equal their neighbours
MATERIAL_GRAIN_MAX_STEP: int = 40  # steps between neighbouring pixels larger than this are edges, not grain
MATERIAL_GRAIN_MIN_STEP: float = 3.0  # grain: the mean small step is at least this many levels (a smooth ramp is about 1)
MATERIAL_FOREIGN_NEAR: float = 0.30  # background / CG only when under this share of the layer is near the colour model: it is not painted from it
MATERIAL_TEXTURE_FLAT_SHARE: float = 0.15  # a cel is flat: most opaque pixels equal their neighbours (anti-aliased art 0.3 to 0.9); brush grain leaves almost none
MATERIAL_TEXTURE_NEAR: float = 0.60  # textured cel: the colours still lie around the colour model's
CROWD_MIN_PIECES: int = 20  # separate pieces of line art of figure size at which a drawing is a crowd (a cel has a handful)
CROWD_MIN_PIECE_PX: int = 60  # (decimated) pixels of line a piece needs to count
CROWD_MAX_HEIGHT_FRACTION: float = 0.35  # a piece taller than this share of the frame is a main figure, not a crowd member
