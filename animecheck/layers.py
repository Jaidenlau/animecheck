"""Which layers are not checked as paint (SPEC 4): effect, camera and background layers.

A layer is chosen by its name, matched case-insensitively against a list (``config.SKIP_LAYER_NAMES`` unless a studio gives its own
as ``skip_layers`` in studio_profile.json or cut.json). The decision is always written down: a skipped layer is listed in the report
with the reason, in Japanese and English, so nothing is silently ignored.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path

from animecheck import config
from animecheck.schemas import CutMeta, SkippedLayer, SkipNote


def _norm(text: str) -> str:
    """NFKC then case-fold, so full-width letters and capitals match plain lower-case ones."""
    return unicodedata.normalize("NFKC", text).casefold()


def match_skip(name: str, patterns: Iterable[str]) -> str | None:
    """The first entry of ``patterns`` that ``name`` matches, or None.

    An entry made only of ASCII letters and digits matches a whole word of the name, with optional trailing digits (``BG`` matches
    ``BG``, ``bg01``, ``A_BG`` and ``背景BG``, not ``background`` or ``subgroup``). Any other entry, such as a Japanese one, matches
    anywhere in the name. Empty entries match nothing.
    """
    n = _norm(name)
    words = re.findall(r"[a-z0-9]+", n)
    for pattern in patterns:
        p = _norm(pattern).strip()
        if not p:
            continue
        if re.fullmatch(r"[a-z0-9]+", p):
            if any(re.fullmatch(re.escape(p) + r"\d*", w) for w in words):
                return pattern
        elif p in n:
            return pattern
    return None


def skipped_layer(name: str, pattern: str, layer: str | None, source: str = "cut") -> SkippedLayer:
    template = config.SKIP_REASON if source == "cut" else config.SKIP_REASON_PSD
    return SkippedLayer(
        layer=layer, name=name, pattern=pattern, source=source,  # type: ignore[arg-type]
        reason_ja=template["ja"].format(name=name, pattern=pattern), reason_en=template["en"].format(name=name, pattern=pattern),
    )


def skip_patterns(root: Path, meta: CutMeta) -> Sequence[str]:
    """The list in force for a cut: cut.json, else a studio_profile.json beside it, else the default in config.py."""
    if meta.skip_layers is not None:
        return meta.skip_layers
    profile = root / "studio_profile.json"
    if profile.is_file():
        try:
            listed = json.loads(profile.read_text(encoding="utf-8")).get("skip_layers")
        except (OSError, ValueError, AttributeError) as e:
            raise ValueError(f"cannot read {profile}: {e}") from e
        if listed is not None:
            if not isinstance(listed, list) or not all(isinstance(x, str) for x in listed):
                raise ValueError(f"{profile}: skip_layers must be a list of names")
            return listed
    return config.SKIP_LAYER_NAMES


def skipped_cel_layers(root: Path, meta: CutMeta, letters: Iterable[str]) -> dict[str, SkippedLayer]:
    """The cel layers of a cut that are not checked as paint, by layer letter. A layer is known by ``layer_names`` or, without one,
    by its letter."""
    patterns = skip_patterns(root, meta)
    out: dict[str, SkippedLayer] = {}
    for letter in sorted(set(letters)):
        name = meta.layer_names.get(letter, letter)
        hit = match_skip(name, patterns)
        if hit is not None:
            out[letter] = skipped_layer(name, hit, letter)
    return out


def all_skipped(cut_skipped: dict[str, SkippedLayer], notes: Iterable[SkipNote]) -> list[SkippedLayer]:
    """Everything the report lists under 未検査レイヤー / Not checked: the cut's cel layers, then the layers an adapter left out."""
    return [cut_skipped[k] for k in sorted(cut_skipped)] + [skipped_layer(n.name, n.pattern, None, "import") for n in notes]
