"""15.4 ELEMENT_DROP (素材抜け): something present in the picture before and after vanishes in this one."""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.video import align
from animecheck.video.align import Triplet
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.schemas import VideoFlag


class ElementDropCheck(VideoCheck):
    code = "ELEMENT_DROP"
    needs_triplets = True

    def judge(self, tri: Triplet) -> list[VideoFlag]:
        clip = tri.clip
        lab_n, lab_p, lab_q = align.lab_blocks(tri.N), align.lab_blocks(tri.P), align.lab_blocks(tri.Q)
        gray = lambda a: cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)  # noqa: E731
        e_n, e_p, e_q = align.edge_blocks(gray(tri.N)), align.edge_blocks(gray(tri.P)), align.edge_blocks(gray(tri.Q))
        ref = np.minimum(e_p, e_q)
        mask = (
            (align.delta_e(lab_p, lab_q) < config.VIDEO_DROP_AGREE_DE)
            & (ref >= config.VIDEO_DROP_EDGE_MIN)
            & (np.minimum(e_p, e_q) >= config.VIDEO_DROP_EDGE_AGREE * np.maximum(e_p, e_q))  # both neighbours have the element
            & (e_n < config.VIDEO_DROP_EDGE_LEFT * ref)  # and it is gone here
        )
        mask &= tri.valid
        b = config.VIDEO_BLOCK_PX
        return [
            make_flag(clip, self.code, tri.pic.frames, config.VIDEO_DROP_CONFIDENCE, "the element seen before and after", "the element is gone", (x0 * b, y0 * b, x1 * b, y1 * b),
                      detail_ja="前後のコマにある素材が見えません", detail_en="seen in the frames before and after, missing here")
            for x0, y0, x1, y1, _ in align.regions(mask)
        ]
