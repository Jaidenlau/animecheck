"""15.4 BLANK_FRAME (空白フレーム): one or two black or flat frames between normal frames of the same content."""

from __future__ import annotations

from animecheck import config
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.clip import Clip, hist_distance
from animecheck.video.schemas import VideoFlag


class BlankFrameCheck(VideoCheck):
    code = "BLANK_FRAME"

    def run(self, clip: Clip) -> list[VideoFlag]:
        mean, std = clip.stats
        blank = std < config.VIDEO_BLANK_STD
        flags: list[VideoFlag] = []
        i = 1
        while i < clip.count - 1:
            if not blank[i]:
                i += 1
                continue
            j = i
            while j + 1 < clip.count and blank[j + 1]:
                j += 1
            before, after = i - 1, j + 1
            if (
                j - i + 1 <= 2 and after < clip.count and std[before] > config.VIDEO_BLANK_NEIGHBOUR_STD and std[after] > config.VIDEO_BLANK_NEIGHBOUR_STD
                and hist_distance(clip.hist[before], clip.hist[after]) < config.VIDEO_CUT_HIST  # the same scene on both sides: a fade between shots is not this
            ):
                black = float(mean[i:j + 1].mean()) < config.VIDEO_BLANK_BLACK_MEAN
                flags.append(make_flag(
                    clip, self.code, list(range(i, j + 1)), config.VIDEO_BLANK_BLACK_CONFIDENCE if black else config.VIDEO_BLANK_FLAT_CONFIDENCE,
                    "a normal picture", "a black frame" if black else "a flat, empty frame",
                    detail_ja="黒" if black else "無地", detail_en="black" if black else "flat colour",
                ))
            i = j + 1
        return flags
