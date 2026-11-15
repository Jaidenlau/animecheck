"""The FastAPI app behind ``animecheck serve``.

A page on localhost can be reached by other web pages open in the same browser, so every request
is checked: the Host header must be a loopback name (this stops DNS rebinding) and every API call
needs a random per-run token that only the page we serve can read. Browsing lists folders only,
checking reads a cut and never writes, and fixing writes a new sibling folder and never overwrites.
"""

from __future__ import annotations

import atexit
import base64
import importlib
import io
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from animecheck import applog, config, i18n
from animecheck import settings as settings_mod
from animecheck.checks.runner import run_all
from animecheck import feedback as fb
from animecheck.feedback import Verdict
from animecheck.fixes.apply import fix_cut
from animecheck.fixes.undo import UndoError, load_log, undo_fix
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.report.html import render_html
from animecheck.report.overlay import render_frame
from animecheck.schemas import Code
from animecheck.episode import EpisodeError
from animecheck import studio_profile_io as profile_io
from animecheck.io.adapters import colour_sheet as sheet_mod
from animecheck.web import notes as notes_mod
from animecheck.web import page as page_mod
from animecheck.web.compare_page import COMPARE_PAGE
from animecheck.web.episode_page import EPISODE_PAGE
from animecheck.web.setup_page import SETUP_PAGE
from animecheck.web.notes import NoteEdit, NoteError, NoteIn, NoteStore
from animecheck.web.notes_ui import NOTES_SNIPPET
from animecheck.web.page import PAGE
from animecheck.web.live_page import LIVE_PAGE
from animecheck.web.studio_page import STUDIO_PAGE
from animecheck.studio import StudioError
from animecheck.web.review_page import REVIEW_PAGE
from animecheck.web.video_page import VIDEO_PAGE
from animecheck.video import feedback as vfb
from animecheck.video.frames import read_jpegs
from animecheck.video.schemas import VideoReport

class StudioCheckBody(BaseModel):
    upload: str
    name: str = Field(default="", max_length=200)


class StudioVerifyBody(BaseModel):
    job: str
    upload: str


class StudioJobBody(BaseModel):
    job: str


class StudioFramesBody(BaseModel):
    job: str
    indices: list[int] = Field(max_length=48)
    width: int = Field(default=960, ge=120, le=1920)


class StudioStatusBody(BaseModel):
    job: str
    since: int = Field(default=0, ge=0)


class StudioCutBody(BaseModel):
    id: str = Field(max_length=40)


class StudioCutFrameBody(BaseModel):
    job: str
    frame: int = Field(ge=0)
    width: int = Field(default=960, ge=120, le=1920)
    bbox: list[int] | None = None
    version: Literal["orig", "fixed"] = "orig"
    crop: bool = False


class StudioUndoBody(BaseModel):
    job: str
    fix: str | None = None


class StudioMarkBody(BaseModel):
    job: str
    code: str
    frame: int
    bbox: list[int] | None = None
    layer: str = ""
    drawing: str = ""
    verdict: Literal["correct", "false_alarm"] | None = None


class StudioExportBody(BaseModel):
    job: str
    lang: Literal["ja", "en", "zh"] = "ja"


class StudioFileBody(BaseModel):
    job: str
    name: str = Field(max_length=200)


class LiveThumbBody(BaseModel):
    side: Literal["planted", "found"]
    index: int = Field(ge=0, le=100000)


class VideoFeedbackBody(BaseModel):
    code: str
    frame: int
    bbox: list[int] | None = None
    verdict: Literal["correct", "false_alarm"] | None = None  # None clears the decision


class VideoFramesBody(BaseModel):
    indices: list[int] = Field(max_length=96)
    width: int = Field(default=640, ge=120, le=1920)


ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
MAX_BROWSE_ENTRIES = 500
MAX_FIXED_COPIES = 99
# Everything the page needs is inline; the report runs in a sandboxed srcdoc frame.
CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'"
)


# Dropped folders are uploaded (copied) file by file into a throwaway folder: the page can never read a path on this computer,
# so a drop cannot reach anything the person did not drop. Limits keep a wrong drop (a whole disk) from filling the disk.
UPLOAD_MAX_FILE_BYTES = 400 * 1024 * 1024
UPLOAD_MAX_TOTAL_BYTES = 6 * 1024 * 1024 * 1024
UPLOAD_MAX_FILES = 20000
UPLOAD_EXTENSIONS = {".png", ".json", ".csv", ".xdts", ".tga", ".psd", ".tif", ".tiff", ".txt"}
_UPLOAD_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")

FRAME_FULL_PX = 1600  # longest side of the picture sent for the viewer
FRAME_THUMB_PX = 200  # ...and for a filmstrip cell
FRAME_PLAY_PX = 960  # ...and while the flipbook plays (lighter, so a whole cut is cached in a moment)
_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


def _line(f, cfg) -> float:  # type: ignore[no-untyped-def]
    """The confidence below which this check's findings are hidden: the check's own sensitivity setting (default: the 0.6 display line)."""
    return cfg.min_confidence(f.code) if cfg is not None else config.REPORT_MIN_CONFIDENCE


def _flag_order(f, cfg=None) -> tuple:  # type: ignore[no-untyped-def]
    low = f.confidence < _line(f, cfg)  # low-confidence flags go last, in their own group
    return low, _SEVERITY_RANK[f.severity], f.frames[0] if f.frames else 10**9, f.layer, f.drawing


def _flag_json(f, saved: dict[str, str], cfg=None) -> dict:  # type: ignore[no-untyped-def]
    """A flag as the page needs it: both languages for the check name and the message, frames, box, saved verdict."""
    key = fb.key_of(f)
    return {
        "key": key, "code": f.code, "code_ja": config.CODE_LABELS["ja"][f.code], "code_en": config.CODE_LABELS["en"][f.code],
        "code_zh": i18n.label(f.code, "zh"), "message_zh": i18n.what(f.code, "zh"),
        "severity": f.severity, "confidence": f.confidence, "low": f.confidence < _line(f, cfg),
        "layer": f.layer, "drawing": f.drawing, "frames": f.frames, "bbox": list(f.bbox) if f.bbox else None,
        "message_ja": f.message_ja, "message_en": f.message_en, "found": f.found, "expected": f.expected,
        "verdict": saved.get(key),
    }


class PathBody(BaseModel):
    path: str


class SetupReadBody(BaseModel):
    name: str = Field(max_length=300)
    data: str = Field(max_length=60_000_000)  # base64 of the sheet
    sheet: str | None = Field(default=None, max_length=200)


class SetupBuildBody(SetupReadBody):
    mapping: sheet_mod.Mapping
    character: str | None = Field(default=None, max_length=200)
    line_color: str | None = Field(default=None, max_length=40)
    tolerance: float = Field(default=config.DEFAULT_TOLERANCE_DELTA_E, ge=0.1, le=20)


class SetupSavePaletteBody(BaseModel):
    path: str = Field(max_length=4000)
    palette: dict
    overwrite: bool = False


class SetupSaveProfileBody(BaseModel):
    path: str = Field(max_length=4000)
    profile: dict
    overwrite: bool = False


class EpisodeStartBody(BaseModel):
    path: str = Field(max_length=4000)


class EpisodeJobBody(BaseModel):
    job: str = Field(max_length=40)


class SettingsBody(BaseModel):
    sensitivity: dict[str, Literal["low", "standard", "high"]] = Field(default_factory=dict)
    lang: Literal["ja", "en", "zh"] = "ja"


class CompareBody(BaseModel):
    """Two versions to compare: cut folders or video files."""

    a: str
    b: str


class CompareFrameBody(CompareBody):
    frame: int = Field(ge=0, le=1_000_000)


class FrameBody(BaseModel):
    """One frame of a cut as a picture: ``full`` for the viewer, ``thumb`` for the filmstrip."""

    path: str
    frame: int = Field(ge=1, le=1_000_000)
    size: Literal["full", "thumb", "play"] = "full"


class UndoBody(BaseModel):
    """Take back one fix of a fixed copy (``fix`` = its id from fixes.json) or every fix (``all``)."""

    path: str
    fix: str | None = Field(default=None, max_length=32)
    all: bool = False


class FeedbackBody(BaseModel):
    """One click on 正しい or 誤検出 (``verdict`` None takes an earlier decision back)."""

    path: str
    verdict: Verdict | None
    code: Code
    layer: str = Field(max_length=8)
    drawing: str = Field(max_length=16)
    bbox: list[int] | None = Field(default=None, min_length=4, max_length=4)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


def _hostname(header: str | None) -> str:
    """'127.0.0.1:8765' -> '127.0.0.1'. IPv6 literals and missing headers give '' (never allowed)."""
    if not header or header.startswith("["):
        return ""
    return header.rsplit(":", 1)[0]


def _folder(raw: str) -> Path:
    p = Path(raw).expanduser()
    try:
        p = p.resolve()
    except OSError as e:
        raise HTTPException(400, f"cannot read {raw}: {e}") from e
    if not p.is_dir():
        raise HTTPException(404, f"not a folder: {p}")
    return p


def _is_upload(p: Path) -> bool:
    """A folder that was dropped on the page lives in a throwaway folder: it is not a "recent cut" to offer again."""
    try:
        p.resolve().relative_to(Path(tempfile.gettempdir()).resolve())
        return True
    except ValueError:
        return False


def _is_cut(p: Path) -> bool:
    return (p / "cut.json").is_file()


def _fixed_sibling(src: Path, suffix: str = "fixed") -> Path:
    for n in range(1, MAX_FIXED_COPIES + 1):
        out = src.with_name(f"{src.name}_{suffix}" + ("" if n == 1 else f"_{n}"))
        if not out.exists():
            return out
    raise HTTPException(409, f"{MAX_FIXED_COPIES} {suffix} copies of {src.name} already exist next to it")


def _fix_payload(out: Path, log, sheet) -> dict:  # type: ignore[no-untyped-def]
    """The fixed copy as the page needs it: each applied fix (with its id for the 元に戻す / Undo button) and the frames changed."""
    fixed = [{"id": x.id, "code": x.code, "code_ja": config.CODE_LABELS["ja"][x.code], "code_en": config.CODE_LABELS["en"][x.code],
              "layer": x.layer, "drawing": x.drawing, "bbox": list(x.bbox), "action": x.action, "undoable": bool(x.undo_file),
              "frames": sheet.frames_showing(x.layer, x.drawing) if sheet else []} for x in log.fixes]
    return {
        "out": str(out),
        "fixed": fixed,
        "fixed_frames": sorted({n for x in fixed for n in x["frames"]}),
        "fixes": len(log.fixes),
        "unfixed": len(log.unfixed),
        "unfixed_reasons": sorted({u.reason for u in log.unfixed})[:10],
    }


def _bilingual(ja: str, en: str) -> str:
    return f"{ja} / {en}"


def _safe_upload_path(raw: str) -> PurePosixPath | None:
    """The relative path of one uploaded file, or None to skip it (hidden files). Raises 400 for anything that could leave the folder."""
    text = raw.replace("\\", "/")
    if not text or len(text) > 400 or text.startswith("/") or "\x00" in text:
        raise HTTPException(400, _bilingual("ファイルの場所が正しくありません", "invalid file path"))
    path = PurePosixPath(text)
    if any(part in ("", ".", "..") for part in path.parts) or re.match(r"^[A-Za-z]:", path.parts[0]):
        raise HTTPException(400, _bilingual("ファイルの場所が正しくありません", "invalid file path"))
    if any(part.startswith(".") for part in path.parts) or path.suffix.lower() not in UPLOAD_EXTENSIONS:
        return None
    return path


CLOSE_GRACE_SECONDS = 6.0  # how long a closed demo page may stay closed before ``serve --demo`` stops (a reload is back within this)


def demo_closed(app: FastAPI, grace: float = CLOSE_GRACE_SECONDS) -> bool:
    """True when the page said bye and no ping has followed for ``grace`` seconds."""
    at = app.state.bye_at
    return at is not None and time.monotonic() - at > grace


def create_app(
    token: str | None = None, start_dir: str | Path | None = None, demo: str | Path | None = None, demo_alt: str | Path | None = None,
    notes: bool = False, notes_path: str | Path | None = None, watch: list[Path] | None = None,
    video: str | Path | None = None, video_report: dict | None = None, video_credit: str = "", video_report_dir: str | Path | None = None, live: object | None = None, verify_pages: dict[str, str] | None = None, studio: object | None = None, episodes: object | None = None,
) -> FastAPI:
    app = FastAPI(title="AnimeCheck", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token = token or secrets.token_urlsafe(24)
    app.state.notes = NoteStore(Path(notes_path) if notes_path else notes_mod.NOTES_FILE) if notes else None  # dev-only; see web/notes.py
    app.state.uploads = {}  # upload id -> {"dir": Path, "bytes": int, "files": int}; the folders live under one temp root removed at exit
    app.state.upload_root = None
    app.state.bye_at = None  # monotonic time the demo page said it was closing; a ping (reload) clears it. See ``demo_closed``
    start = Path(start_dir or os.getcwd()).expanduser().resolve()
    demo_path = str(Path(demo).expanduser().resolve()) if demo else ""  # --demo: open straight into this cut, no folder picker
    demo_alt_path = str(Path(demo_alt).expanduser().resolve()) if demo and demo_alt else ""  # ...with a button to the passing cut

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):  # type: ignore[no-untyped-def]
        applog.logger.error("web request failed: %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse({"detail": "something went wrong; the details are in the log file (animecheck log-path)"}, status_code=500)

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        if _hostname(request.headers.get("host")) not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "this server only answers on localhost"}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def need_token(x_animecheck_token: str | None = Header(default=None)) -> None:
        if not x_animecheck_token or not secrets.compare_digest(x_animecheck_token, app.state.token):
            raise HTTPException(403, "missing or wrong token; reload the page")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        demo_js = json.dumps(demo_path).replace("<", "\\u003c")  # a folder name must never be able to close the script tag
        alt_js = json.dumps(demo_alt_path).replace("<", "\\u003c")
        page = PAGE
        if app.state.notes is not None:  # notes mode: pick up edits to page.py without a restart, and add the notes script
            importlib.reload(page_mod)
            page = page_mod.PAGE.replace("</body>", NOTES_SNIPPET + "</body>")
        return page.replace("__TOKEN__", app.state.token).replace("__DEMO__", demo_js).replace("__DEMO_ALT__", alt_js)

    def notes_store() -> NoteStore:
        if app.state.notes is None:
            raise HTTPException(404, "notes mode is off (start with --notes)")
        return app.state.notes

    @app.get("/api/notes", dependencies=[Depends(need_token)])
    def notes_list() -> dict:
        return {"notes": [n.model_dump(mode="json") for n in notes_store().list()]}

    @app.post("/api/notes", dependencies=[Depends(need_token)])
    def notes_add(body: NoteIn) -> dict:
        try:
            return notes_store().add(body).model_dump(mode="json")
        except NoteError as e:
            raise HTTPException(400, str(e)) from e

    @app.put("/api/notes/{nid}", dependencies=[Depends(need_token)])
    def notes_edit(nid: int, body: NoteEdit) -> dict:
        try:
            return notes_store().update(nid, body).model_dump(mode="json")
        except NoteError as e:
            raise HTTPException(404, str(e)) from e

    @app.delete("/api/notes/{nid}", dependencies=[Depends(need_token)])
    def notes_delete(nid: int) -> Response:
        try:
            notes_store().delete(nid)
        except NoteError as e:
            raise HTTPException(404, str(e)) from e
        return Response(status_code=204)

    @app.get("/api/ui-version", dependencies=[Depends(need_token)])
    def ui_version() -> dict:
        """Live reload: changes when any UI file changes (notes mode only)."""
        notes_store()
        return {"version": notes_mod.ui_version(watch)}

    def upload_root() -> Path:
        if app.state.upload_root is None:
            root = Path(tempfile.mkdtemp(prefix="passato-upload-"))
            app.state.upload_root = root
            atexit.register(shutil.rmtree, root, True)
        return app.state.upload_root

    def upload_dir(uid: str) -> dict:
        info = app.state.uploads.get(uid) if _UPLOAD_ID.match(uid) else None
        if info is None:
            raise HTTPException(404, _bilingual("アップロードが見つかりません。もう一度ドロップしてください", "unknown upload; drop the folder again"))
        return info

    @app.post("/api/upload-start", dependencies=[Depends(need_token)])
    def upload_start() -> dict:
        uid = secrets.token_urlsafe(12)
        folder = upload_root() / uid
        folder.mkdir()
        app.state.uploads[uid] = {"dir": folder, "bytes": 0, "files": 0}
        return {"id": uid}

    @app.put("/api/upload/{uid}", dependencies=[Depends(need_token)])
    async def upload_file(uid: str, path: str, request: Request) -> dict:
        info = upload_dir(uid)
        rel = _safe_upload_path(path)
        if rel is None:
            return {"skipped": True}
        if int(request.headers.get("content-length") or 0) > UPLOAD_MAX_FILE_BYTES:
            raise HTTPException(413, _bilingual("ファイルが大きすぎます", "file too large"))
        data = await request.body()
        if len(data) > UPLOAD_MAX_FILE_BYTES:
            raise HTTPException(413, _bilingual("ファイルが大きすぎます", "file too large"))
        if info["files"] >= UPLOAD_MAX_FILES or info["bytes"] + len(data) > UPLOAD_MAX_TOTAL_BYTES:
            raise HTTPException(413, _bilingual("フォルダが大きすぎます（カットのフォルダだけをドロップしてください）", "folder too large (drop just the cut folder)"))
        target = info["dir"].joinpath(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        info["bytes"] += len(data)
        info["files"] += 1
        return {"ok": True}

    @app.post("/api/upload-finish", dependencies=[Depends(need_token)])
    def upload_finish(body: dict) -> dict:
        """Find the cut in what was dropped (a v0 cut, or a folder of TGAs / PSDs that has what the converter needs) and return its path."""
        info = upload_dir(str(body.get("id", "")))
        root: Path = info["dir"]
        if not info["files"]:
            raise HTTPException(400, _bilingual("取り込めるファイルがありません（PNG・TGA・PSD などのフォルダをドロップしてください）", "no usable files were dropped"))
        cuts = sorted((c.parent for c in root.rglob("cut.json")), key=lambda p: len(p.parts))
        if cuts:
            if len(cuts) > 1 and len(cuts[0].parts) == len(cuts[1].parts):
                raise HTTPException(400, _bilingual("カットのフォルダが複数あります。1カットずつドロップしてください", "several cut folders were dropped; drop one cut at a time"))
            return {"path": str(cuts[0]), "converted": False}
        top = next((c for c in sorted(root.iterdir()) if c.is_dir()), root)
        try:
            if any(top.rglob("*.tga")):
                from animecheck.io.adapters import tga

                out = root / f"{top.name}_cut"
                tga.convert_tga_folder(top, out)
                return {"path": str(out), "converted": True}
            if any(top.rglob("*.psd")):
                from animecheck.io.adapters.psd import load_profile
                from animecheck.io.importer import import_delivery
                from animecheck.schemas import Palette

                profile_path, palette_path = top / "studio_profile.json", top / "palette.json"
                if not profile_path.is_file() or not palette_path.is_file():
                    raise HTTPException(400, _bilingual("PSDのフォルダには studio_profile.json と palette.json が必要です", "a PSD folder needs studio_profile.json and palette.json"))
                out = root / f"{top.name}_cut"
                import_delivery(top, out, profile=load_profile(profile_path), palette=Palette(**json.loads(palette_path.read_text(encoding="utf-8"))))
                return {"path": str(out), "converted": True}
        except HTTPException:
            raise
        except ImportError as e:
            raise HTTPException(400, _bilingual("PSDの取り込みには追加パッケージが必要です", "importing PSDs needs the optional psd package")) from e
        except (ValueError, OSError) as e:  # TgaError, PsdImportError, DeliveryError and bad JSON are all ValueErrors
            raise HTTPException(400, str(e)) from e
        raise HTTPException(400, _bilingual("カットのフォルダではありません（cut.json、または TGA / PSD のフォルダが必要です）", "not a cut folder (it needs cut.json, or TGA / PSD files)"))

    # -- the video view (SPEC 15.7): serves ONE clip chosen on the command line; the page can never name a path -------------------------
    video_path = Path(video).expanduser().resolve() if video else None

    @app.get("/video", response_class=HTMLResponse)
    def video_page() -> str:
        if video_path is None:
            raise HTTPException(404, "no video was given; start with: animecheck serve-video <clip>")
        return VIDEO_PAGE.replace("__TOKEN__", app.state.token)

    @app.post("/api/video/info", dependencies=[Depends(need_token)])
    def video_info() -> dict:
        if video_path is None or video_report is None:
            raise HTTPException(404, "no video was given")
        marked = {k: e.verdict for k, e in vfb.load(Path(video_report_dir)).flags.items()} if video_report_dir else {}
        return {"info": video_report["info"], "report": video_report, "labels": config.VIDEO_CODE_LABELS, "severity": config.SEVERITY_LABELS,
                "credit": video_credit, "feedback": marked, "can_save": bool(video_report_dir)}

    @app.post("/api/video/feedback", dependencies=[Depends(need_token)])
    def video_feedback(body: VideoFeedbackBody) -> dict:
        """Save 正しい / 誤検出 for one flag to video_feedback.json in the report folder. Local only; nothing is sent anywhere."""
        if video_path is None or video_report is None or not video_report_dir:
            raise HTTPException(404, "no report folder to save into")
        try:
            data = vfb.save(Path(video_report_dir), VideoReport.model_validate(video_report), body.code, body.frame, body.bbox, body.verdict)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"feedback": {k: e.verdict for k, e in data.flags.items()}}

    @app.post("/api/video/frames", dependencies=[Depends(need_token)])
    def video_frames(body: VideoFramesBody) -> dict:
        """JPEG data URIs of the asked frames (a throwaway read of the clip; nothing is written)."""
        if video_path is None:
            raise HTTPException(404, "no video was given")
        jpegs = read_jpegs(video_path, body.indices, body.width)
        return {"images": ["data:image/jpeg;base64," + base64.b64encode(j).decode("ascii") if j else "" for j in jpegs]}

    # -- the studio: the video workflow of the app (upload, check with progress, mark, export, verify) -------------------------------------
    def need_studio():  # type: ignore[no-untyped-def]
        if studio is None:
            raise HTTPException(404, "start with: animecheck studio")
        return studio

    def need_episodes():  # type: ignore[no-untyped-def]
        if episodes is None:
            raise HTTPException(404, "start with: animecheck episode")
        return episodes

    @app.get("/episode", response_class=HTMLResponse)
    def episode_page() -> str:
        need_episodes()
        return EPISODE_PAGE.replace("__TOKEN__", app.state.token)

    @app.put("/api/episode/upload", dependencies=[Depends(need_token)])
    async def episode_upload(request: Request, name: str) -> dict:
        mgr = need_episodes()
        try:
            path = mgr.new_upload(name)
        except EpisodeError as e:
            raise HTTPException(400, str(e)) from e
        size = 0
        with path.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 8 * 1024 * 1024 * 1024:
                    raise HTTPException(413, "too large")
                f.write(chunk)
        return {"path": str(path), "bytes": size}

    @app.post("/api/episode/start", dependencies=[Depends(need_token)])
    def episode_start(body: EpisodeStartBody) -> dict:
        mgr = need_episodes()
        try:
            return {"job": mgr.start(body.path).id}
        except EpisodeError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/episode/status", dependencies=[Depends(need_token)])
    def episode_status(body: EpisodeJobBody) -> dict:
        try:
            return need_episodes().get(body.job).status()
        except EpisodeError as e:
            raise HTTPException(404, str(e)) from e

    # -- setup: the colour sheet and the studio profile wizard -----------------------------------------------------------------------
    def _sheet(body: SetupReadBody) -> sheet_mod.Table:
        try:
            raw = base64.b64decode(body.data, validate=True)
        except ValueError as e:
            raise HTTPException(400, "ファイルを読み取れません / the file could not be read") from e
        try:
            return sheet_mod.read_table(body.name, raw, body.sheet)
        except sheet_mod.SheetError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/compare", response_class=HTMLResponse)
    def compare_page() -> str:
        return COMPARE_PAGE.replace("__TOKEN__", app.state.token)

    compare_lock = threading.Lock()
    compare_cache: dict[str, Any] = {}

    def _version(raw: str):  # type: ignore[no-untyped-def]
        from animecheck.compare import CompareError, Version

        key = str(Path(raw).expanduser())
        try:
            v = compare_cache.get(key)
            if v is None:
                if len(compare_cache) >= 4:
                    for old in compare_cache.values():
                        old.close()
                    compare_cache.clear()
                v = compare_cache[key] = Version(key)
            return v
        except CompareError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/compare/open", dependencies=[Depends(need_token)])
    def compare_open(body: CompareBody) -> dict:
        from animecheck.compare import CompareError, compare

        with compare_lock:
            try:
                return compare(_version(body.a), _version(body.b)).model_dump()
            except CompareError as e:
                raise HTTPException(400, str(e)) from e

    @app.post("/api/compare/frame", dependencies=[Depends(need_token)])
    def compare_frame(body: CompareFrameBody) -> dict:
        from animecheck.compare import CompareError, frame_pair

        with compare_lock:
            try:
                pair = frame_pair(_version(body.a), _version(body.b), body.frame)
            except CompareError as e:
                raise HTTPException(400, str(e)) from e
        return {k: ("data:image/png;base64," + base64.b64encode(v).decode("ascii") if v else None) for k, v in pair.items()}

    @app.get("/setup", response_class=HTMLResponse)
    def setup_page() -> str:
        return SETUP_PAGE.replace("__TOKEN__", app.state.token)

    @app.post("/api/setup/read", dependencies=[Depends(need_token)])
    def setup_read(body: SetupReadBody) -> dict:
        table = _sheet(body)
        mapping = sheet_mod.detect(table)
        guess = None
        for row in table.rows[:15]:
            if row and (sheet_mod.classify(row[0]) or ("", None))[0] == "character" and len(row) > 1 and row[1].strip():
                guess = row[1].strip()
                break
        return {"sheets": table.sheets, "sheet": table.sheet, "rows": [r[:30] for r in table.rows[:60]], "cols": min(30, max((len(r) for r in table.rows), default=0)),
                "mapping": mapping.model_dump(), "character": guess}

    @app.post("/api/setup/build", dependencies=[Depends(need_token)])
    def setup_build(body: SetupBuildBody) -> dict:
        table = _sheet(body)
        line = None
        if body.line_color:
            line = sheet_mod.parse_colour(body.line_color)
            if line is None:
                raise HTTPException(400, "線の色を読めません（例：20,15,15 または #14100F） / cannot read the line colour (for example 20,15,15 or #14100F)")
        built = sheet_mod.build(table, body.mapping, body.character, line, body.tolerance, body.name)
        parts = [{"name": p.name, "name_ja": p.name_ja, "normal": list(p.normal), "shadow": list(p.shadow) if p.shadow else None, "shadow2": list(p.shadow2) if p.shadow2 else None,
                  "highlight": list(p.highlight) if p.highlight else None} for p in (built.palette.parts if built.palette else [])]
        return {"palette": json.loads(built.palette.model_dump_json()) if built.palette else None, "warnings": built.warnings, "used": built.used, "skipped": built.skipped, "parts": parts}

    def _dir(raw: str) -> Path:
        p = Path(raw).expanduser()
        try:
            return p.resolve()
        except OSError as e:
            raise HTTPException(400, f"フォルダを開けません / cannot open the folder: {e}") from e

    @app.post("/api/setup/save-palette", dependencies=[Depends(need_token)])
    def setup_save_palette(body: SetupSavePaletteBody) -> dict:
        try:
            return {"file": str(profile_io.save_palette(_dir(body.path), body.palette, body.overwrite))}
        except profile_io.ProfileExists as e:
            raise HTTPException(409, str(e)) from e
        except (profile_io.ProfileError, OSError) as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/setup/profile", dependencies=[Depends(need_token)])
    def setup_profile(path: str) -> dict:
        try:
            prof = profile_io.load_profile(_dir(path))
        except profile_io.ProfileError as e:
            raise HTTPException(400, str(e)) from e
        return {"exists": prof is not None, "profile": prof or {}}

    @app.post("/api/setup/save-profile", dependencies=[Depends(need_token)])
    def setup_save_profile(body: SetupSaveProfileBody) -> dict:
        try:
            return {"file": str(profile_io.save_profile(_dir(body.path), body.profile, body.overwrite))}
        except profile_io.ProfileExists as e:
            raise HTTPException(409, str(e)) from e
        except (profile_io.ProfileError, OSError) as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/studio", response_class=HTMLResponse)
    def studio_page() -> str:
        need_studio()
        return STUDIO_PAGE.replace("__TOKEN__", app.state.token)

    @app.put("/api/studio/upload", dependencies=[Depends(need_token)])
    async def studio_upload(request: Request, name: str) -> dict:
        s = need_studio()
        try:
            uid, path = s.new_upload(name)
        except StudioError as e:
            raise HTTPException(400, str(e)) from e
        size = 0
        with path.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 8 * 1024 * 1024 * 1024:
                    raise HTTPException(413, "too large")
                f.write(chunk)
        return {"upload": uid, "bytes": size}

    def studio_call(fn):  # type: ignore[no-untyped-def]
        try:
            return fn()
        except StudioError as e:
            raise HTTPException(400, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/studio/check", dependencies=[Depends(need_token)])
    def studio_check(body: StudioCheckBody) -> dict:
        s = need_studio()
        return studio_call(lambda: {"job": s.start_check(body.upload, body.name).id})

    @app.post("/api/studio/verify", dependencies=[Depends(need_token)])
    def studio_verify(body: StudioVerifyBody) -> dict:
        s = need_studio()
        return studio_call(lambda: {"job": s.start_verify(body.job, body.upload).id})

    @app.post("/api/studio/status", dependencies=[Depends(need_token)])
    def studio_status(body: StudioStatusBody) -> dict:
        return studio_call(lambda: need_studio().status(body.job, body.since))

    @app.post("/api/studio/cut", dependencies=[Depends(need_token)])
    def studio_cut(body: StudioCutBody) -> dict:
        s = need_studio()
        return studio_call(lambda: {"job": s.start_offered(body.id).id})

    @app.post("/api/studio/offered", dependencies=[Depends(need_token)])
    def studio_offered() -> dict:
        return {"items": need_studio().offers()}

    @app.post("/api/studio/cut-frame", dependencies=[Depends(need_token)])
    def studio_cut_frame(body: StudioCutFrameBody) -> dict:
        s = need_studio()
        if body.crop and body.bbox:
            return studio_call(lambda: {"image": s.cut_crop(body.job, body.frame, body.bbox, body.version, body.width)})  # type: ignore[arg-type]
        return studio_call(lambda: {"image": s.cut_frame(body.job, body.frame, body.width, body.bbox, body.version)})

    @app.post("/api/studio/cut-fix", dependencies=[Depends(need_token)])
    def studio_cut_fix(body: StudioJobBody) -> dict:
        return studio_call(lambda: need_studio().cut_fix(body.job))

    @app.post("/api/studio/cut-undo", dependencies=[Depends(need_token)])
    def studio_cut_undo(body: StudioUndoBody) -> dict:
        return studio_call(lambda: need_studio().cut_undo(body.job, body.fix))

    @app.post("/api/studio/cut-verify", dependencies=[Depends(need_token)])
    def studio_cut_verify(body: StudioJobBody) -> dict:
        return studio_call(lambda: need_studio().cut_verify(body.job))

    @app.post("/api/studio/frames", dependencies=[Depends(need_token)])
    def studio_frames(body: StudioFramesBody) -> dict:
        return studio_call(lambda: {"images": need_studio().frames(body.job, body.indices, body.width)})

    @app.post("/api/studio/mark", dependencies=[Depends(need_token)])
    def studio_mark(body: StudioMarkBody) -> dict:
        return studio_call(lambda: {"marks": need_studio().mark(body.job, body.code, body.frame, body.bbox, body.verdict, body.layer, body.drawing)})

    @app.post("/api/studio/export", dependencies=[Depends(need_token)])
    def studio_export(body: StudioExportBody) -> dict:
        return studio_call(lambda: need_studio().export(body.job, body.lang))

    @app.post("/api/studio/file", dependencies=[Depends(need_token)])
    def studio_file(body: StudioFileBody) -> dict:
        return studio_call(lambda: need_studio().file_b64(body.job, body.name))

    # -- retake verification (Step 30): the finished report, rendered once per language ---------------------------------------------------
    @app.get("/verify", response_class=HTMLResponse)
    def verify_view(lang: str = "ja") -> str:
        if not verify_pages:
            raise HTTPException(404, "start with: animecheck verify-retake <old> <new> --serve")
        return verify_pages.get(lang) or verify_pages["ja"]

    # -- plant and catch (Step 28): one prepared session, chosen on the command line --------------------------------------------------
    @app.get("/live", response_class=HTMLResponse)
    def live_page() -> str:
        if live is None:
            raise HTTPException(404, "start with: animecheck demo-live <clip or cut>")
        return LIVE_PAGE.replace("__TOKEN__", app.state.token)

    @app.post("/api/live/result", dependencies=[Depends(need_token)])
    def live_result() -> dict:
        if live is None:
            raise HTTPException(404, "no live session")
        return live.result.model_dump(mode="json")  # type: ignore[attr-defined]

    @app.get("/review", response_class=HTMLResponse)
    def review_page() -> str:
        if live is None or getattr(live, "kind", "") != "video":
            raise HTTPException(404, "start with: animecheck demo-live <clip> --review")
        return REVIEW_PAGE.replace("__TOKEN__", app.state.token)

    @app.post("/api/live/frames", dependencies=[Depends(need_token)])
    def live_frames(body: VideoFramesBody) -> dict:
        """JPEG data URIs of frames of the planted clip (the review playback plays them on a canvas)."""
        if live is None or getattr(live, "kind", "") != "video":
            raise HTTPException(404, "no clip in this session")
        jpegs = read_jpegs(live.clip_path, body.indices, body.width)  # type: ignore[attr-defined]
        return {"images": ["data:image/jpeg;base64," + base64.b64encode(j).decode("ascii") if j else "" for j in jpegs]}

    @app.post("/api/live/i18n", dependencies=[Depends(need_token)])
    def live_i18n() -> dict:
        from animecheck import i18n

        codes = [*config.CODES, *config.VIDEO_CODES]
        return {"labels": {lg: {c: i18n.label(c, lg) for c in codes} for lg in i18n.UI_LANGS}, "what": {lg: {c: i18n.what(c, lg) for c in codes} for lg in i18n.UI_LANGS}}

    @app.post("/api/live/thumb", dependencies=[Depends(need_token)])
    def live_thumb(body: LiveThumbBody) -> dict:
        if live is None:
            raise HTTPException(404, "no live session")
        try:
            png = live.thumb(body.side, body.index)  # type: ignore[attr-defined]
        except ValueError as e:
            raise HTTPException(404, str(e)) from e
        return {"image": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}

    @app.get("/api/settings", dependencies=[Depends(need_token)])
    def get_settings() -> dict:
        cfg = settings_mod.load()
        codes = [{"code": c, "ja": i18n.label(c, "ja"), "en": i18n.label(c, "en"), "zh": i18n.label(c, "zh")} for c in config.CODES]
        return {"sensitivity": cfg.sensitivity, "lang": cfg.lang, "levels": [{"id": lv, "confidence": settings_mod.LEVEL_CONFIDENCE[lv]} for lv in settings_mod.LEVELS],
                "level_text": settings_mod.LEVEL_TEXT, "codes": codes}

    @app.post("/api/settings", dependencies=[Depends(need_token)])
    def post_settings(body: SettingsBody) -> dict:
        bad = [c for c in body.sensitivity if c not in config.CODES]
        if bad:
            raise HTTPException(400, f"unknown check: {bad[0]}")
        try:
            saved = settings_mod.save(settings_mod.Settings(sensitivity=body.sensitivity, lang=body.lang))
        except OSError as e:
            raise HTTPException(500, f"could not save the settings: {e}") from e
        return {"sensitivity": saved.sensitivity, "lang": saved.lang}

    @app.get("/api/recent", dependencies=[Depends(need_token)])
    def get_recent() -> list[dict]:
        return [r.model_dump() for r in settings_mod.recent_list()]

    @app.get("/api/support-bundle", dependencies=[Depends(need_token)])
    def support_bundle() -> Response:
        """サポート用データを書き出す: the zip of logs and settings (SPEC 17), handed to the browser as a download the person saves and chooses whether to send."""
        from animecheck import support

        with tempfile.TemporaryDirectory(prefix="passato-support-") as tmp:
            built = support.build(Path(tmp) / "passato-support.zip")
            data = built.path.read_bytes()
        return Response(content=data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="passato-support.zip"'})

    @app.post("/api/update-install", dependencies=[Depends(need_token)])
    async def update_install(request: Request) -> dict:
        """Install a signed update package (the file's bytes are the body). Checked completely first; refused with the reason in two languages."""
        from animecheck import updates

        if int(request.headers.get("content-length") or 0) > updates.MAX_TOTAL_BYTES:
            raise HTTPException(413, _bilingual("更新ファイルが大きすぎます", "the update file is too large"))
        data = await request.body()
        try:
            item = updates.install(data)
        except updates.UpdateError as e:
            raise HTTPException(400, f"{e.ja} / {e.en}") from e
        updates.apply_active()
        return {"ok": True, "serial": item.serial, "id": item.id, "message": {lg: updates.message(item, lg) for lg in updates.LANGS}}

    @app.post("/api/ping", dependencies=[Depends(need_token)])
    def ping() -> dict:
        """The demo page is (still) open: forget an earlier ``bye`` (a reload says bye and then pings again)."""
        app.state.bye_at = None
        return {"ok": True}

    @app.post("/api/bye", dependencies=[Depends(need_token)])
    def bye() -> dict:
        """The demo page is closing. ``demo_closed`` lets the server stop once no ping follows."""
        app.state.bye_at = time.monotonic()
        return {"ok": True}

    @app.get("/api/browse", dependencies=[Depends(need_token)])
    def browse(path: str | None = None) -> dict:
        here = _folder(path) if path else start
        entries = []
        try:
            for child in sorted(here.iterdir(), key=lambda c: c.name.lower()):
                if child.name.startswith(".") or not child.is_dir():
                    continue
                entries.append({"name": child.name, "path": str(child), "is_cut": _is_cut(child)})
                if len(entries) >= MAX_BROWSE_ENTRIES:
                    break
        except PermissionError as e:
            raise HTTPException(403, f"not allowed to read {here}") from e
        parent = str(here.parent) if here.parent != here else None
        return {"path": str(here), "parent": parent, "is_cut": _is_cut(here), "entries": entries}

    @app.post("/api/check", dependencies=[Depends(need_token)])
    def check(body: PathBody) -> dict:
        folder = _folder(body.path)
        try:
            cut = load_cut(folder)
        except CutFormatError as e:
            raise HTTPException(400, str(e)) from e
        report = run_all(cut)
        cfg = settings_mod.load()
        shown = [f for f in report.flags if f.confidence >= cfg.min_confidence(f.code)]
        if not _is_upload(folder):
            try:
                settings_mod.add_recent(folder, len(shown), report.seconds)
            except OSError:
                pass  # the list of recent cuts is a convenience: never a reason to fail a check
        saved = fb.verdicts(folder)
        return {
            "cut_id": cut.meta.cut_id,
            "cut_name": folder.name,
            "path": str(folder),
            "width": cut.meta.width,
            "height": cut.meta.height,
            "frames": cut.timesheet.frames,
            "frame_keys": ["|".join(f"{la}:{cut.timesheet.rows[n].get(la)}" for la in cut.meta.layers) for n in cut.timesheet.frames],  # same key = same picture (a hold)
            "flags": [_flag_json(f, saved, cfg) for f in sorted(report.flags, key=lambda g: _flag_order(g, cfg))],
            "skipped_layers": [s.model_dump() for s in report.skipped_layers],
            "html": render_html(cut, report, feedback=True, verdicts=saved),
            "summary": {
                "total": len(shown),
                "high": sum(f.severity == "high" for f in shown),
                "medium": sum(f.severity == "medium" for f in shown),
                "low": sum(f.severity == "low" for f in shown),
                "low_confidence": len(report.flags) - len(shown),
                "seconds": round(report.seconds, 1),
            },
        }

    @app.post("/api/frame", dependencies=[Depends(need_token)])
    def frame(body: FrameBody) -> dict:
        """One frame as a PNG data URI. Pictures are drawn on demand so a long cut opens at once and the filmstrip fills in."""
        folder = _folder(body.path)
        try:
            cut = load_cut(folder)
        except CutFormatError as e:
            raise HTTPException(400, str(e)) from e
        if body.frame not in cut.timesheet.rows:
            raise HTTPException(404, f"frame {body.frame} is not on the timesheet")
        img = render_frame(cut, body.frame, max_side={"thumb": FRAME_THUMB_PX, "play": FRAME_PLAY_PX}.get(body.size, FRAME_FULL_PX))
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=body.size == "thumb", compress_level=1 if body.size == "play" else 6)
        return {"frame": body.frame, "width": img.width, "height": img.height,
                "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")}

    feedback_lock = threading.Lock()

    @app.post("/api/feedback", dependencies=[Depends(need_token)])
    def feedback(body: FeedbackBody) -> dict:
        """Save the inspector's decision about one flag to feedback.json next to the cut. Local only; nothing is sent anywhere."""
        folder = _folder(body.path)
        if not _is_cut(folder):
            raise HTTPException(400, f"{folder.name} is not a cut folder")
        bbox = tuple(body.bbox) if body.bbox else None
        key = fb.flag_key(body.code, body.layer, body.drawing, bbox)
        entry = None if body.verdict is None else fb.Entry(
            verdict=body.verdict, code=body.code, layer=body.layer, drawing=body.drawing, bbox=bbox, confidence=body.confidence,
        )
        try:
            with feedback_lock:
                fb.set_verdict(folder, entry, key)
        except OSError as e:
            raise HTTPException(500, f"could not write {fb.FILE_NAME} next to the cut: {e}") from e
        return {"key": key, "verdict": body.verdict, "file": str(fb.feedback_path(folder))}

    @app.post("/api/fix", dependencies=[Depends(need_token)])
    def fix(body: PathBody) -> dict:
        folder = _folder(body.path)
        out = _fixed_sibling(folder)
        try:
            log = fix_cut(folder, out)
        except (CutFormatError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        try:
            sheet = load_cut(folder).timesheet
        except CutFormatError:
            sheet = None
        return _fix_payload(out, log, sheet)

    @app.post("/api/undo-fix", dependencies=[Depends(need_token)])
    def undo(body: UndoBody) -> dict:
        """Write a new sibling folder (``<fixed>_undone``) with one fix, or all of them, taken back. Nothing is overwritten."""
        folder = _folder(body.path)
        if body.all == (body.fix is not None):
            raise HTTPException(400, "give either a fix id or all")
        out = _fixed_sibling(folder, "undone")
        try:
            undo_fix(folder, out, None if body.all else [body.fix])  # type: ignore[list-item]
            log = load_log(out)
            sheet = load_cut(out).timesheet
        except (UndoError, CutFormatError) as e:
            raise HTTPException(400, str(e)) from e
        return _fix_payload(out, log, sheet)

    return app
