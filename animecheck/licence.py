"""Licence files: signed with Ed25519, checked offline, in Japanese, English and Chinese (SPEC 16).

A licence is a small JSON file: ``{"licence": {...}, "signature": "<base64>"}``. The signature covers the canonical JSON of the ``licence`` object (sorted keys, no spaces), so any edit
(a later expiry date, another studio) breaks it. Only the *public* key is in the app (``PUBLIC_KEY_HEX``); the private key stays on the issuer's computer
(``~/Desktop/passato-data/keys/``, never in the repository; ``scripts/make_licence.py`` signs). Checking is pure Python (``animecheck.ed25519``) and touches no network: the only clock is
the computer's own date, so setting the clock back defeats it (a limit of every offline licence, KNOWN_LIMITS).

What the app does with it (``gate``): no licence file = allowed (demo, development), unless ``ANIMECHECK_REQUIRE_LICENCE=1``; a licence that is expired, not yet valid, damaged or
signed by someone else = blocked with the message below in all three languages; a licence that ends within 30 days = allowed with a one-line notice.
"""

from __future__ import annotations

import base64
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from animecheck import ed25519

# The issuer's public key (the private half is never in this repository). Replace it, and re-issue the licences, when the key is rotated.
PUBLIC_KEY_HEX = "65e73436d481e712120ab9c348c0e2778ba0e176c5b6588c671ca31e050583f6"
ENV_FILE = "ANIMECHECK_LICENCE"
ENV_REQUIRE = "ANIMECHECK_REQUIRE_LICENCE"
FORMAT = 1
EXPIRING_DAYS = 30

State = Literal["ok", "expiring", "missing", "unreadable", "bad_signature", "not_yet_valid", "expired"]
LANGS = ("ja", "en", "zh")


class Licence(BaseModel):
    format: int = FORMAT
    id: str
    studio: str
    plan: str = "studio"
    issued: date
    expires: date
    features: list[str] = Field(default_factory=list)
    note: str = ""


class Status(BaseModel):
    state: State
    licence: Licence | None = None
    days_left: int | None = None
    path: str = ""

    @property
    def usable(self) -> bool:
        return self.state in ("ok", "expiring")


MESSAGES: dict[str, dict[str, str]] = {
    "ok": {"ja": "ライセンス有効：{studio}（{expires}まで）", "en": "Licence valid: {studio} (until {expires})", "zh": "许可证有效：{studio}（有效期至 {expires}）"},
    "expiring": {"ja": "ライセンスの有効期限が近づいています：{expires}まで（残り{days}日）。更新用のファイルをお受け取りください。",
                 "en": "Your licence ends soon: until {expires} ({days} days left). Please get a renewed licence file.",
                 "zh": "许可证即将到期：有效期至 {expires}（剩余 {days} 天）。请获取新的许可证文件。"},
    "expired": {"ja": "ライセンスの有効期限（{expires}）が切れています。更新用のライセンスファイルをお受け取りください。",
                "en": "The licence expired on {expires}. Please obtain a renewed licence file.",
                "zh": "许可证已于 {expires} 到期。请获取新的许可证文件。"},
    "not_yet_valid": {"ja": "このライセンスは{issued}から有効です。パソコンの日付を確認してください。",
                      "en": "This licence is valid from {issued}. Please check the date of this computer.",
                      "zh": "此许可证自 {issued} 起生效。请检查这台电脑的日期。"},
    "bad_signature": {"ja": "ライセンスファイルが正しくありません（署名が一致しません）。発行元から届いたファイルをそのまま使ってください。",
                      "en": "The licence file is not valid (its signature does not match). Please use the file exactly as you received it.",
                      "zh": "许可证文件无效（签名不匹配）。请直接使用收到的原始文件。"},
    "unreadable": {"ja": "ライセンスファイルを読み込めません。発行元から届いたファイルをそのまま使ってください。",
                   "en": "The licence file cannot be read. Please use the file exactly as you received it.",
                   "zh": "无法读取许可证文件。请直接使用收到的原始文件。"},
    "missing": {"ja": "ライセンスファイルが見つかりません。場所：{path}", "en": "No licence file found. Expected at: {path}", "zh": "未找到许可证文件。预期位置：{path}"},
}


def licence_path() -> Path:
    """Where the licence file is looked for: ``ANIMECHECK_LICENCE``, else the app's folder for settings (Application Support, %APPDATA%, ~/.config)."""
    override = os.environ.get(ENV_FILE)
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Passato"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Passato"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "passato"
    return base / "licence.json"


def canonical(licence: dict) -> bytes:
    """The bytes that are signed: the licence object as JSON with sorted keys and no spaces."""
    return json.dumps(licence, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def issue(seed: bytes, licence: Licence) -> dict:
    """A signed licence file as a dict (issuer's computer only)."""
    body = json.loads(licence.model_dump_json())
    return {"licence": body, "signature": base64.b64encode(ed25519.sign(seed, canonical(body))).decode("ascii")}


def check(path: Path | str | None = None, today: date | None = None, public_hex: str | None = None) -> Status:
    """The state of the licence file at ``path`` (default: ``licence_path()``) on ``today`` (default: this computer's date)."""
    p = Path(path) if path else licence_path()
    now = today or date.today()
    if not p.is_file():
        return Status(state="missing", path=str(p))
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        body, sig = raw["licence"], base64.b64decode(raw["signature"], validate=True)
        pub = bytes.fromhex(public_hex or PUBLIC_KEY_HEX)
        valid = ed25519.verify(pub, canonical(body), sig)
        lic = Licence(**body)
    except (OSError, ValueError, KeyError, TypeError, ValidationError):
        return Status(state="unreadable", path=str(p))
    if not valid:
        return Status(state="bad_signature", path=str(p))
    if now < lic.issued:
        return Status(state="not_yet_valid", licence=lic, path=str(p))
    left = (lic.expires - now).days
    if left < 0:
        return Status(state="expired", licence=lic, days_left=left, path=str(p))
    return Status(state="expiring" if left <= EXPIRING_DAYS else "ok", licence=lic, days_left=left, path=str(p))


def message(status: Status, lang: str = "ja") -> str:
    lic = status.licence
    return MESSAGES[status.state][lang].format(studio=lic.studio if lic else "", expires=lic.expires.isoformat() if lic else "", issued=lic.issued.isoformat() if lic else "",
                                               days=status.days_left if status.days_left is not None else "", path=status.path)


def message_all(status: Status) -> str:
    """The message in Japanese, English and Chinese, one per line (Japanese first: it is the default)."""
    return "\n".join(message(status, lg) for lg in LANGS)


def required() -> bool:
    return os.environ.get(ENV_REQUIRE) == "1"


def blocked(status: Status) -> bool:
    """True when the app must not start: a licence that is expired, not yet valid, damaged or forged, or no licence where one is required."""
    if status.state == "missing":
        return required()
    return not status.usable


def gate(path: Path | str | None = None, today: date | None = None, public_hex: str | None = None) -> tuple[bool, str]:
    """(allowed, text to show). The text is empty when there is nothing to say; a notice (not a block) for a licence that ends soon."""
    st = check(path, today, public_hex)
    if blocked(st):
        return False, message_all(st)
    if st.state == "expiring":
        return True, message(st, "ja") + "\n" + message(st, "en")
    return True, ""


def days_from(today: date, n: int) -> date:
    return today + timedelta(days=n)
