"""SPEC 15.5: transitions, intentional effects, static overlays and ignore boxes, cadence and holds, 3:2 pulldown, compression, on hand-made
and synthetic clips. The clean-footage test here is the one that matters: every kind of intentional effect, and no flag at 0.6 or above."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest
from typer.testing import CliRunner

from animecheck import config
from animecheck.cli import app as cli_app
from animecheck.video.checks.frame_dup_drop import FrameDupDropCheck
from animecheck.video.clip import Clip
from animecheck.video.clips import apply_extras, make_extras_clip, telecine
from animecheck.video.context import Context, build_context, find_overlays, find_pulldown, find_transitions, load_ignore_boxes, thumbs
from animecheck.video.runner import check_video, run_checks
from animecheck.video.schemas import VideoFlag
from tests.test_video_checks import _scene, base, on_twos, pan, write  # noqa: F401


@pytest.fixture(scope="module")
def extras(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, list[int]]]:
    p = make_extras_clip(tmp_path_factory.mktemp("extras") / "extras.mp4", seed=2, size=(480, 270), seconds_per_shot=4.0)
    return p, json.loads(p.with_name(p.name + ".extras.json").read_text())


def _flag(code: str, frames: list[int], bbox=None, conf: float = 0.8, shot: int = 0) -> VideoFlag:  # type: ignore[no-untyped-def]
    return VideoFlag(code=code, frame=frames[0], frames=frames, time="", shot=shot, bbox=bbox, confidence=conf, severity="medium", message_ja="", message_en="", expected="", found="")


# -- the clean test with every intentional effect ---------------------------------------------------------------
def test_footage_full_of_effects_transitions_and_overlays_has_no_flag_at_or_above_the_display_threshold(extras, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    path, _ = extras
    report = check_video(path, tmp_path / "out", crops=False)
    shown = [(f.code, f.frame, f.confidence) for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert shown == [], shown
    assert len(report.shots) >= 2


def test_every_effect_kind_is_recognised_as_an_effect_frame(extras) -> None:  # type: ignore[no-untyped-def]
    path, marks = extras
    with Clip(path) as clip:
        ctx = build_context(clip)
    for kind in ("flash", "impact", "lightning", "strobe", "smear"):
        (first,) = marks[kind]
        assert ctx.effect[first], kind
    assert ctx.effect[marks["flash"][0] + 1]  # the second frame of a two-frame flash too


def test_the_crossfade_and_the_fade_through_black_are_transition_frames(extras) -> None:  # type: ignore[no-untyped-def]
    path, marks = extras
    with Clip(path) as clip:
        ctx = build_context(clip)
    for kind in ("crossfade", "fade"):
        first = marks[kind][0]
        inside = [i for i in range(first + 1, first + 7) if ctx.transition[i]]
        assert len(inside) >= 4, (kind, inside)


def test_a_hard_cut_and_a_flash_are_not_transitions() -> None:
    a, b = np.full((18, 32), 40, np.float32), np.full((18, 32), 200, np.float32)
    th = np.stack([a] * 20 + [b] * 20)  # a cut
    assert not find_transitions(th).any()
    th = np.stack([a] * 20)
    th[10] = 240  # a flash
    assert not find_transitions(th).any()
    ramp = np.stack([a + (b - a) * t for t in np.linspace(0, 1, 12)])
    th = np.concatenate([np.stack([a] * 12), ramp, np.stack([b] * 12)])
    assert find_transitions(th)[14:22].all()  # a dissolve is


def test_the_subtitle_and_the_logo_are_found_as_static_overlays(extras) -> None:  # type: ignore[no-untyped-def]
    path, _ = extras
    with Clip(path) as clip:
        zones = find_overlays(clip)
        h, w = clip.ah, clip.aw
    assert zones, "a panning shot with burned-in text has overlays"
    boxes = next(iter(zones.values()))
    assert any(y1 > h * 0.8 and x1 - x0 > w * 0.2 for x0, y0, x1, y1 in boxes), "the subtitle line along the bottom"
    assert any(x0 > w * 0.7 and y1 < h * 0.35 for x0, y0, x1, y1 in boxes), "the logo in the corner"


# -- what the context does to a flag ----------------------------------------------------------------------------
def _ctx(n: int = 100, **kw) -> Context:  # type: ignore[no-untyped-def]
    base_ = dict(transition=np.zeros(n, bool), effect=np.zeros(n, bool), effect_kind={}, violent=np.zeros(n, bool), overlays={}, ignore=[], pulldown=set())
    base_.update(kw)
    return Context(**base_)  # type: ignore[arg-type]


class _Clip:
    scale = 2.0


def test_context_drops_transitions_overlays_and_ignored_boxes_and_caps_effects_and_shake() -> None:
    trans = np.zeros(100, bool)
    trans[10:14] = True
    eff = np.zeros(100, bool)
    eff[40] = True
    ctx = _ctx(transition=trans, effect=eff, effect_kind={40: "flash"}, overlays={0: [(0, 80, 100, 100)]}, ignore=[(100, 0, 150, 40, 50, 60)])
    flags = [
        _flag("COLOR_POP", [11], (0, 0, 50, 50)),  # in a fade: dropped
        _flag("COLOR_POP", [20], (20, 170, 100, 20)),  # inside the subtitle zone (analysis (10,85)-(60,95)): dropped
        _flag("JITTER", [55], (210, 10, 60, 50)),  # inside an ignore box on its frames: dropped
        _flag("JITTER", [70], (210, 10, 60, 50)),  # the same place on other frames: kept
        _flag("ELEMENT_DROP", [40], (0, 0, 50, 50)),  # in an effect: capped
        _flag("BLANK_FRAME", [40]),  # a blank is never an effect
    ]
    out = ctx.apply(flags, _Clip())  # type: ignore[arg-type]
    assert [(f.code, f.frame, f.confidence) for f in out] == [("JITTER", 70, 0.8), ("ELEMENT_DROP", 40, 0.5), ("BLANK_FRAME", 40, 0.8)]
    assert "possibly an effect (flash)" in out[1].message_en and "演出の可能性" in out[1].message_ja and out[1].severity == "low"
    shake = _ctx().apply([_flag("JITTER", [10 + 3 * i], (0, 0, 20, 20)) for i in range(4)], _Clip())  # type: ignore[arg-type]
    assert all(f.confidence == 0.5 and "camera shake" in f.message_en for f in shake)
    lone = _ctx().apply([_flag("JITTER", [10], (0, 0, 20, 20)), _flag("JITTER", [90], (0, 0, 20, 20))], _Clip())  # type: ignore[arg-type]
    assert all(f.confidence == 0.8 for f in lone)


def test_manual_ignore_boxes_in_studio_profile_are_read_and_applied(tmp_path: Path, base: list[np.ndarray]) -> None:  # noqa: F811
    prof = tmp_path / "studio_profile.json"
    prof.write_text(json.dumps({"video": {"ignore_boxes": [{"x": 100, "y": 50, "w": 100, "h": 60, "from_frame": 5, "to_frame": 30}]}}), encoding="utf-8")
    clip_path = write(tmp_path / "c.mp4", base)
    with Clip(clip_path) as clip:
        (box,) = load_ignore_boxes(prof, clip)
        assert box[4:] == (5, 30) and box[0] == int(100 / clip.scale)
        assert load_ignore_boxes(None, clip) == []
    out = CliRunner().invoke(cli_app, ["check-video", str(clip_path), "--out", str(tmp_path / "o"), "--no-crops", "--profile", str(prof)])
    assert out.exit_code == 0 and "0 problems found" in out.output


# -- cadence, holds, pulldown -----------------------------------------------------------------------------------
def test_a_deliberate_hold_in_a_shot_on_twos_is_not_a_duplicate(tmp_path: Path) -> None:
    frames = on_twos(_scene(7), 24)
    frames[20:20] = [frames[20]] * 6  # a picture held 8 frames instead of 2
    p = write(tmp_path / "hold.mp4", frames)
    with Clip(p) as clip:
        assert FrameDupDropCheck().run(clip) == []


def test_a_picture_held_two_frames_too_long_is_a_hold_not_a_duplicate(tmp_path: Path) -> None:
    frames = on_twos(_scene(7), 24)
    frames[20:20] = [frames[20]] * 2  # held 4 frames in a shot on twos
    with Clip(write(tmp_path / "hold2.mp4", frames)) as clip:
        assert FrameDupDropCheck().run(clip) == []


def test_a_pose_held_for_a_frame_in_a_shot_on_ones_is_not_a_duplicate(tmp_path: Path) -> None:
    frames = on_twos(_scene(7), 30, hold=1)
    frames.insert(14, frames[14])  # the same drawing twice in a still-camera shot on ones
    with Clip(write(tmp_path / "pose.mp4", frames)) as clip:
        assert FrameDupDropCheck().run(clip) == []


def test_a_stall_in_a_steady_pan_is_a_duplicate(tmp_path: Path) -> None:
    frames = pan(_scene(8), 50, speed=2.0)
    frames.insert(25, frames[25])
    with Clip(write(tmp_path / "stall.mp4", frames)) as clip:
        flags = FrameDupDropCheck().run(clip)
    assert [(f.frames, f.confidence) for f in flags] == [([25, 26], config.VIDEO_CADENCE_CONFIDENCE)]


def test_eased_fast_motion_is_not_a_skipped_step(tmp_path: Path) -> None:
    scene = _scene(8, w=400)
    t = np.linspace(0, 1, 44)
    xs = (10 + 250 * (3 * t**2 - 2 * t**3)).round().astype(int)  # smoothstep: a fly-through that speeds up and slows down
    frames = [scene[20 : 20 + 96, x : x + 128].copy() for x in xs]
    with Clip(write(tmp_path / "eased.mp4", frames)) as clip:
        assert FrameDupDropCheck().run(clip) == []


def test_3_2_pulldown_is_found_and_its_repeats_are_not_duplicates(tmp_path: Path, base: list[np.ndarray]) -> None:  # noqa: F811
    film = base[:40]
    tele = telecine(film)
    p = tmp_path / "tele.mp4"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 29.97, (tele[0].shape[1], tele[0].shape[0]))
    for f in tele:
        w.write(f)
    w.release()
    with Clip(p) as clip:
        pd = find_pulldown(clip)
        assert len(pd) >= 6 and len({i % 5 for i in pd}) == 1
        ctx = build_context(clip)
        assert ctx.cadence(clip, clip.shots[0]).mode == 1  # after taking the repeats off, the animation is on ones
        assert FrameDupDropCheck().run(clip) == []
        assert run_checks(clip) == []
    with Clip(write(tmp_path / "plain.mp4", film)) as clip:
        assert find_pulldown(clip) == set()  # 24 fps: nothing to undo


# -- compression ------------------------------------------------------------------------------------------------
def _recompress(frames: list[np.ndarray], quality: int) -> list[np.ndarray]:
    out = []
    for f in frames:
        ok, buf = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, quality])
        out.append(cv2.imdecode(buf, cv2.IMREAD_COLOR))
    return out


def test_a_low_bitrate_copy_of_clean_footage_stays_clean_and_errors_are_still_found(tmp_path: Path, base: list[np.ndarray]) -> None:  # noqa: F811
    rough = _recompress(base, 25)
    with Clip(write(tmp_path / "rough.mp4", rough)) as clip:
        assert [f for f in run_checks(clip) if f.confidence >= config.REPORT_MIN_CONFIDENCE] == []
    bad = list(rough)
    bad[20] = np.zeros_like(bad[20])
    hsv = cv2.cvtColor(bad[30][60:140, 80:200], cv2.COLOR_BGR2HSV)
    hsv[..., 0] = (hsv[..., 0].astype(np.int16) + 70) % 180
    bad[30][60:140, 80:200] = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    with Clip(write(tmp_path / "rough_bad.mp4", _recompress(bad, 25))) as clip:
        found = {(f.code, f.frame) for f in run_checks(clip) if f.confidence >= config.REPORT_MIN_CONFIDENCE}
    assert ("BLANK_FRAME", 20) in found and ("COLOR_POP", 30) in found, found


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed (it is a test aid, never a dependency)")
def test_an_x264_copy_at_300_kbit_stays_clean(tmp_path: Path, extras) -> None:  # type: ignore[no-untyped-def]
    src, _ = extras
    dst = tmp_path / "x264.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:v", "libx264", "-b:v", "300k", "-pix_fmt", "yuv420p", str(dst)], check=True)
    with Clip(dst) as clip:
        shown = [(f.code, f.frame) for f in run_checks(clip) if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert shown == [], shown


def test_telecine_and_extras_helpers_are_deterministic_and_pure() -> None:
    f = [np.full((8, 8, 3), i, np.uint8) for i in range(8)]
    t = telecine(f)
    assert [int(x[0, 0, 0]) for x in t] == [0, 1, 2, 2, 3, 4, 5, 6, 6, 7]
    shots = [[np.full((36, 64, 3), 90, np.uint8) for _ in range(60)] for _ in range(3)]
    a, marks_a = apply_extras([list(s) for s in shots], np.random.default_rng(1))
    b, marks_b = apply_extras([list(s) for s in shots], np.random.default_rng(1))
    assert marks_a == marks_b and len(a) == 180 and all((x == y).all() for x, y in zip(a, b))
