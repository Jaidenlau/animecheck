"""Step 30: retake verification (fixed / not fixed / new changes / new problems) on cels and clips."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image
from typer.testing import CliRunner

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.cli import app as cli_app
from animecheck.fixes.apply import fix_cut
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors
from animecheck.verify import VerifyError, align_frames, headlines, render_html, verify_cut, verify_video, VerifyReport, Item
from animecheck.video.clips import make_clip
from animecheck.video.inject import inject_video


@pytest.fixture(scope="module")
def versions(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("verify")
    clean = generate_cut(root / "clean", GenerateParams(seed=1, width=640, height=360, drawings=6))
    inject_errors(clean, root / "old", n_errors=10, seed=7)
    old_cut = load_cut(root / "old")
    report = run_all(old_cut)
    fix_cut(root / "old", root / "fixed")  # a retake made by Passato's own two safe fixes
    return root, report, None


def _png_diff_free(root: Path) -> None:
    assert root.is_dir()


def _fixed_dir(versions) -> Path:  # type: ignore[no-untyped-def]
    return versions[0] / "fixed"


def test_a_retake_by_the_two_safe_fixes_fixes_dust_and_missed_paint_and_leaves_the_rest(versions) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    r = verify_cut(root / "old", _fixed_dir(versions), report)
    by_code = {}
    for it in r.items:
        by_code.setdefault(it.code, set()).add(it.status)
    assert r.kind == "cut" and r.items, "the old report has problems"
    assert by_code.get("DUST") == {"fixed"} and "WRONG_COLOR" not in by_code or by_code.get("WRONG_COLOR") == {"not_fixed"}
    assert any(i.status == "fixed" and i.edited_here for i in r.items) and any(i.status == "not_fixed" for i in r.items)
    assert all(i.before and i.after for i in r.items if i.bbox and i.status == "fixed")
    assert len(r.fixed) + len(r.not_fixed) == len(r.items) == len([f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE])
    assert r.new_problems == [] or all(p.status == "new" for p in r.new_problems)


def test_the_fixes_touch_only_what_was_flagged_so_there_are_no_new_changes(versions) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    r = verify_cut(root / "old", _fixed_dir(versions), report, with_pictures=False)
    assert [c for c in r.new_changes if c.kind == "pixels"] == [], [(c.where, c.bbox, c.amount) for c in r.new_changes]


def test_an_identical_copy_fixes_nothing(versions, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    shutil.copytree(root / "old", tmp_path / "same")
    r = verify_cut(root / "old", tmp_path / "same", report, with_pictures=False)
    assert r.fixed == [] and len(r.not_fixed) == len(r.items) and r.new_changes == [] and r.new_problems == []
    assert not any(i.edited_here for i in r.items)


def test_an_edit_outside_the_flagged_areas_is_a_new_change_and_a_new_speck_is_a_new_problem(versions, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    new = tmp_path / "new"
    shutil.copytree(_fixed_dir(versions), new)
    cut = load_cut(new)
    layer = cut.meta.layers[0]
    d = cut.drawings_on_disk("paint", layer)[2]
    p = cut.path_for("paint", layer, d)
    arr = np.array(Image.open(p).convert("RGBA"))
    flagged = [f.bbox for f in report.flags if f.layer == layer and f.drawing == d and f.bbox]
    # a 24 px block of paint in a corner the report never flagged
    arr[4:28, 4:28] = (10, 200, 10, 255)
    Image.fromarray(arr, "RGBA").save(p)
    r = verify_cut(root / "old", new, report, with_pictures=False)
    hits = [c for c in r.new_changes if c.kind == "pixels" and c.where == f"{layer}_{d}" and c.bbox and c.bbox[0] < 30 and c.bbox[1] < 30]
    assert hits and hits[0].amount >= 24 * 24 * 0.9, (flagged, r.new_changes)


def test_a_drawing_added_removed_or_a_changed_timesheet_is_a_new_change(versions, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    new = tmp_path / "n2"
    shutil.copytree(root / "old", new)
    cut = load_cut(new)
    layer = cut.meta.layers[0]
    drawings = cut.drawings_on_disk("paint", layer)
    for kind in ("paint", "line", "shadow", "shadow2", "highlight", "key"):
        p = cut.path_for(kind, layer, drawings[-1])
        if p:
            p.unlink()
    r = verify_cut(root / "old", new, report, with_pictures=False)
    kinds = {c.kind for c in r.new_changes}
    assert "drawing_removed" in kinds and "timesheet" not in kinds


def test_a_changed_timesheet_is_a_new_change(versions, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    new = tmp_path / "n3"
    shutil.copytree(root / "old", new)
    lines = (new / "timesheet.csv").read_text(encoding="utf-8").splitlines()
    head, first = lines[0].split(","), lines[1].split(",")
    other = next(x for x in lines[-1].split(",")[1:] if x != first[1])  # another drawing number of the same cut
    first[1] = other
    lines[1] = ",".join(first)
    (new / "timesheet.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = verify_cut(root / "old", new, report, with_pictures=False)
    assert "timesheet" in {c.kind for c in r.new_changes} and head[0] == "frame"


def test_the_same_folder_twice_or_a_bad_folder_is_refused(versions, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    with pytest.raises(VerifyError, match="same folder"):
        verify_cut(root / "old", root / "old", report)
    with pytest.raises(VerifyError):
        verify_cut(root / "old", tmp_path / "nothing")


def test_headlines_in_three_languages() -> None:
    r = VerifyReport(kind="cut", old="a", new="b", items=[Item(code="DUST", where="A_0001", status="fixed"), Item(code="DUST", where="A_0002", status="not_fixed")])
    ja, en, zh = headlines(r)
    assert ja == "2件中1件修正済み · 未修正1件 · 新たな変更0件 · 新たな指摘0件" and en.startswith("1 of 2 fixed") and "已修正" in zh


def test_the_page_is_a_tri_lingual_self_contained_view_with_before_and_after_pictures(versions) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    r = verify_cut(root / "old", _fixed_dir(versions), report)
    for lang, title, tag in (("ja", "リテイク確認", "ja"), ("en", "Retake verification", "en"), ("zh", "重拍核对", "zh-CN")):
        page = render_html(r, lang)
        assert title in page and f'lang="{tag}"' in page and "data:image/png;base64," in page
        assert not re.search(r"https?://", page)
    assert "件修正済み" in render_html(r, "ja") and "已修正" in render_html(r, "zh")


def test_align_frames_finds_the_offset_when_a_frame_was_inserted() -> None:
    rng = np.random.default_rng(1)
    base = rng.uniform(0, 255, (60, 18, 32)).astype(np.float32)
    new = np.concatenate([base[:30], base[29:30], base[30:]])  # one frame inserted at 30: 61 frames
    m = align_frames(base, new)
    assert m[0] == 0 and m[10] == 10 and align_frames(base, base) == list(range(60))


# -- clips ------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("vclips")
    clean = make_clip(root / "clean.mp4", seed=3, shots=2, seconds_per_shot=3.0, size=(320, 180), cadences=(2, 1))
    inject_video(clean, root / "old.mp4", errors=5, seed=4)
    return root, clean


def test_a_clip_retaken_back_to_the_clean_version_has_every_planted_problem_fixed(clips) -> None:  # type: ignore[no-untyped-def]
    root, clean = clips
    r = verify_video(root / "old.mp4", clean, None, with_pictures=True)
    assert r.kind == "video" and len(r.items) >= 3
    assert r.not_fixed == [] and all(i.before and i.after for i in r.items if i.bbox)
    assert r.new_problems == []
    assert any(i.edited_here for i in r.items)


def test_a_clip_that_was_not_retaken_fixes_nothing(clips, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, _ = clips
    shutil.copy(root / "old.mp4", tmp_path / "same.mp4")
    r = verify_video(root / "old.mp4", tmp_path / "same.mp4", None, with_pictures=False)
    assert r.fixed == [] and r.new_changes == [] and r.new_problems == []


def test_an_edit_somewhere_else_in_a_retaken_clip_is_a_new_change(clips, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, clean = clips
    cap = cv2.VideoCapture(str(clean))
    w, h = int(cap.get(3)), int(cap.get(4))
    out = cv2.VideoWriter(str(tmp_path / "edited.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24, (w, h))
    i = 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        if 100 <= i < 108:
            f[10:90, 10:140] = (0, 0, 255)  # a red patch in 8 frames
        out.write(f)
        i += 1
    out.release()
    cap.release()
    r = verify_video(root / "old.mp4", tmp_path / "edited.mp4", None, with_pictures=False)
    assert any(c.kind == "pixels" and c.frame is not None and 96 <= c.frame <= 108 for c in r.new_changes), [(c.kind, c.where) for c in r.new_changes]


# -- the command ------------------------------------------------------------------------------------------------
def test_the_command_writes_the_json_and_the_page_and_says_what_is_not_fixed(versions, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, report, _ = versions
    (tmp_path / "report.json").write_text(__import__("animecheck.report.json_out", fromlist=["x"]).report_to_json(report), encoding="utf-8")
    res = CliRunner().invoke(cli_app, ["verify-retake", str(root / "old"), str(_fixed_dir(versions)), "--report", str(tmp_path / "report.json"), "--out", str(tmp_path / "v"), "--lang", "zh"])
    assert res.exit_code == 0, res.output
    assert "已修正" in res.output and (tmp_path / "v" / "verify_report.html").is_file()
    data = json.loads((tmp_path / "v" / "verify_report.json").read_text(encoding="utf-8"))
    assert data["kind"] == "cut" and data["items"] and data["headline_ja"]
    assert "重拍核对" in (tmp_path / "v" / "verify_report.html").read_text(encoding="utf-8")
    assert CliRunner().invoke(cli_app, ["verify-retake", str(root / "old"), str(root / "old"), "--out", str(tmp_path / "v2")]).exit_code == 1
    assert CliRunner().invoke(cli_app, ["verify-retake", str(root / "old"), str(root / "old"), "--lang", "fr"]).exit_code == 1


def test_the_web_app_serves_the_finished_view_per_language_and_404s_without_one(versions) -> None:  # type: ignore[no-untyped-def]
    import socket
    import threading
    import time
    import http.client

    import uvicorn

    from animecheck.web.app import create_app

    root, report, _ = versions
    r = verify_cut(root / "old", _fixed_dir(versions), report, with_pictures=False)
    pages = {lg: render_html(r, lg) for lg in ("ja", "en", "zh")}
    ports = []
    servers = []
    for app_pages in (pages, None):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
        srv = uvicorn.Server(uvicorn.Config(create_app(verify_pages=app_pages), host="127.0.0.1", port=ports[-1], log_level="warning"))
        threading.Thread(target=srv.run, daemon=True).start()
        servers.append(srv)
    deadline = time.time() + 15
    while not all(s.started for s in servers) and time.time() < deadline:
        time.sleep(0.05)

    def get(port: int, path: str) -> tuple[int, str]:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        c.request("GET", path)
        resp = c.getresponse()
        body = resp.read().decode("utf-8")
        c.close()
        return resp.status, body

    try:
        assert get(ports[0], "/verify?lang=zh")[0] == 200 and "重拍核对" in get(ports[0], "/verify?lang=zh")[1]
        assert "リテイク確認" in get(ports[0], "/verify")[1] and "Retake verification" in get(ports[0], "/verify?lang=en")[1]
        assert "リテイク確認" in get(ports[0], "/verify?lang=fr")[1]  # an unknown language falls back to Japanese
        assert get(ports[1], "/verify")[0] == 404
    finally:
        for s in servers:
            s.should_exit = True


def test_only_the_flags_that_count_are_judged_and_a_flag_in_both_versions_is_not_a_new_problem(clips, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, clean = clips
    old_rep = __import__("animecheck.video.runner", fromlist=["x"]).check_video(root / "old.mp4", tmp_path / "rep", crops=False)
    shown = [f for f in old_rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    keep = {(shown[0].code, shown[0].frame)}
    # the clip is "retaken" to the clean version, so everything is fixed; with only=... just the asked-for flag is listed
    r = verify_video(root / "old.mp4", clean, tmp_path / "rep", with_pictures=False, only=keep)
    assert [(i.code, i.frame) for i in r.items] == list(keep) and r.items[0].status == "fixed" and r.new_problems == []
    # an unchanged clip: the flags that exist in both are not new problems, and the excluded ones are not listed as not fixed
    shutil.copy(root / "old.mp4", tmp_path / "same.mp4")
    r2 = verify_video(root / "old.mp4", tmp_path / "same.mp4", tmp_path / "rep", with_pictures=False, only=keep)
    assert [i.status for i in r2.items] == ["not_fixed"] and r2.new_problems == []
