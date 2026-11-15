"""False-alarm filter v0 (SPEC 18): numpy only, off by default, only ever lowers a shown flag, never accepts a recall loss on its training data."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck import cli, config, falsealarm as fa
from animecheck.schemas import Flag

ROOT = Path(__file__).resolve().parent.parent


def flag(code: str = "DUST", conf: float = 0.9, bbox=(10, 10, 6, 6), drawing: str = "0001") -> Flag:  # type: ignore[no-untyped-def]
    return Flag(code=code, layer="A", drawing=drawing, frames=[1], bbox=bbox, confidence=conf, severity="medium", message_ja="日本語", message_en="English", expected="e", found="f")


def row(cut: str, code: str, conf: float, hits: list[int], crop_dark: float) -> fa.Row:
    crop = np.full((20, 20, 3), 255, np.uint8)
    crop[: int(20 * crop_dark)] = 0  # a share of the crop is ink
    return fa.Row(cut=cut, code=code, confidence=conf, hits=hits, features=fa.featurize(code, (5, 5, 6, 6), conf, crop).tolist())


# ---- features

def test_the_feature_vector_has_one_entry_per_name_and_is_deterministic() -> None:
    crop = np.random.default_rng(1).integers(0, 255, (30, 40, 3)).astype(np.uint8)
    a, b = fa.featurize("DUST", (1, 2, 3, 4), 0.9, crop), fa.featurize("DUST", (1, 2, 3, 4), 0.9, crop)
    assert a.shape == (len(fa.FEATURE_NAMES),) and (a == b).all() and np.isfinite(a).all()
    assert len(set(fa.FEATURE_NAMES)) == len(fa.FEATURE_NAMES)
    i = fa.FEATURE_NAMES.index("code_DUST")
    assert a[i] == 1.0 and a[fa.FEATURE_NAMES.index("code_LINE_GAP")] == 0.0 and a[fa.FEATURE_NAMES.index("code_DUST_x_conf")] == pytest.approx(0.9)


def test_a_flag_without_a_box_or_a_crop_still_has_features() -> None:
    v = fa.featurize("FRAME_ORDER", None, 1.0, None)
    assert np.isfinite(v).all() and v[fa.FEATURE_NAMES.index("has_box")] == 0.0 and v[fa.FEATURE_NAMES.index("lum_mean")] == 0.0


def test_crop_statistics_describe_the_picture() -> None:
    white, black = np.full((10, 10, 3), 255, np.uint8), np.zeros((10, 10, 3), np.uint8)
    sw, sb = dict(zip(fa.CROP_FEATURES, fa.crop_stats(white))), dict(zip(fa.CROP_FEATURES, fa.crop_stats(black)))
    assert sw["lum_mean"] == 1.0 and sw["ink"] == 0.0 and sw["not_paper"] == 0.0 and sw["edges"] == 0.0
    assert sb["lum_mean"] == 0.0 and sb["ink"] == 1.0 and sb["not_paper"] == 1.0
    red = np.zeros((10, 10, 3), np.uint8)
    red[..., 0] = 255
    assert dict(zip(fa.CROP_FEATURES, fa.crop_stats(red)))["saturation"] == 1.0


# ---- training

def separable() -> list[fa.Row]:
    rows = []
    for i in range(40):
        rows.append(row(f"c{i}", "DUST", 0.9, [0], 0.0))  # right: a clean crop
        rows.append(row(f"c{i}", "DUST", 0.9, [], 0.9))  # a false alarm: mostly ink
        rows.append(row(f"c{i}", "LINE_GAP", 0.8, [], 0.9))
    return rows


def test_it_learns_a_separable_problem() -> None:
    rows = separable()
    model = fa.train(np.array([r.features for r in rows]), np.array([1.0 if r.right else 0.0 for r in rows]))
    p = model.probability(np.array([r.features for r in rows]))
    right = np.array([r.right for r in rows])
    assert p[right].mean() > 0.8 and p[~right].mean() < 0.2
    assert model.n_train == len(rows) and model.n_false == int((~right).sum())


def test_the_threshold_never_loses_an_injected_error_on_the_training_data() -> None:
    rng = np.random.default_rng(3)
    rows = []
    for i in range(30):  # noisy: right flags sometimes look like false alarms
        dark = float(rng.choice([0.0, 0.0, 0.9]))
        rows.append(row(f"c{i}", "DUST", 0.9, [0], dark))
        rows.append(row(f"c{i}", "DUST", 0.9, [], float(rng.choice([0.0, 0.9]))))
    model = fa.train_rows(rows)
    injected = {f"c{i}": 1 for i in range(30)}
    off, on = fa.score_rows(rows, injected), fa.score_rows(rows, injected, fa.demote_mask(model, rows))
    assert on["found"] == off["found"] and on["recall"] == off["recall"]
    assert on["false_alarms"] <= off["false_alarms"] and on["precision"] >= off["precision"]


def test_an_error_with_only_one_flag_is_never_demoted() -> None:
    rows = [row("a", "DUST", 0.9, [0], 0.95)] + [row(f"c{i}", "DUST", 0.9, [0], 0.0) for i in range(20)] + [row(f"d{i}", "DUST", 0.9, [], 0.95) for i in range(20)]
    model = fa.train_rows(rows)
    mask = fa.demote_mask(model, rows)
    assert not mask[0]  # the one right flag that looks like a false alarm sets the threshold, so it is kept


def test_low_confidence_flags_are_not_judged_and_not_counted() -> None:
    rows = separable() + [row("z", "DUST", 0.5, [], 0.9)]
    model = fa.train_rows(rows)
    assert not fa.demote_mask(model, rows)[-1]
    assert fa.score_rows(rows, {"z": 0})["flags"] == len([r for r in rows if r.confidence >= 0.6])


def test_no_flag_to_learn_from_is_a_clear_error() -> None:
    with pytest.raises(ValueError, match="no flag"):
        fa.train_rows([row("a", "DUST", 0.5, [], 0.0)])


# ---- applying

def trained() -> fa.Model:
    return fa.train_rows(separable())


def test_apply_lowers_a_shown_flag_that_looks_like_a_false_alarm_and_never_raises_or_adds() -> None:
    model = trained()
    model.threshold = 0.99  # demote everything with a probability under 0.99
    dark = np.zeros((20, 20, 3), np.uint8)
    flags = [flag(conf=0.95), flag(conf=0.55, drawing="0002"), flag("FRAME_ORDER", 1.0, None, "0003")]
    out = fa.apply(flags, model, lambda f: dark)
    assert len(out) == 3
    assert out[0].confidence == fa.DEMOTED_CONFIDENCE and out[0].severity == "low" and "誤検出の可能性" in out[0].message_ja and "false alarm" in out[0].message_en
    assert out[1].confidence == 0.55  # below the line already: untouched
    assert all(o.confidence <= f.confidence for o, f in zip(out, flags))
    assert flags[0].confidence == 0.95  # the input is not changed


def test_a_threshold_of_zero_changes_nothing() -> None:
    model = trained()
    model.threshold = 0.0
    flags = [flag(conf=0.95)]
    assert fa.apply(flags, model, lambda f: np.zeros((20, 20, 3), np.uint8)) == flags


def test_model_file_round_trip_and_a_changed_feature_list_is_refused(tmp_path: Path) -> None:
    model = trained()
    model.save(tmp_path / "m.json")
    again = fa.Model.load(tmp_path / "m.json")
    assert again == model
    data = json.loads((tmp_path / "m.json").read_text())
    data["names"] = data["names"][:-1]
    (tmp_path / "old.json").write_text(json.dumps(data))
    with pytest.raises(ValueError, match="different feature list"):
        fa.Model.load(tmp_path / "old.json")


# ---- feedback rows

def test_feedback_rows_become_training_rows(tmp_path: Path) -> None:
    crops = tmp_path / "fb_crops"
    crops.mkdir()
    Image.fromarray(np.full((30, 30, 3), 255, np.uint8)).save(crops / "a.png")
    lines = [
        {"cut": "c", "code": "DUST", "layer": "A", "drawing": "0001", "bbox": [1, 1, 5, 5], "confidence": 0.9, "label": "correct", "crop": "fb_crops/a.png"},
        {"cut": "c", "code": "LINE_GAP", "layer": "A", "drawing": "0001", "bbox": [1, 1, 5, 5], "confidence": 0.8, "label": "false_alarm", "crop": "fb_crops/missing.png"},
        {"cut": "c", "code": "FRAME_ORDER", "layer": "A", "drawing": "0002", "bbox": None, "confidence": 1.0, "label": "correct", "crop": None},
    ]
    (tmp_path / "fb.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    rows = fa.rows_from_feedback(tmp_path / "fb.jsonl")
    assert [r.right for r in rows] == [True, False, True] and all(len(r.features) == len(fa.FEATURE_NAMES) for r in rows)
    assert len({r.cut for r in rows}) == 3  # each is its own "cut"


# ---- off by default, numpy only

def test_the_filter_is_not_part_of_the_checks_and_nothing_loads_it_by_default() -> None:
    code = "import sys; import animecheck.checks.runner, animecheck.cli; print('animecheck.falsealarm' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    assert out == "False"


def test_only_numpy_is_used() -> None:
    text = (ROOT / "animecheck" / "falsealarm.py").read_text(encoding="utf-8")
    for banned in ("sklearn", "scipy", "torch", "tensorflow", "requests", "urllib", "socket"):
        assert banned not in text


def test_check_without_the_option_is_unchanged_and_with_it_demotes(tmp_path: Path) -> None:
    from animecheck.synthetic.generate import GenerateParams, generate_cut
    from animecheck.synthetic.inject import inject_errors

    clean = generate_cut(tmp_path / "c", GenerateParams(seed=1, width=480, height=270, drawings=4))
    inject_errors(clean, tmp_path / "c_broken", n_errors=6, seed=7)
    plain = CliRunner().invoke(cli.app, ["check", str(tmp_path / "c_broken"), "--out", str(tmp_path / "a.html")])
    assert plain.exit_code == 0
    model = trained()
    model.threshold = 1.01  # demote every shown flag
    model.save(tmp_path / "m.json")
    on = CliRunner().invoke(cli.app, ["check", str(tmp_path / "c_broken"), "--out", str(tmp_path / "b.html"), "--false-alarm-filter", str(tmp_path / "m.json")])
    assert on.exit_code == 0 and "0 problems found" in on.output and "problems found" in plain.output and "0 problems found" not in plain.output
    flags = json.loads((tmp_path / "b.json").read_text(encoding="utf-8"))["flags"]
    assert flags and all(f["confidence"] < config.REPORT_MIN_CONFIDENCE for f in flags)
    bad = CliRunner().invoke(cli.app, ["check", str(tmp_path / "c_broken"), "--out", str(tmp_path / "c.html"), "--false-alarm-filter", str(tmp_path / "nope.json")])
    assert bad.exit_code == 1
