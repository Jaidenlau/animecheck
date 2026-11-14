"""Per-user settings and the list of recent cuts, kept in the app's settings folder (never in a cut, never sent anywhere).

Sensitivity is per check, in three plain steps. It only moves the line below which a finding is hidden (the "low confidence" box), never the findings themselves:

    low       only what the check is very sure of (confidence 80% and above): fewer false alarms, more misses
    standard  60% and above: the default, the line of SPEC section 7
    high      50% and above: also the doubtful ones: more false alarms, fewer misses

Precision over recall (CLAUDE.md): the default stays ``standard`` for every check.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from animecheck import config

ENV_DIR = "ANIMECHECK_SETTINGS_DIR"
Level = Literal["low", "standard", "high"]
LEVELS: tuple[str, ...] = ("low", "standard", "high")
LEVEL_CONFIDENCE: dict[str, float] = {"low": 0.8, "standard": config.REPORT_MIN_CONFIDENCE, "high": 0.5}
LANGS = ("ja", "en", "zh")
MAX_RECENT = 12

# What each level means, in plain words, for the settings page (the same words for every check).
LEVEL_TEXT: dict[str, dict[str, tuple[str, str]]] = {
    "ja": {"low": ("控えめ", "確実なものだけ知らせます。誤検出は減りますが、見逃しが増えます。"), "standard": ("標準（おすすめ）", "ふつうの基準です。迷うものは知らせません。"),
           "high": ("敏感", "疑わしいものも知らせます。見逃しは減りますが、誤検出が増えます。")},
    "en": {"low": ("Careful", "Only what is very sure. Fewer false alarms, more misses."), "standard": ("Standard (recommended)", "The usual line. Doubtful findings are not shown."),
           "high": ("Sensitive", "Also the doubtful ones. Fewer misses, more false alarms.")},
    "zh": {"low": ("保守", "只提示非常确定的问题。误报更少，但漏报更多。"), "standard": ("标准（推荐）", "常规标准。拿不准的不提示。"),
           "high": ("敏感", "连可疑的也提示。漏报更少，但误报更多。")},
}


def settings_dir() -> Path:
    override = os.environ.get(ENV_DIR)
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Passato"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Passato"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "passato"


class Settings(BaseModel):
    version: int = 1
    sensitivity: dict[str, Level] = Field(default_factory=dict)  # check code -> level; a missing code is "standard"
    lang: str = "ja"

    def level(self, code: str) -> str:
        return self.sensitivity.get(code, "standard")

    def min_confidence(self, code: str) -> float:
        return LEVEL_CONFIDENCE[self.level(code)]


class Recent(BaseModel):
    path: str
    name: str
    when: str
    shown: int  # findings at or above the line when it was last checked
    seconds: float = 0.0


def _read(path: Path):  # type: ignore[no-untyped-def]
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, data: object) -> None:
    """Atomically: a crash or a second click never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load() -> Settings:
    raw = _read(settings_dir() / "settings.json")
    try:
        s = Settings(**raw) if isinstance(raw, dict) else Settings()
    except ValidationError:
        return Settings()
    s.sensitivity = {c: lv for c, lv in s.sensitivity.items() if c in config.CODES}
    if s.lang not in LANGS:
        s.lang = "ja"
    return s


def save(s: Settings) -> Settings:
    s.sensitivity = {c: lv for c, lv in s.sensitivity.items() if c in config.CODES and lv != "standard"}  # only what differs from the default is kept
    _write(settings_dir() / "settings.json", s.model_dump(mode="json"))
    return s


def recent_list() -> list[Recent]:
    raw = _read(settings_dir() / "recent.json")
    out: list[Recent] = []
    for item in raw if isinstance(raw, list) else []:
        try:
            r = Recent(**item)
        except (ValidationError, TypeError):
            continue
        if Path(r.path).is_dir():  # a cut that is gone is not offered
            out.append(r)
    return out[:MAX_RECENT]


def add_recent(path: Path | str, shown: int, seconds: float = 0.0) -> None:
    p = Path(path).resolve()
    items = [r for r in recent_list() if Path(r.path) != p]
    items.insert(0, Recent(path=str(p), name=p.name, when=datetime.now(timezone.utc).isoformat(timespec="seconds"), shown=shown, seconds=round(seconds, 1)))
    _write(settings_dir() / "recent.json", [r.model_dump() for r in items[:MAX_RECENT]])
