"""15.4 COLOR_POP (色パカ): a region's colour changes for one picture and returns, while its edges stay."""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.video import align
from animecheck.video.align import Triplet
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.schemas import VideoFlag


class ColorPopCheck(VideoCheck):
    code = "COLOR_POP"
    needs_triplets = True

    def judge(self, tri: Triplet) -> list[VideoFlag]:
        clip = tri.clip
        lab_n, lab_p, lab_q = align.lab_blocks(tri.N), align.lab_blocks(tri.P), align.lab_blocks(tri.Q)
        d_np, d_nq, d_pq = align.delta_e(lab_n, lab_p), align.delta_e(lab_n, lab_q), align.delta_e(lab_p, lab_q)
        gray = lambda a: cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)  # noqa: E731
        e_n, e_p, e_q = align.edge_blocks(gray(tri.N)), align.edge_blocks(gray(tri.P)), align.edge_blocks(gray(tri.Q))
        mask = (d_np > config.VIDEO_POP_DE) & (d_nq > config.VIDEO_POP_DE) & (d_pq < config.VIDEO_POP_NEIGHBOUR_DE)
        mask &= tri.valid
        flags = []
        b = config.VIDEO_BLOCK_PX
        for x0, y0, x1, y1, blocks_ in align.regions(mask):
            whole = blocks_ >= config.VIDEO_POP_WHOLE_FRAME_SHARE * mask.size
            cell = np.s_[y0:y1, x0:x1]
            ref_edge = float(np.maximum(e_p, e_q)[cell][mask[cell]].mean())
            if not config.VIDEO_POP_EDGE_RATIO[0] <= float(e_n[cell][mask[cell]].mean()) / max(ref_edge, 1e-3) <= config.VIDEO_POP_EDGE_RATIO[1] and ref_edge > 0.03:
                continue  # the region's structure changed (an element appeared or went): not a colour change on the same drawing
            shift = float(np.median(np.minimum(d_np[cell], d_nq[cell])[mask[cell]]))
            d_l = np.abs(lab_n[..., 0] - (lab_p[..., 0] + lab_q[..., 0]) / 2)[cell][mask[cell]]
            signed = (lab_n[..., 0] - (lab_p[..., 0] + lab_q[..., 0]) / 2)[cell][mask[cell]]
            chroma = lambda lab: np.hypot(lab[..., 1], lab[..., 2])[cell][mask[cell]]  # noqa: E731
            chroma_gain = float(np.median(chroma(lab_n) - (chroma(lab_p) + chroma(lab_q)) / 2))
            light = ((shift < config.VIDEO_GLOW_MAX_DE and float(np.median(d_l)) / max(shift, 1e-6) >= config.VIDEO_EFFECT_LIGHT_SHARE)  # mostly a change of brightness: a glow or flare
                     or (shift < config.VIDEO_GLOW_MAX_DE and float(np.median(signed)) >= config.VIDEO_BRIGHTEN and float(np.median(((lab_p[..., 0] + lab_q[..., 0]) / 2)[cell][mask[cell]])) < config.VIDEO_DARK_L
                         and chroma_gain >= config.VIDEO_GLOW_CHROMA)  # or light and colour added in the dark: a glow, flare or sparkle
                     or tri.global_motion > config.VIDEO_COLOR_MAX_GLOBAL_PX)  # or the picture moves too fast for the neighbours to line up
            conf = config.VIDEO_POP_WHOLE_FRAME_CONFIDENCE if whole else config.VIDEO_POP_CONFIDENCE
            if light:
                conf = min(conf, config.VIDEO_EFFECT_CAP)
            flags.append(make_flag(
                clip, self.code, tri.pic.frames, conf,
                "the colour of the frames before and after", f"colour differs by about {shift:.0f} ΔE", None if whole else (x0 * b, y0 * b, x1 * b, y1 * b),
                detail_ja=f"前後と約{shift:.0f}ΔE違い" + ("・画面全体" if whole else "") + ("・光の演出または速い動きの可能性" if light else ""),
                detail_en=f"about {shift:.0f} ΔE from both neighbours" + (", whole frame" if whole else "") + (", brightening or fast motion: possibly a glow or flare" if light else ""),
            ))
        return flags
