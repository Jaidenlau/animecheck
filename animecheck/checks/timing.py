"""7.22 Timing mismatch (タイミング違い): each drawing's duration on the timesheet against the delivered frames.

Needs the delivered frames of the cut (``cut.json`` ``delivered``: a video or a folder of numbered frame images, SPEC 4); a cut with none says nothing. The frames are read as 96x54 grey
thumbnails and what is compared is *when the picture changes*: the frames at which the timesheet changes a visible drawing, and the frames at which the delivered picture changes.

* A change at another frame than the sheet says is one drawing held longer and its neighbour shorter (「切り替わりが n コマずれています」). Frames after a shift that are all moved by the same
  amount (a frame was added or dropped earlier) are reported once, where the shift starts, not at every later boundary.
* A visible change on the sheet that the delivery lacks, or a change in the delivery that the sheet lacks, is reported on its own.
* A delivery with more or fewer frames than the sheet is reported as a whole (no frame is blamed).

Precision first. A drawing change too small to see on a thumbnail is never required of the delivery. A delivery that hardly ever holds a picture (a camera move over every frame) cannot show
timing and gets no change flags. A change and its shifted partner must lie within ``TIMING_MATCH_TOLERANCE`` frames (one when the sheet changes every two frames) or they are reported as missing and extra.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

from animecheck import config
from animecheck.checks.base import Check
from animecheck.io.delivered import Delivered, DeliveredError, load_delivered, thumb
from animecheck.report.overlay import render_frame
from animecheck.schemas import Cut, Flag


@dataclass(frozen=True)
class Event:
    kind: str  # "shift", "missing" or "extra"
    frame: int  # in timesheet frame numbers
    delta: int = 0  # shift: how many frames later (+) or earlier (-) than before the delivery changes picture


def compare_changes(required: list[int], sheet_all: list[int], delivered: list[int], tolerance: int) -> list[Event]:
    """Match the sheet's visible changes to the delivered ones in order, following a running offset, and say what does not match.

    ``required``: frames at which the sheet changes a drawing that is visible; ``sheet_all``: every frame at which it changes anything;
    ``delivered``: frames at which the delivered picture changes. All in the same frame numbers.
    """
    events: list[Event] = []
    used: set[int] = set()
    offset = 0
    for s in sorted(required):
        want = s + offset
        cands = [d for d in delivered if d not in used and abs(d - want) <= tolerance]
        if not cands:
            events.append(Event("missing", s))
            continue
        d = min(cands, key=lambda x: (abs(x - want), x))
        used.add(d)
        if d - s != offset:
            events.append(Event("shift", s, (d - s) - offset))
            offset = d - s
    sheet = sorted(sheet_all)
    for d in delivered:
        if d in used:
            continue
        if any(abs(d - offset - s) <= tolerance for s in sheet):
            continue  # near a sheet change that is too small to demand of the delivery (or already explained): not an extra change
        events.append(Event("extra", d - offset))
    return sorted(events, key=lambda e: (e.frame, e.kind))


def _mad(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a - b).mean())


class TimingCheck(Check):
    code = "TIMING_MISMATCH"

    def run(self, cut: Cut) -> list[Flag]:
        if not cut.meta.delivered:
            return []
        try:
            dl = load_delivered(cut)
        except DeliveredError as e:
            return [self._flag([], 0.9, "high", "納品フレームを読めません: " + str(e).split("\n")[0], "The delivered frames cannot be read: " + str(e).split("\n")[-1],
                               "readable delivered frames", "unreadable")]
        assert dl is not None
        frames = cut.timesheet.frames
        if len(frames) < 3:
            return []
        flags: list[Flag] = []
        if dl.count != len(frames):
            flags.append(self._flag([], config.TIMING_COUNT_CONFIDENCE, "high", f"納品は{dl.count}コマですが、タイムシートは{len(frames)}コマです",
                                    f"The delivery has {dl.count} frames but the timesheet has {len(frames)}", f"{len(frames)} frames", f"{dl.count} frames"))
        flags += self._changes(cut, dl, frames)
        return flags

    # ------------------------------------------------------------------------------------------------
    def _changes(self, cut: Cut, dl: Delivered, frames: list[int]) -> list[Flag]:
        f0, n = frames[0], min(dl.count, len(frames))
        diffs = [_mad(dl.thumbs[i], dl.thumbs[i - 1]) for i in range(1, n)]
        if not diffs or sum(d < config.TIMING_SAME_MAD for d in diffs) < config.TIMING_MIN_SAME_SHARE * len(diffs):
            return []  # the delivery moves all the time: its timing cannot be read from it
        delivered = [f0 + i for i, d in enumerate(diffs, start=1) if d >= config.TIMING_CHANGE_MAD]
        layers = [la for la in cut.timesheet.layers if not cut.is_skipped(la)]
        rows = cut.timesheet.rows

        def sig(f: int) -> tuple[str | None, ...]:
            return tuple(rows[f].get(la) for la in layers)

        sheet_all = [f for f in frames[1:n] if f - 1 in rows and sig(f) != sig(f - 1)]
        required = [f for f in sheet_all if self._visible(cut, f)]
        if not required:
            return []
        gaps = [b - a for a, b in zip(sheet_all, sheet_all[1:])]
        tol = 1 if gaps and min(gaps) <= 2 else config.TIMING_MATCH_TOLERANCE
        out: list[Flag] = []
        for ev in compare_changes(required, sheet_all, delivered, tol):
            out.append(self._event_flag(cut, ev, layers))
        return out

    def _visible(self, cut: Cut, f: int) -> bool:
        """Is the sheet's change at frame f big enough to be seen on a thumbnail? (A tiny change is not demanded of the delivery.)"""
        a, b = (thumb(np.asarray(render_frame(cut, g, max_side=192).convert("L"))) for g in (f - 1, f))
        return _mad(a, b) >= config.TIMING_CHANGE_MAD

    def _event_flag(self, cut: Cut, ev: Event, layers: list[str]) -> Flag:
        rows = cut.timesheet.rows
        s = ev.frame
        changed = [la for la in layers if s - 1 in rows and s in rows and rows[s].get(la) != rows[s - 1].get(la)]
        layer = changed[0] if changed else ""
        if ev.kind == "shift":
            before = rows.get(s - 1, {}).get(layer)
            run = 0
            f = s - 1
            while f in rows and rows[f].get(layer) == before and before is not None:
                run += 1
                f -= 1
            now = run + ev.delta
            name = f"{layer}_{before}" if before else "?"
            how_ja, how_en = ("遅い", "late") if ev.delta > 0 else ("早い", "early")
            return self._flag(
                [s], config.TIMING_CONFIDENCE, "medium",
                f"{name}の長さが、タイムシートでは{run}コマ、納品では{now}コマです（コマ{s}の切り替わりが{abs(ev.delta)}コマ{how_ja}）",
                f"{name} lasts {run} frames on the timesheet but {now} in the delivery (the change at frame {s} comes {abs(ev.delta)} frame(s) {how_en})",
                f"{name}: {run} frames", f"{name}: {now} frames", layer=layer, drawing=before or "")
        if ev.kind == "missing":
            after = rows.get(s, {}).get(layer)
            name = f"{layer}_{after}" if after else "絵"
            return self._flag(
                [s], config.TIMING_MISSING_CONFIDENCE, "medium",
                f"タイムシートではコマ{s}で{name}に切り替わりますが、納品では切り替わっていません",
                f"The timesheet changes to {name} at frame {s} but the delivered picture does not change there",
                f"a change at frame {s}", "no change", layer=layer, drawing=after or "")
        return self._flag(
            [s], config.TIMING_MISSING_CONFIDENCE, "medium",
            f"コマ{s}で納品の絵が切り替わっていますが、タイムシートでは切り替わりません",
            f"The delivered picture changes at frame {s} but the timesheet keeps the same drawings",
            "no change", f"a change at frame {s}")

    @staticmethod
    def _flag(frames: list[int], conf: float, severity: str, ja: str, en: str, expected: str, found: str, layer: str = "", drawing: str = "") -> Flag:
        return Flag(code="TIMING_MISMATCH", layer=layer, drawing=drawing, frames=frames, bbox=None, confidence=conf, severity=severity,  # type: ignore[arg-type]
                    message_ja=ja, message_en=en, expected=expected, found=found)
