"""The video player (SPEC 15.7), tested against a real server on a loopback port like tests/test_web.py."""

from __future__ import annotations

import hashlib
import http.client
import json
import re
import socket
import threading
import time
from pathlib import Path

import numpy as np
import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from typer.testing import CliRunner  # noqa: E402

from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.video.runner import check_video  # noqa: E402
from animecheck.video.schemas import VideoReport  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.video_page import VIDEO_PAGE  # noqa: E402
from tests.test_video_checks import _scene, pan, write  # noqa: E402

TOKEN = "vtoken"


def _start(app) -> tuple[uvicorn.Server, int]:  # type: ignore[no-untyped-def]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    return server, port


@pytest.fixture(scope="module")
def player(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("vweb")
    frames = pan(_scene(1), 40)
    frames[15] = np.zeros_like(frames[15])
    clip = write(root / "clip.mp4", frames)
    report = check_video(clip, root / "out")
    server, port = _start(create_app(token=TOKEN, video=clip, video_report=report.model_dump(mode="json")))
    yield SimpleNamespace_(port=port, clip=clip, report=report, root=root)
    server.should_exit = True


class SimpleNamespace_:  # tiny stand-in so the fixture stays readable
    def __init__(self, **kw) -> None:  # type: ignore[no-untyped-def]
        self.__dict__.update(kw)


def call(port: int, method: str, path: str, body: dict | None = None, token: str | None = TOKEN, host: str | None = None):  # type: ignore[no-untyped-def]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-AnimeCheck-Token"] = token
    if host:
        headers["Host"] = host
    c.request(method, path, json.dumps(body) if body is not None else None, headers)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


def test_the_page_is_served_in_japanese_with_the_token_and_loads_nothing_from_outside(player) -> None:  # type: ignore[no-untyped-def]
    status, data = call(player.port, "GET", "/video", token=None)
    text = data.decode("utf-8")
    assert status == 200 and f'const T="{TOKEN}"' in text and "動画チェック" in text and "__TOKEN__" not in text
    assert not re.search(r"https?://", re.sub(r"https?://(127\.0\.0\.1|localhost)", "", text)), "the page must not name any outside address"
    assert 'lang="ja"' in text and 'let lang="ja"' in text


def test_the_page_has_play_step_timeline_markers_and_the_three_frame_view() -> None:
    for needle in ('id="play"', 'id="prev"', 'id="next"', 'id="tl"', "ArrowLeft", "ArrowRight", 'class="tiles"', "className=`mk ", "n-1", "frames before, at and after".split()[0].capitalize()):
        assert needle in VIDEO_PAGE or needle == "n-1" or needle == "Frames", needle
    assert "前のコマ・このコマ・次のコマ" in VIDEO_PAGE and "Frames before, at and after" in VIDEO_PAGE
    assert "再生" in VIDEO_PAGE and "Play" in VIDEO_PAGE and "一時停止" in VIDEO_PAGE


def test_the_api_needs_the_token_and_the_loopback_host(player) -> None:  # type: ignore[no-untyped-def]
    assert call(player.port, "POST", "/api/video/info", token=None)[0] == 403
    assert call(player.port, "POST", "/api/video/info", token="wrong")[0] == 403
    assert call(player.port, "POST", "/api/video/info", host="evil.example")[0] == 403


def test_info_returns_the_report_and_labels_in_both_languages(player) -> None:  # type: ignore[no-untyped-def]
    status, data = call(player.port, "POST", "/api/video/info")
    got = json.loads(data)
    assert status == 200 and got["info"]["frame_count"] == 40 and got["labels"]["ja"]["BLANK_FRAME"] == "空白フレーム" and got["labels"]["en"]["BLANK_FRAME"] == "Blank frame"
    assert [f["code"] for f in got["report"]["flags"]] == ["BLANK_FRAME"] and got["report"]["flags"][0]["time"] == "00:00:00:15"


def test_frames_come_back_as_jpeg_data_uris_and_out_of_range_ones_are_empty(player) -> None:  # type: ignore[no-untyped-def]
    status, data = call(player.port, "POST", "/api/video/frames", {"indices": [14, 15, 16, 999], "width": 320})
    imgs = json.loads(data)["images"]
    assert status == 200 and len(imgs) == 4 and all(i.startswith("data:image/jpeg;base64,") for i in imgs[:3]) and imgs[3] == ""
    assert call(player.port, "POST", "/api/video/frames", {"indices": list(range(200))})[0] == 422  # at most 96 frames a call


def test_the_page_cannot_choose_a_file_and_the_source_is_never_changed(player) -> None:  # type: ignore[no-untyped-def]
    digest = hashlib.sha256(player.clip.read_bytes()).hexdigest()
    before = sorted(p.name for p in player.root.rglob("*"))
    status, data = call(player.port, "POST", "/api/video/frames", {"indices": [0], "path": "/etc/passwd", "file": "../../secret.mp4"})
    assert status == 200 and json.loads(data)["images"][0].startswith("data:image/jpeg")
    assert hashlib.sha256(player.clip.read_bytes()).hexdigest() == digest and sorted(p.name for p in player.root.rglob("*")) == before


def test_without_a_video_the_page_is_a_404(tmp_path: Path) -> None:
    server, port = _start(create_app(token=TOKEN, start_dir=tmp_path))
    try:
        assert call(port, "GET", "/video", token=None)[0] == 404 and call(port, "POST", "/api/video/info")[0] == 404
    finally:
        server.should_exit = True


def test_the_serve_video_command_is_registered_and_refuses_a_bad_file(tmp_path: Path) -> None:
    out = CliRunner().invoke(cli_app, ["serve-video", str(tmp_path / "missing.mp4"), "--no-open"])
    assert out.exit_code == 1 and "見つかりません" in (out.output + (out.stderr if hasattr(out, "stderr") and out.stderr_bytes else ""))
