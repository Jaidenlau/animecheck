"""15.4 FRAME_DUP_DROP (コマ重複・コマ落ち): a picture held for a different number of frames than the rest of its shot, or a skipped step.

The shot's cadence is the most common hold length (1 = on ones, 2 = on twos, ...). A shot is judged only when one hold length covers at
least 80% of its pictures (a shot on mixed timing is left alone). The first and last picture of a shot are cut by the shot's edge and
are not judged.
"""

from __future__ import annotations

from collections import Counter

import numpy as np

from animecheck import config
from animecheck.video import align
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.clip import Clip
from animecheck.video.schemas import Shot, VideoFlag


class FrameDupDropCheck(VideoCheck):
    code = "FRAME_DUP_DROP"

    def run(self, clip: Clip) -> list[VideoFlag]:
        flags: list[VideoFlag] = []
        for shot in clip.shots:
            pics = clip.pictures(shot)
            inner = pics[1:-1]
            if len(inner) < config.VIDEO_CADENCE_MIN_PICTURES:
                continue
            lengths = [len(p.frames) for p in pics]
            mode, count = Counter(lengths[1:-1]).most_common(1)[0]
            if count < config.VIDEO_CADENCE_COVER * len(inner):
                continue
            for k in range(1, len(pics) - 1):
                if lengths[k] == mode or lengths[k - 1] != mode and k - 1 != 0 or lengths[k + 1] != mode and k + 1 != len(pics) - 1:
                    continue  # regular, or surrounded by other irregular holds: not an isolated oddity
                longer = lengths[k] > mode
                flags.append(make_flag(
                    clip, self.code, pics[k].frames, config.VIDEO_CADENCE_CONFIDENCE, f"held for {mode} frame(s), like the rest of the shot", f"held for {lengths[k]} frame(s)",
                    detail_ja=f"このショットは{mode}コマ打ち。{lengths[k]}コマ続いています（{'重複' if longer else 'コマ落ち'}）",
                    detail_en=f"this shot is on {'ones' if mode == 1 else 'twos' if mode == 2 else 'threes' if mode == 3 else f'{mode}s'}; held {lengths[k]} ({'duplicate' if longer else 'dropped frame'})",
                ))
            if mode == 1 and len(pics) >= 12:
                flags += self._skips(clip, shot)
        return sorted(flags, key=lambda f: f.frame)

    @staticmethod
    def _skips(clip: Clip, shot: Shot) -> list[VideoFlag]:
        """On ones with a steady camera move, a step twice as long as both its neighbours is a skipped frame."""
        steps = []
        for i in range(shot.start, shot.end):
            fl = align.flow(clip, i, i + 1)
            tex = align.texture_blocks(clip.gray(i)) >= config.VIDEO_JITTER_TEXTURE
            mag = align.blocks(np.hypot(fl[..., 0], fl[..., 1]))
            steps.append(float(np.median(mag[tex])) if tex.sum() >= 0.2 * tex.size else 0.0)
        lo, hi = config.VIDEO_SKIP_RATIO
        out = []
        for k in range(1, len(steps) - 1):
            a, s, b = steps[k - 1], steps[k], steps[k + 1]
            if a < config.VIDEO_SKIP_MIN_STEP_PX or b < config.VIDEO_SKIP_MIN_STEP_PX or abs(a - b) > 0.25 * max(a, b):
                continue
            if lo <= s / ((a + b) / 2) <= hi:
                frame = shot.start + k + 1
                out.append(make_flag(clip, "FRAME_DUP_DROP", [frame], config.VIDEO_SKIP_CONFIDENCE, "a step like the ones around it", f"the step is {s / ((a + b) / 2):.1f} times longer",
                                     detail_ja="動きが前後の約2倍：コマ落ちの可能性", detail_en="movement twice the steps around it: a skipped frame"))
        return out
