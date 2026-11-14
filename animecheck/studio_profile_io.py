"""Reading, checking and writing studio_profile.json for the setup wizard (SPEC 18).

The file also carries other rules (the PSD import mapping, video ignore boxes): the wizard only sets what it asks about (``studio``, ``canvas``, ``naming``, ``skip_layers``) and keeps every other key
as it was. A regular expression that does not compile is refused here, before it can break a check later.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from animecheck.schemas import CanvasSpec, NamingSpec

FILE_NAME = "studio_profile.json"
KNOWN_KEYS = ("studio", "canvas", "naming", "skip_layers")
MAX_SKIP = 200


class ProfileError(ValueError):
    """Bilingual message."""


class ProfileExists(ProfileError):
    pass


def load_profile(folder: Path) -> dict[str, Any] | None:
    p = folder / FILE_NAME
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ProfileError(f"{FILE_NAME} を読めません / cannot read {FILE_NAME}: {e}") from e
    if not isinstance(data, dict):
        raise ProfileError(f"{FILE_NAME} の形が正しくありません / {FILE_NAME} is not a JSON object")
    return data


def clean(profile: dict[str, Any]) -> dict[str, Any]:
    """The wizard's answers, checked and reduced to the known keys (anything empty is left out)."""
    out: dict[str, Any] = {}
    studio = str(profile.get("studio", "")).strip()
    if studio:
        out["studio"] = studio[:200]
    if profile.get("canvas"):
        try:
            spec = CanvasSpec(**{k: v for k, v in profile["canvas"].items() if v not in (None, "", 0)})
        except (ValidationError, TypeError, AttributeError) as e:
            raise ProfileError(f"画像の規格が正しくありません / the image spec is not valid: {e}") from e
        canvas = {k: v for k, v in spec.model_dump().items() if v is not None}
        if canvas:
            out["canvas"] = canvas
    if profile.get("naming"):
        try:
            naming = NamingSpec(**{k: v for k, v in profile["naming"].items() if v})
        except (ValidationError, TypeError, AttributeError) as e:
            raise ProfileError(f"名前の決まりが正しくありません / the naming rules are not valid: {e}") from e
        for key in ("file_pattern", "layer_pattern"):
            pat = getattr(naming, key)
            if pat:
                try:
                    re.compile(pat)
                except re.error as e:
                    raise ProfileError(f"{key}: 正規表現が正しくありません / not a valid regular expression ({e})") from e
        n = {k: v for k, v in naming.model_dump().items() if v}
        if n:
            out["naming"] = n
    skip = profile.get("skip_layers") or []
    if not isinstance(skip, list) or len(skip) > MAX_SKIP or any(not isinstance(x, str) for x in skip):
        raise ProfileError("検査しないレイヤーの指定が正しくありません / the list of layers not to check is not valid")
    skip = [x.strip()[:100] for x in skip if x.strip()]
    if skip:
        out["skip_layers"] = skip
    return out


def _write(path: Path, data: Any) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save_profile(folder: Path, profile: dict[str, Any], overwrite: bool = False) -> Path:
    """Write studio_profile.json into ``folder`` (which must exist). An existing file is replaced only when ``overwrite`` is true, and then only the keys the wizard sets change."""
    if not folder.is_dir():
        raise ProfileError("フォルダが見つかりません / the folder does not exist")
    new = clean(profile)
    path = folder / FILE_NAME
    existing = load_profile(folder) if path.exists() else None
    if existing is not None and not overwrite:
        raise ProfileExists(f"{FILE_NAME} はすでにあります / {FILE_NAME} already exists")
    merged = {k: v for k, v in (existing or {}).items() if k not in KNOWN_KEYS}
    merged.update(new)
    _write(path, merged)
    return path


def save_palette(folder: Path, palette: dict[str, Any], overwrite: bool = False) -> Path:
    """Write palette.json (checked as a Palette first) into ``folder``; an existing one is replaced only with ``overwrite``."""
    from animecheck.schemas import Palette

    if not folder.is_dir():
        raise ProfileError("フォルダが見つかりません / the folder does not exist")
    try:
        pal = Palette(**palette)
    except (ValidationError, TypeError) as e:
        raise ProfileError(f"色指定が正しくありません / the colour model is not valid: {e}") from e
    path = folder / "palette.json"
    if path.exists() and not overwrite:
        raise ProfileExists("palette.json はすでにあります / palette.json already exists")
    _write(path, json.loads(pal.model_dump_json()))
    return path
