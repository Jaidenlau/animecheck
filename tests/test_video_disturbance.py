"""Step 37: a finding whose rest-of-frame is disturbed is an effect, below the display line (SPEC 15.4); a calm rest of the frame keeps it."""

from __future__ import annotations

from animecheck import config
from animecheck.video.runner import _calm
from animecheck.video.schemas import VideoFlag


class _Tri:
    def __init__(self, value: float) -> None:
        self.value = value

    def disturbance(self, box: tuple[int, int, int, int]) -> float:
        return self.value


def _flag(code: str = "COLOR_POP", conf: float = 0.8, bbox: tuple[int, int, int, int] | None = (10, 10, 50, 50)) -> VideoFlag:
    return VideoFlag(code=code, frame=5, frames=[5], time="00:00:00:05", shot=1, bbox=bbox, confidence=conf, severity="high",  # type: ignore[arg-type]
                     message_ja="a", message_en="a", expected="x", found="y")


def test_calm_rest_of_frame_keeps_the_flag() -> None:
    f = _flag()
    assert _calm(f, _Tri(config.VIDEO_DISTURBANCE_MAX - 1)) is f  # type: ignore[arg-type]


def test_disturbed_rest_of_frame_is_capped_below_display() -> None:
    for code in config.VIDEO_DISTURBANCE_CODES:
        out = _calm(_flag(code), _Tri(config.VIDEO_DISTURBANCE_MAX + 5))  # type: ignore[arg-type]
        assert out.confidence <= config.VIDEO_EFFECT_CAP < config.REPORT_MIN_CONFIDENCE
        assert out.severity == "low" and "演出" in out.message_ja


def test_other_codes_whole_frame_and_low_flags_are_untouched() -> None:
    hot = _Tri(99.0)
    for f in (_flag("BLANK_FRAME"), _flag(bbox=None), _flag(conf=0.4)):
        assert _calm(f, hot) is f  # type: ignore[arg-type]
