"""The FastAPI app behind ``animecheck serve``.

A page on localhost can be reached by other web pages open in the same browser, so every request
is checked: the Host header must be a loopback name (this stops DNS rebinding) and every API call
needs a random per-run token that only the page we serve can read. Browsing lists folders only,
checking reads a cut and never writes, and fixing writes a new sibling folder and never overwrites.
"""

from __future__ import annotations

import importlib
import os
import secrets
import base64
import io
import json
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from animecheck import applog, config
from animecheck.checks.runner import run_all
from animecheck import feedback as fb
from animecheck.feedback import Verdict
from animecheck.fixes.apply import fix_cut
from animecheck.fixes.undo import UndoError, load_log, undo_fix
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.report.html import render_html
from animecheck.report.overlay import render_frame
from animecheck.schemas import Code
from animecheck.web import notes as notes_mod
from animecheck.web import page as page_mod
from animecheck.web.notes import NoteEdit, NoteError, NoteIn, NoteStore
from animecheck.web.notes_ui import NOTES_SNIPPET
from animecheck.web.page import PAGE

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
MAX_BROWSE_ENTRIES = 500
MAX_FIXED_COPIES = 99
# Everything the page needs is inline; the report runs in a sandboxed srcdoc frame.
CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'"
)


FRAME_FULL_PX = 1600  # longest side of the picture sent for the viewer
FRAME_THUMB_PX = 200  # ...and for a filmstrip cell
_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


def _flag_order(f) -> tuple:  # type: ignore[no-untyped-def]
    low = f.confidence < config.REPORT_MIN_CONFIDENCE  # low-confidence flags go last, in their own group
    return low, _SEVERITY_RANK[f.severity], f.frames[0] if f.frames else 10**9, f.layer, f.drawing


def _flag_json(f, saved: dict[str, str]) -> dict:  # type: ignore[no-untyped-def]
    """A flag as the page needs it: both languages for the check name and the message, frames, box, saved verdict."""
    key = fb.key_of(f)
    return {
        "key": key, "code": f.code, "code_ja": config.CODE_LABELS["ja"][f.code], "code_en": config.CODE_LABELS["en"][f.code],
        "severity": f.severity, "confidence": f.confidence, "low": f.confidence < config.REPORT_MIN_CONFIDENCE,
        "layer": f.layer, "drawing": f.drawing, "frames": f.frames, "bbox": list(f.bbox) if f.bbox else None,
        "message_ja": f.message_ja, "message_en": f.message_en, "found": f.found, "expected": f.expected,
        "verdict": saved.get(key),
    }


class PathBody(BaseModel):
    path: str


class FrameBody(BaseModel):
    """One frame of a cut as a picture: ``full`` for the viewer, ``thumb`` for the filmstrip."""

    path: str
    frame: int = Field(ge=1, le=1_000_000)
    size: Literal["full", "thumb"] = "full"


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


CLOSE_GRACE_SECONDS = 6.0  # how long a closed demo page may stay closed before ``serve --demo`` stops (a reload is back within this)


def demo_closed(app: FastAPI, grace: float = CLOSE_GRACE_SECONDS) -> bool:
    """True when the page said bye and no ping has followed for ``grace`` seconds."""
    at = app.state.bye_at
    return at is not None and time.monotonic() - at > grace


def create_app(
    token: str | None = None, start_dir: str | Path | None = None, demo: str | Path | None = None, demo_alt: str | Path | None = None,
    notes: bool = False, notes_path: str | Path | None = None, watch: list[Path] | None = None,
) -> FastAPI:
    app = FastAPI(title="AnimeCheck", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token = token or secrets.token_urlsafe(24)
    app.state.notes = NoteStore(Path(notes_path) if notes_path else notes_mod.NOTES_FILE) if notes else None  # dev-only; see web/notes.py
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
        shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        saved = fb.verdicts(folder)
        return {
            "cut_id": cut.meta.cut_id,
            "cut_name": folder.name,
            "path": str(folder),
            "width": cut.meta.width,
            "height": cut.meta.height,
            "frames": cut.timesheet.frames,
            "flags": [_flag_json(f, saved) for f in sorted(report.flags, key=_flag_order)],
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
        img = render_frame(cut, body.frame, max_side=FRAME_THUMB_PX if body.size == "thumb" else FRAME_FULL_PX)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=body.size == "thumb")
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
