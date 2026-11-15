"""7.6 Frame order check (番号違い): drawings on disk match the timing sheet."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.io.cut_folder import KINDS
from animecheck.schemas import Cut, Flag, Severity
from animecheck.util import frame_ranges

_EXACT = re.compile(r"^[A-Za-z]_\d{4}\.png$")
# 'A_0005 (1).png', 'A_0005_copy.png': starts like a drawing but is not exactly one
_STRAY = re.compile(r"^([A-Za-z])_(\d{4})(?!\d|\.png$).+\.png$")
_REQUIRED = ("line", "paint")


def _ranges_en(frames: list[int]) -> str:
    return frame_ranges(frames, " to ")


def _ranges_ja(frames: list[int]) -> str:
    return frame_ranges(frames, "〜") + "コマ"


class FrameOrderCheck(Check):
    code = "FRAME_ORDER"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        layers = sorted(set(cut.timesheet.layers) | {la for k in KINDS for la in cut.files.get(k, {})})
        for layer in layers:
            referenced = cut.timesheet.drawings(layer) if layer in cut.timesheet.layers else []
            on_disk = sorted({d for k in KINDS for d in cut.drawings_on_disk(k, layer)})
            flags += self._missing(cut, layer, referenced)
            flags += self._unreferenced(layer, referenced, on_disk)
            flags += self._gaps(layer, set(referenced) | set(on_disk))
            flags += self._identical(cut, layer)
            if layer in cut.timesheet.layers:
                flags += self._not_ascending(cut, layer)
        flags += self._duplicates(cut)
        return flags

    # -- 2 ------------------------------------------------------------------
    def _missing(self, cut: Cut, layer: str, referenced: list[str]) -> list[Flag]:
        out: list[Flag] = []
        for d in referenced:
            absent = [k for k in _REQUIRED if cut.path_for(k, layer, d) is None]
            if layer in cut.skipped and cut.skipped[layer].source == "auto" and len(absent) < len(_REQUIRED):
                continue  # a background or CG layer has no line art: one picture per drawing is all it needs (SPEC 7.21)
            if not absent:
                continue
            frames = cut.timesheet.frames_showing(layer, d)
            which = "" if len(absent) == len(_REQUIRED) else f" ({'/'.join(absent)} file)"
            out.append(
                self._flag(
                    layer, d, frames, "high", config.FRAME_ORDER_MISSING_CONFIDENCE,
                    ja=f"{layer}_{d} はタイムシートの{_ranges_ja(frames)}にありますが、ファイルが見つかりません",
                    en=f"{layer}_{d} referenced on frames {_ranges_en(frames)} but not found{which}.",
                    expected=f"{layer}_{d}.png", found="missing / なし",
                )
            )
        return out

    # -- 3 ------------------------------------------------------------------
    def _unreferenced(self, layer: str, referenced: list[str], on_disk: list[str]) -> list[Flag]:
        return [
            self._flag(
                layer, d, [], "medium", config.FRAME_ORDER_UNREFERENCED_CONFIDENCE,
                ja=f"{layer}_{d} はファイルがありますが、タイムシートにありません",
                en=f"{layer}_{d} exists but is not on the sheet.",
                expected="referenced on the timing sheet", found="not on the sheet / 記載なし",
            )
            for d in on_disk
            if d not in referenced
        ]

    # -- 4 ------------------------------------------------------------------
    def _gaps(self, layer: str, present: set[str]) -> list[Flag]:
        if len(present) < 2:
            return []
        nums = sorted(int(d) for d in present)
        out: list[Flag] = []
        for lo, hi in zip(nums, nums[1:]):
            if hi - lo > 1:
                first, last = lo + 1, hi - 1
                span = f"{layer}_{first:04d}" if first == last else f"{layer}_{first:04d} to {layer}_{last:04d}"
                out.append(
                    self._flag(
                        layer, f"{first:04d}", [], "low", config.FRAME_ORDER_GAP_CONFIDENCE,
                        ja=f"{span.replace(' to ', '〜')} の番号が飛んでいます（意図的な欠番の可能性あり）",
                        en=f"Numbering gap: {span} not found anywhere (some studios skip numbers on purpose).",
                        expected="consecutive drawing numbers", found=f"{lo:04d} then {hi:04d}",
                    )
                )
        return out

    # -- 5 ------------------------------------------------------------------
    def _duplicates(self, cut: Cut) -> list[Flag]:
        strays: dict[tuple[str, str], list[str]] = defaultdict(list)
        for kind in KINDS:
            folder = cut.root / kind
            if not folder.is_dir():
                continue
            for p in sorted(folder.glob("*.png")):
                m = _STRAY.match(p.name)
                if m and not _EXACT.match(p.name):
                    strays[(m.group(1), m.group(2))].append(f"{kind}/{p.name}")
        return [
            self._flag(
                layer, d, cut.timesheet.frames_showing(layer, d) if layer in cut.timesheet.layers else [],
                "high", config.FRAME_ORDER_DUPLICATE_CONFIDENCE,
                ja=f"{layer}_{d} に重複ファイルがあります: {', '.join(names)}",
                en=f"More than one file for {layer}_{d}: {', '.join(names)}",
                expected=f"one file, {layer}_{d}.png", found=", ".join(names),
            )
            for (layer, d), names in sorted(strays.items())
        ]

    # -- 6 ------------------------------------------------------------------
    def _identical(self, cut: Cut, layer: str) -> list[Flag]:
        seen: dict[str, str] = {}
        out: list[Flag] = []
        if cut.is_skipped(layer):
            return out  # comparing pixels is a paint/line check; the numbering rules above still apply to every layer
        for d in cut.drawings_on_disk("line", layer):
            img = rg.load(cut, "line", layer, d)
            assert img is not None
            if not (img[..., 3] > 0).any():
                continue  # a blank drawing is not evidence of a wrong export
            digest = hashlib.sha1(img.tobytes()).hexdigest()
            first = seen.setdefault(digest, d)
            if first != d:
                out.append(
                    self._flag(
                        layer, d, cut.timesheet.frames_showing(layer, d) if layer in cut.timesheet.layers else [],
                        "medium", config.FRAME_ORDER_IDENTICAL_CONFIDENCE,
                        ja=f"{layer}_{first} と {layer}_{d} は同一です。書き出しミスの可能性があります",
                        en=f"{layer}_{first} and {layer}_{d} are identical, possible wrong export.",
                        expected="different line art for different drawing numbers",
                        found=f"{layer}_{d} pixel-identical to {layer}_{first}",
                    )
                )
        return out

    # -- 7 ------------------------------------------------------------------
    def _not_ascending(self, cut: Cut, layer: str) -> list[Flag]:
        """Drawing numbers should rise in sheet order. A number lower than the one before it is
        flagged (low confidence: a looped cycle also goes down). Holds on the same drawing are ignored."""
        runs: list[str] = []
        for frame in cut.timesheet.frames:
            d = cut.timesheet.rows[frame].get(layer)
            if d is not None and (not runs or runs[-1] != d):
                runs.append(d)
        out: list[Flag] = []
        for prev, d in zip(runs, runs[1:]):
            if int(d) < int(prev):
                frames = cut.timesheet.frames_showing(layer, d)
                out.append(
                    self._flag(
                        layer, d, frames, "low", config.FRAME_ORDER_NOT_ASCENDING_CONFIDENCE,
                        ja=f"{layer}_{d} が {layer}_{prev} の後にあります（{_ranges_ja(frames)}）。番号が昇順ではありません（ループ作画なら問題ありません）",
                        en=f"{layer}_{d} follows {layer}_{prev} on frames {_ranges_en(frames)}: numbers are not ascending in sheet order (possible swap; ignore for a loop).",
                        expected=f"drawing numbers ascending in sheet order, after {layer}_{prev}",
                        found=f"{layer}_{d} after {layer}_{prev}",
                    )
                )
        return out

    @staticmethod
    def _flag(layer: str, drawing: str, frames: list[int], severity: Severity, conf: float,
              *, ja: str, en: str, expected: str, found: str) -> Flag:
        return Flag(code="FRAME_ORDER", layer=layer, drawing=drawing, frames=frames, bbox=None,
                    confidence=conf, severity=severity, message_ja=ja, message_en=en,
                    expected=expected, found=found)
