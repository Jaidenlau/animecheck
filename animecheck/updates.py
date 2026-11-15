"""Offline updates: install a signed update package from a file (SPEC 17). No network, ever.

An update package is a small zip a person is handed (e-mail, USB stick) and chooses to install. It holds ``update.json`` (the signed
description) and the files it lists. The description is signed with the issuer's Ed25519 key, the same key as the licences (the public
half is in ``animecheck.licence``; the private half stays on the issuer's computer and ``scripts/make_update.py`` signs), under its own
domain prefix so a licence can never pass as an update. Installing checks everything before anything is written:

* the signature, the package format, that its ``serial`` is higher than the installed one (no going back to an older package by installing
  it), that this app is new enough (``min_app_version``);
* the zip itself: only ``update.json`` and the listed files, plain file names, size limits, no paths that leave the folder;
* every listed file: its size and SHA-256 as signed, its name on the short list of kinds an update may carry, and its content (below).

What an update may carry is data only, so it works in the packaged app and cannot run code:

* ``config_overrides.json``  ``{"NAME": number, ...}``: new values for thresholds in ``animecheck.config`` (an existing upper-case numeric
  constant, same kind of number; ``REPORT_MIN_CONFIDENCE`` and ``VERSION`` can never be changed, and ``DEFAULT_TOLERANCE_DELTA_E`` is read
  at import time and cannot be either);
* ``labels.json``  ``{"CODE_LABELS": {"ja": {"WRONG_COLOR": "..."}}, "CODE_MESSAGES": {...}}``: new wording for labels that already exist.

A new version of the program itself is not an update package: the packaged app cannot replace itself safely, so that is a new installer.

Installed updates live in ``<settings>/updates/<serial>/`` with ``active.json`` naming the one in force; older ones are kept so
``rollback`` can go back. The app applies the active update at start (``apply_active``); one that no longer verifies is ignored, never
fatal.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shutil
import tempfile
import zipfile
import zlib
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from animecheck import __version__, config, ed25519, licence, settings

log = logging.getLogger("animecheck")

FORMAT = 1
DOMAIN = b"passato-update-v1\n"
MANIFEST = "update.json"
ALLOWED_FILES = ("config_overrides.json", "labels.json")
PROTECTED = frozenset({"REPORT_MIN_CONFIDENCE", "VERSION", "DEFAULT_TOLERANCE_DELTA_E"})
LABEL_TABLES = ("CODE_LABELS", "CODE_MESSAGES")
MAX_FILE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 5 * 1024 * 1024
LANGS = ("ja", "en", "zh")


class UpdateError(ValueError):
    """An update cannot be installed or applied. ``str(error)`` is the Japanese line, then the English line."""

    def __init__(self, ja: str, en: str) -> None:
        super().__init__(f"{ja}\n{en}")
        self.ja, self.en = ja, en


class FileEntry(BaseModel):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=0)


class UpdateInfo(BaseModel):
    format: int = FORMAT
    id: str
    serial: int = Field(ge=1)
    min_app_version: str = "0.0.0"
    issued: date
    notes: dict[str, str] = Field(default_factory=dict)  # language -> what changed
    files: list[FileEntry] = Field(default_factory=list)


class Installed(BaseModel):
    serial: int
    id: str
    notes: dict[str, str] = Field(default_factory=dict)
    path: str = ""


class Applied(BaseModel):
    serial: int
    id: str
    thresholds: int
    labels: int


ENV_DIR = settings.ENV_DIR  # ANIMECHECK_SETTINGS_DIR: one folder for the user's settings, the licence file and the installed updates


def settings_dir() -> Path:
    """The app's folder for settings (the same place as the licence file and the user's preferences)."""
    return settings.settings_dir()


def updates_dir() -> Path:
    return settings_dir() / "updates"


# ------------------------------------------------------------------ signing (issuer's computer) and checking

def canonical(info: dict) -> bytes:
    return DOMAIN + licence.canonical(info)


def issue(seed: bytes, info: UpdateInfo, files: dict[str, bytes], out: Path) -> Path:
    """Write a signed package to ``out`` (issuer's computer only). ``info.files`` is filled from ``files``."""
    entries = [FileEntry(path=name, sha256=hashlib.sha256(data).hexdigest(), size=len(data)) for name, data in sorted(files.items())]
    body = json.loads(info.model_copy(update={"files": entries}).model_dump_json())
    manifest = {"update": body, "signature": base64.b64encode(ed25519.sign(seed, canonical(body))).decode("ascii")}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
        for name, data in sorted(files.items()):
            z.writestr(name, data)
    return out


def _bad(ja: str, en: str) -> UpdateError:
    return UpdateError(ja, en)


def _version_tuple(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError as e:
        raise _bad(f"バージョン表記が不正です: {v}", f"invalid version: {v}") from e


def _read_package(source: Path | bytes, public_hex: str | None) -> tuple[UpdateInfo, dict[str, bytes]]:
    """Open the zip and verify it completely. Returns the signed description and the listed files' bytes. Raises UpdateError."""
    try:
        return _read_package_checked(source, public_hex)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, OSError) as e:  # a damaged or odd zip is a refusal, never a crash
        raise _bad("更新ファイルが壊れています。届いたファイルをそのまま使ってください", "the update file is damaged; use the file exactly as you received it") from e


def _read_package_checked(source: Path | bytes, public_hex: str | None) -> tuple[UpdateInfo, dict[str, bytes]]:
    import io

    try:
        z = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source)
    except (zipfile.BadZipFile, OSError) as e:
        raise _bad("更新ファイルとして開けません。届いたファイルをそのまま使ってください", "the update file cannot be opened; use the file exactly as you received it") from e
    with z:
        infos = z.infolist()
        total = sum(i.file_size for i in infos)
        if total > MAX_TOTAL_BYTES or any(i.file_size > MAX_FILE_BYTES for i in infos):
            raise _bad("更新ファイルが大きすぎます", "the update file is too large")
        for i in infos:
            p = PurePosixPath(i.filename)
            if i.is_dir() or p.is_absolute() or len(p.parts) != 1 or p.parts[0] in ("", ".", "..") or "\\" in i.filename or (i.external_attr >> 28) == 0xA:
                raise _bad(f"更新ファイルに使えない名前があります: {i.filename}", f"the update contains a name that is not allowed: {i.filename}")
        names = [i.filename for i in infos]
        if len(set(names)) != len(names):
            raise _bad("更新ファイルに同じ名前が重複しています", "the update contains duplicate names")
        if MANIFEST not in names:
            raise _bad("更新ファイルに update.json がありません", "the update has no update.json")
        try:
            raw = json.loads(z.read(MANIFEST).decode("utf-8"))
            body, sig = raw["update"], base64.b64decode(raw["signature"], validate=True)
            valid = ed25519.verify(bytes.fromhex(public_hex or licence.PUBLIC_KEY_HEX), canonical(body), sig)
            info = UpdateInfo(**body)
        except (ValueError, KeyError, TypeError, ValidationError) as e:
            raise _bad("更新ファイルを読み込めません（update.json が壊れています）", "the update cannot be read (update.json is damaged)") from e
        if not valid:
            raise _bad("更新ファイルの署名が正しくありません。発行元から届いたファイルをそのまま使ってください",
                       "the update's signature does not match; use the file exactly as you received it")
        if info.format != FORMAT:
            raise _bad(f"この更新ファイルの形式（{info.format}）には対応していません", f"this update's format ({info.format}) is not supported")
        listed = {f.path for f in info.files}
        extra = set(names) - listed - {MANIFEST}
        if extra:
            raise _bad(f"署名にない余分なファイルがあります: {sorted(extra)[0]}", f"the update holds a file the signature does not cover: {sorted(extra)[0]}")
        files: dict[str, bytes] = {}
        for f in info.files:
            if f.path not in ALLOWED_FILES:
                raise _bad(f"更新で扱えないファイルです: {f.path}", f"a file of this kind cannot be installed by an update: {f.path}")
            if f.path not in names:
                raise _bad(f"署名に載っているファイルがありません: {f.path}", f"the update lacks a file the signature lists: {f.path}")
            data = z.read(f.path)
            if len(data) != f.size or hashlib.sha256(data).hexdigest() != f.sha256:
                raise _bad(f"ファイルの内容が署名と一致しません: {f.path}", f"the file does not match the signature: {f.path}")
            files[f.path] = data
    return info, files


# ------------------------------------------------------------------ what the files may say

def _numeric(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def parse_overrides(data: bytes) -> dict[str, int | float]:
    try:
        raw = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise _bad("config_overrides.json を読めません", "config_overrides.json cannot be read") from e
    if not isinstance(raw, dict):
        raise _bad("config_overrides.json は {名前: 数値} の形にしてください", "config_overrides.json must be {name: number}")
    for name, value in raw.items():
        if name in PROTECTED:
            raise _bad(f"{name} は更新で変えられません", f"{name} cannot be changed by an update")
        if not name.isupper() or not hasattr(config, name):
            raise _bad(f"設定にない名前です: {name}", f"not a setting: {name}")
        current = getattr(config, name)
        if not _numeric(current):
            raise _bad(f"{name} は数値の設定ではありません", f"{name} is not a numeric setting")
        if not _numeric(value) or (isinstance(current, int) and isinstance(value, float) and not value.is_integer()):
            raise _bad(f"{name} の値の種類が違います（{value!r}）", f"wrong kind of value for {name}: {value!r}")
    return {k: (int(v) if isinstance(getattr(config, k), int) else float(v)) for k, v in raw.items()}


def parse_labels(data: bytes) -> dict[str, dict[str, dict[str, str]]]:
    try:
        raw = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise _bad("labels.json を読めません", "labels.json cannot be read") from e
    if not isinstance(raw, dict):
        raise _bad("labels.json の形が正しくありません", "labels.json has the wrong shape")
    for table, langs in raw.items():
        if table not in LABEL_TABLES or not isinstance(langs, dict):
            raise _bad(f"更新で変えられない表です: {table}", f"this table cannot be changed by an update: {table}")
        for lang, entries in langs.items():
            if lang not in getattr(config, table) or not isinstance(entries, dict):
                raise _bad(f"{table} にない言語です: {lang}", f"not a language of {table}: {lang}")
            for code, text in entries.items():
                if code not in getattr(config, table)[lang] or not isinstance(text, str) or not text.strip() or len(text) > 400:
                    raise _bad(f"{table}/{lang} に直せない項目です: {code}", f"cannot change this entry of {table}/{lang}: {code}")
    return raw


def _validated(files: dict[str, bytes]) -> tuple[dict[str, int | float], dict[str, dict[str, dict[str, str]]]]:
    over = parse_overrides(files["config_overrides.json"]) if "config_overrides.json" in files else {}
    labels = parse_labels(files["labels.json"]) if "labels.json" in files else {}
    return over, labels


# ------------------------------------------------------------------ installed state

def _active_file() -> Path:
    return updates_dir() / "active.json"


def installed() -> list[Installed]:
    """Every installed update, oldest first (a folder whose description cannot be read is left out)."""
    out: list[Installed] = []
    base = updates_dir()
    for d in sorted((p for p in base.glob("*") if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name)) if base.is_dir() else []:
        try:
            body = json.loads((d / MANIFEST).read_text(encoding="utf-8"))["update"]
            out.append(Installed(serial=int(d.name), id=str(body["id"]), notes=body.get("notes", {}), path=str(d)))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def active_serial() -> int | None:
    try:
        return int(json.loads(_active_file().read_text(encoding="utf-8"))["serial"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_active(serial: int | None) -> None:
    base = updates_dir()
    base.mkdir(parents=True, exist_ok=True)
    tmp = base / "active.json.tmp"
    tmp.write_text(json.dumps({"serial": serial}), encoding="utf-8")
    os.replace(tmp, _active_file())


def install(source: Path | bytes, *, public_hex: str | None = None, app_version: str = __version__) -> Installed:
    """Verify the package at ``source`` (a file path, or its bytes) and install it. Nothing is written unless everything checks."""
    info, files = _read_package(source, public_hex)
    if _version_tuple(app_version) < _version_tuple(info.min_app_version):
        raise _bad(f"この更新にはアプリのバージョン {info.min_app_version} 以上が必要です（現在 {app_version}）。先にアプリを新しくしてください",
                   f"this update needs app version {info.min_app_version} or newer (this is {app_version}); update the app first")
    have = max((i.serial for i in installed()), default=0)
    if info.serial <= have:
        raise _bad(f"この更新（番号 {info.serial}）は、入っている更新（番号 {have}）より新しくありません", f"this update (serial {info.serial}) is not newer than the installed one (serial {have})")
    _validated(files)  # the content must be acceptable before anything is written
    base = updates_dir()
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".installing-", dir=base))
    try:
        (work / MANIFEST).write_text(_manifest_text(source), encoding="utf-8")
        for name, data in files.items():
            (work / name).write_bytes(data)
        os.rename(work, base / str(info.serial))
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    _write_active(info.serial)
    log.info("update installed serial=%d id=%s", info.serial, info.id)
    return Installed(serial=info.serial, id=info.id, notes=info.notes, path=str(base / str(info.serial)))


def _manifest_text(source: Path | bytes) -> str:
    import io

    with zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source) as z:
        return z.read(MANIFEST).decode("utf-8")


def rollback() -> Installed | None:
    """Make the update before the active one active (None when none is left: the app's own settings). Nothing is deleted."""
    items = installed()
    cur = active_serial()
    older = [i for i in items if cur is None or i.serial < cur]
    if cur is None and not items:
        raise _bad("入っている更新がありません", "no update is installed")
    target = older[-1] if older else None
    _write_active(target.serial if target else None)
    reset()  # the settings the update changed go back; the older update (if any) is applied again
    apply_active()
    log.info("update rolled back to %s", target.serial if target else None)
    return target


# ------------------------------------------------------------------ applying

_originals: dict[tuple[str, ...], Any] = {}


def reset() -> None:
    """Put every setting an update changed back (tests, and before a rollback takes effect in the same process)."""
    for key, value in list(_originals.items()):
        if len(key) == 1:
            setattr(config, key[0], value)
        else:
            getattr(config, key[0])[key[1]][key[2]] = value
    _originals.clear()


def _load_active(public_hex: str | None) -> tuple[int, UpdateInfo, dict, dict] | None:
    """The active update, verified again and parsed; None when there is none or it does not verify (logged, never fatal). Changes nothing."""
    serial = active_serial()
    if serial is None:
        return None
    try:
        info, files = _verify_installed(updates_dir() / str(serial), public_hex)
        over, labels = _validated(files)
    except (UpdateError, OSError, ValueError) as e:
        log.warning("update %s ignored: %s", serial, " / ".join(str(e).split("\n")))
        return None
    return serial, info, over, labels


def active_status(public_hex: str | None = None) -> Applied | None:
    """What the active update would change, without changing anything."""
    got = _load_active(public_hex)
    if got is None:
        return None
    serial, info, over, labels = got
    return Applied(serial=serial, id=info.id, thresholds=len(over), labels=sum(len(e) for langs in labels.values() for e in langs.values()))


def apply_active(public_hex: str | None = None) -> Applied | None:
    """Apply the active update to ``animecheck.config``. Verifies it again first; one that does not verify is ignored (and logged), never fatal."""
    got = _load_active(public_hex)
    reset()
    if got is None:
        return None
    serial, info, over, labels = got
    for name, value in over.items():
        _originals[(name,)] = getattr(config, name)
        setattr(config, name, value)
    n_labels = 0
    for table, langs in labels.items():
        for lang, entries in langs.items():
            for code, text in entries.items():
                _originals[(table, lang, code)] = getattr(config, table)[lang][code]
                getattr(config, table)[lang][code] = text
                n_labels += 1
    return Applied(serial=serial, id=info.id, thresholds=len(over), labels=n_labels)


def _verify_installed(folder: Path, public_hex: str | None) -> tuple[UpdateInfo, dict[str, bytes]]:
    """The installed copy is checked like a package: the signature over the description, and every file against its signed hash."""
    try:
        raw = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        body, sig = raw["update"], base64.b64decode(raw["signature"], validate=True)
        valid = ed25519.verify(bytes.fromhex(public_hex or licence.PUBLIC_KEY_HEX), canonical(body), sig)
        info = UpdateInfo(**body)
    except (OSError, ValueError, KeyError, TypeError, ValidationError) as e:
        raise _bad("インストール済みの更新を読めません", "the installed update cannot be read") from e
    if not valid:
        raise _bad("インストール済みの更新の署名が一致しません", "the installed update's signature does not match")
    files: dict[str, bytes] = {}
    for f in info.files:
        data = (folder / f.path).read_bytes() if f.path in ALLOWED_FILES else b""
        if f.path not in ALLOWED_FILES or len(data) != f.size or hashlib.sha256(data).hexdigest() != f.sha256:
            raise _bad(f"インストール済みのファイルが署名と一致しません: {f.path}", f"an installed file does not match the signature: {f.path}")
        files[f.path] = data
    return info, files


def message(item: Installed | None, lang: str = "ja") -> str:
    if item is None:
        return {"ja": "更新はありません（アプリ標準の設定です）", "en": "No update is active (the app's own settings)", "zh": "没有启用的更新（应用默认设置）"}[lang]
    note = item.notes.get(lang) or item.notes.get("ja") or item.notes.get("en") or ""
    head = {"ja": f"更新 {item.id}（番号 {item.serial}）", "en": f"Update {item.id} (serial {item.serial})", "zh": f"更新 {item.id}（序号 {item.serial}）"}[lang]
    return f"{head}: {note}" if note else head
