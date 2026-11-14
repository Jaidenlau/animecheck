"""Step 40: the version compare backend (cuts and clips), its page and its routes."""

from __future__ import annotations

import base64
import http.client
import json
import shutil
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("fastapi")
from typer.testing import CliRunner  # noqa: E402

from animecheck import config  # noqa: E402
from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.compare import CompareError, Version, compare, difference, frame_pair  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from animecheck.synthetic.inject import inject_errors  # noqa: E402
from animecheck.video.clips import make_clip  # noqa: E402
from animecheck.video.inject import inject_video  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.compare_page import COMPARE_PAGE  # noqa: E402


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("compare")
    clean = generate_cut(root / "v1", GenerateParams(seed=1, width=480, height=270, drawings=5, cut_id="v1"))
    same = root / "v1_copy"
    shutil.copytree(clean.path if hasattr(clean, "path") else root / "v1", same)
    inject_errors(clean, root / "v2", n_errors=6, seed=7)
    c = make_clip(root / "a.mp4", seed=3, shots=1, seconds_per_shot=2.0, size=(320, 180), cadences=(2,))
    inject_video(c, root / "b.mp4", errors=3, seed=4)
    return SimpleNamespace(root=root, v1=root / "v1", v1c=same, v2=root / "v2", a=root / "a.mp4", b=root / "b.mp4")


def test_difference_boxes_a_changed_patch_and_ignores_noise() -> None:
    a = np.full((90, 160, 3), 200, np.uint8)
    noisy = np.clip(a.astype(int) + np.random.default_rng(1).integers(-2, 3, a.shape), 0, 255).astype(np.uint8)
    assert difference(a, noisy)[1] == []
    b = a.copy()
    b[20:50, 40:100] = (200, 40, 40)
    _, boxes, share = difference(a, b)
    assert len(boxes) == 1 and abs(boxes[0][0] - 40 / 160) < 0.05 and share > 0.05
    big = np.full((180, 320, 3), 200, np.uint8)
    assert difference(big, big)[1] == [], "the second picture is resized onto the first"


def test_identical_cut_versions_have_no_changes_and_a_damaged_one_has_some(world) -> None:  # type: ignore[no-untyped-def]
    same = compare(Version(world.v1), Version(world.v1c))
    assert same.kind == "cut" and same.changes == [] and same.frames
    res = compare(Version(world.v1), Version(world.v2))
    assert res.changes and all(c.boxes for c in res.changes if c.only_in is None)
    assert all(0 < c.share <= 1 for c in res.changes)


def test_video_versions_compare_and_a_mixed_pair_is_refused(world) -> None:  # type: ignore[no-untyped-def]
    res = compare(Version(world.a), Version(world.b))
    assert res.kind == "video" and res.changes
    with pytest.raises(CompareError):
        compare(Version(world.a), Version(world.v1))
    with pytest.raises(CompareError):
        Version(world.root / "missing")


def test_the_frame_pair_has_both_pictures_and_a_difference_picture(world) -> None:  # type: ignore[no-untyped-def]
    res = compare(Version(world.v1), Version(world.v2))
    f = next(c.frame for c in res.changes if c.only_in is None)
    pair = frame_pair(Version(world.v1), Version(world.v2), f)
    assert all(pair[k] and pair[k][:8] == b"\x89PNG\r\n\x1a\n" for k in ("a", "b", "diff"))
    assert frame_pair(Version(world.v1), Version(world.v2), 99999)["a"] is None


def test_the_page_has_four_modes_three_languages_and_no_network() -> None:
    for text in ("バージョン比較", "Version compare", "版本对比", "並べる", "重ねる", "点滅", "差分", "Side by side", "Overlay", "Blink", "Difference", "并排", "叠加", "闪烁", "差异",
                 "/api/compare/open", "/api/compare/frame", "setInterval", "X-AnimeCheck-Token"):
        assert text in COMPARE_PAGE, text
    assert "http://" not in COMPARE_PAGE and "https://" not in COMPARE_PAGE


@pytest.fixture(scope="module")
def srv():  # type: ignore[no-untyped-def]
    uvicorn = pytest.importorskip("uvicorn")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token="tok"), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield port
    server.should_exit = True
    thread.join(10)


def call(port: int, method: str, path: str, body: dict | None = None, token: str | None = "tok"):  # type: ignore[no-untyped-def]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    headers = {"X-AnimeCheck-Token": token} if token else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8")
    conn.close()
    try:
        return resp.status, json.loads(raw)
    except ValueError:
        return resp.status, raw


def test_routes_serve_the_page_and_the_pictures(srv, world) -> None:  # type: ignore[no-untyped-def]
    status, html = call(srv, "GET", "/compare", token=None)
    assert status == 200 and "バージョン比較" in html and "tok" in html and "__TOKEN__" not in html
    body = {"a": str(world.v1), "b": str(world.v2)}
    assert call(srv, "POST", "/api/compare/open", body, token=None)[0] == 403
    status, opened = call(srv, "POST", "/api/compare/open", body)
    assert status == 200 and opened["changes"] and opened["kind"] == "cut"
    f = next(c["frame"] for c in opened["changes"] if not c["only_in"])
    status, got = call(srv, "POST", "/api/compare/frame", {**body, "frame": f})
    assert status == 200 and base64.b64decode(got["diff"].split(",", 1)[1])[:4] == b"\x89PNG"
    assert call(srv, "POST", "/api/compare/open", {"a": str(world.v1), "b": str(world.root / "nope")})[0] == 400
    assert config.COMPARE_DE > 0


def test_the_cli_lists_the_frames_that_differ(world) -> None:  # type: ignore[no-untyped-def]
    res = CliRunner().invoke(cli_app, ["compare", str(world.v1), str(world.v2), "--list"])
    assert res.exit_code == 0 and "frames differ" in res.output and "frame " in res.output
    assert CliRunner().invoke(cli_app, ["compare", str(world.v1), str(world.root / "none"), "--list"]).exit_code == 1
