"""SPEC 15.6, 15.8, 15.9: the synthetic clip maker, the injector, the scorer and the clean test (one small clip, rendered once)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck import config
from animecheck.cli import app as cli_app
from animecheck.video.clip import Clip
from animecheck.video.eval import Score, format_table, hits, merge, score
from animecheck.video.inject import VideoInjectionError, VideoTruth, VideoTruthError, inject_video
from animecheck.video.clips import make_clip
from animecheck.video.runner import check_video
from animecheck.video.schemas import VideoFlag


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_clip(tmp_path_factory.mktemp("clips") / "clean.mp4", seed=3, shots=2, seconds_per_shot=3.0, size=(320, 180), cadences=(2, 1))


def test_a_clean_synthetic_clip_has_its_shots_and_no_flag_at_or_above_the_display_threshold(clean: Path, tmp_path: Path) -> None:
    report = check_video(clean, tmp_path / "out", crops=False)
    assert [(s.start, s.end) for s in report.shots] == [(0, 71), (72, 143)]
    assert [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE] == [], [(f.code, f.frame) for f in report.flags]


def test_make_clip_refuses_to_overwrite(clean: Path) -> None:
    with pytest.raises(FileExistsError):
        make_clip(clean)


def test_the_injector_plants_the_asked_errors_apart_and_leaves_the_source_alone(clean: Path, tmp_path: Path) -> None:
    digest = hashlib.sha256(clean.read_bytes()).hexdigest()
    out = tmp_path / "bad.mp4"
    truth = inject_video(clean, out, errors=5, seed=4)
    assert hashlib.sha256(clean.read_bytes()).hexdigest() == digest
    assert sorted(e.code for e in truth.errors) == sorted(["COLOR_POP", "ELEMENT_DROP", "JITTER", "FRAME_DUP_DROP", "BLANK_FRAME"])
    firsts = sorted(e.frames[0] for e in truth.errors)
    assert all(b - a >= 10 for a, b in zip(firsts, firsts[1:]))
    key = json.loads((tmp_path / "bad.mp4.truth.json").read_text(encoding="utf-8"))
    assert len(key["errors"]) == 5 and key["source"] == "clean.mp4"
    with Clip(out) as damaged:
        assert abs(damaged.info.frame_count - 144) <= 1
    with pytest.raises(FileExistsError):
        inject_video(clean, out)


def test_the_injected_errors_are_found_and_the_scorer_counts_them(clean: Path, tmp_path: Path) -> None:
    out = tmp_path / "bad2.mp4"
    truth = inject_video(clean, out, errors=5, seed=4)
    report = check_video(out, tmp_path / "rep", crops=False)
    table = score(truth, report.flags)
    assert sum(s.injected for s in table.values()) == 5
    assert sum(s.found for s in table.values()) >= 4, format_table(table)
    assert sum(s.false_alarms for s in table.values()) <= 1, format_table(table)


def test_a_clip_too_short_or_too_irregular_to_hold_the_errors_is_refused(tmp_path: Path) -> None:
    short = make_clip(tmp_path / "s.mp4", seed=1, shots=1, seconds_per_shot=1.0, size=(160, 90), cadences=(2,))
    with pytest.raises(VideoInjectionError):
        inject_video(short, tmp_path / "x.mp4", errors=20)


def _flag(code: str, frames: list[int], bbox=None, conf: float = 0.8) -> VideoFlag:  # type: ignore[no-untyped-def]
    return VideoFlag(code=code, frame=frames[0], frames=frames, time="00:00:00:00", shot=0, bbox=bbox, confidence=conf, severity="medium", message_ja="", message_en="", expected="", found="")


def test_scoring_rules() -> None:
    t = VideoTruthError(code="JITTER", frames=[10, 11], bbox=(100, 100, 50, 50))
    assert hits(_flag("JITTER", [11], (110, 110, 50, 50)), t)
    assert not hits(_flag("JITTER", [12]), t) and not hits(_flag("COLOR_POP", [10]), t)
    assert not hits(_flag("JITTER", [10], (400, 400, 20, 20)), t)  # right frame, wrong place
    assert hits(_flag("JITTER", [10], None), t)  # a whole-frame flag matches whatever the box
    truth = VideoTruth(source="x", errors=[t, VideoTruthError(code="BLANK_FRAME", frames=[30])])
    s = score(truth, [_flag("JITTER", [10], (100, 100, 50, 50)), _flag("JITTER", [50]), _flag("BLANK_FRAME", [30], conf=0.5)])
    assert (s["JITTER"].found, s["JITTER"].flags, s["JITTER"].false_alarms) == (1, 2, 1) and s["BLANK_FRAME"].found == 0  # below 0.6 does not count
    assert s["JITTER"].precision == 0.5 and s["JITTER"].recall == 1.0 and s["COLOR_POP"].recall is None
    assert merge([s, s])["JITTER"].injected == 2 and isinstance(merge([s])["JITTER"], Score)


def test_the_commands_exist_and_say_what_they_wrote(clean: Path, tmp_path: Path) -> None:
    r = CliRunner()
    out = r.invoke(cli_app, ["check-video", str(clean), "--out", str(tmp_path / "o"), "--no-crops"])
    assert out.exit_code == 0 and "2 shot(s)" in out.output and "00:00:03:00" in out.output and "0 problems found" in out.output
    bad = r.invoke(cli_app, ["inject-video", str(clean), "--out", str(tmp_path / "b.mp4"), "--errors", "5", "--seed", "4"])
    assert bad.exit_code == 0 and "5 errors" in bad.output
    miss = r.invoke(cli_app, ["check-video", str(tmp_path / "none.mp4"), "--out", str(tmp_path / "o2")])
    assert miss.exit_code == 1
