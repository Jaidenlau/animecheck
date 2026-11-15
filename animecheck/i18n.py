"""Words in three languages (Japanese, English, Simplified Chinese) for the retake list and, later, the whole UI.

Japanese is the default everywhere. Nothing here is a measurement: it is the plain wording for what each check found and what to do about it.
"""

from __future__ import annotations

LANGS: tuple[str, ...] = ("ja", "en", "zh")
LANG_NAMES = {"ja": "日本語", "en": "English", "zh": "中文"}

CODE_LABELS_ZH: dict[str, str] = {
    "WRONG_COLOR": "颜色错误", "MISSED_PAINT": "漏上色", "DUST": "杂点", "LINE_GAP": "断线", "WRONG_LAYER": "图层错误", "FRAME_ORDER": "编号错误",
    "REGISTRATION": "错位", "FLICKER": "闪色", "TRACE_LEFT": "色线残留", "SEMI_TRANSPARENT": "半透明上色", "LINE_COLOR": "线条颜色错误",
    "ALPHA_HOLE": "透底/溢出", "CANVAS_SPEC": "规格不符", "NAMING": "命名不规范", "LAYER_COUNT": "图层数不一致", "SHAPE_JUMP": "阴影・高光形状跳变", "WRONG_VARIANT": "换色方案错误", "REUSE_MISMATCH": "兼用不一致", "HOLD_BROKEN": "定格内有变化", "OFF_MODEL": "疑似作画崩坏", "TIMING_MISMATCH": "时序不符",
    "COLOR_POP": "颜色突变（色パカ）", "ELEMENT_DROP": "素材缺失", "JITTER": "抖动错位", "FRAME_DUP_DROP": "重复帧/丢帧", "BLANK_FRAME": "空白帧", "CUT_EDGE_FRAME": "头尾残留1帧", "VIDEO_SPEC": "分辨率/帧率不符", "INTERLACE_COMB": "隔行扫描残留", "BLOCK_BANDING": "块状噪点・色带",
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
        "WRONG_VARIANT": {"what": "このカットで指定された色変え（例：夜・夕方）と違う色セットで塗られています。", "todo": "カットに指定された色変えの色指定で塗り直してください。"},
        "REUSE_MISMATCH": {"what": "他のカットと兼用するセルが、元のセルと同じではありません。", "todo": "元のカットのセルと照らし合わせ、兼用のはずなら元と同じものに差し替えてください。"},
        "HOLD_BROKEN": {"what": "タイムシートで止め（動かさない指定）になっている間に、絵が変わっています。", "todo": "止めの間は同じ絵のままにするか、動かすならタイムシートの指定を直してください。"},
        "OFF_MODEL": {"what": "キャラクターの一部の形が、この動画だけ前後の動画と大きく違っています（他の線は一致しています）。", "todo": "前後の動画と見比べて、意図した作画でなければ形を直してください。ポーズや表情の変化なら問題ありません。"},
        "TIMING_MISMATCH": {"what": "納品されたコマで絵が切り替わるタイミングが、タイムシートと合っていません。", "todo": "タイムシートと納品フレームを見比べて、絵の長さ（コマ数）をそろえてください。"},
        "COLOR_POP": {"what": "画面の一部の色が、1〜2コマだけ変わっています。", "todo": "前後のコマと同じ色に直してください。"},
        "ELEMENT_DROP": {"what": "前後のコマにある素材が、このコマだけ消えています。", "todo": "素材（セル・エフェクト）が抜けていないか、撮影データを確認してください。"},
        "JITTER": {"what": "画面の一部が、このコマだけ位置ずれしています。", "todo": "撮影時の位置（ガタつき）を確認し、前後のコマに合わせてください。"},
        "FRAME_DUP_DROP": {"what": "このショットのコマ打ちと合わないコマがあります（重複またはコマ落ち）。", "todo": "撮影のタイムシートとコマ打ちを確認してください。"},
        "BLANK_FRAME": {"what": "黒または無地のコマが挟まっています。", "todo": "空白コマが入っていないか確認し、必要なら削除・差し替えてください。"},
        "CUT_EDGE_FRAME": {"what": "カットの最初または最後に、別のカットの絵が1コマだけ入っています。", "todo": "その1コマを削除するか、カットの頭尻を正しい位置に合わせ直してください。"},
        "VIDEO_SPEC": {"what": "動画の解像度またはフレームレートが、スタジオの規格と合っていません。", "todo": "書き出し設定（サイズとフレームレート）を規格に合わせて、書き出し直してください。"},
        "INTERLACE_COMB": {"what": "動いている輪郭が、櫛の歯のようにずれて見えます。インターレースの処理が残っています。", "todo": "インターレース解除（デインターレース）をかけ直して、書き出し直してください。"},
        "BLOCK_BANDING": {"what": "映像にブロック状のノイズ、または色の帯（バンディング）が見えます。", "todo": "書き出しのビットレートを上げる、またはグラデーションにグレイン（ディザ）を加えて、書き出し直してください。"},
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
        "WRONG_VARIANT": {"what": "It is painted with a different colour variant (for example night or sunset) than the one this cut calls for.", "todo": "Repaint it with the colour set of the variant the cut specifies."},
        "REUSE_MISMATCH": {"what": "A cel shared with another cut is not the same as the original cel.", "todo": "Compare it with the original cut's cel and replace it with the original if it is meant to be shared."},
        "HOLD_BROKEN": {"what": "The picture changes while the timesheet says it is held still.", "todo": "Keep the same picture for the whole hold, or correct the timesheet if it is meant to move."},
        "OFF_MODEL": {"what": "Part of the character's shape is very different in this drawing only; the rest of the line art matches.", "todo": "Compare with the drawings before and after and correct the shape unless the change is intended (a pose or expression change is fine)."},
        "TIMING_MISMATCH": {"what": "The frames where the picture changes in the delivery do not match the timesheet.", "todo": "Compare the timesheet with the delivered frames and make each drawing last as many frames as the sheet says (or correct the sheet)."},
        "COLOR_POP": {"what": "The colour of part of the picture changes for one or two frames.", "todo": "Set it back to the colour of the frames before and after."},
        "ELEMENT_DROP": {"what": "Something present in the frames before and after is missing in this frame only.", "todo": "Check the compositing data for a missing cel or effect layer."},
        "JITTER": {"what": "Part of the picture is out of place in this frame only.", "todo": "Check the shooting position (jitter) and match the frames before and after."},
        "FRAME_DUP_DROP": {"what": "A frame does not fit the shot's timing (a duplicate or a dropped frame).", "todo": "Check the shooting timesheet and the frame timing."},
        "BLANK_FRAME": {"what": "A black or flat frame sits between normal frames.", "todo": "Check for a blank frame; delete or replace it if it is not intended."},
        "CUT_EDGE_FRAME": {"what": "One frame of another picture is left at the very start or end of the cut.", "todo": "Remove that one frame or re-trim the head or tail of the cut."},
        "VIDEO_SPEC": {"what": "The video's resolution or frame rate does not match the studio's spec.", "todo": "Re-export with the spec's size and frame rate."},
        "INTERLACE_COMB": {"what": "Moving edges look like a comb: interlacing was not fully removed.", "todo": "Deinterlace the source again and re-export."},
        "BLOCK_BANDING": {"what": "Block-shaped noise or visible bands in a gradient can be seen in the picture.", "todo": "Re-export at a higher bitrate, or add grain (dither) to the gradient."},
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
        "WRONG_VARIANT": {"what": "上色使用的换色方案（如夜晚、黄昏）与本镜头指定的不一致。", "todo": "请按本镜头指定的换色方案的色指定重新上色。"},
        "REUSE_MISMATCH": {"what": "与其他镜头共用的赛璐珞，与原始赛璐珞不一致。", "todo": "请与原镜头的赛璐珞对照；如应共用，请替换为原件。"},
        "HOLD_BROKEN": {"what": "摄影表指定为定格（不动）期间，画面发生了变化。", "todo": "请在定格期间保持同一画面；如应有动作，请修正摄影表。"},
        "OFF_MODEL": {"what": "角色部分形状仅在这一张与前后动画差异很大（其余线条一致）。", "todo": "请与前后动画对照；如非有意为之，请修正形状（姿势或表情的变化则没有问题）。"},
        "TIMING_MISMATCH": {"what": "交付帧中画面切换的时间点与摄影表不一致。", "todo": "请对照摄影表与交付帧，使每张动画的持续帧数一致（或修正摄影表）。"},
        "COLOR_POP": {"what": "画面一部分的颜色仅在1～2帧内发生变化。", "todo": "请改回与前后帧相同的颜色。"},
        "ELEMENT_DROP": {"what": "前后帧都有的素材，仅在这一帧消失。", "todo": "请检查合成数据中是否缺少赛璐珞或特效图层。"},
        "JITTER": {"what": "画面的一部分仅在这一帧发生位置偏移。", "todo": "请检查摄影位置（抖动），并与前后帧对齐。"},
        "FRAME_DUP_DROP": {"what": "存在与该镜头的打帧节奏不符的帧（重复或丢帧）。", "todo": "请检查摄影表与打帧节奏。"},
        "BLANK_FRAME": {"what": "中间夹有黑色或纯色的空白帧。", "todo": "请确认是否混入空白帧，必要时删除或替换。"},
        "CUT_EDGE_FRAME": {"what": "镜头的最前或最后残留了另一镜头的一帧画面。", "todo": "请删除该帧，或重新修剪镜头的头尾。"},
        "VIDEO_SPEC": {"what": "视频的分辨率或帧率与工作室规格不符。", "todo": "请按规格的尺寸与帧率重新导出。"},
        "INTERLACE_COMB": {"what": "运动的轮廓出现梳齿状错位，说明隔行扫描没有处理干净。", "todo": "请重新做去隔行处理并重新导出。"},
        "BLOCK_BANDING": {"what": "画面中能看到块状噪点，或渐变中出现明显的色带。", "todo": "请提高导出码率，或给渐变加上颗粒（抖动）后重新导出。"},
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


# -- Korean and Vietnamese (the review playback's label cards follow the app language: ja, en, zh, ko, vi) ---------------------------------------
UI_LANGS: tuple[str, ...] = ("ja", "en", "zh", "ko", "vi")
UI_LANG_NAMES = {"ja": "日本語", "en": "English", "zh": "中文", "ko": "한국어", "vi": "Tiếng Việt"}

CODE_LABELS_KO: dict[str, str] = {
    "WRONG_COLOR": "색상 오류", "MISSED_PAINT": "칠 누락", "DUST": "먼지", "LINE_GAP": "선 끊김", "WRONG_LAYER": "레이어 오류", "FRAME_ORDER": "번호 오류",
    "REGISTRATION": "위치 어긋남", "FLICKER": "색 깜빡임", "TRACE_LEFT": "색선 잔존", "SEMI_TRANSPARENT": "반투명 칠", "LINE_COLOR": "선 색상 오류",
    "ALPHA_HOLE": "투명 구멍·삐져나옴", "CANVAS_SPEC": "규격 불일치", "NAMING": "명명 규칙 위반", "LAYER_COUNT": "레이어 수 불일치", "SHAPE_JUMP": "그림자·하이라이트 형태 튐", "WRONG_VARIANT": "색변경 세트 오류", "REUSE_MISMATCH": "겸용 셀 불일치", "HOLD_BROKEN": "정지 구간 내 변화", "OFF_MODEL": "작화 붕괴 의심", "TIMING_MISMATCH": "타이밍 불일치",
    "COLOR_POP": "색 튐(色パカ)", "ELEMENT_DROP": "소재 누락", "JITTER": "흔들림", "FRAME_DUP_DROP": "중복·누락 프레임", "BLANK_FRAME": "빈 프레임", "CUT_EDGE_FRAME": "컷 머리·꼬리 1프레임 잔존", "VIDEO_SPEC": "해상도·프레임레이트 불일치", "INTERLACE_COMB": "인터레이스 잔존", "BLOCK_BANDING": "블록 노이즈·밴딩",
}
CODE_LABELS_VI: dict[str, str] = {
    "WRONG_COLOR": "Sai màu", "MISSED_PAINT": "Sót tô màu", "DUST": "Bụi", "LINE_GAP": "Đứt nét", "WRONG_LAYER": "Sai layer", "FRAME_ORDER": "Sai số thứ tự",
    "REGISTRATION": "Lệch vị trí", "FLICKER": "Nháy màu", "TRACE_LEFT": "Còn nét màu", "SEMI_TRANSPARENT": "Tô màu bán trong suốt", "LINE_COLOR": "Sai màu nét",
    "ALPHA_HOLE": "Lỗ hổng hoặc tràn màu", "CANVAS_SPEC": "Sai quy cách", "NAMING": "Sai quy tắc đặt tên", "LAYER_COUNT": "Số layer không khớp", "SHAPE_JUMP": "Bóng hoặc highlight nhảy hình", "WRONG_VARIANT": "Sai bộ màu biến thể", "REUSE_MISMATCH": "Cel dùng chung bị khác bản gốc", "HOLD_BROKEN": "Thay đổi trong đoạn giữ hình", "OFF_MODEL": "Nghi vẽ lệch mẫu", "TIMING_MISMATCH": "Sai thời gian",
    "COLOR_POP": "Màu đổi đột ngột", "ELEMENT_DROP": "Mất chi tiết", "JITTER": "Rung lệch", "FRAME_DUP_DROP": "Trùng hoặc mất khung hình", "BLANK_FRAME": "Khung hình trống", "CUT_EDGE_FRAME": "Còn sót 1 khung đầu/cuối cut", "VIDEO_SPEC": "Sai độ phân giải hoặc tốc độ khung hình", "INTERLACE_COMB": "Còn sót vết xen kẽ (interlace)", "BLOCK_BANDING": "Nhiễu khối hoặc dải màu (banding)",
}
WHAT_KO: dict[str, str] = {
    "WRONG_COLOR": "칠한 색이 색지정과 다릅니다.", "MISSED_PAINT": "선으로 둘러싸인 영역에 색이 칠해져 있지 않습니다.", "DUST": "그림과 상관없는 작은 점(먼지)이 남아 있습니다.",
    "LINE_GAP": "선이 끊겨 있어 색이 새어 나올 수 있습니다.", "WRONG_LAYER": "원래와 다른 레이어에 칠해져 있습니다.", "FRAME_ORDER": "타임시트와 동화 번호가 맞지 않습니다.",
    "REGISTRATION": "앞뒤 동화와 비교해 위치가 어긋나 있습니다.", "FLICKER": "같은 컷 안에서 색이 갑자기 바뀝니다.", "TRACE_LEFT": "색선(빨강·파랑·초록)이 남아 있습니다.",
    "SEMI_TRANSPARENT": "칠의 일부가 반투명입니다.", "LINE_COLOR": "색지정에 없는 색의 선이 있습니다.", "ALPHA_HOLE": "칠 안에 비치는 구멍이 있거나 윤곽 밖에 칠만 남아 있습니다.",
    "CANVAS_SPEC": "이미지 크기·비트 심도·해상도가 납품 규격과 다릅니다.", "NAMING": "파일명 또는 레이어명이 스튜디오의 명명 규칙에 맞지 않습니다.", "LAYER_COUNT": "레이어 수가 타임시트 열이나 이미지 파일과 맞지 않습니다.",
    "SHAPE_JUMP": "그림자나 하이라이트의 형태·위치가 이 동화만 앞뒤와 다릅니다.", "WRONG_VARIANT": "이 컷에 지정된 색변경(예: 밤·노을)과 다른 색 세트로 칠해져 있습니다.", "REUSE_MISMATCH": "다른 컷과 겸용하는 셀이 원본 셀과 같지 않습니다.", "HOLD_BROKEN": "타임시트에서 정지(움직이지 않음)로 지정된 동안 그림이 바뀌었습니다.", "OFF_MODEL": "캐릭터 일부의 형태가 이 동화만 앞뒤와 크게 다릅니다(나머지 선화는 일치).", "TIMING_MISMATCH": "납품 프레임에서 그림이 바뀌는 시점이 타임시트와 맞지 않습니다.", "COLOR_POP": "화면 일부의 색이 1~2프레임만 바뀌었습니다.", "ELEMENT_DROP": "앞뒤 프레임에 있는 소재가 이 프레임에서만 사라졌습니다.",
    "JITTER": "화면 일부가 이 프레임에서만 위치가 어긋났습니다.", "FRAME_DUP_DROP": "이 샷의 타이밍과 맞지 않는 프레임이 있습니다(중복 또는 누락).", "BLANK_FRAME": "검은색 또는 단색 프레임이 끼어 있습니다.", "CUT_EDGE_FRAME": "컷의 맨 앞이나 맨 뒤에 다른 컷의 그림이 1프레임만 남아 있습니다.", "VIDEO_SPEC": "영상의 해상도 또는 프레임레이트가 스튜디오 규격과 맞지 않습니다.", "INTERLACE_COMB": "움직이는 윤곽이 빗살 모양으로 어긋나 보입니다. 인터레이스가 완전히 제거되지 않았습니다.", "BLOCK_BANDING": "영상에서 블록 모양의 노이즈 또는 그라데이션의 띠(밴딩)가 보입니다.",
}
WHAT_VI: dict[str, str] = {
    "WRONG_COLOR": "Màu đã tô khác với bảng màu chỉ định.", "MISSED_PAINT": "Vùng được bao bởi nét chưa được tô màu.", "DUST": "Còn sót một chấm nhỏ (bụi) không thuộc bản vẽ.",
    "LINE_GAP": "Nét bị đứt nên màu có thể tràn ra.", "WRONG_LAYER": "Màu được tô trên layer không đúng.", "FRAME_ORDER": "Số bản vẽ không khớp với bảng timesheet.",
    "REGISTRATION": "Bản vẽ bị lệch vị trí so với các bản vẽ trước và sau.", "FLICKER": "Màu đổi đột ngột trong cùng một cut.", "TRACE_LEFT": "Còn sót nét màu (đỏ, xanh dương, xanh lá).",
    "SEMI_TRANSPARENT": "Một phần màu tô bị bán trong suốt.", "LINE_COLOR": "Có nét vẽ với màu không có trong bảng màu chỉ định.", "ALPHA_HOLE": "Màu tô có lỗ trong suốt hoặc còn màu nằm ngoài đường viền.",
    "CANVAS_SPEC": "Kích thước, độ sâu bit hoặc độ phân giải ảnh khác quy cách giao hàng.", "NAMING": "Tên file hoặc tên layer không theo quy tắc đặt tên của studio.", "LAYER_COUNT": "Số layer không khớp với cột timesheet hoặc file ảnh.",
    "SHAPE_JUMP": "Bóng hoặc highlight chỉ ở bản vẽ này khác với các bản vẽ trước và sau.", "WRONG_VARIANT": "Được tô bằng bộ màu biến thể (ví dụ ban đêm, hoàng hôn) khác với bộ màu mà cut này yêu cầu.", "REUSE_MISMATCH": "Cel dùng chung với cut khác không giống cel gốc.", "HOLD_BROKEN": "Hình thay đổi trong khi timesheet chỉ định giữ nguyên hình.", "OFF_MODEL": "Một phần hình dạng nhân vật chỉ ở bản vẽ này khác nhiều so với các bản vẽ trước và sau (phần nét còn lại khớp).", "TIMING_MISMATCH": "Thời điểm đổi hình trong các khung hình giao nộp không khớp với bảng thời gian (timesheet).", "COLOR_POP": "Màu của một phần hình thay đổi chỉ trong 1–2 khung hình.", "ELEMENT_DROP": "Chi tiết có ở khung hình trước và sau nhưng mất ở khung hình này.",
    "JITTER": "Một phần hình bị lệch vị trí chỉ ở khung hình này.", "FRAME_DUP_DROP": "Có khung hình không khớp với nhịp của shot (trùng hoặc mất khung).", "BLANK_FRAME": "Có khung hình đen hoặc một màu trơn xen giữa.", "CUT_EDGE_FRAME": "Còn sót đúng một khung hình của cảnh khác ở đầu hoặc cuối cut.", "VIDEO_SPEC": "Độ phân giải hoặc tốc độ khung hình của video không khớp với quy cách của studio.", "INTERLACE_COMB": "Các đường viền chuyển động bị răng cưa như lược: chưa khử xen kẽ hết.", "BLOCK_BANDING": "Có thể thấy nhiễu dạng khối hoặc các dải màu (banding) trong vùng chuyển sắc.",
}


def label(code: str, lang: str) -> str:
    """The name of a check in any of the five UI languages."""
    if lang == "ko":
        return CODE_LABELS_KO.get(code, code)
    if lang == "vi":
        return CODE_LABELS_VI.get(code, code)
    return code_label(code, lang)


def what(code: str, lang: str) -> str:
    """One plain sentence about what is wrong, in any of the five UI languages."""
    if lang == "ko":
        return WHAT_KO.get(code, "")
    if lang == "vi":
        return WHAT_VI.get(code, "")
    return PLAIN[lang].get(code, {"what": ""})["what"]
