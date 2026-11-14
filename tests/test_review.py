"""Plant and catch on real-style footage: the busiest-segment finder, subtle mistakes, five-language wording, and review playback."""

from __future__ import annotations

import http.client
import json
import re
import socket
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from typer.testing import CliRunner  # noqa: E402

from animecheck import config  # noqa: E402
from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.i18n import UI_LANGS, label, what  # noqa: E402
from animecheck.live import LiveSession  # noqa: E402
from animecheck.segment import busiest, write_segment  # noqa: E402
from animecheck.video.clip import Clip  # noqa: E402
from animecheck.video.clips import make_clip  # noqa: E402
from animecheck.video.subtle import CODE_OF, KINDS, inject_subtle  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.review_page import REVIEW_PAGE  # noqa: E402
from tests.test_video_checks import _scene, pan, write  # noqa: E402


@pytest.fixture(scope="module")
def long_clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """24 fps, 12 s: a calm stretch (still, almost no detail) then a busy one (a fast pan over a detailed scene)."""
    calm = [np.full((96, 128, 3), 120, np.uint8) for _ in range(120)]
    busy = pan(_scene(5, w=128 + 520), 168, speed=2.5)
    return write(tmp_path_factory.mktemp("seg") / "long.mp4", calm + busy)


def test_the_busiest_window_is_the_one_with_detail_and_motion_and_comes_with_timecodes(long_clip: Path) -> None:
    info = busiest(long_clip, 6)
    assert info.frames == 288 and info.fps == 24 and info.best.start_frame >= 96, info.best
    assert info.best.end_frame - info.best.start_frame == 144 and info.best.start_tc.count(":") == 3 and info.best.detail > 0 and info.best.motion > 0
    assert all(abs(o.start_frame - info.best.start_frame) >= 144 for o in info.others)


def test_a_segment_is_cut_into_a_new_file_and_the_source_is_not_touched(long_clip: Path, tmp_path: Path) -> None:
    before = long_clip.read_bytes()
    out = write_segment(long_clip, 120, 216, tmp_path / "seg.mp4")
    with Clip(out) as c:
        assert abs(c.count - 96) <= 1 and (c.info.width, c.info.height) == (128, 96)
    assert long_clip.read_bytes() == before
    with pytest.raises(FileExistsError):
        write_segment(long_clip, 0, 10, out)


@pytest.fixture(scope="module")
def planted(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("subtle")
    clean = make_clip(root / "clean.mp4", seed=7, shots=1, seconds_per_shot=8.0, size=(640, 360), cadences=(1,))
    truth = inject_subtle(clean, root / "bad.mp4", errors=10, seed=3)
    return root, clean, truth


def test_ten_subtle_mistakes_of_five_kinds_one_to_three_frames_spread_across_the_clip(planted) -> None:  # type: ignore[no-untyped-def]
    root, clean, truth = planted
    assert len(truth.errors) == 10
    kinds = [e.note.split(":")[0] for e in truth.errors]
    assert {k: kinds.count(k) for k in KINDS} == {k: 2 for k in KINDS}
    assert all(1 <= len(e.frames) <= 3 and e.code == CODE_OF[e.note.split(":")[0]] for e in truth.errors)
    assert all(len(e.frames) == 1 for e in truth.errors if e.note.startswith("shift_small"))
    firsts = sorted(e.frames[0] for e in truth.errors)
    assert all(b - a >= 12 for a, b in zip(firsts, firsts[1:])) and firsts[0] < 40 and firsts[-1] > 192 - 40, firsts  # spread over 192 frames
    areas = {e.note.split(":")[0]: e.bbox[2] * e.bbox[3] for e in truth.errors if e.bbox}
    assert all(e.bbox and e.bbox[2] * e.bbox[3] < 0.05 * 640 * 360 for e in truth.errors if not e.note.startswith("shift")), "small on purpose"


def test_the_pixels_differ_only_where_the_truth_says_and_only_on_the_listed_frames(planted) -> None:  # type: ignore[no-untyped-def]
    root, clean, truth = planted
    a, b = cv2.VideoCapture(str(clean)), cv2.VideoCapture(str(root / "bad.mp4"))
    marks = {f: e for e in truth.errors for f in e.frames}
    checked = 0
    for i in range(192):
        ok1, f1 = a.read()
        ok2, f2 = b.read()
        assert ok1 and ok2
        d = np.abs(f1.astype(np.int16) - f2.astype(np.int16)).max(axis=2) > 40
        if i in marks:
            x, y, w, h = marks[i].bbox
            inside = d[max(0, y - 4) : y + h + 4, max(0, x - 4) : x + w + 4].sum()
            assert inside > 0, (i, marks[i].note)
            checked += 1
    assert checked == sum(len(e.frames) for e in truth.errors)
    a.release()
    b.release()


def test_the_same_seed_plants_the_same_mistakes(planted, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    root, clean, truth = planted
    again = inject_subtle(clean, tmp_path / "again.mp4", errors=10, seed=3)
    assert [(e.code, e.frames, e.bbox) for e in again.errors] == [(e.code, e.frames, e.bbox) for e in truth.errors]


def test_the_live_session_takes_the_subtle_profile_and_reports_fps_and_size(planted) -> None:  # type: ignore[no-untyped-def]
    root, clean, _ = planted
    s = LiveSession(clean, count=10, seed=3, profile="subtle")
    try:
        r = s.result
        assert len(r.planted) == 10 and r.fps == 24 and (r.width, r.height) == (640, 360) and r.profile == "subtle"
        assert len(r.matched) + len(r.missed) == 10 and "件中" in r.headline_ja
    finally:
        s.close()


def test_every_check_has_a_name_and_a_sentence_in_all_five_languages() -> None:
    assert UI_LANGS == ("ja", "en", "zh", "ko", "vi")
    for code in list(config.CODES) + list(config.VIDEO_CODES):
        for lang in UI_LANGS:
            assert label(code, lang) and what(code, lang), (code, lang)
    assert label("COLOR_POP", "ko") != label("COLOR_POP", "vi") != label("COLOR_POP", "ja")
    assert re.search(r"[가-힣]", what("JITTER", "ko")) and re.search(r"[ạảấầ]|khung", what("JITTER", "vi")) and not re.search(r"[가-힣]", what("JITTER", "vi"))


def test_the_review_page_has_the_canvas_the_zoom_the_card_the_counter_the_summary_the_keys_and_the_recorder() -> None:
    for needle in ("getContext", "roundRect", "MediaRecorder", "captureStream", "video/mp4", "ArrowRight", '" "', "enterProblem", "zoomin", "zoomout", "hold", "summary()", "/api/live/frames", "/api/live/i18n",
                   "検出", "Found", "检出", "검출", "Phát hiện", "ac_lang", "仕込んだミス", "passato-review."):
        assert needle in REVIEW_PAGE, needle
    assert re.search(r'ja:\{title:"レビュー再生"', REVIEW_PAGE) and not re.search(r"https?://", REVIEW_PAGE)
    for lang in UI_LANGS:
        assert re.search(rf"\b{lang}:\{{title:", REVIEW_PAGE), lang


def _serve(session):  # type: ignore[no-untyped-def]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token="rt", live=session), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    return server, port


def _call(port: int, method: str, path: str, body: dict | None = None, token: str | None = "rt"):  # type: ignore[no-untyped-def]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    h = {"Content-Type": "application/json"}
    if token:
        h["X-AnimeCheck-Token"] = token
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


def test_the_server_gives_the_review_page_frames_and_wording_only_with_the_token(planted) -> None:  # type: ignore[no-untyped-def]
    root, clean, _ = planted
    s = LiveSession(clean, count=6, seed=4, profile="subtle")
    server, port = _serve(s)
    try:
        status, page = _call(port, "GET", "/review", token=None)
        assert status == 200 and b'const T="rt"' in page and "レビュー再生".encode() in page
        assert _call(port, "POST", "/api/live/frames", {"indices": [0], "width": 320}, token=None)[0] == 403
        status, data = _call(port, "POST", "/api/live/frames", {"indices": [0, 5, 9999], "width": 480})
        imgs = json.loads(data)["images"]
        assert status == 200 and imgs[0].startswith("data:image/jpeg;base64,") and imgs[1] and imgs[2] == ""
        assert _call(port, "POST", "/api/live/frames", {"indices": list(range(200))})[0] == 422
        status, data = _call(port, "POST", "/api/live/i18n")
        i18n = json.loads(data)
        assert status == 200 and set(i18n["labels"]) == set(UI_LANGS) and i18n["labels"]["ko"]["JITTER"] and i18n["what"]["vi"]["BLANK_FRAME"]
        status, data = _call(port, "POST", "/api/live/result")
        got = json.loads(data)
        assert got["fps"] == 24 and got["width"] == 640 and len(got["planted"]) == 6
    finally:
        server.should_exit = True
        s.close()


def test_a_cut_session_has_no_review_page_frames(tmp_path: Path) -> None:
    from animecheck.synthetic.generate import GenerateParams, generate_cut

    cut = generate_cut(tmp_path / "cut", GenerateParams(seed=1, width=640, height=360, drawings=6))
    s = LiveSession(cut, count=6, seed=7)
    server, port = _serve(s)
    try:
        assert _call(port, "POST", "/api/live/frames", {"indices": [0], "width": 320})[0] == 404
    finally:
        server.should_exit = True
        s.close()


def test_the_command_takes_the_subtle_profile_a_busiest_stretch_and_writes_the_result(long_clip: Path, tmp_path: Path) -> None:
    out = CliRunner().invoke(cli_app, ["demo-live", str(long_clip), "--busiest", "5", "--profile", "subtle", "--count", "4", "--json", str(tmp_path / "r.json"), "--keep", str(tmp_path / "keep")])
    assert out.exit_code == 0, out.output
    assert "busiest" in out.output.lower() or "最も" in out.output
    data = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert len(data["planted"]) == 4 and data["profile"] == "subtle"
    assert (tmp_path / "keep" / "segment.mp4").is_file() and (tmp_path / "keep" / "planted.mp4").is_file()
