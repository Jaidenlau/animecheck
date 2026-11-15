"""15.12 VIDEO_SPEC (解像度・フレームレート違い): the clip's resolution or frame rate against the studio's spec.

The spec is ``video.width``, ``video.height`` and ``video.fps`` of the studio_profile.json given to the check (any of the three may be left out; only what is given is compared). Without a
spec there is nothing to compare against and the check says nothing. The frame rate is compared to 0.05%, so a 23.976 stream (24000/1001) matches 23.976 and does not match 24, and 29.97
does not match 30: those are different standards. One flag per property (resolution, frame rate), on the first frame, with no box.
"""

from __future__ import annotations

from animecheck import config
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.clip import Clip
from animecheck.video.schemas import VideoFlag


def _fmt(x: float) -> str:
    return f"{x:.3f}".rstrip("0").rstrip(".")


class VideoSpecCheck(VideoCheck):
    code = "VIDEO_SPEC"

    def run(self, clip: Clip) -> list[VideoFlag]:
        spec = getattr(self.context, "spec", None) or {}
        info = clip.info
        flags: list[VideoFlag] = []
        want_w, want_h = spec.get("width"), spec.get("height")
        if (want_w is not None and int(want_w) != info.width) or (want_h is not None and int(want_h) != info.height):
            exp = f"{int(want_w) if want_w is not None else info.width}x{int(want_h) if want_h is not None else info.height}"
            found = f"{info.width}x{info.height}"
            flags.append(make_flag(clip, self.code, [0], config.VIDEO_SPEC_CONFIDENCE, f"{exp} px", f"{found} px",
                                   detail_ja=f"解像度 {found}、規格は {exp}", detail_en=f"resolution {found}, spec {exp}"))
        want_fps = spec.get("fps")
        if want_fps is not None and abs(info.fps - float(want_fps)) > config.VIDEO_SPEC_FPS_TOLERANCE * float(want_fps):
            flags.append(make_flag(clip, self.code, [0], config.VIDEO_SPEC_CONFIDENCE, f"{_fmt(float(want_fps))} fps", f"{_fmt(info.fps)} fps",
                                   detail_ja=f"フレームレート {_fmt(info.fps)}fps、規格は {_fmt(float(want_fps))}fps",
                                   detail_en=f"frame rate {_fmt(info.fps)} fps, spec {_fmt(float(want_fps))} fps"))
        return flags
