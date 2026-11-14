"""Step 34: the episode dashboard backend (cuts and clips), its time-left estimate, the pages and the routes."""

from __future__ import annotations

import http.client
import json
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from typer.testing import CliRunner  # noqa: E402

from animecheck import config, settings  # noqa: E402
from animecheck.checks.runner import run_all  # noqa: E402
from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.episode import Episode, EpisodeError, EpisodeManager, Row, discover_cuts  # noqa: E402
from animecheck.io.cut_folder import load_cut  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from animecheck.synthetic.inject import inject_errors  # noqa: E402
from animecheck.video.clips import make_clip  # noqa: E402
from animecheck.video.inject import inject_video  # noqa: E402
from animecheck.video.runner import check_video  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.episode_page import EPISODE_PAGE  # noqa: E402
from animecheck.web.page import PAGE  # noqa: E402

TOKEN = "ep-token"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("episode")
    ep = root / "ep01"
    ep.mkdir()
    clean = generate_cut(ep / "c001", GenerateParams(seed=1, width=640, height=360, drawings=6, cut_id="c001"))
    inject_errors(clean, ep / "c002", n_errors=8, seed=7)
    inject_errors(clean, ep / "c003", n_errors=4, seed=9)
    (ep / "notes").mkdir()
    (ep / ".hidden").mkdir()
    (ep / "a_file.txt").write_text("x", encoding="utf-8")
    bad = root / "ep_bad"
    bad.mkdir()
    generate_cut(bad / "ok", GenerateParams(seed=2, width=640, height=360, drawings=4, cut_id="ok"))
    (bad / "broken").mkdir()
    (bad / "broken" / "cut.json").write_text("{}", encoding="utf-8")
    c = make_clip(root / "clean.mp4", seed=3, shots=2, seconds_per_shot=3.0, size=(320, 180), cadences=(2, 1))
    inject_video(c, root / "bad.mp4", errors=5, seed=4)
    return SimpleNamespace(root=root, ep=ep, bad=bad, clip=root / "bad.mp4")


def wait(e: Episode, timeout: float = 180) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        s = e.status()
        if s["state"] != "running":
            return s
        time.sleep(0.05)
    raise AssertionError("the episode did not finish")


def test_discover_finds_the_cut_folders_in_name_order_and_ignores_the_rest(world) -> None:  # type: ignore[no-untyped-def]
    assert [p.name for p in discover_cuts(world.ep)] == ["c001", "c002", "c003"]
    assert discover_cuts(world.ep / "c001") == [world.ep / "c001"], "a cut folder is an episode of one cut"


def test_every_cut_gets_a_row_with_the_same_counts_as_a_plain_check(world, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv(settings.ENV_DIR, str(tmp_path / "s"))
    mgr = EpisodeManager()
    try:
        st = wait(mgr.start(world.ep))
    finally:
        mgr.close()
    assert st["state"] == "done" and st["kind"] == "cuts" and [r["name"] for r in st["rows"]] == ["c001", "c002", "c003"] and st["fraction"] == 1.0 and st["eta"] == 0.0
    for r in st["rows"]:
        rep = run_all(load_cut(world.ep / r["name"]))
        shown = [f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        assert r["status"] == "done" and (r["high"], r["medium"], r["low"]) == tuple(sum(f.severity == s for f in shown) for s in ("high", "medium", "low")) and r["total"] == len(shown)
        assert r["hidden"] == len(rep.flags) - len(shown) and r["frames"] == rep.frame_count
    c = st["counts"]
    assert c["pass"] == sum(r["total"] == 0 for r in st["rows"]) and c["needs"] == sum(r["total"] > 0 for r in st["rows"]) and c["pass"] + c["needs"] == 3 and c["all"] == 3
    assert st["rows"][0]["total"] == 0 and st["rows"][1]["total"] > 0, "the clean cut passes, the broken one does not"


def test_a_cut_that_cannot_be_checked_is_a_row_with_its_error_and_the_rest_go_on(world, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv(settings.ENV_DIR, str(tmp_path / "s"))
    mgr = EpisodeManager()
    try:
        st = wait(mgr.start(world.bad))
    finally:
        mgr.close()
    by = {r["name"]: r for r in st["rows"]}
    assert by["broken"]["status"] == "error" and by["broken"]["error"] and by["ok"]["status"] == "done" and st["counts"]["error"] == 1 and st["state"] == "done"


def test_the_sensitivity_settings_move_the_line_for_the_dashboard_too(world, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv(settings.ENV_DIR, str(tmp_path / "s"))
    totals = {}
    for name, level in (("standard", "standard"), ("low", "low"), ("high", "high")):
        settings.save(settings.Settings(sensitivity={c: level for c in config.CODES}))  # type: ignore[misc]
        mgr = EpisodeManager()
        try:
            totals[name] = sum(r["total"] for r in wait(mgr.start(world.ep))["rows"])
        finally:
            mgr.close()
    assert totals["low"] <= totals["standard"] <= totals["high"]


def test_the_time_left_comes_from_the_frames_done_and_the_time_they_took() -> None:
    e = Episode(Path("x"), "cuts")
    for i in range(4):
        e.rows.append(Row(id=i, name=f"c{i}", kind="cut", frames=100))
        e._weights[i] = 100.0
    assert e.progress() == (0.0, None), "nothing finished: it cannot be told yet"
    for r, secs in zip(e.rows[:2], (4.0, 6.0)):
        r.status, r.seconds = "done", secs
    frac, eta = e.progress()
    assert frac == 0.5 and eta == pytest.approx(10.0), "10 s for 200 frames: 10 s for the other 200"
    e.rows[2].status = "running"
    assert e.progress() == (0.5, pytest.approx(10.0))
    e.state = "done"
    assert e.progress() == (1.0, 0.0)
    v = Episode(Path("x"), "video")
    v.fraction = 0.04
    assert v.progress() == (0.04, None)
    v.fraction = 0.25
    frac, eta = v.progress()
    assert frac == 0.25 and eta is not None and eta >= 0.0


def test_a_clip_is_listed_shot_by_shot_with_the_same_counts_as_the_clip_check(world, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    mgr = EpisodeManager()
    try:
        st = wait(mgr.start(world.clip))
    finally:
        mgr.close()
    rep = check_video(world.clip, tmp_path / "r", crops=False)
    shown = [f for f in rep.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    assert st["kind"] == "video" and len(st["rows"]) == len(rep.shots) and st["fraction"] == 1.0
    assert sum(r["total"] for r in st["rows"]) == len(shown)
    assert all(r["kind"] == "shot" and r["start"] and r["end"] and r["frames"] > 0 for r in st["rows"])


def test_the_manager_refuses_what_it_cannot_check_in_both_languages(world, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    mgr = EpisodeManager()
    try:
        for bad in (tmp_path, tmp_path / "nothing", world.root / "notes.txt"):
            with pytest.raises(EpisodeError) as e:
                mgr.start(bad)
            assert "/" in str(e.value) and any(ord(ch) > 0x3000 for ch in str(e.value)), "Japanese and English"
        with pytest.raises(EpisodeError):
            mgr.new_upload("movie.avi")
        with pytest.raises(EpisodeError):
            mgr.get("nope")
        assert mgr.new_upload("a.MOV").suffix == ".mov"
    finally:
        mgr.close()


@pytest.fixture(scope="module")
def srv(world):  # type: ignore[no-untyped-def]
    mgr = EpisodeManager()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token=TOKEN, episodes=mgr), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield SimpleNamespace(port=port)
    server.should_exit = True
    thread.join(10)
    mgr.close()


def call(srv, method: str, path: str, body: dict | bytes | None = None, token: str | None = TOKEN):  # type: ignore[no-untyped-def]
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=120)
    headers = {"X-AnimeCheck-Token": token} if token else {}
    data = None
    if isinstance(body, dict):
        data, headers["Content-Type"] = json.dumps(body), "application/json"
    elif body is not None:
        data = body
    conn.request(method, path, body=data, headers=headers)
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8")
    conn.close()
    try:
        return resp.status, json.loads(raw)
    except ValueError:
        return resp.status, raw


def test_the_routes_need_the_token_start_a_job_and_report_its_status(srv, world) -> None:  # type: ignore[no-untyped-def]
    status, html = call(srv, "GET", "/episode", token=None)
    assert status == 200 and TOKEN in html and "__TOKEN__" not in html
    assert call(srv, "POST", "/api/episode/start", {"path": str(world.ep)}, token=None)[0] == 403
    assert call(srv, "POST", "/api/episode/start", {"path": str(world.root / "nothing")})[0] == 400
    assert call(srv, "POST", "/api/episode/status", {"job": "nope"})[0] == 404
    status, r = call(srv, "POST", "/api/episode/start", {"path": str(world.ep)})
    assert status == 200
    end = time.time() + 180
    while time.time() < end:
        st = call(srv, "POST", "/api/episode/status", {"job": r["job"]})[1]
        if st["state"] != "running":
            break
        time.sleep(0.1)
    assert st["state"] == "done" and st["counts"]["all"] == 3 and st["name"] == "ep01"


def test_a_clip_can_be_uploaded_and_checked_and_only_clips_are_accepted(srv, world) -> None:  # type: ignore[no-untyped-def]
    assert call(srv, "PUT", "/api/episode/upload?name=x.txt", b"x")[0] == 400
    status, up = call(srv, "PUT", "/api/episode/upload?name=bad.mp4", world.clip.read_bytes())
    assert status == 200 and up["bytes"] == world.clip.stat().st_size
    status, r = call(srv, "POST", "/api/episode/start", {"path": up["path"]})
    assert status == 200
    end = time.time() + 180
    while time.time() < end:
        st = call(srv, "POST", "/api/episode/status", {"job": r["job"]})[1]
        if st["state"] != "running":
            break
        time.sleep(0.1)
    assert st["kind"] == "video" and st["state"] == "done" and st["rows"]


def test_the_episode_page_is_in_three_languages_sorts_filters_and_opens_cuts() -> None:
    for text in ("エピソードの検査", "Episode check", "整集检查", "合格", "要修正", "残り 約{x}", "about {x} left", "剩余约 {x}", 'data-f="needs"', "S.sort", "/api/episode/status", "/api/episode/upload", "#open=",
                 "全て合格", "All passed", "全部合格"):
        assert text in EPISODE_PAGE, text
    assert "http://" not in EPISODE_PAGE and "https://" not in EPISODE_PAGE
    assert '#open=' in PAGE and "openCut(decodeURIComponent(location.hash.slice(6)))" in PAGE
    for key in ("idx", "name", "status", "total", "high", "medium", "low", "seconds"):
        assert f'["{key}"' in EPISODE_PAGE, key


def test_the_episode_command_refuses_a_folder_without_cuts(tmp_path: Path) -> None:
    res = CliRunner().invoke(cli_app, ["episode", str(tmp_path), "--no-open"])
    assert res.exit_code == 1 and "cut.json" in res.output
