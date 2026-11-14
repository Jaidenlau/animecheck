"""7.19 Held frame check (止め): nothing may change inside a hold the timesheet declares.

``cut.json`` lists the holds (止め): a range of frames, optionally on one layer, in which the picture must stand still. On every
layer of a hold the drawing shown on its first frame is the reference. A different drawing number on a later frame is fine when its
pixels are the same (a duplicate export), and a difference otherwise: every plane of every other drawing in the hold is compared with the
reference (line, paint, shadow, second shadow, highlight), within a small tolerance, and each place that differs is flagged on that
drawing. A cel that appears or disappears inside the hold is a change too. A drawing held under one number the whole way cannot change
and is never flagged. Nothing is written.
"""

from __future__ import annotations

from animecheck import config
from animecheck.checks import _compare as cmp
from animecheck.checks.base import Check
from animecheck.io.cut_folder import read_rgba
from animecheck.schemas import Cut, Flag, Hold
from animecheck.util import frame_ranges

PLANE_JA = {"line": "線", "paint": "塗り", "shadow": "影", "shadow2": "影2", "highlight": "ハイライト"}


class HoldCheck(Check):
    code = "HOLD_BROKEN"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        seen: set[tuple] = set()
        for hold in cut.meta.holds:
            layers = [hold.layer] if hold.layer else [la for la in cut.timesheet.layers if not cut.is_skipped(la)]
            for layer in layers:
                if layer not in cut.timesheet.layers or cut.is_skipped(layer):
                    continue
                for f in self._layer(cut, hold, layer):
                    key = (f.layer, f.drawing, f.bbox, f.found)
                    if key not in seen:
                        seen.add(key)
                        flags.append(f)
        return flags

    def _layer(self, cut: Cut, hold: Hold, layer: str) -> list[Flag]:
        frames = [f for f in cut.timesheet.frames if hold.start <= f <= hold.end]
        shown = [(f, cut.timesheet.rows[f].get(layer)) for f in frames]
        if len(frames) < 2 or all(d is None for _, d in shown):
            return []
        span = f"{hold.start}-{hold.end}"
        first_f, ref = shown[0]
        flags: list[Flag] = []
        if ref is None or any(d is None for _, d in shown):  # a cel that appears or goes inside the hold
            first_state = ref is not None
            odd = [f for f, d in shown if (d is not None) != first_state]
            drawing = next(d for _, d in shown if d is not None)
            flags.append(self._flag(
                hold, layer, drawing, odd, None, 0.9, "visibility",
                f"Layer {layer} is {'shown' if first_state else 'empty'} at the start of the hold but not on frames {frame_ranges(odd)}",
                f"{layer} は止め（{span}コマ）の初めは{'表示' if first_state else '空'}ですが、{frame_ranges(odd, '〜')}コマで変わっています",
                f"layer {layer} {'shown' if first_state else 'empty'} on every frame of the hold",
                f"{'empty' if first_state else 'shown'} on frames {frame_ranges(odd)}"))
            if ref is None:
                ref = drawing
        for d in dict.fromkeys(d for _, d in shown if d is not None and d != ref):
            on = [f for f, x in shown if x == d]
            flags += self._compare(cut, hold, layer, ref, d, on)
        return flags

    def _compare(self, cut: Cut, hold: Hold, layer: str, ref: str, d: str, on: list[int]) -> list[Flag]:
        flags: list[Flag] = []
        span = f"{hold.start}-{hold.end}"
        for plane in cmp.PLANES:
            a_path, b_path = cut.path_for(plane, layer, ref), cut.path_for(plane, layer, d)
            if a_path is None and b_path is None:
                continue
            if a_path is None or b_path is None:
                img = read_rgba(a_path or b_path)  # type: ignore[arg-type]
                if cmp.is_empty(img):
                    continue
                flags.append(self._flag(
                    hold, layer, d, on, None, 0.9, plane,
                    f"The {plane} plane is {'missing' if b_path is None else 'added'} in {layer}_{d} compared with {layer}_{ref}",
                    f"{layer}_{d} は {layer}_{ref} と比べて{PLANE_JA[plane]}が{'ない' if b_path is None else '増えている'}",
                    f"same as {layer}_{ref}", f"{plane} {'missing' if b_path is None else 'extra'}"))
                continue
            a, b = read_rgba(a_path), read_rgba(b_path)
            if a.shape != b.shape:
                continue  # a size difference is the canvas check's
            for change in cmp.changes(cmp.difference_mask(a, b))[: config.COMPARE_MAX_FLAGS_PER_PLANE]:
                flags.append(self._flag(
                    hold, layer, d, on, change.bbox, cmp.confidence(change.area), plane,
                    f"{layer}_{d} differs from {layer}_{ref} in the {plane} plane inside a hold ({change.area} px)",
                    f"止め（{span}コマ）の中で {layer}_{d} の{PLANE_JA[plane]}が {layer}_{ref} と違います（{change.area}px）",
                    f"same as {layer}_{ref}", f"{change.area} px differ"))
        return flags

    @staticmethod
    def _flag(hold: Hold, layer: str, drawing: str, frames: list[int], bbox, conf: float, plane: str, en: str, ja: str, expected: str, found: str) -> Flag:  # type: ignore[no-untyped-def]
        return Flag(
            code="HOLD_BROKEN", layer=layer, drawing=drawing, frames=frames, bbox=bbox, confidence=conf,
            severity="high" if conf >= config.REPORT_MIN_CONFIDENCE else "low",
            message_ja=ja, message_en=f"Hold on frames {hold.start} to {hold.end}: {en}", expected=expected, found=f"{found} ({plane})",
        )
