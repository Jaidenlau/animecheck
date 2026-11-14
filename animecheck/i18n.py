"""Words in three languages (Japanese, English, Simplified Chinese) for the retake list and, later, the whole UI.

Japanese is the default everywhere. Nothing here is a measurement: it is the plain wording for what each check found and what to do about it.
"""

from __future__ import annotations

LANGS: tuple[str, ...] = ("ja", "en", "zh")
LANG_NAMES = {"ja": "日本語", "en": "English", "zh": "中文"}

CODE_LABELS_ZH: dict[str, str] = {
    "WRONG_COLOR": "颜色错误", "MISSED_PAINT": "漏上色", "DUST": "杂点", "LINE_GAP": "断线", "WRONG_LAYER": "图层错误", "FRAME_ORDER": "编号错误",
    "REGISTRATION": "错位", "FLICKER": "闪色", "TRACE_LEFT": "色线残留", "SEMI_TRANSPARENT": "半透明上色", "LINE_COLOR": "线条颜色错误",
    "ALPHA_HOLE": "透底/溢出", "CANVAS_SPEC": "规格不符", "NAMING": "命名不规范", "LAYER_COUNT": "图层数不一致", "SHAPE_JUMP": "阴影・高光形状跳变",
    "COLOR_POP": "颜色突变（色パカ）", "ELEMENT_DROP": "素材缺失", "JITTER": "抖动错位", "FRAME_DUP_DROP": "重复帧/丢帧", "BLANK_FRAME": "空白帧",
}
SEVERITY = {
    "ja": {"high": "要リテイク", "medium": "要修正", "low": "確認推奨"},
    "en": {"high": "Retake", "medium": "Fix", "low": "Review"},
    "zh": {"high": "需重拍", "medium": "需修正", "low": "建议确认"},
}

# what each check found, in plain words, and what to do about it
PLAIN: dict[str, dict[str, dict[str, str]]] = {
    "ja": {
        "WRONG_COLOR": {"what": "塗った色が、色指定とずれています。", "todo": "色指定（パレット）の色で塗り直してください。"},
        "MISSED_PAINT": {"what": "線で囲まれた範囲に、色が塗られていません。", "todo": "その範囲を塗ってください。「修正」で自動で塗れる場合があります。"},
        "DUST": {"what": "絵と関係のない小さな点（ゴミ）が残っています。", "todo": "消してください。「修正」で自動で消せます。"},
        "LINE_GAP": {"what": "線が途切れていて、色が漏れるおそれがあります。", "todo": "切れた線を描き足して閉じてください（自動修正はしません）。"},
        "WRONG_LAYER": {"what": "本来と違うレイヤーに塗られています。", "todo": "正しいレイヤーへ移してください。"},
        "FRAME_ORDER": {"what": "タイムシートと動画番号が合っていません。", "todo": "タイムシートと動画番号を見比べて、番号か並びを直してください。"},
        "REGISTRATION": {"what": "前後の動画から、位置がずれています。", "todo": "前後の動画に合わせて位置を直してください。"},
        "FLICKER": {"what": "同じカットの中で、色が急に変わっています。", "todo": "前後の動画と同じ色にそろえてください。"},
        "TRACE_LEFT": {"what": "色トレスの線（赤・青・緑）が残っています。", "todo": "色トレス線を消すか、正しい線の色に直してください。"},
        "SEMI_TRANSPARENT": {"what": "塗りが一部、半透明になっています。", "todo": "その範囲を不透明度100%で塗り直してください。"},
        "LINE_COLOR": {"what": "色指定にない色の線があります。", "todo": "線の色を、指定された線の色（または色トレスの色）に直してください。"},
        "ALPHA_HOLE": {"what": "塗りの中に透けた穴があるか、輪郭の外に塗りだけが残っています。", "todo": "穴は塗りつぶし、はみ出した塗りは消してください。"},
        "CANVAS_SPEC": {"what": "画像の大きさ・ビット深度・解像度が納品規格と違います。", "todo": "規格どおりのキャンバスで書き出し直してください。"},
        "NAMING": {"what": "ファイル名またはレイヤー名が、スタジオの命名規則に合っていません。", "todo": "規則に合う名前に直してください。"},
        "LAYER_COUNT": {"what": "レイヤーの数が、タイムシートの列や画像ファイルと合っていません。", "todo": "タイムシートと画像のレイヤーをそろえてください。"},
        "SHAPE_JUMP": {"what": "影やハイライトの形・位置が、この動画だけ前後と違っています。", "todo": "前後の動画と見比べて、意図した動きでなければ形をそろえてください。"},
        "COLOR_POP": {"what": "画面の一部の色が、1〜2コマだけ変わっています。", "todo": "前後のコマと同じ色に直してください。"},
        "ELEMENT_DROP": {"what": "前後のコマにある素材が、このコマだけ消えています。", "todo": "素材（セル・エフェクト）が抜けていないか、撮影データを確認してください。"},
        "JITTER": {"what": "画面の一部が、このコマだけ位置ずれしています。", "todo": "撮影時の位置（ガタつき）を確認し、前後のコマに合わせてください。"},
        "FRAME_DUP_DROP": {"what": "このショットのコマ打ちと合わないコマがあります（重複またはコマ落ち）。", "todo": "撮影のタイムシートとコマ打ちを確認してください。"},
        "BLANK_FRAME": {"what": "黒または無地のコマが挟まっています。", "todo": "空白コマが入っていないか確認し、必要なら削除・差し替えてください。"},
    },
    "en": {
        "WRONG_COLOR": {"what": "A painted colour differs from the colour model.", "todo": "Repaint it with the colour from the colour model."},
        "MISSED_PAINT": {"what": "An area enclosed by lines has no paint.", "todo": "Paint it. Fix can fill it automatically in some cases."},
        "DUST": {"what": "A small stray speck (dust) is left on the drawing.", "todo": "Remove it. Fix can remove it automatically."},
        "LINE_GAP": {"what": "A line is broken, so paint could leak through.", "todo": "Draw the missing piece to close the line (this is never fixed automatically)."},
        "WRONG_LAYER": {"what": "It is painted on a different layer than it should be.", "todo": "Move it to the correct layer."},
        "FRAME_ORDER": {"what": "The drawings do not match the timing sheet.", "todo": "Compare the timing sheet with the drawing numbers and fix the number or the order."},
        "REGISTRATION": {"what": "The drawing is shifted from its neighbours.", "todo": "Move it back into register with the drawings around it."},
        "FLICKER": {"what": "A colour changes suddenly inside the same cut.", "todo": "Match it to the colour in the drawings around it."},
        "TRACE_LEFT": {"what": "A coloured trace line (red, blue or green) is still there.", "todo": "Erase it, or change it to the proper line colour."},
        "SEMI_TRANSPARENT": {"what": "Part of the paint is semi-transparent.", "todo": "Repaint that area at 100% opacity."},
        "LINE_COLOR": {"what": "A line has a colour the colour model does not allow.", "todo": "Change it to the specified line colour (or one of the coloured-line colours)."},
        "ALPHA_HOLE": {"what": "The paint has a see-through hole, or a patch of paint lies outside the outline.", "todo": "Fill the hole; erase the stray paint."},
        "CANVAS_SPEC": {"what": "The image size, bit depth or resolution differs from the delivery spec.", "todo": "Export again with the specified canvas."},
        "NAMING": {"what": "A file or layer name does not follow the studio's naming rule.", "todo": "Rename it to match the rule."},
        "LAYER_COUNT": {"what": "The number of layers does not match the timesheet columns or the drawing files.", "todo": "Make the layers on the sheet and in the files agree."},
        "SHAPE_JUMP": {"what": "A shadow or highlight differs from the drawings before and after, in this drawing only.", "todo": "Compare with the neighbours and match the shape unless the change is intended."},
        "COLOR_POP": {"what": "The colour of part of the picture changes for one or two frames.", "todo": "Set it back to the colour of the frames before and after."},
        "ELEMENT_DROP": {"what": "Something present in the frames before and after is missing in this frame only.", "todo": "Check the compositing data for a missing cel or effect layer."},
        "JITTER": {"what": "Part of the picture is out of place in this frame only.", "todo": "Check the shooting position (jitter) and match the frames before and after."},
        "FRAME_DUP_DROP": {"what": "A frame does not fit the shot's timing (a duplicate or a dropped frame).", "todo": "Check the shooting timesheet and the frame timing."},
        "BLANK_FRAME": {"what": "A black or flat frame sits between normal frames.", "todo": "Check for a blank frame; delete or replace it if it is not intended."},
    },
    "zh": {
        "WRONG_COLOR": {"what": "所上的颜色与色指定不符。", "todo": "请按色指定（调色板）的颜色重新上色。"},
        "MISSED_PAINT": {"what": "线条围成的区域内没有上色。", "todo": "请为该区域上色。部分情况下可用“修正”自动填色。"},
        "DUST": {"what": "画面上残留与画面无关的小点（杂点）。", "todo": "请擦除。可用“修正”自动擦除。"},
        "LINE_GAP": {"what": "线条断开，颜色可能漏出。", "todo": "请补画断开的线条将其封闭（不会自动修正）。"},
        "WRONG_LAYER": {"what": "颜色涂在了不该涂的图层上。", "todo": "请移到正确的图层。"},
        "FRAME_ORDER": {"what": "摄影表与动画编号不一致。", "todo": "请对照摄影表和动画编号，修正编号或顺序。"},
        "REGISTRATION": {"what": "与前后动画相比，位置发生偏移。", "todo": "请对齐到与前后动画相同的位置。"},
        "FLICKER": {"what": "同一镜头内颜色突然改变。", "todo": "请统一为与前后动画相同的颜色。"},
        "TRACE_LEFT": {"what": "残留了色线（红、蓝、绿）。", "todo": "请擦除色线，或改为正确的线条颜色。"},
        "SEMI_TRANSPARENT": {"what": "部分上色呈半透明状态。", "todo": "请将该区域以100%不透明度重新上色。"},
        "LINE_COLOR": {"what": "存在色指定中没有的线条颜色。", "todo": "请改为指定的线条颜色（或色线的颜色）。"},
        "ALPHA_HOLE": {"what": "上色区域内有透明的孔洞，或轮廓之外残留了颜色。", "todo": "请填补孔洞，并擦除溢出的颜色。"},
        "CANVAS_SPEC": {"what": "图像尺寸、位深或分辨率与交付规格不符。", "todo": "请按规定的画布重新导出。"},
        "NAMING": {"what": "文件名或图层名不符合工作室的命名规则。", "todo": "请改为符合规则的名称。"},
        "LAYER_COUNT": {"what": "图层数量与摄影表的列或图像文件不一致。", "todo": "请使摄影表与图像的图层保持一致。"},
        "SHAPE_JUMP": {"what": "阴影或高光的形状、位置仅在这一张与前后不同。", "todo": "请与前后动画对照；如非有意为之，请统一形状。"},
        "COLOR_POP": {"what": "画面一部分的颜色仅在1～2帧内发生变化。", "todo": "请改回与前后帧相同的颜色。"},
        "ELEMENT_DROP": {"what": "前后帧都有的素材，仅在这一帧消失。", "todo": "请检查合成数据中是否缺少赛璐珞或特效图层。"},
        "JITTER": {"what": "画面的一部分仅在这一帧发生位置偏移。", "todo": "请检查摄影位置（抖动），并与前后帧对齐。"},
        "FRAME_DUP_DROP": {"what": "存在与该镜头的打帧节奏不符的帧（重复或丢帧）。", "todo": "请检查摄影表与打帧节奏。"},
        "BLANK_FRAME": {"what": "中间夹有黑色或纯色的空白帧。", "todo": "请确认是否混入空白帧，必要时删除或替换。"},
    },
}

# the retake list's columns and titles
LIST_TEXT: dict[str, dict[str, object]] = {
    "ja": {"title": "リテイク表", "cols": ["No.", "カット／クリップ", "場所", "コマ", "タイムコード", "チェック種別", "内容", "対応", "確信度", "重大度", "拡大図", "判定"],
           "source": "対象", "made": "作成", "count": "件", "none": "指摘はありません（合格）", "print": "PDFで保存 / 印刷", "note": "AnimeCheckによる自動チェックの結果です。最終判断は人が行ってください。"},
    "en": {"title": "Retake List", "cols": ["No.", "Cut / Clip", "Where", "Frame", "Timecode", "Check", "Description", "What to do", "Confidence", "Severity", "Close-up", "Verdict"],
           "source": "Source", "made": "Made", "count": "item(s)", "none": "No problems found (pass)", "print": "Save as PDF / Print", "note": "Automatic check by AnimeCheck. A person makes the final call."},
    "zh": {"title": "重拍表", "cols": ["序号", "镜头/片段", "位置", "帧", "时间码", "检查类型", "内容", "处理方法", "置信度", "严重程度", "放大图", "判定"],
           "source": "对象", "made": "生成", "count": "项", "none": "未发现问题（合格）", "print": "保存为PDF / 打印", "note": "这是 AnimeCheck 的自动检查结果，最终判断请由人工完成。"},
}


def code_label(code: str, lang: str) -> str:
    from animecheck import config

    if lang == "zh":
        return CODE_LABELS_ZH.get(code, code)
    return {**config.CODE_LABELS[lang], **config.VIDEO_CODE_LABELS[lang]}.get(code, code)
