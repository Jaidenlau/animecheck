"""7.8 Flicker check (ちらつき): a part's colour changes for a drawing or two, then changes back.

Regions come from the palette check's region finder. Each is labelled with the palette part and
colour kind it matches (within tolerance); off-palette regions are the palette check's business and
are left out here so one mistake is not flagged twice. Regions are matched between consecutive
drawings by overlap (IoU) after moving the earlier drawing's regions by the figure's shift between
the two drawings (7.7's phase-correlation estimate). Without that, a figure that moves by more than
about half a region's width would not match and the part would simply not be judged. When no shift
can be estimated the raw masks are used: a miss, never a false alarm.
"""

from __future__ import annotations

import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.checks.registration import line_shift
from animecheck.schemas import Cut, Flag

Label = tuple[str, str]  # (part name, kind)


def _iou(a: rg.Region, b: rg.Region, dx: int = 0, dy: int = 0) -> float:
    """Overlap of ``a`` (moved by dx, dy) with ``b``."""
    ax, ay, aw, ah = a.bbox
    ax, ay = ax + dx, ay + dy
    bx, by, bw, bh = b.bbox
    x0, y0, x1, y1 = max(ax, bx), max(ay, by), min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = int((a.mask[y0 - ay : y1 - ay, x0 - ax : x1 - ax] & b.mask[y0 - by : y1 - by, x0 - bx : x1 - bx]).sum())
    return inter / (a.area + b.area - inter)


def _match(prev: list[rg.Region], nxt: list[rg.Region], shift: tuple[int, int] = (0, 0)) -> dict[int, int]:
    """Mutual-best overlap pairs above the IoU threshold: index in prev -> index in nxt.
    ``shift`` is how far the figure moved from the earlier drawing to the later one."""
    if not prev or not nxt:
        return {}
    iou = np.array([[_iou(a, b, *shift) for b in nxt] for a in prev])
    out: dict[int, int] = {}
    for i in range(len(prev)):
        j = int(iou[i].argmax())
        if iou[i, j] > config.FLICKER_MATCH_IOU and int(iou[:, j].argmax()) == i:
            out[i] = j
    return out


def _figure_shift(cut: Cut, layer: str, a: str, b: str) -> tuple[int, int]:
    est = line_shift(cut, layer, a, b)
    return (0, 0) if est is None else (round(est[0]), round(est[1]))


class FlickerCheck(Check):
    code = "FLICKER"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        entries = rg.palette_entries(cut.palette, ("normal", "shadow", "highlight"))
        if not entries:
            return flags
        tol = cut.palette.tolerance_delta_e
        nearest = rg.make_nearest(entries)
        known = rg.make_known_colour(cut.palette, tol)
        for layer in cut.timesheet.layers:
            if cut.is_skipped(layer):
                continue
            seq = self._sequence(cut, layer)
            labelled: list[list[tuple[rg.Region, Label]]] = []
            for d in seq:
                paint, line = rg.load(cut, "paint", layer, d), rg.load(cut, "line", layer, d)
                assert paint is not None
                items = []
                near = rg.line_margin(line) if line is not None else None
                for region in rg.flat_regions(paint, line, near):
                    e, de = nearest(region.color)
                    if de < tol:
                        if rg.is_edge_blend(paint, region, cut.palette.line_color, tol, known):
                            continue  # a 1 to 3 px blend of the colours beside it (soft edge): not a part, so not judged
                        items.append((region, (e.part.name, e.kind)))
                labelled.append(items)
            matches = [
                _match([r for r, _ in a], [r for r, _ in b], _figure_shift(cut, layer, d0, d1))
                for a, b, d0, d1 in zip(labelled, labelled[1:], seq, seq[1:])
            ]
            flags += self._chains(cut, layer, seq, labelled, matches)
        return flags

    @staticmethod
    def _sequence(cut: Cut, layer: str) -> list[str]:
        """Drawings in sheet order, holds collapsed, skipping any with no paint file."""
        seq: list[str] = []
        for f in cut.timesheet.frames:
            d = cut.timesheet.rows[f].get(layer)
            if d is not None and cut.path_for("paint", layer, d) and (not seq or seq[-1] != d):
                seq.append(d)
        return seq

    def _chains(self, cut, layer, seq, labelled, matches) -> list[Flag]:  # type: ignore[no-untyped-def]
        flags: list[Flag] = []
        targets = [set(m.values()) for m in matches]
        for i0, items in enumerate(labelled):
            for r0 in range(len(items)):
                if i0 > 0 and r0 in targets[i0 - 1]:
                    continue  # not a chain start
                chain = [(i0, r0)]
                while chain[-1][0] < len(matches) and chain[-1][1] in matches[chain[-1][0]]:
                    i, r = chain[-1]
                    chain.append((i + 1, matches[i][r]))
                flags += self._analyse(cut, layer, seq, labelled, chain)
        return sorted(flags, key=lambda f: (f.drawing, f.bbox or (0, 0, 0, 0)))

    def _analyse(self, cut, layer, seq, labelled, chain) -> list[Flag]:  # type: ignore[no-untyped-def]
        labels = [labelled[i][r][1] for i, r in chain]
        flags: list[Flag] = []
        s = 1
        while s < len(chain):
            if labels[s] == labels[s - 1]:
                s += 1
                continue
            e = s
            while e + 1 < len(chain) and labels[e + 1] == labels[s]:
                e += 1
            before = labels[s - 1]
            if e + 1 < len(chain):
                if labels[e + 1] == before and e - s + 1 <= config.FLICKER_MAX_RUN:
                    for k in range(s, e + 1):
                        flags.append(self._flag(cut, layer, seq, labelled, chain[k], before, labels[k], back=True))
            elif chain[e][0] == len(seq) - 1 and labels[s] not in labels[:s]:  # a genuinely new colour, not a return
                flags.append(self._flag(cut, layer, seq, labelled, chain[s], before, labels[s], back=False))
            s = e + 1
        return flags

    @staticmethod
    def _flag(cut, layer, seq, labelled, node, was, now, *, back: bool) -> Flag:  # type: ignore[no-untyped-def]
        i, r = node
        drawing, region = seq[i], labelled[i][r][0]
        w, n = "/".join(was), "/".join(now)
        part_ja = next(p.name_ja for p in cut.palette.parts if p.name == now[0])
        if back:
            en, ja = f"{now[0]} changes from {w} to {n} and back", f"{part_ja}の色が {w} → {n} → {w} と変わっています"
        else:
            en = f"{now[0]} changed from {w} to {n} and stayed, possibly intentional"
            ja = f"{part_ja}の色が {w} → {n} に変わったままです。意図的な可能性があります"
        return Flag(
            code="FLICKER", layer=layer, drawing=drawing,
            frames=cut.timesheet.frames_showing(layer, drawing), bbox=region.bbox,
            confidence=config.FLICKER_CONFIDENCE if back else config.FLICKER_STAYED_CONFIDENCE,
            severity="high" if back else "low",
            message_ja=ja, message_en=en, expected=w, found=n,
        )
