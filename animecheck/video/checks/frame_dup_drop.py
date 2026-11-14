"""15.4 FRAME_DUP_DROP (コマ重複・コマ落ち): a picture held for a different number of frames than the rest of its shot, or a skipped step.

The evidence is the shot's own cadence (SPEC 15.5): the most common hold length, judged only when it covers at least 95% of the shot's
interior pictures (mixed timing is normal in TV anime). A picture held one frame too long is a duplicate, one frame too short a dropped
frame. Longer holds are deliberate (a held explosion, a title card, a logo) and are never flagged. A skipped step needs a steady
neighbourhood: eased motion and fly-throughs change their steps smoothly and fail that test.
"""

from __future__ import annotations

import numpy as np

from animecheck import config
from animecheck.video import align
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.clip import Clip
from animecheck.video.context import build_context
from animecheck.video.schemas import Shot, VideoFlag


class FrameDupDropCheck(VideoCheck):
    code = "FRAME_DUP_DROP"

    def run(self, clip: Clip) -> list[VideoFlag]:
        ctx = self.context or build_context(clip)
        flags: list[VideoFlag] = []
        for shot in clip.shots:
            pics = clip.pictures(shot)
            cad = ctx.cadence(clip, shot, pics)
            if cad is None or cad.interior < config.VIDEO_CADENCE_MIN_PICTURES or cad.irregular > max(1, int((1 - config.VIDEO_CADENCE_COVER) * cad.interior)):
                continue
            mode = cad.mode
            if mode >= config.VIDEO_DELIBERATE_HOLD:
                continue  # the whole shot is a hold
            lengths = [ctx.length(p) for p in pics]
            for k in range(1, len(pics) - 1):
                L = lengths[k]
                if L == mode or L >= config.VIDEO_DELIBERATE_HOLD or L >= mode + 2 or any(f in ctx.pulldown for f in pics[k].frames[:1]) and L == mode:
                    continue  # regular, or a deliberate hold
                if lengths[k - 1] != mode and k - 1 != 0 or lengths[k + 1] != mode and k + 1 != len(pics) - 1:
                    continue  # not isolated
                longer = L > mode
                if not longer and mode < 2:
                    continue
                if mode == 1 and not _steady_around(clip, pics[k]):
                    continue  # a pose held for a frame looks the same as a duplicate; only steady motion with a stall is evidence
                flags.append(make_flag(
                    clip, self.code, pics[k].frames, config.VIDEO_CADENCE_CONFIDENCE, f"held for {mode} frame(s), like the rest of the shot", f"held for {L} frame(s)",
                    detail_ja=f"このショットは{mode}コマ打ち（{cad.coverage:.0%}が同じ）。{L}コマ続いています（{'重複' if longer else 'コマ落ち'}）",
                    detail_en=f"this shot is on {_name(mode)} ({cad.coverage:.0%} of its pictures); held {L} ({'duplicate' if longer else 'dropped frame'})",
                ))
            if mode == 1:
                flags += self._skips(clip, shot)
        return sorted(flags, key=lambda f: f.frame)

    @staticmethod
    def _skips(clip: Clip, shot: Shot) -> list[VideoFlag]:
        """On ones with steady motion, a step twice as long as the steady steps around it is a skipped frame (SPEC 15.5)."""
        steps = []
        for i in range(shot.start, shot.end):
            fl = align.flow(clip, i, i + 1)
            tex = align.texture_blocks(clip.gray(i)) >= config.VIDEO_JITTER_TEXTURE
            mag = align.blocks(np.hypot(fl[..., 0], fl[..., 1]))
            steps.append(float(np.median(mag[tex])) if tex.sum() >= 0.2 * tex.size else 0.0)
        lo, hi = config.VIDEO_SKIP_RATIO
        out = []
        for k in range(3, len(steps) - 3):
            around = np.array(steps[k - 3 : k] + steps[k + 1 : k + 4])
            med = float(np.median(around))
            if med < config.VIDEO_SKIP_MIN_STEP_PX or float(around.min()) < config.VIDEO_SKIP_MIN_STEP_PX:
                continue
            if float(around.std() / around.mean()) > config.VIDEO_SKIP_STEADY_CV:
                continue  # the steps around it change: eased or accelerating motion, not a steady one with a gap
            ratio = steps[k] / med
            if lo <= ratio <= hi:
                frame = shot.start + k + 1
                out.append(make_flag(clip, "FRAME_DUP_DROP", [frame], config.VIDEO_SKIP_CONFIDENCE, "a step like the steady ones around it", f"the step is {ratio:.1f} times longer",
                                     detail_ja="一定の動きの中で、この動きだけ約2倍：コマ落ちの可能性", detail_en="movement twice the steady steps around it: a skipped frame"))
        return out


def _step(clip: Clip, i: int) -> float:
    fl = align.flow(clip, i, i + 1)
    tex = align.texture_blocks(clip.gray(i)) >= config.VIDEO_JITTER_TEXTURE
    mag = align.blocks(np.hypot(fl[..., 0], fl[..., 1]))
    return float(np.median(mag[tex])) if tex.sum() >= 0.2 * tex.size else 0.0


def _steady_around(clip: Clip, pic) -> bool:  # type: ignore[no-untyped-def]
    """Three steps before and three after a held picture are steady (small spread, none tiny): the motion was going on and stalled."""
    a, b = pic.first, pic.last
    if a < 4 or b + 4 >= clip.count:
        return False
    s = np.array([_step(clip, i) for i in (a - 3, a - 2, a - 1, b, b + 1, b + 2)])
    return bool(s.min() >= config.VIDEO_SKIP_MIN_STEP_PX and s.std() / s.mean() <= config.VIDEO_SKIP_STEADY_CV)


def _name(mode: int) -> str:
    return {1: "ones", 2: "twos", 3: "threes"}.get(mode, f"{mode}s")
