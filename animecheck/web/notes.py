"""Dev-only notes mode for the web UI (``animecheck serve --demo --notes``): leave a note on any element of the page.

Never shown to studios: it is off unless ``--notes`` is given, and none of this code is reachable (no endpoint, no script in the page)
without it. Notes are stored in ``ui_notes.json`` in the repo root (git-tracked: they hold no studio data, only UI feedback), and each
note's screenshot crop is a small PNG in ``ui_notes/`` next to it. Nothing is sent anywhere.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
NOTES_FILE = REPO_ROOT / "ui_notes.json"
MAX_CROP_BYTES = 1_000_000
_PNG = b"\x89PNG\r\n\x1a\n"
Status = Literal["open", "done"]


class Viewport(BaseModel):
    w: int = Field(ge=0, le=20000)
    h: int = Field(ge=0, le=20000)


class NoteIn(BaseModel):
    """A note as the page sends it."""

    screen: str = Field(max_length=200)  # which screen it was left on, e.g. "viewer:cut_flagged frame 1"
    selector: str = Field(max_length=1000)  # CSS path of the element
    element_text: str = Field(default="", max_length=400)  # its visible text
    note: str = Field(min_length=1, max_length=4000)
    crop: str | None = Field(default=None, max_length=2_000_000)  # PNG data URI of the element's area
    viewport: Viewport | None = None


class NoteEdit(BaseModel):
    """What can change afterwards: the text, the status, and the one-line reply that closes a note."""

    note: str | None = Field(default=None, min_length=1, max_length=4000)
    status: Status | None = None
    reply: str | None = Field(default=None, max_length=1000)


class Note(BaseModel):
    id: int
    screen: str
    selector: str
    element_text: str = ""
    note: str
    crop: str | None = None  # path relative to the notes file, or None
    viewport: Viewport | None = None
    created: str
    updated: str
    status: Status = "open"
    reply: str = ""


class NotesFile(BaseModel):
    version: int = 1
    notes: list[Note] = Field(default_factory=list)


class NoteError(ValueError):
    """A request the store refuses (bad crop, unknown id)."""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _decode_crop(data_uri: str) -> bytes:
    m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", data_uri)
    if m is None:
        raise NoteError("the crop must be a PNG data URI")
    raw = base64.b64decode(m.group(1), validate=True)
    if len(raw) > MAX_CROP_BYTES or not raw.startswith(_PNG):
        raise NoteError("the crop is not a small PNG image")
    return raw


class NoteStore:
    """ui_notes.json plus its crops folder. Every change is written atomically; a lock keeps two clicks from interleaving."""

    def __init__(self, path: Path = NOTES_FILE) -> None:
        self.path = Path(path)
        self.crops_dir = self.path.with_name(self.path.stem)  # ui_notes.json -> ui_notes/
        self._lock = threading.Lock()

    def _load(self) -> NotesFile:
        if not self.path.is_file():
            return NotesFile()
        return NotesFile(**json.loads(self.path.read_text(encoding="utf-8")))

    def _save(self, data: NotesFile) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".ui_notes-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(data.model_dump_json(indent=2) + "\n")
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def list(self) -> list[Note]:
        with self._lock:
            return self._load().notes

    def add(self, new: NoteIn) -> Note:
        raw = _decode_crop(new.crop) if new.crop else None  # refuse a bad crop before anything is written
        with self._lock:
            data = self._load()
            nid = max((n.id for n in data.notes), default=0) + 1
            crop_rel = None
            if raw is not None:
                self.crops_dir.mkdir(parents=True, exist_ok=True)
                (self.crops_dir / f"note-{nid}.png").write_bytes(raw)
                crop_rel = f"{self.crops_dir.name}/note-{nid}.png"
            now = _now()
            note = Note(id=nid, screen=new.screen, selector=new.selector, element_text=new.element_text, note=new.note.strip(),
                        crop=crop_rel, viewport=new.viewport, created=now, updated=now)
            data.notes.append(note)
            self._save(data)
            return note

    def update(self, nid: int, edit: NoteEdit) -> Note:
        with self._lock:
            data = self._load()
            note = next((n for n in data.notes if n.id == nid), None)
            if note is None:
                raise NoteError(f"no note {nid}")
            if edit.note is not None:
                note.note = edit.note.strip()
            if edit.status is not None:
                note.status = edit.status
            if edit.reply is not None:
                note.reply = edit.reply.strip()
            note.updated = _now()
            self._save(data)
            return note

    def delete(self, nid: int) -> None:
        with self._lock:
            data = self._load()
            note = next((n for n in data.notes if n.id == nid), None)
            if note is None:
                raise NoteError(f"no note {nid}")
            data.notes.remove(note)
            if note.crop:
                (self.path.parent / note.crop).unlink(missing_ok=True)
            self._save(data)


def format_notes(notes: list[Note], include_done: bool = False) -> str:
    """The readable list ``animecheck notes`` prints."""
    shown = [n for n in notes if include_done or n.status == "open"]
    if not shown:
        return "No open notes." if notes else "No notes yet."
    out: list[str] = []
    for n in shown:
        mark = "open" if n.status == "open" else "done"
        out.append(f"#{n.id} [{mark}] {n.screen}")
        out.append(f"    element: {n.selector}" + (f'  "{n.element_text[:60]}"' if n.element_text else ""))
        out.append(f"    note:    {n.note}")
        if n.crop:
            out.append(f"    crop:    {n.crop}")
        if n.reply:
            out.append(f"    reply:   {n.reply}")
        out.append(f"    left:    {n.created}")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Live reload: a version string that changes when any UI file does
# ---------------------------------------------------------------------------

_WEB = Path(__file__).resolve().parent
_REPORT = _WEB.parent / "report"


def ui_files(extra: list[Path] | None = None) -> list[Path]:
    """Every file the browser UI is built from: the web package (page, app, notes, fonts) and the report templates."""
    files = [p for p in _WEB.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    files += [p for p in _REPORT.glob("*.py")]
    for e in extra or []:
        files += [p for p in Path(e).rglob("*") if p.is_file()] if Path(e).is_dir() else [Path(e)]
    return sorted(files)


def ui_version(extra: list[Path] | None = None) -> str:
    """Changes whenever a UI file is added, removed, edited or touched."""
    h = hashlib.sha1()
    for p in ui_files(extra):
        try:
            st = p.stat()
        except OSError:
            continue
        h.update(f"{p}:{st.st_mtime_ns}:{st.st_size}".encode())
    return h.hexdigest()[:16]
