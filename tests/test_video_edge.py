"""15.11 CUT_EDGE_FRAME (Step 44): one stray frame at the head or tail of a cut, on tiny hand-made clips (128x96). Precision first: leaders, fades, dissolves and two odd frames are left alone."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from animecheck import config
from animecheck.video.checks.edge_frame import EdgeFrameCheck
from animecheck.video.clip import Clip
from animecheck.video.runner import ALL_VIDEO_CHECKS, run_checks
from tests.test_video_checks import _scene, flags_of, pan, write


@pytest.fixture(scope="module")
def cut_a() -> list[np.ndarray]:
    return pan(_scene(1), 40)


@pytest.fixture(scope="module")
def cut_b() -> list[np.ndarray]:
    return pan(_scene(2, base=200), 40)  # another picture altogether: the neighbouring cut


def codes(path: Path) -> list[tuple[int, str, float]]:
    return [(f.frame, f.code, f.confidence) for f in flags_of(path, EdgeFrameCheck)]


def test_a_clean_cut_has_no_edge_flags(tmp_path: Path, cut_a: list[np.ndarray]) -> None:
    assert codes(write(tmp_path / "a.mp4", cut_a)) == []


def test_one_frame_of_the_next_cut_at_the_head_is_found(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    flags = flags_of(write(tmp_path / "h.mp4", [cut_b[0]] + cut_a[1:]), EdgeFrameCheck)
    assert [(f.frame, f.code, f.confidence, f.severity) for f in flags] == [(0, "CUT_EDGE_FRAME", config.VIDEO_EDGE_CONFIDENCE, "high")]
    f = flags[0]
    assert f.bbox is None and f.time == "00:00:00:00" and "頭" in f.message_ja and "head" in f.message_en and "頭尻の1コマ残り" in config.VIDEO_CODE_LABELS["ja"]["CUT_EDGE_FRAME"]


def test_one_frame_of_the_previous_cut_at_the_tail_is_found(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    flags = flags_of(write(tmp_path / "t.mp4", cut_a[:-1] + [cut_b[3]]), EdgeFrameCheck)
    assert [(f.frame, f.code) for f in flags] == [(39, "CUT_EDGE_FRAME")] and "尻" in flags[0].message_ja and "tail" in flags[0].message_en


def test_both_ends_are_two_flags(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    assert [(f, c) for f, c, _ in codes(write(tmp_path / "x.mp4", [cut_b[0]] + cut_a[1:-1] + [cut_b[5]]))] == [(0, "CUT_EDGE_FRAME"), (39, "CUT_EDGE_FRAME")]


def test_two_odd_frames_are_not_one_stray_frame(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    assert codes(write(tmp_path / "two.mp4", [cut_b[0], cut_b[1]] + cut_a[2:])) == []


def test_a_black_leader_and_a_flat_frame_are_not_a_stray_picture(tmp_path: Path, cut_a: list[np.ndarray]) -> None:
    assert codes(write(tmp_path / "black.mp4", [np.zeros_like(cut_a[0])] + cut_a[1:])) == []
    assert codes(write(tmp_path / "flat.mp4", cut_a[:-1] + [np.full_like(cut_a[0], 230)])) == []


def test_a_fade_in_and_a_dissolve_are_not_a_stray_frame(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    fade = [(cut_a[i].astype(np.float32) * (i + 1) / 7).astype(np.uint8) if i < 6 else cut_a[i] for i in range(40)]
    assert codes(write(tmp_path / "fade.mp4", fade)) == []
    dissolve = [cv2.addWeighted(cut_b[i], 1 - i / 9, cut_a[i], i / 9, 0) if i < 9 else cut_a[i] for i in range(40)]
    assert codes(write(tmp_path / "dissolve.mp4", dissolve)) == []


def test_an_odd_frame_in_the_middle_is_not_this_checks_business(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    frames = list(cut_a)
    frames[20] = cut_b[0]
    assert codes(write(tmp_path / "mid.mp4", frames)) == []


def test_two_cuts_in_one_file_have_no_edge_flag_at_their_join(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    assert codes(write(tmp_path / "join.mp4", cut_a + cut_b)) == []


def test_a_clip_too_short_to_tell_is_left_alone(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    assert codes(write(tmp_path / "short.mp4", [cut_b[0]] + cut_a[1 : config.VIDEO_EDGE_MIN_FRAMES - 1])) == []


def test_the_whole_run_reports_it_and_the_check_is_registered(tmp_path: Path, cut_a: list[np.ndarray], cut_b: list[np.ndarray]) -> None:
    assert EdgeFrameCheck in ALL_VIDEO_CHECKS and "CUT_EDGE_FRAME" in config.VIDEO_CODES
    with Clip(write(tmp_path / "run.mp4", [cut_b[0]] + cut_a[1:])) as clip:
        flags = run_checks(clip)
    assert [f.code for f in flags if f.code == "CUT_EDGE_FRAME"] == ["CUT_EDGE_FRAME"]
    with Clip(write(tmp_path / "clean.mp4", cut_a)) as clip:
        assert [f for f in run_checks(clip) if f.confidence >= config.REPORT_MIN_CONFIDENCE] == []


def test_the_words_exist_in_every_language() -> None:
    from animecheck import i18n

    for lang in ("ja", "en", "zh", "ko", "vi"):
        assert i18n.label("CUT_EDGE_FRAME", lang) != "CUT_EDGE_FRAME" and i18n.what("CUT_EDGE_FRAME", lang)
    assert set(config.VIDEO_CODES) == set(config.VIDEO_CODE_LABELS["ja"]) == set(config.VIDEO_CODE_LABELS["en"]) == set(config.VIDEO_CODE_MESSAGES["ja"]) == set(config.VIDEO_SEVERITY)
