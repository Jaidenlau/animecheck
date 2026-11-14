"""Step 38: the TV-vs-BD harness on hand-made pairs (a patch recoloured on the TV version for a few frames, a shifted start, encoding-like noise)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from typer.testing import CliRunner

from animecheck import config
from animecheck.cli import app
from animecheck.video import tvbd
from animecheck.video.clip import Clip
from animecheck.video.schemas import VideoFlag

W, H = 320, 180


def scene(n: int, seed: int = 1) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    base = cv2.GaussianBlur(rng.integers(40, 200, (H + 40, W + 120, 3), dtype=np.uint8), (0, 0), 9)
    base = cv2.addWeighted(base, 1.5, np.zeros_like(base), 0, -30)
    return [base[20:20 + H, 20 + i:20 + W + i].copy() for i in range(n)]  # a slow pan: every frame distinct


def write(path: Path, frames: list[np.ndarray]) -> Path:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (W, H))
    assert w.isOpened()
    for f in frames:
        w.write(f)
    w.release()
    return path


def pair(tmp: Path, offset: int = 0) -> tuple[Path, Path, list[int]]:
    bd_frames = scene(60)
    tv_frames = [f.copy() for f in bd_frames]
    bad = [20, 21, 22]
    for i in bad:
        tv_frames[i][40:100, 120:200] = (0, 0, 220)  # the TV version has a wrong colour here; the BD has it fixed
    bd_frames = bd_frames[offset:] if offset else bd_frames
    if offset:
        tv_frames = tv_frames[: len(bd_frames)]
        bad = bad  # the TV frames keep their numbers; the BD starts `offset` frames into the same footage
    return write(tmp / "a_tv.mp4", tv_frames), write(tmp / "a_bd.mp4", bd_frames), bad


def test_fixes_are_found_between_two_versions(tmp_path: Path) -> None:
    tv, bd, bad = pair(tmp_path)
    with Clip(tv) as a, Clip(bd) as b:
        pairs, offset = tvbd.match_frames(a, b)
        fixes = tvbd.differences(a, b, pairs)
    assert offset == 0 and len(pairs) == 60
    assert len(fixes) == 1
    assert set(bad) <= set(fixes[0].frames) and fixes[0].bbox[0] <= 130 and fixes[0].bbox[1] <= 50


def test_an_identical_pair_has_no_fixes(tmp_path: Path) -> None:
    frames = scene(30)
    a, b = write(tmp_path / "x_tv.mp4", frames), write(tmp_path / "x_bd.mp4", frames)
    with Clip(a) as ca, Clip(b) as cb:
        assert tvbd.differences(ca, cb, tvbd.match_frames(ca, cb)[0]) == []


def test_a_shifted_start_is_matched(tmp_path: Path) -> None:
    tv, bd, _ = pair(tmp_path, offset=3)
    with Clip(tv) as a, Clip(bd) as b:
        _, offset = tvbd.match_frames(a, b)
    assert offset == -3  # BD frame = TV frame + offset: the BD starts 3 frames into the same footage


def _flag(frame: int, bbox: tuple[int, int, int, int] | None, conf: float = 0.8) -> VideoFlag:
    return VideoFlag(code="COLOR_POP", frame=frame, frames=[frame], time="00:00:00:00", shot=1, bbox=bbox, confidence=conf, severity="high",  # type: ignore[arg-type]
                     message_ja="a", message_en="a", expected="x", found="y")


def test_scoring_counts_caught_missed_and_unexplained() -> None:
    near = tvbd.Fix(frames=[20, 21], bbox=(100, 40, 80, 60), delta_e=40.0)
    far = tvbd.Fix(frames=[50], bbox=(10, 10, 30, 30), delta_e=30.0)
    flags = [_flag(21, (110, 45, 40, 30)), _flag(5, (0, 0, 20, 20)), _flag(21, (110, 45, 40, 30), conf=0.4)]
    r = tvbd.score([near, far], flags)
    assert (r.caught, r.shown, r.unexplained) == (1, 2, 1)
    assert r.missed == [far] and r.by_code == {"COLOR_POP": 1}
    assert config.REPORT_MIN_CONFIDENCE > 0.4  # the third flag is below the display line and does not count


def test_cli_scores_a_pair_and_a_folder(tmp_path: Path) -> None:
    pair(tmp_path)
    one = CliRunner().invoke(app, ["tvbd", str(tmp_path / "a_tv.mp4"), str(tmp_path / "a_bd.mp4"), "--out", str(tmp_path / "o1")])
    assert one.exit_code == 0 and "fixes found between the versions" in one.output
    assert (tmp_path / "o1" / "a_tv" / "tvbd_report.json").is_file()
    many = CliRunner().invoke(app, ["tvbd", str(tmp_path), "--out", str(tmp_path / "o2")])
    assert many.exit_code == 0 and "a_tv.mp4 vs a_bd.mp4" in many.output
    assert CliRunner().invoke(app, ["tvbd", str(tmp_path / "empty_nothing")]).exit_code == 1
