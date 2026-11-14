"""Plant and catch (Step 28): plant N hidden mistakes in a COPY of a cut or a clip, run the checks, and say honestly how many were found.

Everything planted is labelled as planted: this is a demonstration on a copy, never a result on a real delivery. The original is never
touched; the damaged copy lives in a throwaway folder that ``close()`` removes.
"""

from __future__ import annotations

import io
import shutil
import tempfile
import time
from pathlib import Path

from pydantic import BaseModel, Field

from animecheck import config

NOTE_JA = "これは実演です。ミスは私たちが意図的に仕込んだもので、本物の納品物の結果ではありません。"
NOTE_EN = "This is a demonstration. The mistakes were planted by us on a copy on purpose; this is not a result on a real delivery."


class Item(BaseModel):
    code: str
    label_ja: str
    label_en: str
    where_ja: str
    where_en: str
    frame: int | None = None
    layer: str | None = None
    drawing: str | None = None
    bbox: tuple[int, int, int, int] | None = None  # x, y, w, h
    confidence: float | None = None


class LiveResult(BaseModel):
    kind: str  # "cut" or "video"
    name: str
    planted: list[Item]
    found: list[Item]
    matched: list[tuple[int, int]] = Field(default_factory=list)  # (planted index, found index)
    missed: list[int] = Field(default_factory=list)  # planted indices nobody found
    false_alarms: list[int] = Field(default_factory=list)  # found indices that hit nothing planted
    frames: int = 0
    fps: float = 0.0
    width: int = 0
    height: int = 0
    profile: str = "mixed"
    footage_seconds: float = 0.0
    check_seconds: float = 0.0
    headline_ja: str = ""
    headline_en: str = ""
    note_ja: str = NOTE_JA
    note_en: str = NOTE_EN


class LiveError(ValueError):
    """The demo cannot run on this input; the message is bilingual."""


def duration_ja(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 60}分{s % 60}秒" if s >= 60 else f"{s}秒"


def duration_en(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def headline(res: LiveResult) -> tuple[str, str]:
    n, m, fa = len(res.planted), len(res.matched), len(res.false_alarms)
    return (f"{n}件中{m}件検出 · 誤検出{fa}件 · {res.frames:,}フレーム · {duration_ja(res.check_seconds)}で検査",
            f"{m} of {n} found · {fa} false alarm(s) · {res.frames:,} frames · checked in {duration_en(res.check_seconds)}")


def _pair(planted_hits: list[list[int]], n_found: int) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """planted_hits[i] = indices of found flags that hit planted error i. One found flag may explain one planted error only once."""
    matched, used = [], set()
    for i, hits in enumerate(planted_hits):
        for j in hits:
            if j not in used:
                matched.append((i, j))
                used.add(j)
                break
    hit_any = {j for hits in planted_hits for j in hits}
    paired = {i for i, _ in matched}
    missed = [i for i in range(len(planted_hits)) if i not in paired]  # a planted error whose only hit explained another one counts as missed
    false_alarms = [j for j in range(n_found) if j not in hit_any]
    return matched, missed, false_alarms


class LiveSession:
    """One run: ``result`` is what the page shows, ``thumb`` draws a picture of one planted or found item."""

    def __init__(self, source: str | Path, count: int = 10, seed: int = 7, profile: str = "mixed") -> None:
        self.source = Path(source).expanduser().resolve()
        self.profile = profile
        self.tmp = Path(tempfile.mkdtemp(prefix="animecheck-live-"))
        try:
            if self.source.is_dir() and (self.source / "cut.json").is_file():
                self.kind = "cut"
                self.result = self._run_cut(count, seed)
            elif self.source.is_file() and self.source.suffix.lower() in (".mp4", ".mov"):
                self.kind = "video"
                self.result = self._run_video(count, seed)
                self.result.profile = self.profile
            else:
                raise LiveError(f"カットのフォルダ（cut.jsonがあるもの）か、mp4・movの動画を指定してください: {source} / Give a cut folder (with cut.json) or an .mp4 / .mov clip: {source}")
        except BaseException:
            self.close()
            raise
        self.result.headline_ja, self.result.headline_en = headline(self.result)

    def close(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- cels ------------------------------------------------------------------------------------------------------
    def _run_cut(self, count: int, seed: int) -> LiveResult:
        from animecheck.checks.runner import run_all
        from animecheck.eval.score import _hits, load_truth
        from animecheck.io.cut_folder import load_cut
        from animecheck.synthetic.inject import InjectionError, inject_errors

        self.cut_dir = self.tmp / "cut"
        try:
            inject_errors(self.source, self.cut_dir, n_errors=count, seed=seed)
        except (InjectionError, ValueError) as e:
            raise LiveError(f"このカットにはミスを仕込めませんでした: {e} / Could not plant mistakes in this cut: {e}") from e
        truth = load_truth(self.cut_dir / "truth.json")
        cut = load_cut(self.cut_dir)
        t0 = time.perf_counter()
        report = run_all(cut)
        took = time.perf_counter() - t0
        flags = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        planted = [Item(code=t.code, label_ja=config.CODE_LABELS["ja"][t.code], label_en=config.CODE_LABELS["en"][t.code],
                        where_ja=f"{t.layer}_{t.drawing}" if t.drawing else (t.layer or ""), where_en=f"{t.layer}_{t.drawing}" if t.drawing else (t.layer or ""),
                        layer=t.layer, drawing=t.drawing, bbox=(t.bbox[0], t.bbox[1], t.bbox[2] - t.bbox[0], t.bbox[3] - t.bbox[1]) if t.bbox else None) for t in truth.errors]
        found = [Item(code=f.code, label_ja=config.CODE_LABELS["ja"][f.code], label_en=config.CODE_LABELS["en"][f.code],
                      where_ja=f"{f.layer}_{f.drawing}・コマ{f.frames[0]}" if f.frames and f.drawing else f.layer, where_en=f"{f.layer}_{f.drawing} · frame {f.frames[0]}" if f.frames and f.drawing else f.layer,
                      frame=f.frames[0] if f.frames else None, layer=f.layer, drawing=f.drawing, bbox=f.bbox, confidence=f.confidence) for f in flags]
        hits = [[j for j, f in enumerate(flags) if _hits(f, t)] for t in truth.errors]
        matched, missed, fa = _pair(hits, len(flags))
        fps = cut.meta.fps or 24
        return LiveResult(kind="cut", name=self.source.name, planted=planted, found=found, matched=matched, missed=missed, false_alarms=fa,
                          frames=len(cut.timesheet.frames), footage_seconds=len(cut.timesheet.frames) / fps, check_seconds=took)

    # -- video -----------------------------------------------------------------------------------------------------
    def _run_video(self, count: int, seed: int) -> LiveResult:
        from animecheck.video.clip import VideoError
        from animecheck.video.eval import hits as video_hits
        from animecheck.video.inject import VideoInjectionError, inject_video
        from animecheck.video.runner import check_video

        self.clip_path = self.tmp / "planted.mp4"
        try:
            if self.profile == "subtle":
                from animecheck.video.subtle import inject_subtle

                truth = inject_subtle(self.source, self.clip_path, errors=count, seed=seed)
            else:
                truth = inject_video(self.source, self.clip_path, errors=count, seed=seed)
            t0 = time.perf_counter()
            report = check_video(self.clip_path, self.tmp / "report", crops=False)
            took = time.perf_counter() - t0
        except (VideoError, VideoInjectionError) as e:
            raise LiveError(f"この動画にはミスを仕込めませんでした: {e} / Could not plant mistakes in this clip: {e}") from e
        flags = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        lab = config.VIDEO_CODE_LABELS
        planted = [Item(code=t.code, label_ja=lab["ja"][t.code], label_en=lab["en"][t.code], where_ja=f"コマ{t.frames[0]}", where_en=f"frame {t.frames[0]}", frame=t.frames[0], bbox=t.bbox) for t in truth.errors]
        found = [Item(code=f.code, label_ja=lab["ja"][f.code], label_en=lab["en"][f.code], where_ja=f"{f.time}（コマ{f.frame}）", where_en=f"{f.time} (frame {f.frame})", frame=f.frame, bbox=f.bbox, confidence=f.confidence) for f in flags]
        hits = [[j for j, f in enumerate(flags) if video_hits(f, t)] for t in truth.errors]
        matched, missed, fa = _pair(hits, len(flags))
        info = report.info
        return LiveResult(kind="video", name=self.source.name, planted=planted, found=found, matched=matched, missed=missed, false_alarms=fa,
                          frames=info.frame_count, fps=info.fps, width=info.width, height=info.height, footage_seconds=info.frame_count / (info.fps or 24), check_seconds=took)

    # -- pictures --------------------------------------------------------------------------------------------------
    def thumb(self, side: str, index: int, width: int = 560) -> bytes:
        """A PNG of one item: the drawing (or video frame) with its place outlined. Planted items are outlined in orange, found ones in red."""
        items = self.result.planted if side == "planted" else self.result.found
        if side not in ("planted", "found") or not 0 <= index < len(items):
            raise LiveError("no such item")
        it = items[index]
        colour = (255, 140, 0) if side == "planted" else (220, 40, 40)
        from PIL import Image, ImageDraw

        if self.kind == "cut":
            from animecheck.io.cut_folder import load_cut
            from animecheck.report.closeup import crop_window
            from animecheck.report.overlay import render_drawing

            img = render_drawing(load_cut(self.cut_dir), it.layer or "", it.drawing or "").convert("RGB")
            if it.bbox:
                x, y, w, h = it.bbox
                ImageDraw.Draw(img).rectangle((x - 3, y - 3, x + w + 3, y + h + 3), outline=colour, width=max(2, img.width // 300))
                x0, y0, cw, ch = crop_window((x, y, w, h), img.size)
                img = img.crop((x0, y0, x0 + cw, y0 + ch))
        else:
            import cv2
            import numpy as np

            from animecheck.video.frames import read_jpegs

            data = read_jpegs(self.clip_path, [it.frame or 0], width=960)[0]
            if not data:
                raise LiveError("frame not readable")
            img = Image.fromarray(cv2.cvtColor(cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB))
            if it.bbox:
                k = img.width / max(1, self._video_width())
                x, y, w, h = (v * k for v in it.bbox)
                ImageDraw.Draw(img).rectangle((x - 3, y - 3, x + w + 3, y + h + 3), outline=colour, width=4)
        img.thumbnail((width, width))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def _video_width(self) -> int:
        import cv2

        cap = cv2.VideoCapture(str(self.clip_path))
        try:
            return int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1
        finally:
            cap.release()
