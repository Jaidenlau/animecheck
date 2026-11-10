"""7.2 Missed paint check (塗り残し): enclosed areas with no paint."""

from __future__ import annotations

import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag

_LAYERS = ("paint", "shadow", "highlight")


class MissedPaintCheck(Check):
    code = "MISSED_PAINT"

    def run(self, cut: Cut) -> list[Flag]:
        flags: list[Flag] = []
        for layer, drawing in rg.iter_drawings(cut, "line"):
            paint = rg.load(cut, "paint", layer, drawing)
            if paint is None:  # a missing paint file is the frame-order check's finding
                continue
            line = rg.load(cut, "line", layer, drawing)
            assert line is not None
            covered = np.zeros(line.shape[:2], dtype=bool)
            for kind in _LAYERS:
                img = rg.load(cut, kind, layer, drawing)
                if img is not None:
                    covered |= img[..., 3] >= config.MISSED_PAINTED_ALPHA_MIN
            enclosed = rg.enclosed_areas(line)
            frames = cut.timesheet.frames_showing(layer, drawing)
            for area_id in enclosed.ids:
                area = enclosed.areas[area_id]
                if area <= config.MISSED_MIN_AREA_PX:
                    continue
                inside = enclosed.labels == area_id
                bare = inside & ~covered
                n_bare = int(bare.sum())
                if n_bare / area <= config.MISSED_MIN_FRACTION:
                    continue
                ys, xs = np.nonzero(bare)
                x, y = int(xs.min()), int(ys.min())
                bbox = (x, y, int(xs.max()) - x + 1, int(ys.max()) - y + 1)
                full = n_bare == area
                flags.append(
                    Flag(
                        code="MISSED_PAINT",
                        layer=layer,
                        drawing=drawing,
                        frames=frames,
                        bbox=bbox,
                        confidence=config.MISSED_FULL_CONFIDENCE if full else config.MISSED_PARTIAL_CONFIDENCE,
                        severity="high" if n_bare > config.MISSED_HIGH_SEVERITY_PX else "low",
                        message_ja=f"線で囲まれた領域が{'全く' if full else '一部'}塗られていません（{n_bare}px）",
                        message_en=f"Enclosed area is {'completely' if full else 'partly'} unpainted ({n_bare} px)",
                        expected="painted with a colour from the colour model",
                        found=f"{n_bare} of {area} px unpainted",
                    )
                )
        return flags
