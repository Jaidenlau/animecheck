from pathlib import Path

import pytest

from animecheck.eval.score import (
    CodeScore,
    Truth,
    format_table,
    load_truth,
    merge,
    score_cut,
    score_folders,
)
from animecheck.schemas import Flag

TRUTH = Path(__file__).parent / "fixtures" / "truth.json"


def flag(code: str, drawing: str, bbox: tuple[int, int, int, int] | None, conf: float = 0.9, layer: str = "A") -> Flag:
    """bbox is x, y, w, h as in Flag."""
    return Flag(code=code, layer=layer, drawing=drawing, frames=[1], bbox=bbox, confidence=conf, severity="medium",
                message_ja="x", message_en="x", expected="x", found="x")


FLAGS = [
    flag("WRONG_COLOR", "0005", (820, 310, 100, 100)),   # inside the truth box: hit
    flag("WRONG_COLOR", "0005", (812, 300, 50, 50)),     # second flag on the same error: not a false alarm
    flag("WRONG_COLOR", "0008", (90, 90, 50, 50)),       # 4% overlap: false alarm, truth 0008 missed
    flag("DUST", "0002", (1500, 900, 6, 6)),             # hit
    flag("DUST", "0004", (100, 100, 4, 4)),              # right place, wrong drawing: false alarm
    flag("MISSED_PAINT", "0006", (230, 200, 60, 60)),    # 50% overlap: hit
    flag("FRAME_ORDER", "0007", None),                   # frame-level: drawing match is enough
    flag("FLICKER", "0003", (0, 0, 5, 5), conf=0.5),     # below 0.6: ignored by default
]


def test_truth_loads_from_spec_json() -> None:
    truth = load_truth(TRUTH)
    assert isinstance(truth, Truth)
    assert truth.cut_id == "001" and len(truth.errors) == 6
    assert truth.errors[0].bbox == (812, 300, 940, 420)
    assert truth.errors[-1].bbox is None


def test_scores_per_code_against_hand_made_truth() -> None:
    s = score_cut(load_truth(TRUTH), FLAGS)
    assert s["WRONG_COLOR"] == CodeScore(injected=2, found=1, flags=3, true_flags=2, false_alarms=1)
    assert s["DUST"] == CodeScore(injected=2, found=1, flags=2, true_flags=1, false_alarms=1)
    assert s["MISSED_PAINT"] == CodeScore(injected=1, found=1, flags=1, true_flags=1, false_alarms=0)
    assert s["FRAME_ORDER"] == CodeScore(injected=1, found=1, flags=1, true_flags=1, false_alarms=0)
    assert "FLICKER" not in s  # its only flag is under the report threshold


def test_derived_numbers() -> None:
    s = score_cut(load_truth(TRUTH), FLAGS)["WRONG_COLOR"]
    assert s.missed == 1
    assert s.precision == pytest.approx(2 / 3)
    assert s.recall == pytest.approx(0.5)


def test_low_confidence_flags_count_when_asked() -> None:
    s = score_cut(load_truth(TRUTH), FLAGS, min_confidence=0.0)
    assert s["FLICKER"] == CodeScore(injected=0, found=0, flags=1, true_flags=0, false_alarms=1)
    assert s["FLICKER"].precision == 0.0 and s["FLICKER"].recall is None


def test_wrong_layer_does_not_match() -> None:
    truth = load_truth(TRUTH)
    s = score_cut(truth, [flag("FRAME_ORDER", "0007", None, layer="B")])
    assert s["FRAME_ORDER"].found == 0 and s["FRAME_ORDER"].false_alarms == 1


def test_clean_cut_with_no_flags_scores_nothing() -> None:
    assert score_cut(Truth(cut_id="001", errors=[]), []) == {}


def test_merge_adds_counts_across_cuts() -> None:
    one = score_cut(load_truth(TRUTH), FLAGS)
    both = merge([one, one])
    assert both["DUST"] == CodeScore(injected=4, found=2, flags=4, true_flags=2, false_alarms=2)


def test_table_has_the_spec_columns_and_one_row_per_code() -> None:
    table = format_table(score_cut(load_truth(TRUTH), FLAGS))
    lines = table.splitlines()
    assert lines[0].split() == ["code", "injected", "found", "missed", "false_alarms", "precision", "recall"]
    rows = {ln.split()[0]: ln.split() for ln in lines[1:]}
    assert rows["WRONG_COLOR"] == ["WRONG_COLOR", "2", "1", "1", "1", "0.67", "0.50"]
    assert rows["MISSED_PAINT"] == ["MISSED_PAINT", "1", "1", "0", "0", "1.00", "1.00"]
    assert [ln.split()[0] for ln in lines[1:]] == ["WRONG_COLOR", "MISSED_PAINT", "DUST", "FRAME_ORDER"]  # config.CODES order


def test_table_shows_a_dash_when_a_ratio_is_undefined() -> None:
    table = format_table(score_cut(Truth(cut_id="x", errors=[]), [flag("DUST", "0001", (1, 1, 1, 1))]))
    assert table.splitlines()[1].split() == ["DUST", "0", "0", "0", "1", "0.00", "-"]


def test_score_folders_runs_the_checker_on_every_broken_folder(tmp_path: Path) -> None:
    for name in ("cut_001_broken", "cut_002_broken", "cut_001"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "truth.json").write_text(TRUTH.read_text(encoding="utf-8"), encoding="utf-8")
    seen: list[str] = []

    def runner(folder: Path) -> list[Flag]:
        seen.append(folder.name)
        return FLAGS

    scores = score_folders(tmp_path, runner)
    assert seen == ["cut_001_broken", "cut_002_broken"]  # the clean folder is not scored
    assert scores["DUST"].injected == 4 and scores["DUST"].found == 2
