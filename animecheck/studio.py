"""The studio backend (the video workflow of the app): upload a clip, check it in the background with real progress, mark problems 正しい / 誤検出,
export the retake list, and verify a retake against it. One ``Studio`` per running app; everything lives in a throwaway folder that is removed at exit.
Nothing leaves the computer and the uploaded clips are never modified."""

from __future__ import annotations

import base64
import io
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image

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
        self.live: list[dict[str, Any]] = []  # candidates as the check finds them (before the footage context has judged them); the final list replaces these
        self.heat: dict[int, int] = {}  # picture index -> how many candidates touch it, for the scan view's heat strip
        self.scanned = 0  # how far the analysis has got, in frames
        self.kind_of = "video"  # video | cut
        self.folder: Path | None = None  # a cut: the folder checked (never modified)
        self.cut: Any = None
        self.fix_out: Path | None = None
        self.fixlog: Any = None
        self.checks_done = 0
        self.frame0 = 0  # a cut: the first frame on its timesheet
        self.checks_total = 0
        self.marks: list[dict[str, Any]] = []  # cut decisions: code, layer, drawing, verdict

    def progress_cb(self, base: float = 0.0, span: float = 1.0) -> Callable[[str, int, int], None]:
        def cb(phase: str, done: int, total: int) -> None:
            lo, hi = WEIGHTS.get(phase, (0.0, 1.0))
            self.phase = phase
            self.frames = max(self.frames, total if phase == "decode" else self.frames)
            self.fraction = max(self.fraction, base + span * (lo + (hi - lo) * (min(done, total) / max(1, total))))
            if phase == "analysis":
                self.scanned = max(self.scanned, done)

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
        self.offered: dict[str, dict[str, Any]] = {}  # cuts the app was started with (``studio --cut``): the page may start these, never an arbitrary path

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
                def on_flag(f: Any, at: int) -> None:
                    if f.confidence < config.REPORT_MIN_CONFIDENCE:
                        return
                    job.live.append(item_of(f))
                    for n in f.frames:
                        job.heat[n] = job.heat.get(n, 0) + 1

                rep = check_video(clip, job.report_dir, crops=False, progress=job.progress_cb(), on_flag=on_flag)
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

    def status(self, jid: str, since: int = 0) -> dict[str, Any]:
        j = self.job(jid)
        out: dict[str, Any] = {"state": j.state, "phase": j.phase, "fraction": round(j.fraction, 4), "frames": j.frames, "elapsed": round(time.time() - j.started, 1),
                               "scanned": j.scanned, "kind": j.kind_of, "live": j.live[since:], "live_total": len(j.live), "heat": [[n, c] for n, c in list(j.heat.items())],
                               "checks": [j.checks_done, j.checks_total], "f0": j.frame0}
        if j.state == "done":
            out["result"] = j.result
        if j.state == "error":
            out["error"] = j.error
        return out

    # -- frames, marks, export -------------------------------------------------------------------------------------
    def frames(self, jid: str, indices: list[int], width: int) -> list[str]:
        j = self.job(jid)
        return ["data:image/jpeg;base64," + base64.b64encode(b).decode("ascii") if b else "" for b in read_jpegs(j.clip, indices, width)]

    def mark(self, jid: str, code: str, frame: int, bbox: list[int] | None, verdict: str | None, layer: str = "", drawing: str = "") -> dict[str, str]:
        j = self.job(jid)
        if j.kind_of == "cut":
            j.marks = [m for m in j.marks if not (m["code"] == code and m["layer"] == layer and m["drawing"] == drawing and m["bbox"] == bbox)]
            if verdict:
                j.marks.append({"code": code, "layer": layer, "drawing": drawing, "bbox": bbox, "verdict": verdict})
            return {f"{m['code']}|{m['layer']}|{m['drawing']}": m["verdict"] for m in j.marks}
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
        if j.kind_of == "cut":
            return self._export_cut(j, lang, formats)
        marks = vfb.load(j.report_dir).flags
        rows: list[rl.Row] = []
        for f in j.report.flags:
            e = marks.get(vfb.flag_key(f.code, f.frame, f.bbox))
            if e is None or e.verdict != "correct":
                continue
            img = _crop_png(j.clip, f, j.report.info.width)
            rows.append(rl.Row(no=len(rows) + 1, source=j.result["name"] if j.result else j.clip.name, where=f"ショット{f.shot + 1} / shot {f.shot + 1} / 镜头{f.shot + 1}", frame=f.frame, timecode=f.time, code=f.code,
                               severity=f.severity, confidence=f.confidence, detail_ja=f.message_ja, detail_en=f.message_en, image=img))
        return self._write_rows(j, rows, lang, formats)

    def _export_cut(self, j: Job, lang: str, formats: tuple[str, ...]) -> dict[str, Any]:
        from animecheck import retake_list as rl
        from animecheck.report.closeup import crop_window
        from animecheck.report.overlay import draw_box, render_frame

        done = {(m["code"], m["layer"], m["drawing"]) for m in j.marks if m["verdict"] == "correct"}
        rows: list[rl.Row] = []
        for f in j.report.flags:
            if f.confidence < config.REPORT_MIN_CONFIDENCE or (f.code, f.layer, f.drawing) not in done:
                continue
            img = None
            frame = f.frames[0] if f.frames else 0
            if f.bbox:
                im = draw_box(render_frame(j.cut, frame), tuple(f.bbox))
                x0, y0, w, h = crop_window(tuple(f.bbox), im.size)  # type: ignore[arg-type]
                buf = io.BytesIO()
                im.crop((x0, y0, x0 + w, y0 + h)).resize((w * 3, h * 3), Image.NEAREST).save(buf, format="PNG")
                img = buf.getvalue()
            rows.append(rl.Row(no=len(rows) + 1, source=j.result["name"] if j.result else j.folder.name, where=f"{f.layer} {f.drawing}", frame=frame, timecode=f"#{frame}", code=f.code,  # type: ignore[union-attr]
                               severity=f.severity, confidence=f.confidence, detail_ja=f.message_ja, detail_en=f.message_en, image=img))
        return self._write_rows(j, rows, lang, formats)

    def _write_rows(self, j: Job, rows: list[Any], lang: str, formats: tuple[str, ...]) -> dict[str, Any]:
        from animecheck import retake_list as rl

        out_dir = j.report_dir / "retake"  # type: ignore[operator]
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


    # -- cels (the same studio shows a cut next to a clip) ----------------------------------------------------------
    def offer_cut(self, path: str | Path, name: str = "") -> str:
        p = Path(path).expanduser().resolve()
        oid = uuid.uuid4().hex[:8]
        self.offered[oid] = {"id": oid, "name": name or p.name, "path": str(p)}
        return oid

    def offers(self) -> list[dict[str, str]]:
        return [{"id": o["id"], "name": o["name"], "kind": "cut"} for o in self.offered.values()]

    def start_offered(self, oid: str) -> Job:
        o = self.offered.get(oid)
        if o is None:
            raise StudioError("見つかりません / Not found")
        return self.start_cut(o["path"], o["name"])

    def start_cut(self, path: str | Path, display_name: str = "") -> Job:
        from animecheck.checks.runner import run_all
        from animecheck.io.cut_folder import CutFormatError, load_cut

        folder = Path(path).expanduser().resolve()
        try:
            cut = load_cut(folder)
        except CutFormatError as e:
            raise StudioError(str(e)) from e
        job = Job("check", folder)
        job.kind_of, job.folder, job.cut = "cut", folder, cut
        job.frames = len(cut.timesheet.frames)
        job.frame0 = min(cut.timesheet.frames)
        job.report_dir = self.root / f"cutreport_{job.id}"
        job.report_dir.mkdir()
        self.jobs[job.id] = job

        def on_check(check: Any, found: list[Any], total: int) -> None:
            job.checks_done += 1
            job.checks_total = total
            job.fraction = job.checks_done / max(1, total) * 0.97
            job.scanned = round(job.frames * job.checks_done / max(1, total))
            for f in found:
                if f.confidence >= config.REPORT_MIN_CONFIDENCE:
                    job.live.append(cut_item_of(f, cut))
                    for n in f.frames:
                        job.heat[n] = job.heat.get(n, 0) + 1

        def run() -> None:
            try:
                job.checks_total = 1
                rep = run_all(cut, on_check=on_check)
                job.report = rep
                shown = sorted((f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE), key=lambda f: (f.frames[0] if f.frames else 0, f.code))
                job.result = {"info": {"width": cut.meta.width, "height": cut.meta.height, "frames": len(cut.timesheet.frames), "frame_min": min(cut.timesheet.frames), "frame_max": max(cut.timesheet.frames), "layers": list(cut.meta.layers), "fps": 24.0},
                              "items": [cut_item_of(f, cut) for f in shown], "low": len(rep.flags) - len(shown), "name": display_name or folder.name, "seconds": rep.seconds}
                job.fraction, job.state = 1.0, "done"
            except BaseException as e:  # noqa: BLE001
                job.error, job.state = str(e), "error"
            job.seconds = time.time() - job.started

        threading.Thread(target=run, daemon=True).start()
        return job

    def cut_frame(self, jid: str, frame: int, width: int, bbox: list[int] | None, version: str = "orig") -> str:
        """One frame of the cut (``version`` orig or fixed) as a PNG data URI, the problem boxed when ``bbox`` is given."""
        from animecheck.io.cut_folder import load_cut
        from animecheck.report.overlay import draw_box, render_frame

        j = self.job(jid)
        if j.folder is None:
            raise StudioError("not a cut")
        src = j.fix_out if version == "fixed" and j.fix_out else j.folder
        cut = load_cut(src)
        if frame not in cut.timesheet.rows:
            raise StudioError("frame not on the timesheet")
        img = render_frame(cut, frame)
        if bbox:
            img = draw_box(img, tuple(bbox))  # type: ignore[arg-type]
        img.thumbnail((width, width))
        buf = io.BytesIO()
        img.save(buf, format="PNG", compress_level=1)
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    def cut_crop(self, jid: str, frame: int, bbox: list[int], version: str, width: int = 520) -> str:
        """The zoomed problem area of a frame, orig or fixed, for the before/after slider (same window both sides)."""
        from animecheck.io.cut_folder import load_cut
        from animecheck.report.closeup import crop_window
        from animecheck.report.overlay import render_frame

        j = self.job(jid)
        if j.folder is None:
            raise StudioError("not a cut")
        src = j.fix_out if version == "fixed" and j.fix_out else j.folder
        img = render_frame(load_cut(src), frame)
        x0, y0, w, h = crop_window(tuple(bbox), img.size)  # type: ignore[arg-type]
        crop = img.crop((x0, y0, x0 + w, y0 + h))
        crop = crop.resize((width, max(1, round(h * width / w))), Image.NEAREST)
        buf = io.BytesIO()
        crop.save(buf, format="PNG", compress_level=1)
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    def cut_fix(self, jid: str) -> dict[str, Any]:
        """The deterministic fixes of SPEC section 8, into a new sibling folder of the throwaway folder; the cut itself is never touched."""
        from animecheck.fixes.apply import fix_cut

        j = self.job(jid)
        if j.folder is None or j.report is None:
            raise StudioError("先にチェックを終えてください / Finish the check first")
        out = self.root / f"fixed_{j.id}"
        shutil.rmtree(out, ignore_errors=True)
        log = fix_cut(j.folder, out)
        j.fix_out, j.fixlog = out, log
        return self._fix_payload(j)

    def cut_undo(self, jid: str, fix_id: str | None) -> dict[str, Any]:
        from animecheck.fixes.undo import undo_fix

        j = self.job(jid)
        if j.fix_out is None:
            raise StudioError("no fixes to undo")
        out = self.root / f"undone_{j.id}_{uuid.uuid4().hex[:4]}"
        undo_fix(j.fix_out, out, None if fix_id is None else [fix_id])
        j.fix_out = out
        from animecheck.fixes.undo import load_log

        j.fixlog = load_log(out)
        return self._fix_payload(j)

    @staticmethod
    def _fix_payload(j: Job) -> dict[str, Any]:
        from animecheck.io.cut_folder import load_cut

        sheet = load_cut(j.folder).timesheet  # type: ignore[arg-type]
        rows = []
        for fx in j.fixlog.fixes:
            frames = sheet.frames_showing(fx.layer, fx.drawing)
            rows.append({"id": fx.id, "code": fx.code, "layer": fx.layer, "drawing": fx.drawing, "frame": frames[0] if frames else 0, "bbox": list(fx.bbox), "pixels": fx.pixels,
                         "action": fx.action, "label": {lg: i18n.label(fx.code, lg) for lg in i18n.UI_LANGS}})
        return {"fixes": rows, "unfixed": len(j.fixlog.unfixed), "reverted": len(j.fixlog.reverted)}

    def cut_verify(self, jid: str) -> dict[str, Any]:
        from animecheck.verify import verify_cut

        j = self.job(jid)
        if j.fix_out is None or j.folder is None:
            raise StudioError("先に自動修正してください / Apply the fixes first")
        marks = {(m["code"], m["layer"], m["drawing"]) for m in j.marks if m["verdict"] == "correct"}
        res = verify_cut(j.folder, j.fix_out, j.report, with_pictures=False, only=marks or None)
        return {"items": [{"code": it.code, "where": it.where, "frame": it.frame, "bbox": list(it.bbox) if it.bbox else None, "status": it.status} for it in res.items],
                "new_changes": len(res.new_changes), "new_problems": len(res.new_problems), "headline": {"ja": res.headline_ja, "en": res.headline_en, "zh": res.headline_zh}}


def cut_item_of(f: Any, cut: Any) -> dict[str, Any]:
    from animecheck.report.closeup import swatches_for

    try:
        sw = [{"role": s.role, "rgb": list(s.rgb), "name_ja": s.name_ja, "name_en": s.name_en} for s in swatches_for(cut, f)]
    except Exception:  # noqa: BLE001
        sw = []
    return {"code": f.code, "frame": f.frames[0] if f.frames else 0, "frames": f.frames, "layer": f.layer, "drawing": f.drawing, "bbox": list(f.bbox) if f.bbox else None, "confidence": f.confidence,
            "severity": f.severity, "label": {lg: i18n.label(f.code, lg) for lg in i18n.UI_LANGS}, "what": {lg: i18n.what(f.code, lg) for lg in i18n.UI_LANGS},
            "message_ja": f.message_ja, "message_en": f.message_en, "swatches": sw, "time": "", "shot": 0}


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
