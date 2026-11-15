"""15.14 BLOCK_BANDING (Step 47): block noise and colour banding, on small clips (640x360) written with OpenCV. Block noise is made by quantising the 8x8 DCT of every frame; banding by
a gradient with too few levels. A clean textured clip, a flat-colour line-art clip and a smooth gradient must stay silent."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from animecheck import config
from animecheck.video.checks.block_band import BlockBandCheck, band_share, block_stat
from animecheck.video.clip import Clip
from animecheck.video.runner import ALL_VIDEO_CHECKS, run_checks
from tests.test_video_checks import flags_of, write
from tests.test_video_interlace import progressive


def cel_frames(n: int) -> list[np.ndarray]:
    """Flat colours and line art, at 640x360 (the interlace tests' scene, doubled)."""
    return [cv2.resize(f, (W, H), interpolation=cv2.INTER_NEAREST) for f in progressive(n)]

W, H = 640, 360


def sky(levels: int, axis: int = 1) -> np.ndarray:
    """A grey ramp of ``levels`` grey levels across the width (axis 1) or the height (axis 0): steps of 640 / levels pixels."""
    ramp = np.linspace(0, 1, W if axis == 1 else H)
    base = (120 + levels * ramp).round()
    return (np.tile(base[None, :], (H, 1)) if axis == 1 else np.tile(base[:, None], (1, W))).astype(np.uint8)


def frame(bg: np.ndarray, i: int) -> np.ndarray:
    g = np.repeat(bg[:, :, None], 3, axis=2).copy()
    g[..., 0] = np.clip(g[..., 0].astype(int) + 40, 0, 255)
    g[..., 2] = np.clip(g[..., 2].astype(int) - 20, 0, 255)
    cv2.rectangle(g, (30 + 3 * i, 100), (80 + 3 * i, 160), (70, 120, 230), -1)
    cv2.rectangle(g, (30 + 3 * i, 100), (80 + 3 * i, 160), (20, 15, 15), 2)
    return g


def blocky(img: np.ndarray, q: float) -> np.ndarray:
    out = np.zeros(img.shape, np.float32)
    for c in range(3):
        ch = img[:, :, c].astype(np.float32)
        res = ch.copy()
        for y in range(0, H // 8 * 8, 8):
            for x in range(0, W // 8 * 8, 8):
                res[y : y + 8, x : x + 8] = cv2.idct(np.round(cv2.dct(ch[y : y + 8, x : x + 8]) / q) * q)
        out[:, :, c] = res
    return np.clip(out, 0, 255).astype(np.uint8)


def flags(path: Path) -> list:  # type: ignore[type-arg]
    return flags_of(path, BlockBandCheck)


def kinds(found: list) -> list[str]:  # type: ignore[type-arg]
    return sorted("block" if "ブロック" in f.message_ja else "band" for f in found)


# ---------------------------------------------------------------- the measures on plain pictures

def test_block_edges_are_measured_and_a_plain_gradient_or_texture_is_not_one() -> None:
    gray = cv2.cvtColor(blocky(frame(sky(100), 0), 48), cv2.COLOR_BGR2GRAY)
    ratio, peak = block_stat(gray)
    assert ratio >= config.VIDEO_BLOCK_RATIO and peak >= config.VIDEO_BLOCK_PEAK
    assert block_stat(sky(100))[1] < config.VIDEO_BLOCK_PEAK  # a smooth ramp has only one-level steps, which are left out
    rng = np.random.default_rng(1)
    grain = np.clip(120 + rng.normal(0, 12, (H, W)), 0, 255).astype(np.uint8)
    assert block_stat(grain)[0] < config.VIDEO_BLOCK_RATIO


def test_bands_are_a_staircase_of_one_level_steps_and_nothing_else_is() -> None:
    share, box = band_share(sky(12))
    assert share >= config.VIDEO_BAND_SHARE and box is not None and box[2] - box[0] == W
    assert band_share(sky(100))[0] == 0  # steps every 3 px: a gradient, not bands
    assert band_share(np.full((H, W), 120, np.uint8))[0] == 0
    rng = np.random.default_rng(2)
    assert band_share(np.clip(sky(12).astype(np.float32) + rng.normal(0, 1.5, (H, W)), 0, 255).round().astype(np.uint8))[0] == 0  # grain breaks the runs
    cel = cv2.cvtColor(cel_frames(1)[0], cv2.COLOR_BGR2GRAY)
    assert band_share(cel)[0] == 0


# ---------------------------------------------------------------- the check on clips

def test_clean_footage_is_silent(tmp_path: Path) -> None:
    from animecheck.video.clips import make_clip

    assert flags(write(tmp_path / "cel.mp4", cel_frames(40))) == []
    clean = make_clip(tmp_path / "clean.mp4", seed=5, shots=2, seconds_per_shot=2.0, size=(640, 360), cadences=(1, 2))
    assert flags(clean) == []


def test_block_noise_is_one_flag(tmp_path: Path) -> None:
    found = flags(write(tmp_path / "b.mp4", [blocky(frame(sky(100), i), 48) for i in range(40)]))
    assert kinds(found) == ["block"]
    f = found[0]
    assert f.code == "BLOCK_BANDING" and f.confidence == config.VIDEO_BLOCK_CONFIDENCE and f.severity == "medium" and f.bbox is None and len(f.frames) >= 20
    assert "ブロックノイズ" in f.message_ja and "block noise" in f.message_en


@pytest.mark.parametrize("axis", [1, 0])
def test_banding_is_a_flag_with_the_banded_region(tmp_path: Path, axis: int) -> None:
    """(The test codec puts block noise of its own on a smooth gradient, so a block flag may come with it: only the banding flag is asserted.)"""
    found = flags(write(tmp_path / f"band{axis}.mp4", [frame(sky(12 if axis == 1 else 10, axis), i) for i in range(40)]))
    bands = [f for f in found if "バンディング" in f.message_ja]
    assert len(bands) == 1
    f = bands[0]
    assert f.code == "BLOCK_BANDING" and "banding" in f.message_en and f.bbox is not None and f.bbox[2] > 100 and f.bbox[3] > 60 and len(f.frames) >= 20


def test_one_blocky_frame_is_not_enough(tmp_path: Path) -> None:
    frames = cel_frames(40)
    frames[20] = blocky(frames[20], 48)
    assert flags(write(tmp_path / "one.mp4", frames)) == []


def test_a_clip_under_24_frames_or_narrower_than_480_px_is_not_judged(tmp_path: Path) -> None:
    assert flags(write(tmp_path / "s.mp4", [blocky(frame(sky(100), i), 48) for i in range(20)])) == []
    narrow = [cv2.resize(blocky(frame(sky(100), i), 48), (320, 180)) for i in range(40)]
    assert flags(write(tmp_path / "n.mp4", narrow)) == []


def test_it_is_registered_and_reported(tmp_path: Path) -> None:
    assert BlockBandCheck in ALL_VIDEO_CHECKS and "BLOCK_BANDING" in config.VIDEO_CODES
    with Clip(write(tmp_path / "b.mp4", [blocky(frame(sky(100), i), 48) for i in range(40)])) as clip:
        assert any(f.code == "BLOCK_BANDING" for f in run_checks(clip))


def test_the_words_exist_in_every_language() -> None:
    from animecheck import i18n

    for lang in ("ja", "en", "zh", "ko", "vi"):
        assert i18n.label("BLOCK_BANDING", lang) != "BLOCK_BANDING" and i18n.what("BLOCK_BANDING", lang)
    assert config.VIDEO_CODE_LABELS["ja"]["BLOCK_BANDING"] == "ブロックノイズ・バンディング"
    assert set(config.VIDEO_CODES) == set(config.VIDEO_CODE_LABELS["ja"]) == set(config.VIDEO_CODE_LABELS["en"]) == set(config.VIDEO_CODE_MESSAGES["ja"]) == set(config.VIDEO_SEVERITY)
