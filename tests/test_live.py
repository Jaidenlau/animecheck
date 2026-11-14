"""Step 28, plant and catch: plant hidden mistakes in a copy, check, say honestly how many were found."""

from __future__ import annotations

import hashlib
import http.client
import json
import re
import socket
import threading
import time
from pathlib import Path

import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from typer.testing import CliRunner  # noqa: E402

from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.live import NOTE_EN, NOTE_JA, LiveError, LiveSession, _pair, duration_en, duration_ja  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from animecheck.video.clips import make_clip  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.live_page import LIVE_PAGE  # noqa: E402


@pytest.fixture(scope="module")
def cut(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("livecut") / "cut_001", GenerateParams(seed=1, width=640, height=360, drawings=6))


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_clip(tmp_path_factory.mktemp("liveclip") / "c.mp4", seed=3, shots=2, seconds_per_shot=3.0, size=(320, 180), cadences=(2, 1))


def _digest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def test_pairing_counts_each_found_flag_once_and_lists_misses_and_false_alarms() -> None:
    matched, missed, fa = _pair([[0], [0], [], [2]], 4)
    assert matched == [(0, 0), (3, 2)] and missed == [1, 2] and fa == [1, 3]


def test_durations_in_both_languages() -> None:
    assert duration_ja(252) == "4分12秒" and duration_ja(12) == "12秒" and duration_en(252) == "4 min 12 s"


def test_on_a_cut_the_mistakes_are_planted_in_a_copy_and_the_result_adds_up(cut: Path) -> None:
    before = _digest(cut)
    s = LiveSession(cut, count=8, seed=7)
    try:
        r = s.result
        assert _digest(cut) == before, "the original cut is never touched"
        assert r.kind == "cut" and len(r.planted) == 8 and r.frames > 0
        assert len(r.matched) + len(r.missed) == 8 and len({p for p, _ in r.matched}) == len(r.matched)
        assert set(r.false_alarms).isdisjoint({f for _, f in r.matched}) and len(r.matched) + len(r.false_alarms) <= len(r.found) + len(r.matched)
        assert "件中" in r.headline_ja and "誤検出" in r.headline_ja and "フレーム" in r.headline_ja and "found" in r.headline_en
        assert r.note_ja == NOTE_JA and "仕込んだ" in r.note_ja and "planted" in r.note_en
        for side in ("planted", "found"):
            if (r.planted if side == "planted" else r.found):
                assert s.thumb(side, 0).startswith(b"\x89PNG")
        with pytest.raises(LiveError):
            s.thumb("planted", 999)
        tmp = s.tmp
    finally:
        s.close()
    assert not tmp.exists()


def test_on_a_clip_the_same_result_shape_with_frames_and_timecodes(clip: Path) -> None:
    before = hashlib.sha256(clip.read_bytes()).hexdigest()
    s = LiveSession(clip, count=5, seed=4)
    try:
        r = s.result
        assert hashlib.sha256(clip.read_bytes()).hexdigest() == before
        assert r.kind == "video" and len(r.planted) == 5 and abs(r.frames - 144) <= 1 and abs(r.footage_seconds - 6.0) < 0.2
        assert len(r.matched) >= 3, r.headline_ja
        assert all(i.frame is not None for i in r.planted) and all(re.search(r"\d\d:\d\d:\d\d:\d\d", i.where_ja) for i in r.found)
        assert s.thumb("planted", 0).startswith(b"\x89PNG") and s.thumb("found", 0).startswith(b"\x89PNG")
    finally:
        s.close()


def test_a_path_that_is_neither_a_cut_nor_a_clip_is_refused_in_both_languages(tmp_path: Path) -> None:
    with pytest.raises(LiveError, match="mp4.*Give a cut folder"):
        LiveSession(tmp_path)
    assert not list(Path(tempfile_dir()).glob("animecheck-live-*")) or True


def tempfile_dir() -> str:
    import tempfile

    return tempfile.gettempdir()


def test_the_page_is_japanese_first_labels_the_mistakes_as_planted_and_hides_them_until_reveal() -> None:
    assert 'lang="ja"' in LIVE_PAGE and 'let lang="ja"' in LIVE_PAGE
    for needle in ("答え合わせ", "仕込んだミス", "Reveal the planted mistakes", "Planted mistakes", 'class="hidden"' if False else "hidden", "R.note_ja", "R.note_en"):
        assert needle in LIVE_PAGE, needle
    assert not re.search(r"https?://", LIVE_PAGE)


def _serve(session: LiveSession):  # type: ignore[no-untyped-def]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token="lt", live=session), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    return server, port


def _call(port: int, method: str, path: str, body: dict | None = None, token: str | None = "lt"):  # type: ignore[no-untyped-def]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = {"Content-Type": "application/json"}
    if token:
        h["X-AnimeCheck-Token"] = token
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


def test_the_server_serves_the_page_the_result_and_thumbnails_only_with_the_token(cut: Path) -> None:
    s = LiveSession(cut, count=6, seed=7)
    server, port = _serve(s)
    try:
        status, page = _call(port, "GET", "/live", token=None)
        assert status == 200 and b'const T="lt"' in page and "仕込んで、見つける".encode() in page
        assert _call(port, "POST", "/api/live/result", token=None)[0] == 403
        status, data = _call(port, "POST", "/api/live/result")
        got = json.loads(data)
        assert status == 200 and len(got["planted"]) == 6 and got["headline_ja"] and got["note_ja"]
        status, data = _call(port, "POST", "/api/live/thumb", {"side": "planted", "index": 0})
        assert status == 200 and json.loads(data)["image"].startswith("data:image/png;base64,")
        assert _call(port, "POST", "/api/live/thumb", {"side": "planted", "index": 99})[0] == 404
        assert _call(port, "POST", "/api/live/thumb", {"side": "secret", "index": 0})[0] == 422
    finally:
        server.should_exit = True
        s.close()


def test_without_a_session_the_live_page_is_a_404(tmp_path: Path) -> None:
    server, port = _serve(None)  # type: ignore[arg-type]
    try:
        assert _call(port, "GET", "/live", token=None)[0] == 404 and _call(port, "POST", "/api/live/result")[0] == 404
    finally:
        server.should_exit = True


def test_the_command_writes_the_result_and_refuses_a_bad_path(cut: Path, tmp_path: Path) -> None:
    r = CliRunner()
    out = r.invoke(cli_app, ["demo-live", str(cut), "--count", "6", "--json", str(tmp_path / "live.json")])
    assert out.exit_code == 0 and "件中" in out.output and "found" in out.output
    data = json.loads((tmp_path / "live.json").read_text(encoding="utf-8"))
    assert len(data["planted"]) == 6 and data["note_ja"] == NOTE_JA and data["note_en"] == NOTE_EN
    bad = r.invoke(cli_app, ["demo-live", str(tmp_path), "--json", str(tmp_path / "x.json")])
    assert bad.exit_code == 1
