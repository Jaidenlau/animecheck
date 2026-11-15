"""7.22 TIMING_MISMATCH (Step 43): the matching of changes on lists of frame numbers, and the check on a tiny hand-made cut whose delivered frames are made from the cut itself."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from animecheck import config
from animecheck.checks.runner import ALL_CHECKS, run_all
from animecheck.checks.timing import Event, TimingCheck, compare_changes
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.report.overlay import render_frame
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures.builder import PALETTE

W, H = 160, 90


# ---------------------------------------------------------------- the matching, on plain numbers

def test_identical_changes_have_no_events() -> None:
    assert compare_changes([3, 6, 9], [3, 6, 9], [3, 6, 9], 2) == []


def test_one_boundary_a_frame_late_is_one_shift() -> None:
    assert compare_changes([3, 6, 9], [3, 6, 9], [3, 7, 9], 2) == [Event("shift", 6, 1), Event("shift", 9, -1)]


def test_a_frame_added_earlier_moves_everything_after_it_and_is_said_once() -> None:
    assert compare_changes([3, 6, 9, 12], [3, 6, 9, 12], [3, 7, 10, 13], 2) == [Event("shift", 6, 1)]


def test_a_missing_and_an_extra_change() -> None:
    assert compare_changes([3, 6, 9], [3, 6, 9], [3, 9], 2) == [Event("missing", 6)]
    assert compare_changes([3, 9], [3, 9], [3, 6, 9], 2) == [Event("extra", 6)]


def test_a_change_too_far_away_is_a_missing_one_and_an_extra_one_not_a_shift() -> None:
    assert compare_changes([10], [10], [14], 2) == [Event("missing", 10), Event("extra", 14)]


def test_a_delivered_change_near_a_sheet_change_that_is_too_small_to_demand_is_not_extra() -> None:
    assert compare_changes([3], [3, 6], [3, 6], 2) == []
    assert compare_changes([3], [3, 6], [3, 7], 2) == []


# ---------------------------------------------------------------- a tiny cut and its delivered frames

def make_cut(root: Path, durations: list[int], *, tiny_last: bool = False) -> Path:
    """One layer; drawing k is a skin-coloured block at its own place (a visible change), or, for the last drawing when ``tiny_last``, the previous block plus one dot."""
    (root / "line").mkdir(parents=True)
    (root / "paint").mkdir()
    rows = ["frame,A"]
    f = 1
    for k, d in enumerate(durations, start=1):
        x = 10 + 28 * (k - 1)
        paint = np.zeros((H, W, 4), np.uint8)
        line = np.zeros((H, W, 4), np.uint8)
        px = x - 28 if (tiny_last and k == len(durations)) else x
        paint[20:70, px : px + 24] = (255, 220, 190, 255)
        if tiny_last and k == len(durations):
            paint[5:7, 150:152] = (255, 220, 190, 255)
        line[20, px : px + 24] = (20, 15, 15, 255)
        Image.fromarray(paint).save(root / "paint" / f"A_{k:04d}.png")
        Image.fromarray(line).save(root / "line" / f"A_{k:04d}.png")
        rows += [f"{f + i},{k:04d}" for i in range(d)]
        f += d
    (root / "timesheet.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "T1", "width": W, "height": H, "fps": 24, "layers": ["A"]}), encoding="utf-8")
    return root


def render_all(cut_dir: Path) -> list[Image.Image]:
    cut = load_cut(cut_dir)
    return [render_frame(cut, f) for f in cut.timesheet.frames]


def deliver(cut_dir: Path, images: list[Image.Image], name: str = "delivered") -> None:
    folder = cut_dir / name
    folder.mkdir(exist_ok=True)
    for i, im in enumerate(images, start=1):
        im.save(folder / f"{i:04d}.png")
    meta = json.loads((cut_dir / "cut.json").read_text(encoding="utf-8"))
    meta["delivered"] = name
    (cut_dir / "cut.json").write_text(json.dumps(meta), encoding="utf-8")


def flags_of(cut_dir: Path) -> list:  # type: ignore[type-arg]
    return TimingCheck().run(load_cut(cut_dir))


DUR = [2, 3, 2, 3]  # 10 frames, changes at 3, 6, 8


def test_a_delivery_that_follows_the_sheet_has_no_flags(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    deliver(cut, render_all(cut))
    assert flags_of(cut) == []


def test_a_cut_without_delivered_frames_says_nothing(tmp_path: Path) -> None:
    assert flags_of(make_cut(tmp_path / "c", DUR)) == []


def test_a_drawing_held_one_frame_longer_in_the_delivery_is_found_with_the_durations(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    imgs = render_all(cut)
    imgs[5] = imgs[1 + 1]  # frame 6 (the first of drawing 3) still shows drawing 2: drawing 2 lasts 4 frames, drawing 3 only 1
    deliver(cut, imgs)
    found = flags_of(cut)
    shifts = [f for f in found if f.code == "TIMING_MISMATCH" and f.frames == [6]]
    assert len(shifts) == 1
    f = shifts[0]
    assert (f.layer, f.drawing) == ("A", "0002") and "3コマ" in f.message_ja and "4コマ" in f.message_ja and "3 frames" in f.expected and "4 frames" in f.found
    assert f.confidence == config.TIMING_CONFIDENCE and f.bbox is None


def test_an_added_frame_is_one_shift_and_a_frame_count_flag(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    imgs = render_all(cut)
    imgs.insert(1, imgs[0])  # drawing 1 lasts 3 frames: everything after moves one frame later
    deliver(cut, imgs)
    found = flags_of(cut)
    counts = [f for f in found if f.frames == []]
    shifts = [f for f in found if f.frames]
    assert len(counts) == 1 and "11コマ" in counts[0].message_ja and "10コマ" in counts[0].message_ja and counts[0].confidence == config.TIMING_COUNT_CONFIDENCE
    assert len(shifts) == 1 and shifts[0].frames == [3]


def test_a_change_the_delivery_does_not_make_is_found(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    imgs = render_all(cut)
    imgs[2] = imgs[1]  # frame 3 should show drawing 2 but still shows drawing 1... and so on for the rest of its run
    imgs[3] = imgs[1]
    imgs[4] = imgs[1]
    deliver(cut, imgs)
    found = flags_of(cut)
    assert found and all(f.code == "TIMING_MISMATCH" and f.confidence >= 0.6 for f in found)


def test_a_missing_drawing_change_is_reported_as_missing(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", [3, 3, 3, 3])
    imgs = render_all(cut)
    for i in range(3, 6):
        imgs[i] = imgs[2]  # drawing 2 never appears: drawing 1 simply continues
    deliver(cut, imgs)
    found = flags_of(cut)
    assert any("切り替わっていません" in f.message_ja and f.frames == [4] for f in found)


def test_a_delivery_that_never_holds_a_picture_is_not_judged(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    imgs = []
    for i in range(10):  # a camera move: every frame differs from the one before
        a = np.zeros((H, W, 3), np.uint8)
        a[:, :] = 40
        a[10:60, 5 + 9 * i : 25 + 9 * i] = 220
        imgs.append(Image.fromarray(a))
    deliver(cut, imgs)
    assert flags_of(cut) == []


def test_a_drawing_change_too_small_to_see_is_not_demanded_of_the_delivery(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", [2, 2, 2, 2], tiny_last=True)
    imgs = render_all(cut)
    for i in (6, 7):
        imgs[i] = imgs[5]  # the delivery holds the previous picture through the tiny change
    assert flags_of(cut) == [], "no delivered frames yet"
    deliver(cut, imgs)
    assert flags_of(cut) == []


def test_a_video_delivery_is_read_too(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    imgs = render_all(cut)
    imgs[5] = imgs[2]
    path = cut / "delivered.mp4"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24, (W, H))
    for im in imgs:
        w.write(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR))
    w.release()
    meta = json.loads((cut / "cut.json").read_text(encoding="utf-8"))
    meta["delivered"] = "delivered.mp4"
    (cut / "cut.json").write_text(json.dumps(meta), encoding="utf-8")
    found = flags_of(cut)
    assert [f.frames for f in found] == [[6], [8]], [f.message_en for f in found]  # drawing 2 is a frame too long and drawing 3 a frame too short: two durations differ


def test_a_delivered_path_that_does_not_exist_is_refused_by_the_loader(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    meta = json.loads((cut / "cut.json").read_text(encoding="utf-8"))
    meta["delivered"] = "nope"
    (cut / "cut.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(CutFormatError, match="delivered frames not found"):
        load_cut(cut)


def test_unreadable_delivered_frames_are_said_not_skipped(tmp_path: Path) -> None:
    cut = make_cut(tmp_path / "c", DUR)
    deliver(cut, render_all(cut))
    (cut / "delivered" / "0004.png").write_bytes(b"not a picture")
    found = flags_of(cut)
    assert len(found) == 1 and found[0].frames == [] and "0004.png" in found[0].message_en and found[0].confidence == config.TIMING_UNREADABLE_CONFIDENCE


# ---------------------------------------------------------------- the whole run

def test_the_check_is_registered_and_costs_nothing_on_a_clean_synthetic_cut(tmp_path: Path) -> None:
    assert TimingCheck in ALL_CHECKS and "TIMING_MISMATCH" in config.CODES
    clean = generate_cut(tmp_path / "clean", GenerateParams(seed=2, width=320, height=180, drawings=6))
    report = run_all(load_cut(clean))
    assert [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE] == []
    deliver(clean, render_all(clean))  # the cut's own frames as the delivery: still nothing
    report = run_all(load_cut(clean))
    assert [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE] == []


def test_the_words_exist_in_every_language() -> None:
    from animecheck import i18n

    for lang in ("ja", "en", "zh", "ko", "vi"):
        assert i18n.label("TIMING_MISMATCH", lang) != "TIMING_MISMATCH" and i18n.what("TIMING_MISMATCH", lang)
    assert config.CODE_LABELS["ja"]["TIMING_MISMATCH"] == "タイミング違い"
