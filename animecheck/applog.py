"""Local rotating log file. Never sent anywhere; never holds image data or file contents.

Where (per user, not per project):
  macOS    ~/Library/Logs/Passato/animecheck.log
  Windows  %LOCALAPPDATA%\\Passato\\Logs\\animecheck.log
  Linux    ~/.local/state/passato/animecheck.log      ($XDG_STATE_HOME/passato when set)
It rotates at 2 MB and keeps 5 files in all (the log and four older ones). ``ANIMECHECK_LOG_DIR`` overrides the folder (tests).

What goes in: version, command name, cut name, per-check seconds, flag counts, warnings, errors with tracebacks. Only the
standard library is used (``logging``); there is no network handler. Paths of cut folders are not logged, only the folder's
own name. Each record is cut at ``MAX_RECORD_CHARS`` so a long exception message cannot drag file contents in.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from animecheck import config

LOG_NAME = "animecheck"
FILE_NAME = "animecheck.log"
MAX_BYTES = 2 * 1024 * 1024
BACKUPS = 4  # + the live file = 5 files
MAX_RECORD_CHARS = 4000
ENV_DIR = "ANIMECHECK_LOG_DIR"

logger = logging.getLogger(LOG_NAME)
_lock = threading.Lock()


def log_dir() -> Path:
    """The folder the log lives in on this computer."""
    override = os.environ.get(ENV_DIR)
    if override:
        return Path(override).expanduser()
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Logs" / "Passato"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Passato" / "Logs"
    return Path(os.environ.get("XDG_STATE_HOME") or home / ".local" / "state") / "passato"


def log_path() -> Path:
    return log_dir() / FILE_NAME


class _Formatter(logging.Formatter):
    """Time, level, message; the traceback when there is one. Truncated so one record cannot grow without limit."""

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        return text if len(text) <= MAX_RECORD_CHARS else text[:MAX_RECORD_CHARS] + " …[cut]"


def setup() -> Path | None:
    """Start logging to the file (once per process). Returns its path, or None when the folder cannot be written: the tool
    still works without a log, so a read-only home folder never stops a check."""
    with _lock:
        for h in logger.handlers:
            if isinstance(h, RotatingFileHandler):
                return Path(h.baseFilename)
        try:
            folder = log_dir()
            folder.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(folder / FILE_NAME, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
        except OSError:
            return None
        handler.setFormatter(_Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False  # nothing leaks to a root handler that might print or ship records
        return Path(handler.baseFilename)


def close() -> None:
    """Detach and close the file handlers (tests, and a clean exit on Windows where an open file cannot be moved)."""
    with _lock:
        for h in list(logger.handlers):
            logger.removeHandler(h)
            h.close()


def start_command(command: str) -> None:
    """First line of a run: version and which command."""
    if setup() is not None:
        logger.info("start version=%s command=%s", config.VERSION, command)


def install_excepthook() -> None:
    """Write any uncaught exception, with its traceback, to the log before Python prints it."""
    previous = sys.excepthook

    def hook(kind, value, tb):  # type: ignore[no-untyped-def]
        if not issubclass(kind, (KeyboardInterrupt, SystemExit)):
            logger.error("uncaught %s", kind.__name__, exc_info=(kind, value, tb))
        previous(kind, value, tb)

    sys.excepthook = hook
