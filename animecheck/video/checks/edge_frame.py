"""15.11 CUT_EDGE_FRAME (カット頭尻の1コマ残り): one frame of another picture left at the very start or end of a cut.

A delivered cut that opens (or closes) with a single frame from the neighbouring cut shows it for 1/24 s: a flash of the wrong picture. The frame is flagged only when it is a clear
picture of its own (not black, not flat: a leader, a fade or a slate is not this), it differs from each of the next three frames by a hard-cut distance, and those three frames are one
steady picture. A fade or dissolve at the edge (the picture changes gradually), two or more odd frames, and a clip too short to tell are left alone. Only the first and the last frame
of the clip are examined: inside an episode, a stray frame at a cut boundary looks like one more frame of the shot before it, which a picture alone cannot tell.
"""

from __future__ import annotations

from animecheck import config
from animecheck.video.checks.base import VideoCheck, make_flag
from animecheck.video.clip import Clip, hist_distance
from animecheck.video.schemas import VideoFlag


class EdgeFrameCheck(VideoCheck):
    code = "CUT_EDGE_FRAME"

    def run(self, clip: Clip) -> list[VideoFlag]:
        n = clip.count
        if n < config.VIDEO_EDGE_MIN_FRAMES:
            return []
        _, std = clip.stats
        flags: list[VideoFlag] = []
        for head in (True, False):
            odd = 0 if head else n - 1
            rest = [1, 2, 3] if head else [n - 2, n - 3, n - 4]
            if min(std[odd], *(std[r] for r in rest)) < config.VIDEO_BLANK_NEIGHBOUR_STD:
                continue  # a black, flat or nearly flat frame is a leader or a fade, not a picture of another cut
            if any(hist_distance(clip.hist[odd], clip.hist[r]) < config.VIDEO_CUT_HIST for r in rest):
                continue  # it looks like the cut itself
            if any(hist_distance(clip.hist[a], clip.hist[b]) >= config.VIDEO_EDGE_REST_SAME for a, b in zip(rest, rest[1:])):
                continue  # the picture after it is not steady: a fade, a dissolve or fast action, not one stray frame
            where_ja, where_en = ("頭", "head") if head else ("尻", "tail")
            flags.append(make_flag(
                clip, self.code, [odd], config.VIDEO_EDGE_CONFIDENCE, "the picture of this cut", f"a different picture on the {where_en} frame",
                detail_ja=f"{where_ja}の1コマ", detail_en=f"{where_en} frame",
            ))
        return flags
