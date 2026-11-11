"""Inspector feedback: saved locally next to the cut, summarised per check."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from animecheck import feedback as fb
from animecheck.cli import app
from animecheck.io.cut_folder import load_cut
from animecheck.checks.runner import run_all
from animecheck.report.html import render_html

CUTS = Path(__file__).parent / "fixtures" / "cuts"


def entry(verdict: str, code: str = "WRONG_COLOR", drawing: str = "0001") -> fb.Entry:
    return fb.Entry(verdict=verdict, code=code, layer="A", drawing=drawing, bbox=(1, 2, 3, 4), confidence=0.9)  # type: ignore[arg-type]


def test_a_decision_is_saved_next_to_the_cut_and_not_inside_it(tmp_path: Path) -> None:
    cut = tmp_path / "ep" / "c001"
    shutil.copytree(CUTS / "wrong_color", cut)
    before = sorted(p.relative_to(cut) for p in cut.rglob("*"))
    fb.set_verdict(cut, entry("correct"), "k1")
    assert (tmp_path / "ep" / "feedback.json").is_file()
    assert sorted(p.relative_to(cut) for p in cut.rglob("*")) == before  # the cut folder is untouched
    saved = json.loads((tmp_path / "ep" / "feedback.json").read_text(encoding="utf-8"))
    assert saved["cuts"]["c001"]["flags"]["k1"]["verdict"] == "correct" and saved["cuts"]["c001"]["flags"]["k1"]["at"]


def test_a_later_click_replaces_and_none_takes_it_back(tmp_path: Path) -> None:
    cut = tmp_path / "c001"
    cut.mkdir()
    fb.set_verdict(cut, entry("correct"), "k1")
    fb.set_verdict(cut, entry("false_alarm"), "k1")
    assert fb.verdicts(cut) == {"k1": "false_alarm"}
    fb.set_verdict(cut, None, "k1")
    assert fb.verdicts(cut) == {} and fb.load(fb.feedback_path(cut)).cuts == {}


def test_summary_counts_accepted_and_rejected_per_check_with_precision(tmp_path: Path) -> None:
    for name, flags in (("c001", [("a", "correct", "DUST"), ("b", "correct", "DUST"), ("c", "false_alarm", "DUST"), ("d", "false_alarm", "LINE_GAP")]),
                        ("c002", [("a", "correct", "DUST"), ("b", "correct", "LINE_GAP")])):
        cut = tmp_path / name
        cut.mkdir()
        for key, verdict, code in flags:
            fb.set_verdict(cut, entry(verdict, code), key)
    tallies = {t.code: t for t in fb.summarize(fb.load(tmp_path / "feedback.json"))}
    assert (tallies["DUST"].accepted, tallies["DUST"].rejected) == (3, 1) and tallies["DUST"].precision == 0.75
    assert (tallies["LINE_GAP"].accepted, tallies["LINE_GAP"].rejected) == (1, 1) and tallies["LINE_GAP"].precision == 0.5
    only = {t.code: t for t in fb.summarize(fb.load(tmp_path / "feedback.json"), "c002")}
    assert only["DUST"].accepted == 1 and only["LINE_GAP"].accepted == 1
    text = fb.format_summary(list(tallies.values()))
    assert "DUST" in text and "0.75" in text and "all" in text


def test_precision_is_not_a_number_before_anything_is_decided() -> None:
    assert fb.CheckTally(code="DUST").precision is None
    assert "n/a" in fb.format_summary([])


def test_feedback_summary_command_for_an_episode_and_for_one_cut(tmp_path: Path) -> None:
    ep = tmp_path / "ep"
    for name in ("c001", "c002"):
        (ep / name).mkdir(parents=True)
        (ep / name / "cut.json").write_text("{}", encoding="utf-8")
    fb.set_verdict(ep / "c001", entry("correct", "DUST"), "a")
    fb.set_verdict(ep / "c002", entry("false_alarm", "DUST"), "a")
    both = CliRunner().invoke(app, ["feedback-summary", str(ep)])
    assert both.exit_code == 0 and "DUST" in both.output and "0.50" in both.output
    one = CliRunner().invoke(app, ["feedback-summary", str(ep / "c001")])
    assert one.exit_code == 0 and "1.00" in one.output


def test_feedback_summary_without_a_file_or_folder_fails_cleanly(tmp_path: Path) -> None:
    assert CliRunner().invoke(app, ["feedback-summary", str(tmp_path)]).exit_code == 1
    assert CliRunner().invoke(app, ["feedback-summary", str(tmp_path / "nope")]).exit_code == 1
    (tmp_path / "feedback.json").write_text("{not json", encoding="utf-8")
    assert CliRunner().invoke(app, ["feedback-summary", str(tmp_path)]).exit_code == 1


def test_report_has_the_two_buttons_only_for_the_web_ui_and_marks_saved_ones() -> None:
    cut = load_cut(CUTS / "wrong_color")
    report = run_all(cut)
    plain = render_html(cut, report)
    assert "正しい" not in plain and 'class="fb"' not in plain  # saved and batch reports stay static
    page = render_html(cut, report, feedback=True)
    assert "正しい" in page and "誤検出" in page and page.count('class="fb"') == len(report.flags)
    flag = report.flags[0]
    marked = render_html(cut, report, feedback=True, verdicts={fb.key_of(flag): "false_alarm"})
    assert 'data-verdict="false_alarm" class="on"' in marked and 'data-verdict="correct" class=""' in marked
