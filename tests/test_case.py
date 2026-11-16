"""Step 48, the free check: intake, review verdicts, export of only the confirmed flags, and purge. Real checks on the committed demo cut and on a tiny hand-made clip."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import socket
import threading
import time
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
import uvicorn
from typer.testing import CliRunner

from animecheck import case as cases
from animecheck import cli
from animecheck import feedback as fb
from animecheck.cli import app
from animecheck.video import feedback as vfb
from animecheck.video.schemas import VideoReport
from animecheck.web.app import create_app
from tests.test_video_checks import _scene, pan, write

DEMO = Path(__file__).resolve().parent.parent / "demo" / "cut_flagged"
STUDIO = "ひなた工房"


def digest(root: Path) -> dict[str, str]:
    files = [root] if root.is_file() else [p for p in sorted(root.rglob("*")) if p.is_file()]
    return {p.name if root.is_file() else p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def run(*args: str, input: str | None = None):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(app, list(args), input=input)


@pytest.fixture(scope="module")
def base_case(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("cases")
    case_dir, _ = cases.intake(DEMO, STUDIO, root)
    return case_dir


@pytest.fixture()
def case_dir(base_case: Path, tmp_path: Path) -> Path:
    return shutil.copytree(base_case, tmp_path / "cases" / base_case.name, symlinks=True)


def mark(case_dir: Path, verdicts: list[str | None]) -> list[cases.Item]:
    """Mark the shown flags in order, as the review screen's buttons do (the same fb.set_verdict the page's /api/feedback calls)."""
    c = cases.load_case(case_dir)
    its = [i for i in cases.items(case_dir, c) if i.shown]
    for it, v in zip(its, verdicts):
        if v is not None:
            f = it.flag
            fb.set_verdict(cases.cut_folder(case_dir, c), fb.Entry(verdict=v, code=f.code, layer=f.layer, drawing=f.drawing, bbox=f.bbox, confidence=f.confidence), fb.key_of(f))  # type: ignore[arg-type,attr-defined]
    return cases.items(case_dir, c)


# ---------------------------------------------------------------- intake

def test_intake_makes_a_case_with_a_copy_a_draft_and_a_purge_date(tmp_path: Path) -> None:
    before = digest(DEMO)
    res = run("intake", str(DEMO), "--studio", STUDIO, "--root", str(tmp_path / "cases"), "--no-review")
    assert res.exit_code == 0, res.output
    (case_dir,) = [p for p in (tmp_path / "cases").iterdir()]
    assert case_dir.name == f"{date.today():%Y%m%d}-01" and STUDIO not in str(case_dir), "the studio's name is never in a path"
    c = cases.load_case(case_dir)
    assert (c.studio, c.kind, c.status, c.shown) == (STUDIO, "cel", "checked", 9)
    assert date.fromisoformat(c.purge_by) - date.fromisoformat(c.created) == timedelta(days=30)
    assert (case_dir / "delivery" / "cut.json").is_file() and (case_dir / "run" / "report.html").is_file() and (case_dir / "run" / "report.json").is_file()
    assert digest(DEMO) == before, "the original is never touched"
    assert digest(case_dir / "delivery") == before, "the case holds an exact copy"
    for needle in ("削除期限", "Purge by", c.purge_by, "30", f"animecheck purge {case_dir}", "元のファイル", "export-case", "purge"):
        assert needle in res.output, needle
    assert "nothing is reviewed or sent" in res.output


def test_a_second_case_on_the_same_day_gets_the_next_number(tmp_path: Path) -> None:
    for n in (1, 2):
        d, _ = cases.intake(DEMO, STUDIO, tmp_path / "cases")
        assert d.name.endswith(f"-0{n}")


def test_intake_refuses_clearly_and_leaves_no_case_behind(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    odd = tmp_path / "odd"
    odd.mkdir()
    (odd / "x.docx").write_bytes(b"x")
    two = tmp_path / "two"
    two.mkdir()
    for n in (1, 2):
        (two / f"c{n}.mp4").write_bytes(b"x")
    empty = tmp_path / "empty"
    empty.mkdir()
    for src, studio, words in ((tmp_path / "nope", STUDIO, "見つかりません"), (DEMO, "  ", "--studio"), (odd, STUDIO, "No supported format"), (two, STUDIO, "動画が2本"), (empty, STUDIO, "空のフォルダ")):
        res = run("intake", str(src), "--studio", studio, "--root", str(root), "--no-review")
        assert res.exit_code == 1 and words in res.output and "Traceback" not in res.output, (src, res.output)
    assert not root.exists() or list(root.iterdir()) == [], "a refused intake leaves no case folder"


def test_a_cloud_synced_cases_folder_is_warned_about(tmp_path: Path) -> None:
    home = tmp_path / "home"
    assert cases.sync_warning(home / "cases", home) is None
    for sub in ("OneDrive", "Dropbox/cases", "Google Drive/x", "Library/Mobile Documents/com~apple~CloudDocs/cases"):
        w = cases.sync_warning(home / sub, home)
        assert w and "WARNING" in w and "警告" in w, sub
    (home / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "Desktop").mkdir(parents=True)  # iCloud syncs the Desktop
    assert cases.sync_warning(home / "Desktop" / "passato-data" / "cases", home) is not None
    assert cases.sync_warning(home / "elsewhere", home) is None


# ---------------------------------------------------------------- the review, read back

def test_the_verdicts_the_review_screen_saves_are_counted(case_dir: Path) -> None:
    its = mark(case_dir, ["correct", "correct", "false_alarm", "correct", None])
    ok, bad, open_ = cases.totals(its)
    assert (ok, bad, open_) == (3, 1, 5)
    t = cases.tally(its)
    assert sum(v["true"] for v in t.values()) == 3 and sum(v["false"] for v in t.values()) == 1 and sum(v["unreviewed"] for v in t.values()) == 5


def test_review_opens_the_apps_own_screen_on_the_right_files(case_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, dict] = {}  # type: ignore[type-arg]
    monkeypatch.setattr(cli, "serve_cmd", lambda **k: calls.setdefault("cel", k))
    monkeypatch.setattr(cli, "serve_video_cmd", lambda **k: calls.setdefault("video", k))
    res = run("review", str(case_dir), "--no-open")
    assert res.exit_code == 0 and list(calls) == ["cel"]
    assert calls["cel"]["demo_cut"] == case_dir / "delivery" and calls["cel"]["start"] == case_dir and calls["cel"]["open_browser"] is False
    assert "未確認 9" in res.output and "review" in res.output


def test_the_real_review_screen_saves_what_the_export_reads(case_dir: Path) -> None:
    """Start the app's own review server on the case, mark every flag through its /api/feedback (as the buttons do), and export: only what was clicked 正しい is in send/."""
    c = cases.load_case(case_dir)
    cut = cases.cut_folder(case_dir, c)
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token="t", start_dir=cut.parent, demo=cut), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started

    def post(path: str, body: dict) -> dict:  # type: ignore[type-arg]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
        conn.request("POST", path, body=json.dumps(body), headers={"X-AnimeCheck-Token": "t", "Content-Type": "application/json"})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert resp.status == 200, data
        return data  # type: ignore[no-any-return]

    try:
        flags = [f for f in post("/api/check", {"path": str(cut)})["flags"] if not f["low"]]
        assert len(flags) == c.shown
        for n, f in enumerate(flags):
            post("/api/feedback", {"path": str(cut), "verdict": "correct" if n % 3 == 0 else "false_alarm", "code": f["code"], "layer": f["layer"], "drawing": f["drawing"], "bbox": f["bbox"], "confidence": f["confidence"]})
    finally:
        server.should_exit = True
        thread.join(10)
    its = cases.items(case_dir, c)
    assert cases.totals(its) == (3, 6, 0)
    assert run("export-case", str(case_dir)).exit_code == 0
    assert len(json.loads((case_dir / "send" / "report.json").read_text(encoding="utf-8"))["flags"]) == 3


# ---------------------------------------------------------------- export of the confirmed flags only

def test_export_stops_when_flags_are_not_reviewed(case_dir: Path) -> None:
    mark(case_dir, ["correct", "false_alarm"])
    res = run("export-case", str(case_dir))
    assert res.exit_code == 1 and "7件" in res.output and "have not been reviewed" in res.output
    assert not (case_dir / "send").exists()


def test_only_the_confirmed_flags_are_exported(case_dir: Path) -> None:
    its = mark(case_dir, ["correct", "false_alarm", "correct", "false_alarm", "correct", "false_alarm", "correct", "false_alarm", "false_alarm"])
    confirmed = [i for i in its if i.verdict == "correct"]
    res = run("export-case", str(case_dir))
    assert res.exit_code == 0, res.output
    send = case_dir / "send"
    assert {p.name for p in send.iterdir() if p.is_file()} >= {"report.html", "report.json", "retake_list_ja.xlsx", "retake_list_ja.html"}
    rep = json.loads((send / "report.json").read_text(encoding="utf-8"))
    assert [(f["code"], f["layer"], f["drawing"], f["frames"]) for f in rep["flags"]] == [(i.flag.code, i.flag.layer, i.flag.drawing, i.flag.frames) for i in confirmed]  # type: ignore[attr-defined]
    page = (send / "report.html").read_text(encoding="utf-8")
    assert 'lang="ja"' in page and len(confirmed) == 4
    sheet = (send / "retake_list_ja.html").read_text(encoding="utf-8")
    rejected_labels = {i.flag.message_ja for i in its if i.verdict == "false_alarm"} - {i.flag.message_ja for i in confirmed}  # type: ignore[attr-defined]
    assert rejected_labels, "the check below would prove nothing"
    assert all(m not in sheet and m not in page for m in rejected_labels), "a false alarm never reaches the studio"
    assert "確認済み 4 件" in res.output and "誤検出 5 件" in res.output
    assert cases.load_case(case_dir).status == "exported"


def test_everything_marked_a_false_alarm_exports_a_clean_pass(case_dir: Path) -> None:
    mark(case_dir, ["false_alarm"] * 9)
    res = run("export-case", str(case_dir))
    assert res.exit_code == 0 and "確認済み 0 件" in res.output
    assert json.loads((case_dir / "send" / "report.json").read_text(encoding="utf-8"))["flags"] == []


def test_skip_unreviewed_sends_only_what_is_confirmed(case_dir: Path) -> None:
    mark(case_dir, ["correct", "correct"])
    assert run("export-case", str(case_dir), "--skip-unreviewed").exit_code == 0
    assert len(json.loads((case_dir / "send" / "report.json").read_text(encoding="utf-8"))["flags"]) == 2


def test_export_says_what_it_cannot_do(case_dir: Path, tmp_path: Path) -> None:
    assert run("export-case", str(tmp_path)).exit_code == 1
    mark(case_dir, ["correct"] * 9)
    bad = run("export-case", str(case_dir), "--lang", "fr")
    assert bad.exit_code == 1 and "--lang" in bad.output


# ---------------------------------------------------------------- purge

def test_purge_needs_an_export_and_a_yes(case_dir: Path) -> None:
    refused = run("purge", str(case_dir), "--yes")
    assert refused.exit_code == 1 and "export-case" in refused.output and (case_dir / "delivery").exists()
    mark(case_dir, ["correct"] * 9)
    assert run("export-case", str(case_dir)).exit_code == 0
    no = run("purge", str(case_dir), input="n\n")
    assert no.exit_code == 1 and "Nothing was deleted" in no.output and (case_dir / "delivery").exists()


def test_purge_deletes_everything_but_anonymous_counts(case_dir: Path) -> None:
    mark(case_dir, ["correct", "correct", "false_alarm", "correct", "correct", "false_alarm", "correct", "correct", "correct"])
    run("export-case", str(case_dir))
    res = run("purge", str(case_dir), "--yes")
    assert res.exit_code == 0 and "消去しました" in res.output and "元のファイル" in res.output
    assert sorted(p.name for p in case_dir.iterdir()) == ["counts.json"]
    text = (case_dir / "counts.json").read_text(encoding="utf-8")
    k = json.loads(text)
    assert sum(v["true"] for v in k["counts"].values()) == 7 and sum(v["false"] for v in k["counts"].values()) == 2 and k["kind"] == "cel" and k["purged"] == date.today().isoformat()
    for secret in (STUDIO, "cut_flagged", "delivery", case_dir.name, "ひなた"):
        assert secret not in text, f"counts.json must be anonymous: {secret}"
    assert set(k) == {"version", "app_version", "month", "kind", "shown", "counts", "purged"}
    again = run("purge", str(case_dir), "--yes")
    assert again.exit_code == 1 and "消去済み" in again.output


def test_force_purges_a_case_that_was_never_exported(case_dir: Path) -> None:
    res = run("purge", str(case_dir), "--yes", "--force")
    assert res.exit_code == 0 and sorted(p.name for p in case_dir.iterdir()) == ["counts.json"]
    assert json.loads((case_dir / "counts.json").read_text(encoding="utf-8"))["counts"]  # unreviewed counts are kept


def test_purge_only_ever_touches_a_case_folder(tmp_path: Path) -> None:
    folder = tmp_path / "my_work"
    folder.mkdir()
    (folder / "important.txt").write_text("mine", encoding="utf-8")
    res = run("purge", str(folder), "--yes", "--force")
    assert res.exit_code == 1 and "ケースフォルダではありません" in res.output and (folder / "important.txt").read_text(encoding="utf-8") == "mine"
    (folder / "case.json").write_text('{"marker": "something else"}', encoding="utf-8")
    assert run("purge", str(folder), "--yes", "--force").exit_code == 1 and (folder / "important.txt").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="creating a symbolic link needs a privilege on Windows")
def test_purge_removes_a_link_and_never_follows_it(case_dir: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("not the studio's", encoding="utf-8")
    os.symlink(outside, case_dir / "delivery" / "link")
    os.symlink(outside / "keep.txt", case_dir / "filelink")
    run("purge", str(case_dir), "--yes", "--force")
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "not the studio's"
    assert sorted(p.name for p in case_dir.iterdir()) == ["counts.json"]


# ---------------------------------------------------------------- listing and reminders

def test_cases_lists_status_and_marks_an_overdue_case(base_case: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "cases"
    shutil.copytree(base_case, root / base_case.name, symlinks=True)
    out = run("cases", "--root", str(root)).output
    assert base_case.name in out and STUDIO in out and "checked" in out and "OVERDUE" not in out
    monkeypatch.setattr(cases, "_today", lambda: date.today() + timedelta(days=31))
    late = run("cases", "--root", str(root)).output
    assert "期限超過" in late and f"animecheck purge {base_case.name}" in late
    run("purge", base_case.name, "--root", str(root), "--yes", "--force")
    assert "purged" in run("cases", "--root", str(root)).output and STUDIO not in run("cases", "--root", str(root)).output


# ---------------------------------------------------------------- footage

@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    frames = pan(_scene(1), 40)
    frames[15] = np.zeros_like(frames[15])  # one black frame: a BLANK_FRAME flag
    return write(tmp_path_factory.mktemp("clip") / "cut_a.mp4", frames)


def test_a_finished_clip_goes_through_the_same_four_steps(clip: Path, tmp_path: Path) -> None:
    before = digest(clip)
    res = run("intake", str(clip), "--studio", STUDIO, "--root", str(tmp_path / "cases"), "--no-review")
    assert res.exit_code == 0, res.output
    (case_dir,) = list((tmp_path / "cases").iterdir())
    c = cases.load_case(case_dir)
    assert c.kind == "video" and c.shown == 1 and (case_dir / "delivery" / "cut_a.mp4").is_file() and digest(clip) == before
    its = cases.items(case_dir, c)
    assert [(i.code, i.verdict) for i in its] == [("BLANK_FRAME", None)]
    assert run("export-case", str(case_dir)).exit_code == 1, "unreviewed"
    report = VideoReport.model_validate_json((case_dir / "run" / "video_report.json").read_text(encoding="utf-8"))
    f = report.flags[0]
    vfb.save(case_dir / "run", report, f.code, f.frame, list(f.bbox) if f.bbox else None, "correct")
    ex = run("export-case", str(case_dir))
    assert ex.exit_code == 0 and "確認済み 1 件" in ex.output
    assert "空白フレーム" in (case_dir / "send" / "video_report.html").read_text(encoding="utf-8") and (case_dir / "send" / "retake_list_ja.xlsx").is_file()
    assert run("purge", str(case_dir), "--yes").exit_code == 0
    assert sorted(p.name for p in case_dir.iterdir()) == ["counts.json"] and json.loads((case_dir / "counts.json").read_text(encoding="utf-8"))["kind"] == "video"


def test_a_clip_marked_a_false_alarm_exports_a_pass(clip: Path, tmp_path: Path) -> None:
    case_dir, c = cases.intake(clip, STUDIO, tmp_path / "cases")
    report = VideoReport.model_validate_json((case_dir / "run" / "video_report.json").read_text(encoding="utf-8"))
    f = report.flags[0]
    vfb.save(case_dir / "run", report, f.code, f.frame, list(f.bbox) if f.bbox else None, "false_alarm")
    assert run("export-case", str(case_dir)).exit_code == 0
    assert "空白フレーム" not in (case_dir / "send" / "video_report.html").read_text(encoding="utf-8").replace("空白フレーム検出なし", "")


def test_the_new_commands_are_listed() -> None:
    out = run("--help").output
    for name in ("intake", "review", "export-case", "purge", "cases"):
        assert name in out
