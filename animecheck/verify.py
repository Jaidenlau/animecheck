"""Retake verification (Step 30): did the retake fix what was flagged, and did anything else change?

Given the OLD version, the NEW version and the report made on the old one, every flagged problem becomes *fixed* (a re-check of the new version no longer
reports it) or *not fixed* (it is still reported). Everything that differs between old and new outside the flagged areas, beyond a pixel tolerance, is a
*new change*; problems the new version has that the old one did not are *new problems*. Cels and clips. Nothing is written into either version.
"""

from __future__ import annotations

import base64
import html as html_mod
import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from animecheck import config
from animecheck.i18n import PLAIN, code_label

FILE_LEVEL = ("FRAME_ORDER", "NAMING", "CANVAS_SPEC", "LAYER_COUNT", "TIMING_MISMATCH")  # flags about a whole drawing or layer, with no box
PIXEL_TOL = 10  # a cel pixel counts as changed when a channel differs by more than this (re-exports shift a value or two)
MIN_CHANGE_PX = 8  # a changed patch smaller than this is noise
MARGIN_PX = 10  # how far around a flagged box the retake may legitimately have worked
OVERLAP = 0.3  # a re-found flag is "the same problem" when its box overlaps the old one by this share of the smaller
VIDEO_TOL = 14.0  # mean grey difference of a block (analysis size) that counts as changed, above compression noise
VIDEO_MIN_BLOCKS = 4


class Item(BaseModel):
    code: str
    where: str  # layer_drawing, or the timecode of a clip
    frame: int | None = None
    bbox: tuple[int, int, int, int] | None = None  # x, y, w, h
    status: str  # "fixed" | "not_fixed"
    edited_here: bool = False  # the area was edited in the new version (False: the fix, if any, happened elsewhere)
    confidence: float = 0.0
    before: str | None = None  # data URI of the old picture
    after: str | None = None  # data URI of the new picture


class Change(BaseModel):
    kind: str  # "pixels" | "drawing_added" | "drawing_removed" | "timesheet" | "palette" | "canvas" | "frames"
    where: str
    plane: str | None = None
    frame: int | None = None
    bbox: tuple[int, int, int, int] | None = None
    amount: int = 0  # changed pixels, or changed blocks for a clip
    before: str | None = None
    after: str | None = None


class VerifyReport(BaseModel):
    kind: str  # "cut" | "video"
    old: str
    new: str
    items: list[Item] = Field(default_factory=list)
    new_changes: list[Change] = Field(default_factory=list)
    new_problems: list[Item] = Field(default_factory=list)
    headline_ja: str = ""
    headline_en: str = ""
    headline_zh: str = ""

    @property
    def fixed(self) -> list[Item]:
        return [i for i in self.items if i.status == "fixed"]

    @property
    def not_fixed(self) -> list[Item]:
        return [i for i in self.items if i.status == "not_fixed"]


class VerifyError(ValueError):
    """Bilingual message."""


def headlines(r: VerifyReport) -> tuple[str, str, str]:
    n, f, nf, c, p = len(r.items), len(r.fixed), len(r.not_fixed), len(r.new_changes), len(r.new_problems)
    return (f"{n}件中{f}件修正済み · 未修正{nf}件 · 新たな変更{c}件 · 新たな指摘{p}件",
            f"{f} of {n} fixed · {nf} not fixed · {c} new change(s) · {p} new problem(s)",
            f"{n}项中{f}项已修正 · 未修正{nf}项 · 新增改动{c}处 · 新增问题{p}项")


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    iw = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    ih = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return 0.0 if iw <= 0 or ih <= 0 else iw * ih / max(1, min(a[2] * a[3], b[2] * b[3]))


def _grow(b: tuple[int, int, int, int], m: int, w: int, h: int) -> tuple[int, int, int, int]:
    mm = max(m, round(0.1 * max(b[2], b[3])))
    x0, y0 = max(0, b[0] - mm), max(0, b[1] - mm)
    return x0, y0, min(w, b[0] + b[2] + mm) - x0, min(h, b[1] + b[3] + mm) - y0


def _uri(img: Image.Image, width: int = 360) -> str:
    img = img.convert("RGB")
    img.thumbnail((width, width))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _crop(img: Image.Image, box: tuple[int, int, int, int] | None, outline: tuple[int, int, int] | None = (255, 0, 160)) -> Image.Image:
    from animecheck.report.closeup import crop_window

    img = img.convert("RGB")
    if box is None:
        return img
    x, y, w, h = box
    if outline:
        ImageDraw.Draw(img).rectangle((x - 2, y - 2, x + w + 2, y + h + 2), outline=outline, width=max(2, img.width // 400))
    x0, y0, cw, ch = crop_window((x, y, w, h), img.size)
    return img.crop((x0, y0, x0 + cw, y0 + ch)).resize((cw * 3, ch * 3), Image.NEAREST)


# ==================================================================================================================
# cels
# ==================================================================================================================
def verify_cut(old: str | Path, new: str | Path, report=None, with_pictures: bool = True, only: set[tuple[str, str, str]] | None = None) -> VerifyReport:  # type: ignore[no-untyped-def]
    from animecheck.checks import _regions as rg
    from animecheck.checks.runner import run_all
    from animecheck.io.cut_folder import CutFormatError, KINDS, load_cut
    from animecheck.report.overlay import render_drawing

    try:
        old_cut, new_cut = load_cut(old), load_cut(new)
    except CutFormatError as e:
        raise VerifyError(str(e)) from e
    if Path(old).resolve() == Path(new).resolve():
        raise VerifyError("古い版と新しい版が同じフォルダです / The old and the new version are the same folder")
    old_report = report or run_all(old_cut)
    new_report = run_all(new_cut)
    old_flags = [f for f in old_report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE and (only is None or (f.code, f.layer, f.drawing) in only)]
    new_flags = [f for f in new_report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    W, H = new_cut.meta.width, new_cut.meta.height
    cache: dict[tuple[str, str, str], Image.Image] = {}

    def picture(cut, layer: str, drawing: str, tag: str) -> Image.Image | None:  # type: ignore[no-untyped-def]
        key = (tag, layer, drawing)
        if key not in cache:
            try:
                cache[key] = render_drawing(cut, layer, drawing)
            except Exception:  # a drawing the new version does not have
                return None
        return cache.get(key)

    def planes(cut, layer: str, drawing: str) -> dict[str, np.ndarray]:  # type: ignore[no-untyped-def]
        out = {}
        for kind in KINDS:
            if cut.path_for(kind, layer, drawing) is not None:
                a = rg.load(cut, kind, layer, drawing)
                if a is not None:
                    out[kind] = a
        return out

    def changed_mask(layer: str, drawing: str) -> np.ndarray | None:
        a, b = planes(old_cut, layer, drawing), planes(new_cut, layer, drawing)
        if not a and not b:
            return None
        mask = np.zeros((H, W), bool)
        for kind in set(a) | set(b):
            x, y = a.get(kind), b.get(kind)
            if x is None or y is None:
                mask |= ((x if x is not None else y)[..., 3] > 0)  # a plane that exists on one side only: everything in it is a change
                continue
            if x.shape != y.shape:
                return np.ones((H, W), bool)
            mask |= (np.abs(x.astype(np.int16) - y.astype(np.int16)).max(axis=2) > PIXEL_TOL)
        return mask

    items: list[Item] = []
    allowed: dict[tuple[str, str], list[tuple[int, int, int, int]]] = {}
    for f in old_flags:
        refl = [g for g in new_flags if g.code == f.code and g.layer == f.layer and g.drawing == f.drawing
                and (f.code in FILE_LEVEL or f.bbox is None or g.bbox is None or _overlap(f.bbox, g.bbox) >= OVERLAP)]
        edited = False
        if f.bbox is not None and f.drawing:
            box = _grow(f.bbox, MARGIN_PX, W, H)
            allowed.setdefault((f.layer, f.drawing), []).append(box)
            m = changed_mask(f.layer, f.drawing)
            edited = bool(m is not None and m[box[1]:box[1] + box[3], box[0]:box[0] + box[2]].sum() >= MIN_CHANGE_PX)
        before = after = None
        if with_pictures and f.drawing:
            a, b = picture(old_cut, f.layer, f.drawing, "old"), picture(new_cut, f.layer, f.drawing, "new")
            before = _uri(_crop(a, f.bbox)) if a is not None else None
            after = _uri(_crop(b, f.bbox, None)) if b is not None else None
        items.append(Item(code=f.code, where=f"{f.layer}_{f.drawing}" if f.drawing else f.layer, frame=f.frames[0] if f.frames else None, bbox=f.bbox,
                          status="not_fixed" if refl else "fixed", edited_here=edited, confidence=f.confidence, before=before, after=after))

    # what else changed
    changes: list[Change] = []
    old_set = {(la, d) for k in KINDS for la in old_cut.files.get(k, {}) for d in old_cut.files[k][la]}
    new_set = {(la, d) for k in KINDS for la in new_cut.files.get(k, {}) for d in new_cut.files[k][la]}
    for la, d in sorted(new_set - old_set):
        changes.append(Change(kind="drawing_added", where=f"{la}_{d}"))
    for la, d in sorted(old_set - new_set):
        changes.append(Change(kind="drawing_removed", where=f"{la}_{d}"))
    for la, d in sorted(old_set & new_set):
        m = changed_mask(la, d)
        if m is None or not m.any():
            continue
        for x, y, w, h in allowed.get((la, d), []):
            m[y:y + h, x:x + w] = False
        n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(m.astype(np.uint8), np.ones((9, 9), np.uint8)), connectivity=8)
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            px = int(m[y:y + h, x:x + w].sum())
            if px < MIN_CHANGE_PX:
                continue
            a, b = (picture(old_cut, la, d, "old"), picture(new_cut, la, d, "new")) if with_pictures else (None, None)
            changes.append(Change(kind="pixels", where=f"{la}_{d}", bbox=(x, y, w, h), amount=px,
                                  before=_uri(_crop(a, (x, y, w, h))) if a is not None else None, after=_uri(_crop(b, (x, y, w, h), None)) if b is not None else None))
    if old_cut.timesheet.rows != new_cut.timesheet.rows:
        changes.append(Change(kind="timesheet", where="timesheet.csv"))
    if old_cut.palette.model_dump() != new_cut.palette.model_dump():
        changes.append(Change(kind="palette", where="palette.json"))
    if (old_cut.meta.width, old_cut.meta.height) != (new_cut.meta.width, new_cut.meta.height):
        changes.append(Change(kind="canvas", where="cut.json"))

    # problems that the new version has and the old one did not
    new_problems = []
    for g in new_flags:
        same = any(f.code == g.code and f.layer == g.layer and f.drawing == g.drawing and (f.code in FILE_LEVEL or f.bbox is None or g.bbox is None or _overlap(f.bbox, g.bbox) >= OVERLAP) for f in old_flags)
        if not same:
            b = picture(new_cut, g.layer, g.drawing, "new") if with_pictures and g.drawing else None
            new_problems.append(Item(code=g.code, where=f"{g.layer}_{g.drawing}" if g.drawing else g.layer, frame=g.frames[0] if g.frames else None, bbox=g.bbox,
                                     status="new", confidence=g.confidence, after=_uri(_crop(b, g.bbox, (255, 0, 160))) if b is not None else None))
    r = VerifyReport(kind="cut", old=Path(old).name, new=Path(new).name, items=items, new_changes=changes, new_problems=new_problems)
    r.headline_ja, r.headline_en, r.headline_zh = headlines(r)
    return r


# ==================================================================================================================
# clips
# ==================================================================================================================
def _thumbs(clip) -> np.ndarray:  # type: ignore[no-untyped-def]
    return np.stack([cv2.resize(clip.gray(i), (32, 18), interpolation=cv2.INTER_AREA) for i in range(clip.count)]).astype(np.float32)


def align_frames(old_th: np.ndarray, new_th: np.ndarray) -> list[int | None]:
    """new-frame index for every old frame. Same length: identity. Otherwise a global offset from anchor frames, then the nearest picture within a window."""
    n_old, n_new = len(old_th), len(new_th)
    if n_old == n_new:
        return list(range(n_old))
    offs = []
    for a in np.linspace(0, n_old - 1, 12).astype(int):
        lo, hi = max(0, a - 40), min(n_new, a + 41)
        d = [float(np.abs(old_th[a] - new_th[j]).mean()) for j in range(lo, hi)]
        offs.append(lo + int(np.argmin(d)) - a)
    delta = int(np.median(offs))
    out: list[int | None] = []
    for i in range(n_old):
        j = i + delta
        out.append(j if 0 <= j < n_new else None)
    return out


def verify_video(old: str | Path, new: str | Path, report_dir: str | Path | None = None, with_pictures: bool = True, progress=None, only: set[tuple[str, int]] | None = None) -> VerifyReport:  # type: ignore[no-untyped-def]
    import tempfile

    from animecheck.video.clip import Clip, VideoError
    from animecheck.video.schemas import VideoReport
    from animecheck.video.runner import check_video

    tmp = Path(tempfile.mkdtemp(prefix="animecheck-verify-"))
    try:
        try:
            old_rep = (VideoReport.model_validate_json((Path(report_dir) / "video_report.json").read_text(encoding="utf-8")) if report_dir and (Path(report_dir) / "video_report.json").is_file()
                       else check_video(old, tmp / "old", crops=False))
            new_rep = check_video(new, tmp / "new", crops=False, progress=progress)
            old_clip, new_clip = Clip(old), Clip(new)
        except VideoError as e:
            raise VerifyError(str(e)) from e
        try:
            return _verify_video(old_rep, new_rep, old_clip, new_clip, Path(old).name, Path(new).name, with_pictures, only)
        finally:
            old_clip.close()
            new_clip.close()
    finally:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)


def _verify_video(old_rep, new_rep, oc, nc, old_name: str, new_name: str, with_pictures: bool, only=None) -> VerifyReport:  # type: ignore[no-untyped-def]
    """``only``: (code, frame) of the flags that count as problems to fix (those a person marked 正しい); every old flag still marks an area the retake may touch, and
    a flag that is in both versions is never a new problem."""
    from animecheck.video import align

    o_flags = [f for f in old_rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    n_flags = [f for f in new_rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    mapping = align_frames(_thumbs(oc), _thumbs(nc))
    b = config.VIDEO_BLOCK_PX
    gh, gw = oc.ah // b, oc.aw // b
    scale = oc.scale

    def blocks_of(box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        x, y, w, h = (v / scale for v in box)
        return max(0, int(x // b) - 1), max(0, int(y // b) - 1), min(gw, int(np.ceil((x + w) / b)) + 1), min(gh, int(np.ceil((y + h) / b)) + 1)

    def diff_blocks(i: int, j: int) -> np.ndarray:
        d = np.abs(oc.gray(i).astype(np.float32) - nc.gray(j).astype(np.float32)) if oc.gray(i).shape == nc.gray(j).shape else np.full((oc.ah, oc.aw), 255, np.float32)
        return align.blocks(d)[:gh, :gw]

    def frame_img(clip, i: int):  # type: ignore[no-untyped-def]
        f = clip.full_frame(i)
        return None if f is None else Image.fromarray(cv2.cvtColor(f, cv2.COLOR_BGR2RGB))

    items, zones = [], {}
    for f in o_flags:
        j = mapping[f.frame] if 0 <= f.frame < len(mapping) else None
        refl = [g for g in n_flags if g.code == f.code and j is not None and any(abs(x - j) <= 2 for x in g.frames) and (f.bbox is None or g.bbox is None or _overlap(f.bbox, g.bbox) >= OVERLAP)]
        edited = False
        if j is not None:
            for k in range(-1, len(f.frames) + 1):
                jj = mapping[f.frame + k] if 0 <= f.frame + k < len(mapping) else None
                if jj is not None:
                    zones.setdefault(f.frame + k, []).append(blocks_of(f.bbox) if f.bbox else (0, 0, gw, gh))
            if f.bbox:
                x0, y0, x1, y1 = blocks_of(f.bbox)
                edited = bool((diff_blocks(f.frame, j)[y0:y1, x0:x1] > VIDEO_TOL).sum() >= VIDEO_MIN_BLOCKS)
            else:
                edited = bool((diff_blocks(f.frame, j) > VIDEO_TOL).sum() >= VIDEO_MIN_BLOCKS)
        before = after = None
        if with_pictures:
            a_img = frame_img(oc, f.frame)
            b_img = frame_img(nc, j) if j is not None else None
            before = _uri(_crop(a_img, f.bbox, (255, 0, 160)), 480) if a_img is not None else None
            after = _uri(_crop(b_img, f.bbox, None), 480) if b_img is not None else None
        if only is None or (f.code, f.frame) in only:
            items.append(Item(code=f.code, where=f.time, frame=f.frame, bbox=f.bbox, status="not_fixed" if (refl or j is None) else "fixed", edited_here=edited, confidence=f.confidence, before=before, after=after))

    changes: list[Change] = []
    if oc.count != nc.count:
        changes.append(Change(kind="frames", where=f"{oc.count} → {nc.count}", amount=nc.count - oc.count))
    run: list[tuple[int, np.ndarray]] = []

    def flush() -> None:
        if not run:
            return
        union = np.logical_or.reduce([m for _, m in run])
        ys, xs = np.nonzero(union)
        box = (int(xs.min() * b * scale), int(ys.min() * b * scale), int((xs.max() + 1 - xs.min()) * b * scale), int((ys.max() + 1 - ys.min()) * b * scale))
        i0 = run[0][0]
        a_img = frame_img(oc, i0) if with_pictures else None
        b_img = frame_img(nc, mapping[i0]) if with_pictures and mapping[i0] is not None else None
        changes.append(Change(kind="frames" if False else "pixels", where=f"{oc.tc(run[0][0])}–{oc.tc(run[-1][0])}", frame=i0, bbox=box, amount=int(sum(m.sum() for _, m in run)),
                              before=_uri(_crop(a_img, box), 480) if a_img is not None else None, after=_uri(_crop(b_img, box, None), 480) if b_img is not None else None))
        run.clear()

    for i in range(oc.count):
        j = mapping[i]
        if j is None:
            continue
        m = diff_blocks(i, j) > VIDEO_TOL
        for x0, y0, x1, y1 in zones.get(i, []):
            m[y0:y1, x0:x1] = False
        if m.sum() >= VIDEO_MIN_BLOCKS:
            if run and i - run[-1][0] > 2:
                flush()
            run.append((i, m))
        elif run and i - run[-1][0] > 2:
            flush()
    flush()

    new_problems = []
    inv = {j: i for i, j in enumerate(mapping) if j is not None}
    for g in n_flags:
        i = inv.get(g.frame)
        same = i is not None and any(f.code == g.code and abs(f.frame - i) <= 2 and (f.bbox is None or g.bbox is None or _overlap(f.bbox, g.bbox) >= OVERLAP) for f in o_flags)
        if not same:
            img = frame_img(nc, g.frame) if with_pictures else None
            new_problems.append(Item(code=g.code, where=g.time, frame=g.frame, bbox=g.bbox, status="new", confidence=g.confidence, after=_uri(_crop(img, g.bbox, (255, 0, 160)), 480) if img is not None else None))
    r = VerifyReport(kind="video", old=old_name, new=new_name, items=items, new_changes=changes, new_problems=new_problems)
    r.headline_ja, r.headline_en, r.headline_zh = headlines(r)
    return r


# ==================================================================================================================
# the page (also served at /verify)
# ==================================================================================================================
_T = {
    "ja": {"title": "リテイク確認", "fixed": "修正済み", "not": "未修正", "changes": "新たな変更", "problems": "新たな指摘", "before": "前（古い版）", "after": "後（新しい版）",
           "edited": "この範囲に手が入っています", "notedited": "この範囲は編集されていません", "none": "なし", "note": "古い版と新しい版を画素で比べた結果です。許容差は小さな書き出しの揺れを無視します。最終判断は人が行ってください。",
           "kinds": {"pixels": "ピクセルの変更", "drawing_added": "動画が追加されました", "drawing_removed": "動画が削除されました", "timesheet": "タイムシートが変わっています", "palette": "色指定が変わっています", "canvas": "キャンバスの大きさが変わっています", "frames": "コマ数が変わっています"}},
    "en": {"title": "Retake verification", "fixed": "Fixed", "not": "Not fixed", "changes": "New changes", "problems": "New problems", "before": "Before (old version)", "after": "After (new version)",
           "edited": "this area was edited", "notedited": "this area was not edited", "none": "none", "note": "A pixel comparison of the old and the new version, with a tolerance that ignores small export wobble. A person makes the final call.",
           "kinds": {"pixels": "Pixels changed", "drawing_added": "A drawing was added", "drawing_removed": "A drawing was removed", "timesheet": "The timesheet changed", "palette": "The colour model changed", "canvas": "The canvas size changed", "frames": "The frame count changed"}},
    "zh": {"title": "重拍核对", "fixed": "已修正", "not": "未修正", "changes": "新增改动", "problems": "新增问题", "before": "之前（旧版本）", "after": "之后（新版本）",
           "edited": "该区域已被修改", "notedited": "该区域未被修改", "none": "无", "note": "这是旧版本与新版本的像素对比结果，容差会忽略导出时的微小差异。最终判断请由人工完成。",
           "kinds": {"pixels": "像素有改动", "drawing_added": "新增了动画", "drawing_removed": "删除了动画", "timesheet": "摄影表有变化", "palette": "色指定有变化", "canvas": "画布尺寸有变化", "frames": "帧数有变化"}},
}


def render_html(r: VerifyReport, lang: str = "ja") -> str:
    e = html_mod.escape
    tx = _T[lang]
    heads = {"ja": r.headline_ja, "en": r.headline_en, "zh": r.headline_zh}
    css = ('body{margin:0;background:#f6f5f2;color:#1d1d1f;font:15px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Microsoft YaHei",sans-serif}main{max-width:1100px;margin:0 auto;padding:18px}'
           'h1{font-size:20px;margin:0}.big{font-size:clamp(26px,5vw,44px);font-weight:800;margin:12px 0}.sub{color:#6b6b70;font-size:13px}.card{background:#fff;border:1px solid #d9d7d0;border-radius:12px;padding:10px 12px;margin:10px 0}'
           '.pair{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:6px}.pair img{max-width:100%;border-radius:8px;border:1px solid #d9d7d0}.pair b{display:block;font-size:12px;color:#6b6b70}'
           '.tag{display:inline-block;border-radius:999px;padding:1px 10px;font-size:12px;font-weight:700;color:#fff;margin-right:6px}.fixed{background:#1f7a4d}.not_fixed{background:#c4332f}.new{background:#c76a00}.chg{background:#6b6b70}'
           'nav button{font:inherit;border:1px solid #d9d7d0;background:#fff;border-radius:8px;padding:4px 10px;margin-right:6px;cursor:pointer}')

    def pair(before: str | None, after: str | None) -> str:
        if not before and not after:
            return ""
        return (f'<div class="pair"><div><b>{e(tx["before"])}</b>' + (f'<img alt="" src="{before}">' if before else "") + f'</div><div><b>{e(tx["after"])}</b>' + (f'<img alt="" src="{after}">' if after else "") + "</div></div>")

    def section(title: str, cards: list[str]) -> str:
        return f"<h2>{e(title)} ({len(cards)})</h2>" + ("".join(cards) if cards else f'<p class="sub">{e(tx["none"])}</p>')

    items = []
    for it in r.items:
        plain = PLAIN[lang].get(it.code, {"what": ""})["what"]
        items.append(f'<div class="card"><span class="tag {it.status}">{e(tx["fixed"] if it.status == "fixed" else tx["not"])}</span><b>{e(code_label(it.code, lang))}</b> · {e(it.where)}'
                     f'{"" if it.frame is None else f" · #{it.frame}"} <span class="sub">· {e(tx["edited"] if it.edited_here else tx["notedited"])}</span><div class="sub">{e(plain)}</div>{pair(it.before, it.after)}</div>')
    chg = [f'<div class="card"><span class="tag chg">{e(tx["kinds"].get(c.kind, c.kind))}</span>{e(c.where)}{"" if not c.amount or c.kind != "pixels" else f" · {c.amount}"}{pair(c.before, c.after)}</div>' for c in r.new_changes]
    prob = [f'<div class="card"><span class="tag new">{e(tx["problems"])}</span><b>{e(code_label(p.code, lang))}</b> · {e(p.where)}{"" if p.frame is None else f" · #{p.frame}"}{pair(None, p.after)}</div>' for p in r.new_problems]
    langs = "".join(f'<button onclick="location.search=\'?lang={x}\'">{n}</button>' for x, n in (("ja", "日本語"), ("en", "English"), ("zh", "中文")))
    return (f'<!doctype html><html lang="{ {"ja": "ja", "en": "en", "zh": "zh-CN"}[lang] }"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(tx["title"])}</title><style>{css}</style></head><body><main>'
            f'<nav style="float:right">{langs}</nav><h1>{e(tx["title"])}</h1><div class="sub">{e(r.old)} → {e(r.new)}</div><div class="big">{e(heads[lang])}</div>'
            + section(tx["not"], [c for c, it in zip(items, r.items) if it.status == "not_fixed"]) + section(tx["fixed"], [c for c, it in zip(items, r.items) if it.status == "fixed"])
            + section(tx["changes"], chg) + section(tx["problems"], prob) + f'<p class="sub">{e(tx["note"])}</p></main></body></html>')
