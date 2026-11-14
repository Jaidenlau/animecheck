"""SPEC 15.5 Output: the episode report, the retake list (リテイク表), and 正しい / 誤検出 on video flags with export-feedback."""

from __future__ import annotations

import csv
import http.client
import json
import socket
import threading
import time
from pathlib import Path

import numpy as np
import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from typer.testing import CliRunner  # noqa: E402

from animecheck import config  # noqa: E402
from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.video import feedback as vfb  # noqa: E402
from animecheck.video.retakes import HEADER, render_html, rows, write_retake_csv  # noqa: E402
from animecheck.video.runner import check_video  # noqa: E402
from animecheck.video.schemas import VideoReport  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from tests.test_video_checks import _scene, pan, write  # noqa: E402


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("outputs")
    frames = pan(_scene(1), 60)
    frames[15] = np.zeros_like(frames[15])
    frames[40] = np.full_like(frames[40], (150, 170, 140))
    clip = write(root / "clip.mp4", frames)
    report = check_video(clip, root / "out")
    return root, clip, report


def test_check_video_writes_the_report_page_and_the_retake_list_next_to_the_json(made) -> None:  # type: ignore[no-untyped-def]
    root, _, report = made
    for name in ("video_report.json", "video_report.html", "retake_list.csv"):
        assert (root / "out" / name).is_file(), name
    page = (root / "out" / "video_report.html").read_text(encoding="utf-8")
    assert "動画チェック報告" in page and "Video check report" in page and 'lang="ja"' in page
    assert "00:00:00:15" in page and "空白フレーム" in page and "data:image/png;base64," in page  # timecode, label, the crop embedded
    assert "https://" not in page and "http://" not in page  # nothing is loaded from outside


def test_the_retake_list_has_the_bilingual_header_a_blank_verdict_column_and_a_bom(made) -> None:  # type: ignore[no-untyped-def]
    root, _, report = made
    raw = (root / "out" / "retake_list.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "a BOM, so Excel shows the Japanese"
    table = list(csv.reader(raw.decode("utf-8-sig").splitlines()))
    assert table[0] == HEADER and len(table) == 1 + len([f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE])
    first = table[1]
    assert first[1] == "00:00:00:15" and first[2] == "15" and first[4] == "BLANK_FRAME" and first[5] == "空白フレーム" and first[6] == "Blank frame" and first[-1] == ""
    assert [r[0] for r in table[1:]] == [str(i) for i in range(1, len(table))]


def test_low_confidence_flags_are_left_out_of_the_retake_list_unless_asked(made, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, _, report = made
    low = report.model_copy(deep=True)
    low.flags[0] = low.flags[0].model_copy(update={"confidence": 0.5})
    assert len(rows(low)) == len(rows(report)) - 1 and len(rows(low, include_low=True)) == len(rows(report))
    assert write_retake_csv(low, tmp_path / "x.csv") == len(rows(low))
    assert "低確信" in render_html(low)


def test_export_retakes_writes_it_again_and_refuses_a_folder_without_a_report(made, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, _, report = made
    r = CliRunner()
    ok = r.invoke(cli_app, ["export-retakes", str(root / "out"), "--out", str(tmp_path / "again.csv")])
    assert ok.exit_code == 0 and (tmp_path / "again.csv").is_file() and f"{len(rows(report))} rows" in ok.output
    bad = r.invoke(cli_app, ["export-retakes", str(tmp_path)])
    assert bad.exit_code == 1


# -- feedback ---------------------------------------------------------------------------------------------------
def test_feedback_is_saved_cleared_and_refused_for_a_flag_that_is_not_in_the_report(made, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, _, report = made
    f = report.flags[0]
    data = vfb.save(tmp_path, report, f.code, f.frame, list(f.bbox) if f.bbox else None, "false_alarm")
    key = vfb.flag_key(f.code, f.frame, f.bbox)
    assert data.flags[key].verdict == "false_alarm" and vfb.load(tmp_path).flags[key].time == f.time
    vfb.save(tmp_path, report, f.code, f.frame, list(f.bbox) if f.bbox else None, "correct")
    assert vfb.load(tmp_path).flags[key].verdict == "correct"
    vfb.save(tmp_path, report, f.code, f.frame, list(f.bbox) if f.bbox else None, None)
    assert key not in vfb.load(tmp_path).flags
    with pytest.raises(ValueError):
        vfb.save(tmp_path, report, "JITTER", 999, None, "correct")
    with pytest.raises(ValueError):
        vfb.save(tmp_path, report, f.code, f.frame, list(f.bbox) if f.bbox else None, "maybe")


def test_export_feedback_on_a_video_report_folder_writes_one_line_per_decision_with_its_crop(made, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, _, report = made
    folder = tmp_path / "rep"
    folder.mkdir()
    for name in ("video_report.json",):
        (folder / name).write_bytes((root / "out" / name).read_bytes())
    (folder / "crops").mkdir()
    for p in (root / "out" / "crops").glob("*.png"):
        (folder / "crops" / p.name).write_bytes(p.read_bytes())
    a, b = report.flags[0], report.flags[1]
    vfb.save(folder, report, a.code, a.frame, list(a.bbox) if a.bbox else None, "correct")
    vfb.save(folder, report, b.code, b.frame, list(b.bbox) if b.bbox else None, "false_alarm")
    out = tmp_path / "judged" / "fb.jsonl"
    res = CliRunner().invoke(cli_app, ["export-feedback", str(folder), "--out", str(out)])
    assert res.exit_code == 0 and "2 rows, 2 crops" in res.output
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert {r["label"] for r in lines} == {"correct", "false_alarm"} and all(r["kind"] == "video" and r["crop"] for r in lines)
    assert all((out.parent / r["crop"]).is_file() for r in lines)
    nothing = CliRunner().invoke(cli_app, ["export-feedback", str(root / "out"), "--out", str(tmp_path / "n.jsonl")])
    assert nothing.exit_code == 1 and "nothing has been marked" in nothing.output


# -- the player -------------------------------------------------------------------------------------------------
def _call(port: int, path: str, body: dict | None = None, token: str = "t") -> tuple[int, dict]:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request("POST", path, json.dumps(body or {}), {"Content-Type": "application/json", "X-AnimeCheck-Token": token})
    r = c.getresponse()
    data = json.loads(r.read() or b"{}")
    c.close()
    return r.status, data


def test_the_player_saves_a_verdict_into_the_report_folder_and_remembers_it(made, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, clip, report = made
    folder = tmp_path / "rep2"
    folder.mkdir()
    (folder / "video_report.json").write_bytes((root / "out" / "video_report.json").read_bytes())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token="t", video=clip, video_report=report.model_dump(mode="json"), video_report_dir=folder), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    try:
        f = report.flags[0]
        body = {"code": f.code, "frame": f.frame, "bbox": list(f.bbox) if f.bbox else None, "verdict": "false_alarm"}
        status, got = _call(port, "/api/video/feedback", body)
        assert status == 200 and list(got["feedback"].values()) == ["false_alarm"]
        assert vfb.load(folder).flags[vfb.flag_key(f.code, f.frame, f.bbox)].verdict == "false_alarm"
        info = _call(port, "/api/video/info")[1]
        assert info["can_save"] is True and list(info["feedback"].values()) == ["false_alarm"]
        assert _call(port, "/api/video/feedback", body, token="wrong")[0] == 403
        assert _call(port, "/api/video/feedback", {**body, "frame": 12345})[0] == 400
        assert _call(port, "/api/video/feedback", {**body, "verdict": "maybe"})[0] == 422
    finally:
        server.should_exit = True


def test_the_player_page_has_the_two_buttons_in_both_languages() -> None:
    from animecheck.web.video_page import VIDEO_PAGE

    for needle in ('id="fbok"', 'id="fbno"', "正しい", "誤検出", "False alarm", "Correct", "/api/video/feedback"):
        assert needle in VIDEO_PAGE, needle
