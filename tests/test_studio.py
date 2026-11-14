"""The studio (the video workflow of the app) and the demo planting profile: upload, check with real progress, mark, export, verify, and obvious mistakes that are caught."""

from __future__ import annotations

import http.client
import json
import re
import shutil
import socket
import threading
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from animecheck import config  # noqa: E402
from animecheck.studio import Studio, StudioError  # noqa: E402
from animecheck.video.clip import Clip  # noqa: E402
from animecheck.video.clips import make_clip  # noqa: E402
from animecheck.video.demo_plant import KINDS, MAX_LEN, Recipe, apply_recipe, inject_demo, write_copy  # noqa: E402
from animecheck.video.inject import inject_video  # noqa: E402
from animecheck.video.runner import check_video  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.studio_page import STUDIO_PAGE  # noqa: E402


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("studio")
    clean = make_clip(root / "clean.mp4", seed=3, shots=2, seconds_per_shot=3.0, size=(320, 180), cadences=(2, 1))
    inject_video(clean, root / "bad.mp4", errors=5, seed=4)
    return root, clean


def _wait(st: Studio, jid: str, timeout: float = 120) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        s = st.status(jid)
        if s["state"] != "running":
            return s
        time.sleep(0.05)
    raise AssertionError("job did not finish")


# -- progress -----------------------------------------------------------------------------------------------------
def test_the_check_reports_real_progress_through_decode_context_analysis_and_finish(clips, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, _ = clips
    seen: list[tuple[str, int, int]] = []
    check_video(root / "bad.mp4", tmp_path / "o", crops=False, progress=lambda p, d, t: seen.append((p, d, t)))
    phases = [p for p, _, _ in seen]
    assert phases[0] == "decode" and phases[-1] == "finish" and {"decode", "context", "analysis", "finish"} <= set(phases)
    assert phases.index("context") > phases.index("decode") and phases.index("analysis") > phases.index("context")
    dec = [d for p, d, t in seen if p == "decode"]
    assert dec == sorted(dec) and abs(dec[-1] - 144) <= 1 and all(0 <= d <= t for p, d, t in seen if p in ("decode", "analysis"))


def test_a_clip_still_loads_without_a_progress_callback(clips) -> None:  # type: ignore[no-untyped-def]
    with Clip(clips[0] / "bad.mp4") as c:
        assert abs(c.count - 144) <= 1


# -- the studio -----------------------------------------------------------------------------------------------------
def test_only_mp4_and_mov_are_accepted_and_unknown_ids_are_refused() -> None:
    st = Studio()
    try:
        for bad in ("evil.exe", "x.png", "noext", "a.mp4.txt"):
            with pytest.raises(StudioError, match="mp4"):
                st.new_upload(bad)
        uid, path = st.new_upload("Clip.MOV")
        assert path.suffix == ".mov" and path.parent == st.root
        with pytest.raises(StudioError):
            st.upload_path(uid)  # nothing written yet
        with pytest.raises(StudioError):
            st.job("nope")
    finally:
        st.close()


def test_check_mark_export_and_verify_through_the_studio(clips) -> None:  # type: ignore[no-untyped-def]
    root, clean = clips
    st = Studio()
    try:
        uid, path = st.new_upload("bad.mp4")
        shutil.copyfile(root / "bad.mp4", path)
        job = st.start_check(uid, "bad.mp4")
        s = _wait(st, job.id)
        assert s["state"] == "done" and s["fraction"] == 1.0, s
        items = s["result"]["items"]
        assert {i["code"] for i in items} >= {"BLANK_FRAME", "COLOR_POP", "ELEMENT_DROP", "JITTER"} and abs(s["result"]["info"]["frame_count"] - 144) <= 1
        it = items[0]
        assert set(it["label"]) == {"ja", "en", "zh", "ko", "vi"} and it["what"]["ja"] and it["time"].count(":") == 3
        # frames come back as JPEG data URIs
        imgs = st.frames(job.id, [0, it["frame"], 9999], 320)
        assert imgs[0].startswith("data:image/jpeg;base64,") and imgs[2] == ""
        # marks: 正しい ones go into the retake list, a 誤検出 does not
        for k, i in enumerate(items):
            marks = st.mark(job.id, i["code"], i["frame"], i["bbox"], "correct" if k else "false_alarm")
        assert list(marks.values()).count("correct") == len(items) - 1
        out = st.export(job.id, "ja", ("xlsx", "html"))
        assert out["count"] == len(items) - 1 and out["files"] == ["retake_list_ja.xlsx", "retake_list_ja.html"] and out["title"] == "リテイク表"
        assert all(r["image"].startswith("data:image/png;base64,") for r in out["rows"]) and out["rows"][0]["cells"][4].count(":") == 3
        f = st.file_b64(job.id, "retake_list_ja.xlsx")
        assert f["name"].endswith(".xlsx") and f["data"]
        with pytest.raises(StudioError):
            st.file_b64(job.id, "../../etc/passwd")
        # verify the retake: the clean clip fixes everything that was found
        uid2, p2 = st.new_upload("fixed.mp4")
        shutil.copyfile(clean, p2)
        v = _wait(st, st.start_verify(job.id, uid2).id)
        assert v["state"] == "done", v
        # only what was marked 正しい is judged: the one marked 誤検出 is not a problem to fix, so it is neither "fixed" nor "not fixed"
        assert [i["status"] for i in v["result"]["items"]] == ["fixed"] * (len(items) - 1) and (items[0]["code"], items[0]["frame"]) not in {(i["code"], i["frame"]) for i in v["result"]["items"]}
        assert v["result"]["new_problems"] == [] and "修正済み" in v["result"]["headline"]["ja"]
        with pytest.raises(StudioError):
            st.start_verify("nope", uid2)
    finally:
        st.close()


def test_a_verify_against_an_unchanged_clip_fixes_nothing(clips) -> None:  # type: ignore[no-untyped-def]
    root, _ = clips
    st = Studio()
    try:
        uid, path = st.new_upload("bad.mp4")
        shutil.copyfile(root / "bad.mp4", path)
        job = st.start_check(uid)
        _wait(st, job.id)
        uid2, p2 = st.new_upload("again.mp4")
        shutil.copyfile(root / "bad.mp4", p2)
        v = _wait(st, st.start_verify(job.id, uid2).id)
        assert v["result"]["items"] and all(i["status"] == "not_fixed" for i in v["result"]["items"])
    finally:
        st.close()


def test_a_broken_upload_is_an_error_job_not_a_crash(tmp_path: Path) -> None:
    st = Studio()
    try:
        uid, path = st.new_upload("broken.mp4")
        path.write_bytes(b"not a video")
        s = _wait(st, st.start_check(uid).id)
        assert s["state"] == "error" and "開けません" in s["error"]
    finally:
        st.close()


# -- the endpoints, against a real server ---------------------------------------------------------------------------
@pytest.fixture()
def server():  # type: ignore[no-untyped-def]
    st = Studio()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(token="st", studio=st), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    deadline = time.time() + 15
    while not srv.started and time.time() < deadline:
        time.sleep(0.05)
    yield port, st
    srv.should_exit = True
    st.close()


def _req(port: int, method: str, path: str, body: bytes | dict | None = None, token: str | None = "st"):  # type: ignore[no-untyped-def]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    h = {}
    if token:
        h["X-AnimeCheck-Token"] = token
    data = None
    if isinstance(body, dict):
        data, h["Content-Type"] = json.dumps(body), "application/json"
    elif body is not None:
        data = body
    c.request(method, path, data, h)
    r = c.getresponse()
    raw = r.read()
    c.close()
    return r.status, raw


def test_the_whole_workflow_over_http_needs_the_token_and_refuses_what_it_should(server, clips) -> None:  # type: ignore[no-untyped-def]
    port, _ = server
    root, _ = clips
    status, page = _req(port, "GET", "/studio", token=None)
    assert status == 200 and b'const TK="st"' in page
    assert _req(port, "PUT", "/api/studio/upload?name=a.mp4", b"x", token=None)[0] == 403
    assert _req(port, "PUT", "/api/studio/upload?name=a.exe", b"x")[0] == 400
    status, raw = _req(port, "PUT", "/api/studio/upload?name=bad.mp4", (root / "bad.mp4").read_bytes())
    assert status == 200
    uid = json.loads(raw)["upload"]
    job = json.loads(_req(port, "POST", "/api/studio/check", {"upload": uid, "name": "bad.mp4"})[1])["job"]
    for _ in range(600):
        s = json.loads(_req(port, "POST", "/api/studio/status", {"job": job})[1])
        if s["state"] != "running":
            break
        time.sleep(0.1)
    assert s["state"] == "done" and s["result"]["items"]
    it = s["result"]["items"][0]
    assert _req(port, "POST", "/api/studio/frames", {"job": job, "indices": [it["frame"]], "width": 480})[0] == 200
    assert _req(port, "POST", "/api/studio/frames", {"job": job, "indices": list(range(60))})[0] == 422
    assert _req(port, "POST", "/api/studio/status", {"job": "nope"})[0] == 400
    assert _req(port, "POST", "/api/studio/mark", {"job": job, "code": it["code"], "frame": it["frame"], "bbox": it["bbox"], "verdict": "maybe"})[0] == 422
    marks = json.loads(_req(port, "POST", "/api/studio/mark", {"job": job, "code": it["code"], "frame": it["frame"], "bbox": it["bbox"], "verdict": "correct"})[1])["marks"]
    assert list(marks.values()) == ["correct"]
    ex = json.loads(_req(port, "POST", "/api/studio/export", {"job": job, "lang": "en"})[1])
    assert ex["count"] == 1 and ex["title"] == "Retake List"
    assert _req(port, "POST", "/api/studio/file", {"job": job, "name": "retake_list_en.xlsx"})[0] == 200


def test_without_a_studio_the_page_and_the_api_are_404(tmp_path: Path) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(token="st"), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    deadline = time.time() + 15
    while not srv.started and time.time() < deadline:
        time.sleep(0.05)
    try:
        assert _req(port, "GET", "/studio", token=None)[0] == 404 and _req(port, "POST", "/api/studio/status", {"job": "x"})[0] == 404
    finally:
        srv.should_exit = True


def test_the_page_is_japanese_first_self_contained_and_has_the_whole_workflow() -> None:
    assert 'lang="ja"' in STUDIO_PAGE and 'let L="ja"' in STUDIO_PAGE and not re.search(r"https?://", STUDIO_PAGE)
    for needle in ("ここに動画をドラッグ＆ドロップ", "全フレーム検査中", "要修正", "リテイク表を出力", "修正版をここにドロップ", "修正済み", "合格", "全件 修正済み", "自動修正", "前のコマ", "正しい", "誤検出",
                   'id="dz"', 'id="vz"', 'id="tl"', 'id="pass"', 'id="modal"', 'id="slider"', 'id="heat"', "/api/studio/check", "/api/studio/verify", "/api/studio/export", "dragover", "XMLHttpRequest", "k===\"j\""):
        assert needle in STUDIO_PAGE, needle
    assert "Drag and drop a clip here" in STUDIO_PAGE and "Retake list" in STUDIO_PAGE


# -- the demo planting profile ----------------------------------------------------------------------------------------
def test_recipes_are_deterministic_visible_and_change_only_their_frames_and_box() -> None:
    rng = np.random.default_rng(1)
    base = [np.full((180, 320, 3), 90, np.uint8) for _ in range(2)]
    for f in base:
        f[40:140, 60:260] = rng.integers(0, 255, (100, 200, 3))
    r = Recipe(kind="color_patch", first=10, n=2, box=(80, 50, 60, 40), angle=90)
    a, b = apply_recipe(r, base), apply_recipe(r, base)
    assert all((x == y).all() for x, y in zip(a, b)) and len(a) == 2 and MAX_LEN["blank"] == 2
    diff = np.abs(a[0].astype(int) - base[0].astype(int)).max(axis=2) > 10
    ys, xs = np.nonzero(diff)
    assert xs.min() >= 80 and xs.max() < 140 and ys.min() >= 50 and ys.max() < 90 and diff.sum() > 0.4 * 60 * 40
    blank = apply_recipe(Recipe(kind="blank", first=0, box=(0, 0, 320, 180)), base[:1])
    assert int(blank[0].max()) == 0
    assert len(KINDS) == 8 and sorted(set(KINDS)) == ["blank", "color_patch", "jitter", "missing_element"]


@pytest.fixture(scope="module")
def planted(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("demoplant")
    clean = make_clip(root / "clean.mp4", seed=9, shots=2, seconds_per_shot=8.0, size=(640, 360), cadences=(1, 1))
    truth = inject_demo(clean, root / "planted.mp4", count=4, seed=5)
    fixed = write_copy(clean, root / "fixed.mp4")
    return root, clean, truth, fixed


def test_obvious_mistakes_are_planted_spread_out_and_every_one_is_caught(planted) -> None:  # type: ignore[no-untyped-def]
    root, clean, truth, fixed = planted
    assert len(truth.errors) == 4 and {e.code for e in truth.errors} <= {"COLOR_POP", "ELEMENT_DROP", "JITTER", "BLANK_FRAME"}
    firsts = sorted(e.frames[0] for e in truth.errors)
    assert all(b - a >= 24 for a, b in zip(firsts, firsts[1:])) and firsts[0] > 20 and firsts[-1] < 480 - 20
    big = [e for e in truth.errors if e.code != "BLANK_FRAME"]
    assert all(e.bbox[2] * e.bbox[3] >= 0.015 * 640 * 360 for e in big), "big enough to be obvious"
    rep = check_video(root / "planted.mp4", root / "rep", crops=False)
    from animecheck.video.eval import hits

    shown = [f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert all(any(hits(f, e) for f in shown) for e in truth.errors), "the demo catches what it plants"
    assert (root / "planted.mp4.truth.json").is_file()


def test_the_fixed_version_is_the_same_footage_without_the_mistakes(planted) -> None:  # type: ignore[no-untyped-def]
    root, clean, truth, fixed = planted
    rep = check_video(fixed, root / "rep_fixed", crops=False)
    assert [f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE] == []
    with Clip(fixed) as a, Clip(root / "planted.mp4") as b:
        assert a.count == b.count == 384 and (a.info.width, a.info.height) == (b.info.width, b.info.height)
    with pytest.raises(FileExistsError):
        write_copy(clean, fixed)


def test_verifying_the_planted_clip_against_the_fixed_one_fixes_every_item(planted) -> None:  # type: ignore[no-untyped-def]
    from animecheck.verify import verify_video

    root, clean, truth, fixed = planted
    r = verify_video(root / "planted.mp4", fixed, None, with_pictures=False)
    assert len(r.items) >= len(truth.errors) and r.not_fixed == [] and r.new_problems == [], (r.headline_en, [(i.code, i.where) for i in r.not_fixed])


def test_the_bold_profile_makes_larger_mistakes_and_a_jump_of_four_to_eight_pixels_at_analysis_size() -> None:
    from animecheck.video.demo_plant import KINDS_BOLD, _plan_recipe

    assert "blank" not in KINDS_BOLD and len(KINDS_BOLD) == 6
    rng = np.random.default_rng(3)
    frame = np.full((1080, 1920, 3), 120, np.uint8)
    frame[300:700, 700:1300] = rng.integers(0, 255, (400, 600, 3))
    jit = [_plan_recipe("jitter", frame, 10, 1, np.random.default_rng(s), bold=True) for s in range(6)]
    assert all(4 <= max(abs(r.dx), abs(r.dy)) * 320 / 1920 <= 8.5 for r in jit), [(r.dx, r.dy) for r in jit]
    bold, plain = _plan_recipe("color_patch", frame, 10, 1, np.random.default_rng(1), bold=True), _plan_recipe("color_patch", frame, 10, 1, np.random.default_rng(1))
    assert bold.box[2] * bold.box[3] > plain.box[2] * plain.box[3] and bold.sat > plain.sat
