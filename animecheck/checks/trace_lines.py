"""7.9 Trace line check (色トレス残り): coloured guide lines left on the line layer."""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.checks import _regions as rg
from animecheck.checks.base import Check
from animecheck.schemas import Cut, Flag

# Not implemented: SPEC 7.9 also says colours the palette lists as intentional coloured outlines
# (色トレス線) are excluded. Palette has no field for that yet, so every trace colour is judged.


class TraceLinesCheck(Check):
    code = "TRACE_LEFT"

    def run(self, cut: Cut) -> list[Flag]:
        names = list(cut.palette.trace_colors)
        if not names:
            return []
        refs = [cut.palette.trace_colors[n] for n in names]
        flags: list[Flag] = []
        for layer, drawing in rg.iter_drawings(cut, "line"):
            img = rg.load(cut, "line", layer, drawing)
            assert img is not None
            solid = img[..., 3] > config.LINE_ALPHA_MIN
            rgb = img[..., :3].astype(np.int32)
            key = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
            uniq = np.unique(key[solid])
            if uniq.size == 0:
                continue
            colors = [(int(k >> 16), int((k >> 8) & 255), int(k & 255)) for k in uniq]
            de = rg.delta_e_matrix(colors, refs)
            near = de.min(axis=1) <= config.TRACE_DELTA_E
            if not near.any():
                continue
            trace = solid & np.isin(key, uniq[near])
            n, labels, stats, _ = cv2.connectedComponentsWithStats(trace.astype(np.uint8), connectivity=8)
            frames = cut.timesheet.frames_showing(layer, drawing)
            for i in range(1, n):
                x, y, w, h, area = (int(v) for v in stats[i])
                if area <= config.TRACE_MIN_PX:
                    continue
                px = img[labels == i][0, :3]
                name = names[int(rg.delta_e_matrix([(int(px[0]), int(px[1]), int(px[2]))], refs).argmin())]
                flags.append(
                    Flag(
                        code="TRACE_LEFT", layer=layer, drawing=drawing, frames=frames, bbox=(x, y, w, h),
                        confidence=config.TRACE_CONFIDENCE, severity="medium",
                        message_ja=f"色トレス線（{name}）が線レイヤーに残っています（{area}px）",
                        message_en=f"Leftover {name} trace line on the line layer ({area} px)",
                        expected="line colour only on the line layer",
                        found=f"{name} trace colour RGB({int(px[0])}, {int(px[1])}, {int(px[2])}), {area} px",
                    )
                )
        return flags
