"""15.12 VIDEO_SPEC (Step 45): the clip's resolution and frame rate against video.width / height / fps of the studio profile, on tiny hand-made clips (128x96)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from animecheck import config
from animecheck.cli import app
from animecheck.video.checks.spec import VideoSpecCheck
from animecheck.video.clip import Clip
from animecheck.video.context import load_video_spec
from animecheck.video.runner import ALL_VIDEO_CHECKS, check_video, run_checks
from tests.test_video_checks import W, H, _scene, pan, write


@pytest.fixture(scope="module")
def frames() -> list[np.ndarray]:
    return pan(_scene(1), 40)


def profile(tmp_path: Path, **video: object) -> Path:
    p = tmp_path / "studio_profile.json"
    p.write_text(json.dumps({"video": video}), encoding="utf-8")
    return p


def spec_flags(clip_path: Path, prof: Path | None) -> list:  # type: ignore[type-arg]
    with Clip(clip_path) as clip:
        return [f for f in run_checks(clip, (VideoSpecCheck,), profile=prof) if f.code == "VIDEO_SPEC"]


def test_a_clip_that_matches_the_spec_has_no_flags(tmp_path: Path, frames: list[np.ndarray]) -> None:
    clip = write(tmp_path / "a.mp4", frames, fps=24.0)
    assert spec_flags(clip, profile(tmp_path, width=W, height=H, fps=24)) == []


def test_without_a_spec_or_without_a_video_section_nothing_is_said(tmp_path: Path, frames: list[np.ndarray]) -> None:
    clip = write(tmp_path / "a.mp4", frames)
    assert spec_flags(clip, None) == []
    p = tmp_path / "studio_profile.json"
    p.write_text(json.dumps({"canvas": {"width": 1920}}), encoding="utf-8")
    assert spec_flags(clip, p) == []
    p.write_text(json.dumps({"video": {"ignore_boxes": []}}), encoding="utf-8")
    assert spec_flags(clip, p) == []


def test_a_wrong_resolution_is_one_flag_with_both_sizes(tmp_path: Path, frames: list[np.ndarray]) -> None:
    flags = spec_flags(write(tmp_path / "a.mp4", frames), profile(tmp_path, width=1920, height=1080))
    assert len(flags) == 1
    f = flags[0]
    assert (f.frame, f.bbox, f.severity, f.confidence) == (0, None, "high", config.VIDEO_SPEC_CONFIDENCE)
    assert f.expected == "1920x1080 px" and f.found == f"{W}x{H} px" and "1920x1080" in f.message_ja and f"{W}x{H}" in f.message_en


def test_a_wrong_frame_rate_is_a_flag_and_both_wrong_are_two(tmp_path: Path, frames: list[np.ndarray]) -> None:
    clip = write(tmp_path / "a.mp4", frames, fps=24.0)
    flags = spec_flags(clip, profile(tmp_path, fps=30))
    assert [(f.expected, f.found) for f in flags] == [("30 fps", "24 fps")] and "24fps" in flags[0].message_ja
    assert len(spec_flags(clip, profile(tmp_path, width=1920, height=1080, fps=30))) == 2


def test_only_what_the_spec_gives_is_compared(tmp_path: Path, frames: list[np.ndarray]) -> None:
    clip = write(tmp_path / "a.mp4", frames, fps=24.0)
    assert spec_flags(clip, profile(tmp_path, width=W)) == []
    assert len(spec_flags(clip, profile(tmp_path, height=1080))) == 1


def test_24_and_23_976_are_different_standards_and_29_97_is_not_30(tmp_path: Path, frames: list[np.ndarray]) -> None:
    ntsc = write(tmp_path / "ntsc.mp4", frames, fps=24000 / 1001)
    assert spec_flags(ntsc, profile(tmp_path, fps=23.976)) == []
    assert len(spec_flags(ntsc, profile(tmp_path, fps=24))) == 1
    t30 = write(tmp_path / "t.mp4", frames, fps=30000 / 1001)
    assert spec_flags(t30, profile(tmp_path, fps=29.97)) == [] and len(spec_flags(t30, profile(tmp_path, fps=30))) == 1


def test_the_flag_survives_a_fade_at_the_start(tmp_path: Path, frames: list[np.ndarray]) -> None:
    fade = [(frames[i].astype(np.float32) * (i + 1) / 9).astype(np.uint8) if i < 8 else frames[i] for i in range(40)]
    assert len(spec_flags(write(tmp_path / "fade.mp4", fade), profile(tmp_path, width=1920))) == 1


def test_a_value_that_is_not_a_positive_number_is_left_out_and_said(tmp_path: Path) -> None:
    notes: list[str] = []
    p = profile(tmp_path, width="1920", height=-1, fps=True)
    assert load_video_spec(p, notes) == {} and len(notes) == 3 and "video.width" in notes[0]
    assert load_video_spec(profile(tmp_path, width=1920, height=1080, fps=23.976)) == {"width": 1920, "height": 1080, "fps": 23.976}


def test_it_is_registered_and_a_matching_clean_clip_has_no_flags_at_all(tmp_path: Path, frames: list[np.ndarray]) -> None:
    assert VideoSpecCheck in ALL_VIDEO_CHECKS and "VIDEO_SPEC" in config.VIDEO_CODES
    clip = write(tmp_path / "a.mp4", frames, fps=24.0)
    with Clip(clip) as c:
        assert [f for f in run_checks(c, profile=profile(tmp_path, width=W, height=H, fps=24)) if f.confidence >= config.REPORT_MIN_CONFIDENCE] == []


def test_the_report_and_the_command_carry_it(tmp_path: Path, frames: list[np.ndarray]) -> None:
    clip = write(tmp_path / "a.mp4", frames, fps=24.0)
    prof = profile(tmp_path, width=1920, height=1080, fps=24)
    report = check_video(clip, tmp_path / "rep", profile=prof)
    assert [f.code for f in report.flags if f.code == "VIDEO_SPEC"] == ["VIDEO_SPEC"]
    res = CliRunner().invoke(app, ["check-video", str(clip), "--out", str(tmp_path / "rep2"), "--profile", str(prof)])
    assert res.exit_code == 0 and "problem" in res.output, res.output


def test_the_words_exist_in_every_language() -> None:
    from animecheck import i18n

    for lang in ("ja", "en", "zh", "ko", "vi"):
        assert i18n.label("VIDEO_SPEC", lang) != "VIDEO_SPEC" and i18n.what("VIDEO_SPEC", lang)
    assert config.VIDEO_CODE_LABELS["ja"]["VIDEO_SPEC"] == "解像度・フレームレート違い"
    assert set(config.VIDEO_CODES) == set(config.VIDEO_CODE_LABELS["ja"]) == set(config.VIDEO_CODE_LABELS["en"]) == set(config.VIDEO_CODE_MESSAGES["ja"]) == set(config.VIDEO_SEVERITY)
