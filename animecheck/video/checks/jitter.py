"""15.4 JITTER (ガタつき): a region jumps out of place for one picture and returns.

In steady motion the flow from n to the previous picture and the flow to the next one point opposite ways (they cancel). A picture
that is out of place has both pointing the same way, and the neighbours agree with each other about where the content really is.
"""

from __future__ import annotations

import cv2
import numpy as np

from animecheck import config
from animecheck.video import align
from animecheck.video.align import Triplet
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.schemas import VideoFlag


def _block_median(fl: np.ndarray, b: int) -> np.ndarray:
    h, w = fl.shape[:2]
    gh, gw = h // b, w // b
    return np.median(fl[: gh * b, : gw * b].reshape(gh, b, gw, b, 2).transpose(0, 2, 1, 3, 4).reshape(gh, gw, b * b, 2), axis=2)


class JitterCheck(VideoCheck):
    code = "JITTER"
    needs_triplets = True

    def judge(self, tri: Triplet) -> list[VideoFlag]:
        clip = tri.clip
        b = config.VIDEO_BLOCK_PX
        fp, fq = _block_median(tri.flow_p, b), _block_median(tri.flow_q, b)
        total = np.hypot(*(fp + fq).transpose(2, 0, 1))
        gap = np.hypot(*(fp - fq).transpose(2, 0, 1))
        textured = align.texture_blocks(clip.gray(tri.n)) >= config.VIDEO_JITTER_TEXTURE
        gn = clip.gray(tri.n).astype(np.float32)
        gp, gq = cv2.cvtColor(tri.P, cv2.COLOR_BGR2GRAY).astype(np.float32), cv2.cvtColor(tri.Q, cv2.COLOR_BGR2GRAY).astype(np.float32)
        res = np.maximum(align.blocks(np.abs(gn - gp)), align.blocks(np.abs(gn - gq)))
        matched = res < config.VIDEO_JITTER_RESIDUAL
        moved = textured & (total >= config.VIDEO_JITTER_SUM_PX) & (gap < config.VIDEO_JITTER_AGREE * total)
        moved &= tri.valid
        mask = moved & matched
        # the same content moved reads close to zero; a redrawn pose or a moving character does not (SPEC 15.4): anything less solid is capped
        solid = bool(mask.any()) and float(np.percentile(res[mask], 10)) < config.VIDEO_JITTER_SOLID
        fast = tri.global_motion > config.VIDEO_JITTER_MAX_GLOBAL_PX or not solid
        flags = []
        found = align.regions(mask)
        if found and int(moved.sum()) >= config.VIDEO_JITTER_WHOLE_SHARE * max(1, int(textured.sum())):  # most of what can be tracked moved: the frame jumped
            move = float(np.median(total[moved])) / 2.0 * clip.scale
            return [make_flag(clip, self.code, tri.pic.frames, min(config.VIDEO_JITTER_WHOLE_FRAME_CONFIDENCE, config.VIDEO_EFFECT_CAP) if fast else config.VIDEO_JITTER_WHOLE_FRAME_CONFIDENCE, "the position the frames before and after agree on",
                              f"the whole frame is out of place by about {move:.0f} px", None, detail_ja=f"約{move:.0f}px位置がずれています・画面全体",
                              detail_en=f"about {move:.0f} px out of place, whole frame")]
        for x0, y0, x1, y1, blocks_ in found:
            whole = False
            cell = np.s_[y0:y1, x0:x1]
            move = float(np.median(total[cell][mask[cell]])) / 2.0 * clip.scale
            flags.append(make_flag(
                clip, self.code, tri.pic.frames, min(config.VIDEO_JITTER_CONFIDENCE, config.VIDEO_EFFECT_CAP) if fast else config.VIDEO_JITTER_CONFIDENCE,
                "the position the frames before and after agree on", f"out of place by about {move:.0f} px", None if whole else (x0 * b, y0 * b, x1 * b, y1 * b),
                detail_ja=f"約{move:.0f}px位置がずれています" + ("・画面全体" if whole else ""), detail_en=f"about {move:.0f} px out of place" + (", whole frame" if whole else ""),
            ))
        return flags
