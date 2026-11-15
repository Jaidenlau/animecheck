"""15.13 INTERLACE_COMB (Step 46): comb-like interlace artefacts, on tiny hand-made clips (320x180 line-art scenes written with OpenCV, so they pass through real lossy compression)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from animecheck import config
from animecheck.video.checks.interlace import InterlaceCheck, comb_blocks
from animecheck.video.clip import Clip
from animecheck.video.fullres import gray_frames, sample_indices
from animecheck.video.runner import ALL_VIDEO_CHECKS, run_checks
from tests.test_video_checks import flags_of, write

W, H = 320, 180


def scene(pos: int) -> np.ndarray:
    """Flat colours, fine horizontal line art and two moving shapes: what a comb needs, and what a false alarm would feed on."""
    img = np.full((H, W, 3), (200, 230, 255), np.uint8)
    for y in range(12, H - 6, 17):
        cv2.line(img, (10, y), (W - 10, y), (20, 15, 15), 1)
    cv2.rectangle(img, (40 + pos, 50), (100 + pos, 130), (150, 120, 220), -1)
    cv2.rectangle(img, (40 + pos, 50), (100 + pos, 130), (20, 15, 15), 2)
    cv2.circle(img, (200 + pos, 90), 26, (60, 180, 90), -1)
    return img


def weave(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    out = a.copy()
    out[1::2] = b[1::2]
    return out


def progressive(n: int = 40) -> list[np.ndarray]:
    return [scene(4 * i) for i in range(n)]


def combed(i: int) -> np.ndarray:
    return weave(scene(4 * i), scene(4 * i + 3))  # the odd lines are from half a frame later: a comb of 3 px on every moving edge


def flags(path: Path) -> list:  # type: ignore[type-arg]
    return flags_of(path, InterlaceCheck)


def test_a_progressive_clip_has_no_comb(tmp_path: Path) -> None:
    assert flags(write(tmp_path / "p.mp4", progressive())) == []


def test_a_fully_interlaced_clip_is_one_flag_with_a_box(tmp_path: Path) -> None:
    found = flags(write(tmp_path / "i.mp4", [combed(i) for i in range(40)]))
    assert len(found) == 1
    f = found[0]
    assert f.code == "INTERLACE_COMB" and f.confidence == config.VIDEO_COMB_CONFIDENCE and f.severity == "medium" and len(f.frames) >= 20
    x, y, w, h = f.bbox  # type: ignore[misc]
    assert 0 <= x < W and 0 <= y < H and x + w <= W + 16 and y + h <= H + 16 and w > 20 and h > 20
    assert "櫛" in f.message_ja and "comb" in f.message_en and "インターレースの残り" == config.VIDEO_CODE_LABELS["ja"]["INTERLACE_COMB"]


def test_a_telecine_pattern_of_two_combed_frames_in_five_is_one_flag_listing_them(tmp_path: Path) -> None:
    frames = [combed(i) if i % 5 in (2, 3) else scene(4 * i) for i in range(40)]
    found = flags(write(tmp_path / "t.mp4", frames))
    assert len(found) == 1 and set(found[0].frames) <= {i for i in range(40) if i % 5 in (2, 3)} and len(found[0].frames) >= 8


def test_a_single_combed_frame_is_flagged_with_less_confidence(tmp_path: Path) -> None:
    frames = progressive()
    frames[20] = combed(20)
    found = flags(write(tmp_path / "one.mp4", frames))
    assert [(f.frames, f.confidence) for f in found] == [([20], config.VIDEO_COMB_SINGLE_CONFIDENCE)]


def test_combed_frames_far_apart_are_separate_flags(tmp_path: Path) -> None:
    frames = progressive()
    frames[8], frames[30] = combed(8), combed(30)
    assert [f.frames for f in flags(write(tmp_path / "two.mp4", frames))] == [[8], [30]]


def test_hatching_grain_and_stillness_are_not_a_comb(tmp_path: Path) -> None:
    hatch = np.full((H, W, 3), (200, 230, 255), np.uint8)
    hatch[0::2] = (40, 40, 40)  # a still picture of horizontal stripes: lines alternate, nothing moves
    assert flags(write(tmp_path / "hatch.mp4", [hatch.copy() for _ in range(20)])) == []
    rng = np.random.default_rng(3)
    grain = [np.clip(f.astype(np.float32) + rng.normal(0, 9, f.shape), 0, 255).astype(np.uint8) for f in progressive()]
    assert flags(write(tmp_path / "grain.mp4", grain)) == []
    moving_hatch = [np.roll(hatch, 3 * i, axis=1) for i in range(20)]  # stripes sliding sideways: they look alike on both fields
    assert flags(write(tmp_path / "slide.mp4", moving_hatch)) == []


def test_a_vertical_pan_of_line_art_is_not_a_comb(tmp_path: Path) -> None:
    base = np.vstack([scene(0), scene(0)])
    frames = [base[3 * i : 3 * i + H].copy() for i in range(40)]
    assert flags(write(tmp_path / "pan.mp4", frames)) == []


def test_a_short_clip_is_left_alone(tmp_path: Path) -> None:
    assert flags(write(tmp_path / "s.mp4", [combed(i) for i in range(7)])) == []


def test_the_block_measure_on_plain_pictures() -> None:
    g = cv2.cvtColor(combed(5), cv2.COLOR_BGR2GRAY)
    prev = cv2.cvtColor(scene(16), cv2.COLOR_BGR2GRAY)
    n, act, box = comb_blocks(g, prev)
    assert n >= config.VIDEO_COMB_MIN_BLOCKS and n >= config.VIDEO_COMB_MIN_SHARE * act and box is not None
    clean = cv2.cvtColor(scene(20), cv2.COLOR_BGR2GRAY)
    assert comb_blocks(clean, prev)[0] == 0


def test_the_sampler_is_even_and_the_reader_gives_each_frame_with_its_predecessor(tmp_path: Path) -> None:
    assert sample_indices(10, 240) == list(range(1, 10)) and len(sample_indices(5000, 240)) == 240 and sample_indices(5000, 240)[0] == 1
    path = write(tmp_path / "p.mp4", progressive(12))
    got = list(gray_frames(path, [3, 4, 9], with_previous=True))
    assert [i for i, _, _ in got] == [3, 4, 9] and all(p is not None for _, _, p in got) and got[0][1].shape == (H, W)


def test_it_is_registered_reported_and_silent_on_clean_synthetic_footage(tmp_path: Path) -> None:
    from animecheck.video.clips import make_clip

    assert InterlaceCheck in ALL_VIDEO_CHECKS and "INTERLACE_COMB" in config.VIDEO_CODES
    with Clip(write(tmp_path / "i.mp4", [combed(i) for i in range(40)])) as clip:
        assert any(f.code == "INTERLACE_COMB" for f in run_checks(clip))
    clean = make_clip(tmp_path / "clean.mp4", seed=5, shots=2, seconds_per_shot=2.0, size=(320, 180), cadences=(1, 2))
    with Clip(clean) as clip:
        assert [f for f in run_checks(clip) if f.code == "INTERLACE_COMB"] == []


def test_the_words_exist_in_every_language() -> None:
    from animecheck import i18n

    for lang in ("ja", "en", "zh", "ko", "vi"):
        assert i18n.label("INTERLACE_COMB", lang) != "INTERLACE_COMB" and i18n.what("INTERLACE_COMB", lang)
    assert set(config.VIDEO_CODES) == set(config.VIDEO_CODE_LABELS["ja"]) == set(config.VIDEO_CODE_LABELS["en"]) == set(config.VIDEO_CODE_MESSAGES["ja"]) == set(config.VIDEO_SEVERITY)
