"""The studio backend (the video workflow of the app): upload a clip, check it in the background with real progress, mark problems 正しい / 誤検出,
export the retake list, and verify a retake against it. One ``Studio`` per running app; everything lives in a throwaway folder that is removed at exit.
Nothing leaves the computer and the uploaded clips are never modified."""

from __future__ import annotations

import base64
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from animecheck import config, i18n
from animecheck.video import feedback as vfb
from animecheck.video.frames import read_jpegs

ALLOWED = (".mp4", ".mov")
MAX_BYTES = 8 * 1024 * 1024 * 1024
WEIGHTS = {"decode": (0.0, 0.30), "context": (0.30, 0.45), "analysis": (0.45, 0.95), "finish": (0.95, 1.0)}  # share of the whole check each phase takes


class StudioError(ValueError):
    """Bilingual message."""


class Job:
    def __init__(self, kind: str, clip: Path) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.clip = clip
        self.state = "running"  # running | done | error
        self.phase = ""
        self.fraction = 0.0
        self.frames = 0
        self.result: dict[str, Any] | None = None
        self.error = ""
        self.report_dir: Path | None = None
        self.started = time.time()
        self.seconds = 0.0
        self.report: Any = None  # VideoReport
        self.rows: list[Any] = []

    def progress_cb(self, base: float = 0.0, span: float = 1.0) -> Callable[[str, int, int], None]:
        def cb(phase: str, done: int, total: int) -> None:
            lo, hi = WEIGHTS.get(phase, (0.0, 1.0))
            self.phase = phase
            self.frames = max(self.frames, total if phase == "decode" else self.frames)
            self.fraction = max(self.fraction, base + span * (lo + (hi - lo) * (min(done, total) / max(1, total))))

        return cb


def item_of(f: Any, lang_pairs: bool = True) -> dict[str, Any]:
    """One flag as the page shows it: label and plain sentence in every UI language, so the page can switch language without asking again."""
    return {
        "code": f.code, "frame": f.frame, "frames": f.frames, "time": f.time, "shot": f.shot, "bbox": list(f.bbox) if f.bbox else None, "confidence": f.confidence, "severity": f.severity,
        "label": {lg: i18n.label(f.code, lg) for lg in i18n.UI_LANGS}, "what": {lg: i18n.what(f.code, lg) for lg in i18n.UI_LANGS}, "message_ja": f.message_ja, "message_en": f.message_en,
    }


class Studio:
    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="animecheck-studio-"))
        self.uploads: dict[str, Path] = {}
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    # -- uploads -----------------------------------------------------------------------------------------------
    def new_upload(self, name: str) -> tuple[str, Path]:
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED:
            raise StudioError("mp4またはmovの動画だけ受け付けます / Only .mp4 and .mov clips are accepted")
        uid = uuid.uuid4().hex[:12]
        path = self.root / f"upload_{uid}{suffix}"
        self.uploads[uid] = path
        return uid, path

    def upload_path(self, uid: str) -> Path:
        p = self.uploads.get(uid)
        if p is None or not p.is_file():
            raise StudioError("アップロードが見つかりません / Upload not found")
        return p

    # -- jobs --------------------------------------------------------------------------------------------------
    def job(self, jid: str) -> Job:
        j = self.jobs.get(jid)
        if j is None:
            raise StudioError("ジョブが見つかりません / Job not found")
        return j

    def start_check(self, uid: str, display_name: str = "") -> Job:
        clip = self.upload_path(uid)
        job = Job("check", clip)
        job.report_dir = self.root / f"report_{job.id}"
        self.jobs[job.id] = job

        def run() -> None:
            from animecheck.video.runner import check_video

            try:
                rep = check_video(clip, job.report_dir, crops=False, progress=job.progress_cb())
                job.report = rep
                shown = [f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
                job.result = {"info": rep.info.model_dump(), "shots": [s.model_dump() for s in rep.shots], "items": [item_of(f) for f in shown], "low": len(rep.flags) - len(shown),
                              "name": display_name or clip.name, "seconds": rep.seconds}
                job.fraction, job.state = 1.0, "done"
            except BaseException as e:  # noqa: BLE001
                job.error, job.state = str(e), "error"
            job.seconds = time.time() - job.started

        threading.Thread(target=run, daemon=True).start()
        return job

    def start_verify(self, jid: str, uid: str) -> Job:
        old = self.job(jid)
        if old.report is None:
            raise StudioError("先にチェックを終えてください / Finish the check first")
        new_clip = self.upload_path(uid)
        job = Job("verify", new_clip)
        self.jobs[job.id] = job

        def run() -> None:
            from animecheck.verify import verify_video

            try:
                cb = job.progress_cb(0.0, 0.85)
                marks = vfb.load(old.report_dir).flags if old.report_dir else {}
                only = {(e.code, e.frame) for e in marks.values() if e.verdict == "correct"} or None  # the retake list is what was asked to be fixed; a 誤検出 is not
                res = verify_video(old.clip, new_clip, old.report_dir, with_pictures=False, progress=cb, only=only)
                job.fraction = 0.97
                shown_old = [f for f in old.report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
                job.result = {"items": [{"code": it.code, "frame": it.frame, "bbox": list(it.bbox) if it.bbox else None, "status": it.status, "edited_here": it.edited_here} for it in res.items],
                              "new_changes": len(res.new_changes), "new_problems": [item_of_v(p) for p in res.new_problems], "headline": {"ja": res.headline_ja, "en": res.headline_en, "zh": res.headline_zh},
                              "order": [[f.code, f.frame] for f in shown_old]}
                job.fraction, job.state = 1.0, "done"
            except BaseException as e:  # noqa: BLE001
                job.error, job.state = str(e), "error"
            job.seconds = time.time() - job.started

        threading.Thread(target=run, daemon=True).start()
        return job

    def status(self, jid: str) -> dict[str, Any]:
        j = self.job(jid)
        out: dict[str, Any] = {"state": j.state, "phase": j.phase, "fraction": round(j.fraction, 4), "frames": j.frames, "elapsed": round(time.time() - j.started, 1)}
        if j.state == "done":
            out["result"] = j.result
        if j.state == "error":
            out["error"] = j.error
        return out

    # -- frames, marks, export -------------------------------------------------------------------------------------
    def frames(self, jid: str, indices: list[int], width: int) -> list[str]:
        j = self.job(jid)
        return ["data:image/jpeg;base64," + base64.b64encode(b).decode("ascii") if b else "" for b in read_jpegs(j.clip, indices, width)]

    def mark(self, jid: str, code: str, frame: int, bbox: list[int] | None, verdict: str | None) -> dict[str, str]:
        j = self.job(jid)
        if j.report is None or j.report_dir is None:
            raise StudioError("no report")
        data = vfb.save(j.report_dir, j.report, code, frame, bbox, verdict)
        return {k: e.verdict for k, e in data.flags.items()}

    def export(self, jid: str, lang: str = "ja", formats: tuple[str, ...] = ("xlsx", "html", "pdf")) -> dict[str, Any]:
        """The retake list of everything marked 正しい: rows with close-ups, the files written (xlsx, html print view, pdf where a browser exists)."""
        from animecheck import retake_list as rl

        j = self.job(jid)
        if j.report is None or j.report_dir is None:
            raise StudioError("no report")
        marks = vfb.load(j.report_dir).flags
        rows: list[rl.Row] = []
        for f in j.report.flags:
            e = marks.get(vfb.flag_key(f.code, f.frame, f.bbox))
            if e is None or e.verdict != "correct":
                continue
            img = _crop_png(j.clip, f, j.report.info.width)
            rows.append(rl.Row(no=len(rows) + 1, source=j.result["name"] if j.result else j.clip.name, where=f"ショット{f.shot + 1} / shot {f.shot + 1} / 镜头{f.shot + 1}", frame=f.frame, timecode=f.time, code=f.code,
                               severity=f.severity, confidence=f.confidence, detail_ja=f.message_ja, detail_en=f.message_en, image=img))
        out_dir = j.report_dir / "retake"
        out_dir.mkdir(exist_ok=True)
        written: list[Path] = []
        warnings: list[str] = []
        for fmt in formats:
            try:
                written += rl.export_all(rows, out_dir / f"retake_list_{lang}", lang, (fmt,))
            except ValueError as e:  # no Chrome or Edge for the PDF
                warnings.append(str(e))
        from animecheck.i18n import LIST_TEXT

        cols = list(LIST_TEXT[lang]["cols"])  # type: ignore[arg-type]
        return {"count": len(rows), "files": [p.name for p in written], "warnings": warnings, "columns": cols, "title": LIST_TEXT[lang]["title"],
                "rows": [{"cells": rl.cells(r, lang), "image": ("data:image/png;base64," + base64.b64encode(r.image).decode("ascii")) if r.image else None} for r in rows]}

    def file_b64(self, jid: str, name: str) -> dict[str, str]:
        j = self.job(jid)
        p = (j.report_dir / "retake" / Path(name).name) if j.report_dir else None
        if p is None or not p.is_file():
            raise StudioError("file not found")
        return {"name": p.name, "data": base64.b64encode(p.read_bytes()).decode("ascii")}


def item_of_v(it: Any) -> dict[str, Any]:
    return {"code": it.code, "frame": it.frame, "bbox": list(it.bbox) if it.bbox else None, "label": {lg: i18n.label(it.code, lg) for lg in i18n.UI_LANGS}}


def _crop_png(clip: Path, f: Any, width: int) -> bytes | None:
    """Frames n-1, n and n+1 side by side with the problem outlined (red on n), as a PNG, read back from the clip."""
    ids = [max(0, f.frames[0] - 1), f.frames[0], f.frames[-1] + 1]
    try:
        raws = read_jpegs(clip, ids, 640)
        tiles = []
        for k, raw in enumerate(raws):
            im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if im is None:
                return None
            if f.bbox:
                s = im.shape[1] / max(1, width)
                x, y, w, h = (int(v * s) for v in f.bbox)
                cv2.rectangle(im, (x - 2, y - 2), (x + w + 2, y + h + 2), (0, 0, 255) if k == 1 else (0, 200, 0), 2)
            tiles.append(im)
        ok, buf = cv2.imencode(".png", np.hstack(tiles))
        return np.asarray(buf).tobytes() if ok else None
    except Exception:  # noqa: BLE001
        return None
