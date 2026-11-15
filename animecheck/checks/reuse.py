"""7.18 Reused cel check (兼用): a cel shared with another cut must be the same picture as the original.

``cut.json`` lists the cels this cut takes from another cut (``reused``: the cel here, the folder of the original cut, and the original's
layer and drawing when they differ). Every plane of the cel (line, paint, shadow, second shadow, highlight) is compared with the
original, pixel for pixel within a small tolerance, and each place that differs is flagged. A plane that exists on one side only is a
difference when it shows anything. When the original cannot be read nothing can be verified, and the flag says so at a confidence below
the display line. Nothing is written; the original cut is only read.
"""

from __future__ import annotations

import json
from pathlib import Path

from animecheck import config
from animecheck.checks import _compare as cmp
from animecheck.checks.base import Check
from animecheck.io.cut_folder import _scan_files, read_rgba
from animecheck.schemas import Cut, Flag, ReusedCel

PLANE_JA = {"line": "線", "paint": "塗り", "shadow": "影", "shadow2": "影2", "highlight": "ハイライト"}


class ReuseCheck(Check):
    code = "REUSE_MISMATCH"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        for r in cut.meta.reused:
            if cut.is_skipped(r.layer):
                continue  # an effect, camera or background layer is not judged as paint (SPEC 4)
            flags += self._one(cut, r)
        return flags

    # ------------------------------------------------------------------ one declared reuse
    def _one(self, cut: Cut, r: ReusedCel) -> list[Flag]:
        src_root = Path(r.source) if Path(r.source).is_absolute() else cut.root / r.source
        sl, sd = r.source_layer or r.layer, r.source_drawing or r.drawing
        frames = cut.timesheet.frames_showing(r.layer, r.drawing)
        name_here, name_there = f"{r.layer}_{r.drawing}", f"{sl}_{sd}"
        where = src_root.name or str(src_root)
        meta_path = src_root / "cut.json"
        if not src_root.is_dir() or not meta_path.is_file():
            return [self._cannot(r, frames, name_here, name_there, where, "the original cut folder or its cut.json was not found",
                                 "兼用元のカットのフォルダ（cut.json）が見つかりません")]
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            size = (int(meta["width"]), int(meta["height"]))
        except (OSError, ValueError, KeyError, TypeError):
            return [self._cannot(r, frames, name_here, name_there, where, "the original's cut.json cannot be read",
                                 "兼用元の cut.json を読めません")]
        theirs = _scan_files(src_root)
        mine_any = any(cut.path_for(p, r.layer, r.drawing) for p in cmp.PLANES)
        there_any = any(theirs.get(p, {}).get(sl, {}).get(sd) for p in cmp.PLANES)
        if not mine_any:
            return []  # the drawing is not in this cut at all: the frame-order check reports a missing file
        if not there_any:
            return [self._cannot(r, frames, name_here, name_there, where, f"the original has no drawing {name_there}",
                                 f"兼用元に {name_there} がありません")]
        if size != (cut.meta.width, cut.meta.height):
            return [self._flag(r, frames, None, 0.95, name_here, name_there, where, "canvas",
                               f"The original's canvas is {size[0]}x{size[1]}; this cut's is {cut.meta.width}x{cut.meta.height}",
                               f"兼用元のキャンバス（{size[0]}x{size[1]}）とこのカット（{cut.meta.width}x{cut.meta.height}）の大きさが違います",
                               f"{size[0]}x{size[1]}", f"{cut.meta.width}x{cut.meta.height}")]
        flags: list[Flag] = []
        for plane in cmp.PLANES:
            a_path, b_path = cut.path_for(plane, r.layer, r.drawing), theirs.get(plane, {}).get(sl, {}).get(sd)
            if a_path is None and b_path is None:
                continue
            if a_path is None or b_path is None:
                shown = read_rgba(a_path or b_path)  # type: ignore[arg-type]
                if cmp.is_empty(shown):
                    continue
                gone_here = a_path is None
                flags.append(self._flag(
                    r, frames, None, 0.9, name_here, name_there, where, plane,
                    f"The {plane} plane is {'missing here but present in the original' if gone_here else 'here but not in the original'}",
                    f"{PLANE_JA[plane]}が{'このカットにだけない' if gone_here else 'このカットにだけある'}（兼用元と違います）",
                    "the same planes as the original", f"{plane} {'missing' if gone_here else 'extra'}"))
                continue
            a, b = read_rgba(a_path), read_rgba(b_path)
            if a.shape != b.shape:
                flags.append(self._flag(
                    r, frames, None, 0.95, name_here, name_there, where, plane,
                    f"The {plane} file is {a.shape[1]}x{a.shape[0]} here and {b.shape[1]}x{b.shape[0]} in the original",
                    f"{PLANE_JA[plane]}の画像の大きさが兼用元と違います（{a.shape[1]}x{a.shape[0]} / {b.shape[1]}x{b.shape[0]}）",
                    f"{b.shape[1]}x{b.shape[0]}", f"{a.shape[1]}x{a.shape[0]}"))
                continue
            found = cmp.changes(cmp.difference_mask(a, b, r.tolerance))
            for change in found[: config.COMPARE_MAX_FLAGS_PER_PLANE]:
                flags.append(self._flag(
                    r, frames, change.bbox, cmp.confidence(change.area), name_here, name_there, where, plane,
                    f"The {plane} differs from the original here ({change.area} px)",
                    f"{PLANE_JA[plane]}が兼用元と違います（{change.area}px）",
                    f"same as {name_there} in {where}", f"{change.area} px differ"))
        return flags

    # ------------------------------------------------------------------ flags
    @staticmethod
    def _flag(r: ReusedCel, frames, bbox, conf, name_here, name_there, where, plane, en, ja, expected, found) -> Flag:  # type: ignore[no-untyped-def]
        return Flag(
            code="REUSE_MISMATCH", layer=r.layer, drawing=r.drawing, frames=frames, bbox=bbox, confidence=conf,
            severity="high" if conf >= config.REPORT_MIN_CONFIDENCE else "low",
            message_ja=f"兼用セル {name_here} は {where} の {name_there} と同じはずですが、{ja}",
            message_en=f"Reused cel {name_here} should be the same as {name_there} in {where}: {en}",
            expected=expected, found=found,
        )

    @staticmethod
    def _cannot(r: ReusedCel, frames, name_here, name_there, where, en, ja) -> Flag:  # type: ignore[no-untyped-def]
        return Flag(
            code="REUSE_MISMATCH", layer=r.layer, drawing=r.drawing, frames=frames, bbox=None, confidence=config.REUSE_UNVERIFIED_CONFIDENCE,
            severity="low",
            message_ja=f"兼用セル {name_here}（元: {where} の {name_there}）は照合できません: {ja}",
            message_en=f"Reused cel {name_here} (from {name_there} in {where}) cannot be verified: {en}",
            expected=f"the original {name_there}", found="not verified",
        )
