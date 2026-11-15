"""Support bundle (サポート用データ, SPEC 17): one zip of logs and settings that a person can choose to send us. Nothing is ever sent by the app.

What goes in, and nothing else (``ALLOWED``): ``README.txt`` (says what is inside, in Japanese and English), ``system.json`` (app version, operating system,
Python, the versions of the libraries, CPU and memory), ``settings.json`` (the licence's state and expiry, the active update and the settings it changed),
``updates.json`` (the installed updates' ids and notes) and ``logs/`` (the app's own rotating log, up to five files).

What never goes in: pictures, cut folders, drawings, timesheets, palettes, reports, the licence's signature, or any file of a studio. The log itself holds only what
``animecheck.applog`` writes (command, cut folder *name*, per-check seconds, flag counts, warnings and errors with tracebacks; never pixels or file contents). On top of
that this module removes the person's home folder and user name from the text (``~`` and ``<user>``), because a traceback carries file paths. The cut names the log
holds are kept (support needs them to read it) and the README says so.
"""

from __future__ import annotations

import getpass
import importlib.metadata
import json
import os
import platform
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from animecheck import __version__, applog, licence, settings, updates

ALLOWED = ("README.txt", "system.json", "settings.json", "updates.json")
LOG_PREFIX = "logs/"
LIBRARIES = ("numpy", "opencv-python-headless", "Pillow", "scikit-image", "pydantic", "typer", "jinja2", "fastapi", "uvicorn", "psd-tools")
MAX_BYTES = 12 * 1024 * 1024

README_JA = """AnimeCheck / Passato サポート用データ
====================================

このファイルは、アプリが書き出したものです。アプリが自動で送ることはありません。
送るかどうかは、あなたが決めてください。送る前に、中身を自由に確認できます（zipを開いてください）。

入っているもの
- system.json   アプリのバージョン、OS、Python、ライブラリのバージョン、CPUとメモリ
- settings.json ライセンスの状態と期限、適用中の更新と、それが変えた設定
- updates.json  入っている更新の名前とメモ
- logs/         アプリの動作ログ（コマンド名、カットのフォルダ名、チェックごとの秒数、指摘の数、警告とエラー）

入っていないもの
- 画像、動画、カットのフォルダ、描画、タイムシート、色指定、レポート（スタジオのファイルは一切含みません）
- ログの中のパソコンのユーザー名とホームフォルダは「~」「<user>」に置き換えています。
- カットのフォルダ名はログに残っています（原因の調査に必要なため）。名前を知られたくない場合は送る前に確認してください。
"""
README_EN = """AnimeCheck / Passato support data
=================================

The app wrote this file. The app never sends it anywhere. Whether to send it is your decision, and you can open the zip and read everything in it first.

Inside
- system.json   app version, operating system, Python, library versions, CPU and memory
- settings.json the licence's state and expiry, the active update and the settings it changed
- updates.json  the ids and notes of installed updates
- logs/         the app's activity log (command, cut folder name, seconds per check, flag counts, warnings and errors)

Not inside
- pictures, video, cut folders, drawings, timesheets, colour models, reports (no studio file of any kind)
- in the log, the computer's user name and home folder are replaced by "~" and "<user>"
- cut folder names stay in the log (they are needed to read it). If a name must stay private, check before sending.
"""


class SupportBundle(BaseModel):
    path: Path
    files: dict[str, int]  # name in the zip -> bytes
    redactions: int


def _redactor() -> tuple[list[tuple[re.Pattern[str], str]], list[str]]:
    home = str(Path.home())
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - no user name known: nothing to hide by name
        user = ""
    pats: list[tuple[re.Pattern[str], str]] = []
    for variant in {home, home.replace("\\", "/"), home.replace("/", "\\")}:
        if variant and variant not in ("/", "\\"):
            pats.append((re.compile(re.escape(variant), re.I), "~"))
    if len(user) >= 3:
        pats.append((re.compile(r"(?<![A-Za-z0-9_])" + re.escape(user) + r"(?![A-Za-z0-9_])", re.I), "<user>"))
    return pats, [home, user]


def redact(text: str) -> tuple[str, int]:
    """``text`` with the home folder and user name replaced, and how many replacements were made."""
    pats, _ = _redactor()
    n = 0
    for pat, repl in pats:
        text, k = pat.subn(repl, text)
        n += k
    return text, n


def system_info() -> dict:
    libs = {}
    for name in LIBRARIES:
        try:
            libs[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            libs[name] = None
    mem = None
    try:
        mem = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        pass
    return {
        "app_version": __version__, "platform": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)), "cpu_count": os.cpu_count(), "memory_bytes": mem, "libraries": libs,
        "env_names_set": sorted(k for k in os.environ if k.startswith("ANIMECHECK_")),  # names only: a value can be a path
        "made": datetime.now().isoformat(timespec="seconds"),
    }


def settings_info() -> dict:
    st = licence.check()
    lic = st.licence
    items = updates.installed()
    cur = updates.active_serial()
    return {
        "licence": {"state": st.state, "days_left": st.days_left,
                    **({"id": lic.id, "studio": lic.studio, "plan": lic.plan, "issued": lic.issued.isoformat(), "expires": lic.expires.isoformat(), "features": lic.features} if lic else {})},
        "preferences": {"lang": (prefs := settings.load()).lang, "sensitivity": prefs.sensitivity},  # never the recent-cuts list: it holds folder paths
        "active_update": cur,
        "update_settings_in_force": {"serial": a.serial, "id": a.id, "thresholds": a.thresholds, "labels": a.labels} if (a := updates.active_status()) else None,
        "installed_updates": [i.serial for i in items],
    }


def build(out: str | Path) -> SupportBundle:
    """Write the support zip to ``out`` (never inside the log folder; an existing file is replaced). Returns what it holds."""
    out = Path(out)
    if out.suffix.lower() != ".zip":
        out = out.with_name(out.name + ".zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    redactions = 0
    entries: dict[str, bytes] = {}
    entries["README.txt"] = (README_JA + "\n----\n\n" + README_EN).encode("utf-8")
    entries["system.json"] = json.dumps(system_info(), ensure_ascii=False, indent=2).encode("utf-8")
    entries["settings.json"] = json.dumps(settings_info(), ensure_ascii=False, indent=2).encode("utf-8")
    entries["updates.json"] = json.dumps([i.model_dump(exclude={"path"}) for i in updates.installed()], ensure_ascii=False, indent=2).encode("utf-8")
    folder = applog.log_dir()
    logs = sorted(folder.glob(applog.FILE_NAME + "*")) if folder.is_dir() else []
    for p in logs[: applog.BACKUPS + 1]:
        if not p.is_file() or p.name != applog.FILE_NAME and not re.fullmatch(re.escape(applog.FILE_NAME) + r"\.\d+", p.name):
            continue
        text, n = redact(p.read_text(encoding="utf-8", errors="replace"))
        redactions += n
        entries[LOG_PREFIX + p.name] = text.encode("utf-8")
    for name in ("system.json", "settings.json", "updates.json"):  # the same rule for what we wrote ourselves
        text, n = redact(entries[name].decode("utf-8"))
        redactions += n
        entries[name] = text.encode("utf-8")
    if sum(len(v) for v in entries.values()) > MAX_BYTES:
        entries = {k: (v if not k.startswith(LOG_PREFIX) else v[-MAX_BYTES // 8 :]) for k, v in entries.items()}  # keep the end of a big log
    tmp = out.with_name(out.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            assert name in ALLOWED or name.startswith(LOG_PREFIX), name
            z.writestr(name, data)
    os.replace(tmp, out)
    return SupportBundle(path=out, files={k: len(v) for k, v in entries.items()}, redactions=redactions)
