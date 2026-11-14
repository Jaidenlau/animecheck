"""SPEC 15: video checks on tiny hand-made clips (128x96, written with OpenCV), plus a tiny synthetic clip for the clean test."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from animecheck import config
from animecheck.video.checks.blank_frame import BlankFrameCheck
from animecheck.video.checks.color_pop import ColorPopCheck
from animecheck.video.checks.element_drop import ElementDropCheck
from animecheck.video.checks.frame_dup_drop import FrameDupDropCheck
from animecheck.video.checks.jitter import JitterCheck
from animecheck.video.clip import Clip, VideoError, detect_shots
from animecheck.video.runner import check_video, run_checks
from animecheck.video.timecode import timecode

W, H = 128, 96


def _scene(seed: int, w: int = W + 160, h: int = H + 40, base: int = 110) -> np.ndarray:
    """A textured colour scene (BGR), larger than the frame so a camera can move over it."""
    rng = np.random.default_rng(seed)
    noise = sum(cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), sigma) * amp for sigma, amp in ((1.2, 55), (6.0, 150), (14.0, 300)))  # several scales, like a real picture
    img = np.dstack([base + noise + 30 * np.sin(np.linspace(0, 4, w))[None, :] * k for k in (1, -1, 0.5)])
    for _ in range(30):  # blocks with edges
        x, y, bw, bh = int(rng.integers(0, w - 24)), int(rng.integers(0, h - 24)), int(rng.integers(14, 34)), int(rng.integers(14, 34))
        img[y : y + bh, x : x + bw] = rng.integers(30, 230, 3)
    return np.clip(img, 0, 255).astype(np.uint8)


def pan(scene: np.ndarray, n: int, speed: float = 1.5, start: int = 0) -> list[np.ndarray]:
    out = []
    for i in range(n):
        x = int(round(10 + speed * (start + i)))
        out.append(scene[20 : 20 + H, x : x + W].copy())
    return out


def write(path: Path, frames: list[np.ndarray], fps: float = 24.0) -> Path:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (frames[0].shape[1], frames[0].shape[0]))
    assert w.isOpened()
    for f in frames:
        w.write(f)
    w.release()
    return path


def still(scene: np.ndarray, n: int) -> list[np.ndarray]:
    return [scene[20 : 20 + H, 20 : 20 + W].copy() for _ in range(n)]


def on_twos(scene: np.ndarray, pictures: int, hold: int = 2) -> list[np.ndarray]:
    """A still camera and a 'drawing' (a bright block) that changes place every ``hold`` frames."""
    frames = []
    for k in range(pictures):
        f = scene[20 : 20 + H, 20 : 20 + W].copy()
        x, y = 20 + (k * 11) % 70, 20 + (k * 7) % 40
        f[y : y + 22, x : x + 18] = (40 + (k * 37) % 180, 200, 60 + (k * 53) % 150)
        frames += [f] * hold
    return frames


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> list[np.ndarray]:
    """Frames 0 to 47 of a small rendered synthetic clip (a character over a panning background, shot on ones): content a flow can follow."""
    from animecheck.video.clips import make_clip

    path = make_clip(tmp_path_factory.mktemp("base") / "base.mp4", seed=5, shots=1, seconds_per_shot=2.0, size=(320, 180), cadences=(1,))
    cap = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    return frames


def flags_of(path: Path, check) -> list:  # type: ignore[no-untyped-def]
    with Clip(path) as clip:
        return check().run(clip)


# -- reading, timecodes, shots ------------------------------------------------------------------------------
def test_timecode_uses_the_rounded_frame_rate() -> None:
    assert timecode(0, 24) == "00:00:00:00" and timecode(25, 24) == "00:00:01:01" and timecode(24 * 3661 + 5, 24) == "01:01:01:05"
    assert timecode(30, 29.97) == "00:00:01:00" and timecode(24, 23.976) == "00:00:01:00"


def test_a_missing_file_a_garbage_file_and_a_too_short_clip_are_refused_in_both_languages(tmp_path: Path) -> None:
    with pytest.raises(VideoError, match="見つかりません.*not found"):
        Clip(tmp_path / "nope.mp4")
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(VideoError, match="開けません.*Cannot open"):
        Clip(bad)
    short = write(tmp_path / "short.mp4", still(_scene(1), 2))
    with pytest.raises(VideoError, match="短すぎます.*too short"):
        Clip(short)


def test_two_scenes_make_two_shots_with_timecodes(tmp_path: Path) -> None:
    p = write(tmp_path / "two.mp4", pan(_scene(1), 30) + pan(_scene(2, base=200), 30))
    with Clip(p) as clip:
        assert [(s.start, s.end) for s in clip.shots] == [(0, 29), (30, 59)]
        assert clip.shots[1].start_tc == "00:00:01:06" and clip.info.fps == 24 and clip.info.frame_count == 60


def test_one_odd_frame_is_not_a_cut(tmp_path: Path) -> None:
    frames = pan(_scene(1), 40)
    frames[20] = np.full_like(frames[20], 250)
    with Clip(write(tmp_path / "odd.mp4", frames)) as clip:
        assert len(clip.shots) == 1


def test_tiny_shots_are_merged_and_detect_shots_keeps_one_shot_for_flat_history() -> None:
    hist = np.tile(np.eye(1, 512, 3, dtype=np.float32), (10, 1))
    assert len(detect_shots(hist, 24)) == 1


# -- BLANK_FRAME --------------------------------------------------------------------------------------------
def test_a_black_frame_is_blank_at_0_9_and_a_flat_colour_at_0_8(tmp_path: Path) -> None:
    frames = pan(_scene(1), 40)
    frames[15] = np.zeros_like(frames[15])
    frames[30] = np.full_like(frames[30], (150, 170, 140))
    flags = flags_of(write(tmp_path / "b.mp4", frames), BlankFrameCheck)
    assert [(f.frame, f.confidence, f.code) for f in flags] == [(15, 0.9, "BLANK_FRAME"), (30, 0.8, "BLANK_FRAME")]
    assert flags[0].time == "00:00:00:15" and flags[0].bbox is None and "黒" in flags[0].message_ja


def test_two_blank_frames_are_one_flag_and_three_are_left_alone(tmp_path: Path) -> None:
    frames = pan(_scene(1), 60)
    frames[10] = frames[11] = np.zeros_like(frames[10])
    for i in (30, 31, 32):
        frames[i] = np.zeros_like(frames[i])
    flags = flags_of(write(tmp_path / "b2.mp4", frames), BlankFrameCheck)
    assert [f.frames for f in flags] == [[10, 11]]


def test_a_fade_through_black_between_two_scenes_is_not_blank(tmp_path: Path) -> None:
    frames = pan(_scene(1), 25) + [np.zeros((H, W, 3), np.uint8)] + pan(_scene(2, base=200), 25)
    assert flags_of(write(tmp_path / "f.mp4", frames), BlankFrameCheck) == []


def test_blank_frames_at_the_start_and_end_of_a_clip_are_not_judged(tmp_path: Path) -> None:
    frames = [np.zeros((H, W, 3), np.uint8)] + pan(_scene(1), 20) + [np.zeros((H, W, 3), np.uint8)]
    assert flags_of(write(tmp_path / "e.mp4", frames), BlankFrameCheck) == []


# -- COLOR_POP ----------------------------------------------------------------------------------------------
def _recolour(frame: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    x, y, w, h = box
    out = frame.copy()
    hsv = cv2.cvtColor(out[y : y + h, x : x + w], cv2.COLOR_BGR2HSV)
    hsv[..., 0] = (hsv[..., 0].astype(np.int16) + 70) % 180
    out[y : y + h, x : x + w] = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    return out


def test_the_base_clip_is_one_shot_and_clean(tmp_path: Path, base: list[np.ndarray]) -> None:
    with Clip(write(tmp_path / "base.mp4", base)) as clip:
        assert len(clip.shots) == 1 and clip.info.frame_count == len(base)
        assert run_checks(clip) == []


def test_a_region_that_changes_colour_for_one_frame_is_a_colour_pop_with_its_box(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = list(base)
    frames[20] = _recolour(frames[20], (60, 90, 110, 60))
    (flag,) = flags_of(write(tmp_path / "c.mp4", frames), ColorPopCheck)
    assert (flag.code, flag.frame, flag.confidence) == ("COLOR_POP", 20, config.VIDEO_POP_CONFIDENCE)
    x, y, w, h = flag.bbox
    assert x < 170 and x + w > 60 and y < 150 and y + h > 90


def test_a_pop_on_a_held_picture_flags_every_frame_of_it(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = [base[i // 2 * 2] for i in range(len(base))]  # the same clip held on twos (camera frozen between the pairs)
    for i in (20, 21):
        frames[i] = _recolour(frames[i], (60, 90, 110, 60))
    flags = flags_of(write(tmp_path / "c2.mp4", frames), ColorPopCheck)
    assert flags and all(f.frames == [20, 21] for f in flags)


def test_a_colour_change_that_stays_is_not_a_pop(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = list(base)
    for i in range(20, len(frames)):
        frames[i] = _recolour(frames[i], (60, 90, 110, 60))
    assert flags_of(write(tmp_path / "c3.mp4", frames), ColorPopCheck) == []


def test_a_whole_frame_flash_is_capped_below_the_display_threshold(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = list(base)
    frames[20] = _recolour(frames[20], (0, 0, 320, 180))
    flags = flags_of(write(tmp_path / "c4.mp4", frames), ColorPopCheck)
    assert flags and all(f.confidence < config.REPORT_MIN_CONFIDENCE and f.bbox is None for f in flags)


def test_a_steady_pan_has_no_flags_from_any_flow_check(tmp_path: Path) -> None:
    p = write(tmp_path / "pan.mp4", pan(_scene(4), 50, speed=1.5))
    with Clip(p) as clip:
        assert run_checks(clip) == []


# -- ELEMENT_DROP -------------------------------------------------------------------------------------------
def _inpaint(frame: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    x, y, w, h = box
    mask = np.zeros(frame.shape[:2], np.uint8)
    mask[y : y + h, x : x + w] = 255
    return cv2.inpaint(frame, mask, 7, cv2.INPAINT_TELEA)


def test_an_element_that_vanishes_for_one_frame_is_flagged(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = list(base)
    cap = cv2.Canny(cv2.cvtColor(frames[20], cv2.COLOR_BGR2GRAY), 80, 160)
    best = max(((x, y) for x in range(20, 240, 10) for y in range(10, 110, 10)), key=lambda xy: cap[xy[1] : xy[1] + 60, xy[0] : xy[0] + 80].mean())
    frames[20] = _inpaint(frames[20], (best[0], best[1], 80, 60))
    flags = flags_of(write(tmp_path / "d.mp4", frames), ElementDropCheck)
    assert flags and all(f.code == "ELEMENT_DROP" and f.frame == 20 for f in flags)


def test_an_element_that_stays_gone_is_not_a_drop(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = list(base)
    for i in range(20, len(frames)):
        frames[i] = _inpaint(frames[i], (100, 40, 80, 60))
    assert flags_of(write(tmp_path / "d2.mp4", frames), ElementDropCheck) == []


# -- JITTER -------------------------------------------------------------------------------------------------
def test_a_region_that_jumps_for_one_frame_is_jitter(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = list(base)
    f = frames[20].copy()
    f[20:140, 40:260] = frames[20][20 - 10 : 140 - 10, 40 - 18 : 260 - 18]
    frames[20] = f
    flags = flags_of(write(tmp_path / "j.mp4", frames), JitterCheck)
    assert flags and all(x.code == "JITTER" and x.frame == 20 for x in flags)


def test_the_whole_frame_jumping_is_one_flag_at_0_6(tmp_path: Path, base: list[np.ndarray]) -> None:
    frames = list(base)
    frames[20] = np.roll(frames[20], (8, 18), axis=(0, 1))
    (flag,) = flags_of(write(tmp_path / "j2.mp4", frames), JitterCheck)
    assert (flag.frame, flag.confidence, flag.bbox) == (20, config.VIDEO_JITTER_WHOLE_FRAME_CONFIDENCE, None)


def test_a_camera_that_speeds_up_smoothly_is_not_jitter(tmp_path: Path) -> None:
    scene = _scene(6, w=W + 120)
    xs = [10 + int(round(0.04 * i * i)) for i in range(40)]  # acceleration, not a jump
    frames = [scene[20 : 20 + H, x : x + W].copy() for x in xs]
    assert flags_of(write(tmp_path / "j3.mp4", frames), JitterCheck) == []


# -- FRAME_DUP_DROP -----------------------------------------------------------------------------------------
def test_a_picture_held_three_frames_in_a_shot_on_twos_is_a_duplicate(tmp_path: Path) -> None:
    frames = on_twos(_scene(7), 20)
    frames.insert(21, frames[21])  # one picture is now held for 3 frames
    flags = flags_of(write(tmp_path / "t.mp4", frames), FrameDupDropCheck)
    assert len(flags) == 1 and flags[0].confidence == config.VIDEO_CADENCE_CONFIDENCE and "duplicate" in flags[0].message_en and "重複" in flags[0].message_ja


def test_a_picture_held_one_frame_in_a_shot_on_twos_is_a_dropped_frame(tmp_path: Path) -> None:
    frames = on_twos(_scene(7), 20)
    del frames[21]
    flags = flags_of(write(tmp_path / "t2.mp4", frames), FrameDupDropCheck)
    assert len(flags) == 1 and "dropped" in flags[0].message_en


def test_a_shot_on_mixed_timing_is_left_alone(tmp_path: Path) -> None:
    frames = []
    for k, hold in enumerate([1, 2, 3, 2, 1, 3, 1, 2, 2, 3, 1, 2, 3, 1]):
        frames += on_twos(_scene(7), k + 1, hold)[-hold:]
    assert flags_of(write(tmp_path / "t3.mp4", frames), FrameDupDropCheck) == []


def test_a_regular_shot_on_twos_has_no_flags(tmp_path: Path) -> None:
    assert flags_of(write(tmp_path / "t4.mp4", on_twos(_scene(7), 20)), FrameDupDropCheck) == []


def test_a_skipped_step_in_a_steady_pan_is_flagged_below_the_regular_confidence(tmp_path: Path) -> None:
    frames = pan(_scene(8, w=W + 140), 50, speed=2.0)
    del frames[25]
    flags = flags_of(write(tmp_path / "t5.mp4", frames), FrameDupDropCheck)
    assert [(f.frame, f.confidence) for f in flags] == [(25, config.VIDEO_SKIP_CONFIDENCE)]


# -- the command, the report, the originals -----------------------------------------------------------------
def test_check_video_writes_only_into_the_output_folder_and_never_changes_the_source(tmp_path: Path) -> None:
    frames = pan(_scene(1), 40)
    frames[15] = np.zeros_like(frames[15])
    src = write(tmp_path / "in" / "clip.mp4" if (tmp_path / "in").mkdir() is None else tmp_path / "x.mp4", frames)
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    before = {p for p in tmp_path.rglob("*")}
    report = check_video(src, tmp_path / "out")
    assert hashlib.sha256(src.read_bytes()).hexdigest() == digest
    new = {p for p in tmp_path.rglob("*")} - before
    assert all((tmp_path / "out") in p.parents or p == tmp_path / "out" for p in new)
    data = json.loads((tmp_path / "out" / "video_report.json").read_text(encoding="utf-8"))
    assert data["info"]["frame_count"] == 40 and data["shots"][0]["start_tc"] == "00:00:00:00"
    (flag,) = [f for f in report.flags if f.code == "BLANK_FRAME"]
    assert (tmp_path / "out" / report.crops["0"]).is_file() and flag.time == "00:00:00:15"
    with pytest.raises(ValueError):
        check_video(src, src)


def test_every_video_code_has_labels_in_both_languages() -> None:
    assert set(config.VIDEO_CODES) == set(config.VIDEO_CODE_LABELS["ja"]) == set(config.VIDEO_CODE_LABELS["en"]) == set(config.VIDEO_CODE_MESSAGES["ja"]) == set(config.VIDEO_CODE_MESSAGES["en"])
    assert config.VIDEO_CODE_LABELS["ja"]["COLOR_POP"] == "色パカ" and config.VIDEO_CODE_LABELS["ja"]["ELEMENT_DROP"] == "素材抜け" and config.VIDEO_CODE_LABELS["ja"]["JITTER"] == "ガタつき"


def test_a_recoloured_region_is_not_also_reported_as_jitter() -> None:
    from animecheck.video.runner import _without_explained_jitter
    from animecheck.video.schemas import VideoFlag

    def f(code: str, bbox: tuple[int, int, int, int], frames: list[int] = [20]) -> VideoFlag:  # noqa: B006
        return VideoFlag(code=code, frame=frames[0], frames=frames, time="", shot=0, bbox=bbox, confidence=0.8, severity="medium", message_ja="", message_en="", expected="", found="")  # type: ignore[arg-type]

    pop, inside, apart, other_frame = f("COLOR_POP", (100, 100, 200, 100)), f("JITTER", (120, 110, 100, 60)), f("JITTER", (500, 400, 100, 60)), f("JITTER", (120, 110, 100, 60), [30])
    kept = _without_explained_jitter([pop, inside, apart, other_frame])
    assert pop in kept and apart in kept and other_frame in kept and inside not in kept
