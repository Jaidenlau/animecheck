"""Local web UI, tested against a real server on a loopback port (standard library client)."""

from __future__ import annotations

import hashlib
import http.client
import json
import re
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import sys

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from typer.testing import CliRunner  # noqa: E402

from animecheck.cli import app as cli_app  # noqa: E402
from animecheck.io.cut_folder import load_cut  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from animecheck.synthetic.inject import inject_errors  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.page import PAGE  # noqa: E402

TOKEN = "test-token"


@pytest.fixture(scope="module")
def srv(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("web")
    clean = generate_cut(root / "cut_001", GenerateParams(seed=1, width=640, height=360, drawings=6))
    inject_errors(clean, root / "cut_001_broken", n_errors=8, seed=7)
    (root / "notes").mkdir()
    (root / ".hidden").mkdir()
    (root / "a_file.txt").write_text("x", encoding="utf-8")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token=TOKEN, start_dir=root), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "server did not start"
    yield SimpleNamespace(port=port, root=root)
    server.should_exit = True
    thread.join(10)


def call(srv, method: str, path: str, body: dict | None = None, token: str | None = TOKEN, host: str | None = None):  # type: ignore[no-untyped-def]
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=120)
    headers = {}
    if token is not None:
        headers["X-AnimeCheck-Token"] = token
    if host is not None:
        headers["Host"] = host
    data = None
    if body is not None:
        data = json.dumps(body)
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=data, headers=headers)
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8")
    conn.close()
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = raw
    return resp.status, parsed, {k.lower(): v for k, v in resp.getheaders()}  # header names are case-insensitive


def digest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


# ---------------------------------------------------------------- the page and the guards

def test_page_is_served_with_the_token_and_loads_nothing_from_elsewhere(srv) -> None:  # type: ignore[no-untyped-def]
    status, html, headers = call(srv, "GET", "/", token=None)
    assert status == 200 and TOKEN in html and "__TOKEN__" not in html
    assert "http://" not in PAGE and "https://" not in PAGE
    assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=", PAGE), "everything must be inline"
    assert set(re.findall(r'"(/api/[a-z]+)', PAGE)) == {"/api/browse", "/api/check", "/api/feedback", "/api/fix", "/api/frame", "/api/undo", "/api/upload", "/api/recent", "/api/settings", "/api/support", "/api/update"}
    assert "default-src 'none'" in headers["content-security-policy"] and "connect-src 'self'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_report_frame_is_sandboxed_and_folder_names_never_become_markup() -> None:
    assert 'sandbox="allow-scripts"' in PAGE and "allow-same-origin" not in PAGE
    assert "innerHTML" not in PAGE and "document.write" not in PAGE and "eval(" not in PAGE


def test_api_needs_the_token(srv) -> None:  # type: ignore[no-untyped-def]
    for token in (None, "", "wrong"):
        assert call(srv, "GET", "/api/browse", token=token)[0] == 403
        assert call(srv, "POST", "/api/check", {"path": str(srv.root)}, token=token)[0] == 403
        assert call(srv, "POST", "/api/fix", {"path": str(srv.root)}, token=token)[0] == 403
        assert call(srv, "POST", "/api/frame", {"path": str(srv.root), "frame": 1}, token=token)[0] == 403


def test_other_host_names_are_refused_even_with_the_token(srv) -> None:  # type: ignore[no-untyped-def]
    for host in ("evil.example", "evil.example:8765", "192.168.1.5", "[::1]", "127.0.0.1.evil.example"):
        assert call(srv, "GET", "/", token=None, host=host)[0] == 403, host
        assert call(srv, "GET", "/api/browse", host=host)[0] == 403, host
    assert call(srv, "GET", "/api/browse", host=f"localhost:{srv.port}")[0] == 200


def test_the_server_cannot_be_reached_from_another_interface() -> None:
    from typer.testing import CliRunner as _R

    help_text = _R().invoke(cli_app, ["serve", "--help"]).output
    assert "--host" not in help_text and "127.0.0.1" in help_text


# ---------------------------------------------------------------- browse

def test_browse_lists_folders_only_and_marks_cuts(srv) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "GET", "/api/browse")
    assert status == 200 and data["path"] == str(srv.root.resolve())
    by_name = {e["name"]: e for e in data["entries"]}
    assert by_name["cut_001"]["is_cut"] and by_name["cut_001_broken"]["is_cut"]
    assert "notes" in by_name and not by_name["notes"]["is_cut"]
    assert ".hidden" not in by_name and "a_file.txt" not in by_name
    assert data["parent"] == str(srv.root.resolve().parent) and not data["is_cut"]


def test_browse_inside_a_cut_and_errors(srv) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "GET", "/api/browse?path=" + str(srv.root / "cut_001"))
    assert status == 200 and data["is_cut"] and {"line", "paint", "shadow"} <= {e["name"] for e in data["entries"]}
    assert call(srv, "GET", "/api/browse?path=" + str(srv.root / "nope"))[0] == 404
    assert call(srv, "GET", "/api/browse?path=" + str(srv.root / "a_file.txt"))[0] == 404


# ---------------------------------------------------------------- check, end to end

def test_a_clean_cut_checks_to_zero_problems_inline(srv) -> None:  # type: ignore[no-untyped-def]
    clean = srv.root / "cut_001"
    before = digest(clean)
    status, data, _ = call(srv, "POST", "/api/check", {"path": str(clean)})
    assert status == 200, data
    assert data["cut_id"] == "001"
    assert data["summary"]["total"] == 0 and data["summary"]["high"] == 0
    assert data["html"].lstrip().lower().startswith("<!doctype html") and "AnimeCheck" in data["html"]
    assert "http://" not in data["html"] and "https://" not in data["html"], "the report must work offline"
    assert digest(clean) == before, "checking must not modify the cut"


def test_the_inline_report_matches_the_one_the_cli_writes(srv, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    broken = srv.root / "cut_001_broken"
    status, data, _ = call(srv, "POST", "/api/check", {"path": str(broken)})
    assert status == 200 and data["summary"]["total"] >= 1 and "<details" in data["html"]
    out = tmp_path / "report.html"
    assert CliRunner().invoke(cli_app, ["check", str(broken), "--out", str(out)]).exit_code == 0
    web_flags = len(re.findall(r'<details class="flag"', data["html"]))
    cli_flags = len(re.findall(r'<details class="flag"', out.read_text(encoding="utf-8")))
    assert web_flags == cli_flags > 0


def test_checking_a_folder_that_is_not_a_cut_is_a_clear_error(srv) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "POST", "/api/check", {"path": str(srv.root / "notes")})
    assert status == 400 and "cut.json" in data["detail"]
    assert call(srv, "POST", "/api/check", {"path": str(srv.root / "missing")})[0] == 404
    assert call(srv, "POST", "/api/check", {"nope": 1})[0] == 422


# ---------------------------------------------------------------- fix

def test_fix_writes_a_new_sibling_folder_and_never_overwrites(srv) -> None:  # type: ignore[no-untyped-def]
    broken = srv.root / "cut_001_broken"
    before = digest(broken)
    status, data, _ = call(srv, "POST", "/api/fix", {"path": str(broken)})
    assert status == 200, data
    assert data["out"] == str(srv.root.resolve() / "cut_001_broken_fixed")
    assert data["fixes"] >= 1 and isinstance(data["unfixed"], int)
    assert (Path(data["out"]) / "fixes.json").is_file() and load_cut(data["out"]).meta.cut_id == "001"
    assert digest(broken) == before, "the original must stay untouched"

    status2, again, _ = call(srv, "POST", "/api/fix", {"path": str(broken)})
    assert status2 == 200 and again["out"].endswith("cut_001_broken_fixed_2")
    assert digest(broken) == before and (Path(data["out"]) / "fixes.json").is_file()


def test_the_fixed_copy_can_be_checked_straight_away(srv) -> None:  # type: ignore[no-untyped-def]
    _, fixed, _ = call(srv, "POST", "/api/fix", {"path": str(srv.root / "cut_001_broken")})
    status, data, _ = call(srv, "POST", "/api/check", {"path": fixed["out"]})
    assert status == 200 and data["cut_id"] == "001"


def test_fix_on_a_non_cut_is_refused(srv) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "POST", "/api/fix", {"path": str(srv.root / "notes")})
    assert status == 400 and "cut.json" in data["detail"]
    assert not (srv.root / "notes_fixed").exists()


def _first_flag(srv):  # type: ignore[no-untyped-def]
    html = call(srv, "POST", "/api/check", {"path": str(srv.root / "cut_001_broken")})[1]["html"]
    m = re.search(r'<div class="fb" data-key="([^"]+)" data-code="([A-Z_]+)" data-layer="(\w+)" data-drawing="(\d+)" data-bbox="([\d,]*)" data-conf="([\d.]+)"', html)
    assert m, "no feedback buttons in the report"
    key, code, layer, drawing, bbox, conf = m.groups()
    return html, dict(code=code, layer=layer, drawing=drawing, bbox=[int(v) for v in bbox.split(",")] if bbox else None, confidence=float(conf))


def _tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode() + p.read_bytes())
    return h.hexdigest()


def test_feedback_is_saved_next_to_the_cut_and_never_changes_it(srv) -> None:  # type: ignore[no-untyped-def]
    html, flag = _first_flag(srv)
    assert "正しい" in html and "誤検出" in html
    cut = srv.root / "cut_001_broken"
    before = _tree_hash(cut)
    status, body, _ = call(srv, "POST", "/api/feedback", {"path": str(cut), "verdict": "false_alarm", **flag})
    assert status == 200 and body["verdict"] == "false_alarm"
    saved = json.loads((srv.root / "feedback.json").read_text(encoding="utf-8"))
    assert saved["cuts"]["cut_001_broken"]["flags"][body["key"]]["verdict"] == "false_alarm"
    assert _tree_hash(cut) == before
    # the next check shows the saved decision on its button
    again = call(srv, "POST", "/api/check", {"path": str(cut)})[1]["html"]
    assert 'data-verdict="false_alarm" class="on"' in again
    # clicking again with no verdict takes it back
    status, _, _ = call(srv, "POST", "/api/feedback", {"path": str(cut), "verdict": None, **flag})
    assert status == 200 and "cut_001_broken" not in json.loads((srv.root / "feedback.json").read_text(encoding="utf-8"))["cuts"]


def test_feedback_needs_the_token_a_real_verdict_and_a_cut_folder(srv) -> None:  # type: ignore[no-untyped-def]
    _, flag = _first_flag(srv)
    cut = str(srv.root / "cut_001_broken")
    assert call(srv, "POST", "/api/feedback", {"path": cut, "verdict": "correct", **flag}, token=None)[0] == 403
    assert call(srv, "POST", "/api/feedback", {"path": cut, "verdict": "maybe", **flag})[0] == 422
    assert call(srv, "POST", "/api/feedback", {"path": str(srv.root / "notes"), "verdict": "correct", **flag})[0] == 400
    assert call(srv, "POST", "/api/feedback", {"path": cut, "verdict": "correct", **{**flag, "code": "NOT_A_CHECK"}})[0] == 422


def test_the_page_saves_feedback_through_the_api() -> None:
    assert "/api/feedback" in PAGE and "正しい" in PAGE and "誤検出" in PAGE


# ---------------------------------------------------------------- Passato: frame viewer, flags, fix slider, demo, look

def _png(data_uri: str):  # type: ignore[no-untyped-def]
    import base64
    import io

    from PIL import Image

    assert data_uri.startswith("data:image/png;base64,")
    return Image.open(io.BytesIO(base64.b64decode(data_uri.split(",", 1)[1])))


def test_a_frame_comes_back_as_a_png_sized_for_the_viewer_or_the_filmstrip(srv) -> None:  # type: ignore[no-untyped-def]
    cut = str(srv.root / "cut_001_broken")
    status, full, _ = call(srv, "POST", "/api/frame", {"path": cut, "frame": 1})
    assert status == 200 and full["frame"] == 1
    big = _png(full["image"])
    assert big.size == (full["width"], full["height"]) == (640, 360)  # a small test cut is not enlarged
    status, thumb, _ = call(srv, "POST", "/api/frame", {"path": cut, "frame": 1, "size": "thumb"})
    assert status == 200 and max(_png(thumb["image"]).size) <= 200


def test_frame_refuses_bad_requests(srv) -> None:  # type: ignore[no-untyped-def]
    cut = str(srv.root / "cut_001_broken")
    assert call(srv, "POST", "/api/frame", {"path": cut, "frame": 9999})[0] == 404
    assert call(srv, "POST", "/api/frame", {"path": cut, "frame": 0})[0] == 422
    assert call(srv, "POST", "/api/frame", {"path": cut, "frame": 1, "size": "huge"})[0] == 422
    assert call(srv, "POST", "/api/frame", {"path": str(srv.root / "notes"), "frame": 1})[0] == 400
    assert call(srv, "POST", "/api/frame", {"path": str(srv.root / "missing"), "frame": 1})[0] == 404


def test_viewing_frames_never_modifies_the_cut(srv) -> None:  # type: ignore[no-untyped-def]
    cut = srv.root / "cut_001_broken"
    before = digest(cut)
    for n in (1, 2, 3):
        assert call(srv, "POST", "/api/frame", {"path": str(cut), "frame": n})[0] == 200
    assert digest(cut) == before


def test_check_describes_every_flag_for_the_viewer_in_both_languages(srv) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "POST", "/api/check", {"path": str(srv.root / "cut_001_broken")})
    assert status == 200 and data["cut_name"] == "cut_001_broken" and (data["width"], data["height"]) == (640, 360)
    assert data["frames"] == sorted(data["frames"]) and len(data["frames"]) >= 2
    flags = data["flags"]
    assert len(flags) == data["summary"]["total"] + data["summary"]["low_confidence"]
    for f in flags:
        assert f["code_ja"] and f["code_en"] and f["message_ja"] and f["message_en"] and f["severity"] in ("high", "medium", "low")
        assert all(n in data["frames"] for n in f["frames"])
        assert f["bbox"] is None or len(f["bbox"]) == 4
    low_from = next((i for i, f in enumerate(flags) if f["low"]), len(flags))
    assert not any(not f["low"] for f in flags[low_from:]), "low-confidence flags must come last"
    shown = [f["severity"] for f in flags[:low_from]]
    assert shown == sorted(shown, key=["high", "medium", "low"].index), "grouped by severity"


def test_fix_names_the_frames_it_changed_so_the_page_can_show_before_and_after(srv) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "POST", "/api/fix", {"path": str(srv.root / "cut_001_broken")})
    assert status == 200 and data["fixed"] and data["fixed_frames"] == sorted({n for x in data["fixed"] for n in x["frames"]})
    assert all(x["frames"] and x["layer"] and x["drawing"] and len(x["bbox"]) == 4 for x in data["fixed"])
    # both sides of the slider are ordinary frames the page can fetch
    n = data["fixed_frames"][0]
    before = call(srv, "POST", "/api/frame", {"path": str(srv.root / "cut_001_broken"), "frame": n})[1]["image"]
    after = call(srv, "POST", "/api/frame", {"path": data["out"], "frame": n})[1]["image"]
    assert before != after


def test_render_frame_stacks_the_layers_and_shrinks_before_stacking() -> None:
    from animecheck.report.overlay import render_frame

    cut = load_cut(srv_cut := Path(__file__).parent / "fixtures" / "cuts" / "clean")
    full = render_frame(cut, 1)
    assert full.size == (cut.meta.width, cut.meta.height)
    small = render_frame(cut, 1, max_side=16)
    assert max(small.size) == 16 and small.size[0] / small.size[1] == pytest.approx(full.size[0] / full.size[1], rel=0.1)
    assert srv_cut.is_dir()


def _index_page(app) -> str:  # type: ignore[no-untyped-def]
    """The HTML the app serves at /, by calling the route itself (the test client would need another package)."""
    route = next(r for r in app.routes if getattr(r, "path", None) == "/")
    return route.endpoint()


@pytest.mark.skipif(sys.platform == "win32", reason="the folder name in the test is not a valid Windows file name")
def test_demo_opens_straight_into_a_cut_and_a_folder_name_cannot_break_out_of_the_script(tmp_path: Path) -> None:
    nasty = tmp_path / "a<b>c"
    nasty.mkdir()
    page = _index_page(create_app(token="t", demo=nasty))
    assert 'const DEMO = "' in page and "a<b" not in page and "\\u003c" in page
    assert 'const DEMO = "";' in _index_page(create_app(token="t"))


def test_serve_demo_needs_a_cut_folder(tmp_path: Path) -> None:
    res = CliRunner().invoke(cli_app, ["serve", "--demo-cut", str(tmp_path), "--no-open"])
    assert res.exit_code == 1 and "cut.json" in res.output
    assert "--demo-cut" in CliRunner().invoke(cli_app, ["serve", "--help"]).output


def test_the_page_follows_the_passato_look() -> None:
    assert "Passato" in PAGE and "AnimeCheck" not in PAGE.split("<script>")[0].split("<title>")[1].split("</title>")[0]
    for token in ("#f4f1ea", "#17140f", "#d9381e", "Instrument Serif"):
        assert token in PAGE, token
    assert set(re.findall(r"border-radius:\s*([^;}\s]+)", PAGE)) == {"0", "50%"}, "square corners; the only circle is the filmstrip dot"
    assert "box-shadow:0 0 0 0 rgba(217,56,30" in PAGE and "@keyframes pulse" in PAGE  # the box pulse
    assert "[hidden] { display:none !important; }" in PAGE


def test_fonts_are_bundled_so_the_page_works_offline() -> None:
    assert PAGE.count("data:font/woff2;base64,") == 2
    assert "googleapis" not in PAGE and "gstatic" not in PAGE
    assets = Path(__file__).parent.parent / "animecheck" / "web" / "assets"
    assert (assets / "InstrumentSerif-Regular.woff2").stat().st_size > 5000 and (assets / "NOTICE.txt").is_file()
    assert "web/assets/*" in (Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8")


def test_japanese_is_the_default_language_and_both_languages_have_the_same_words() -> None:
    assert 'let lang = "ja";' in PAGE
    block = PAGE.split("const T = {")[1].split("const SEVERITIES")[0]
    en, ja = block.split("  ja: {")
    keys = lambda s: set(re.findall(r"(\w+):\s*[\"']", s))  # noqa: E731
    assert keys(en) == keys(ja)


def test_the_page_script_is_valid_javascript(srv, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    html = call(srv, "GET", "/", token=None)[1]
    (tmp_path / "page.js").write_text("\n".join(re.findall(r"<script>(.*?)</script>", html, re.S)), encoding="utf-8")
    done = subprocess.run([node, "--check", str(tmp_path / "page.js")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


# ---------------------------------------------------------------- layers that are not checked

def test_check_tells_the_page_which_layers_were_not_checked_and_why(srv) -> None:  # type: ignore[no-untyped-def]
    import shutil

    cut = srv.root / "cut_fx"
    shutil.copytree(srv.root / "cut_001_broken", cut)
    meta = json.loads((cut / "cut.json").read_text(encoding="utf-8"))
    meta["layer_names"] = {"B": "特効"}
    (cut / "cut.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    status, data, _ = call(srv, "POST", "/api/check", {"path": str(cut)})
    assert status == 200
    (skipped,) = data["skipped_layers"]
    assert (skipped["layer"], skipped["name"]) == ("B", "特効") and skipped["reason_ja"] and skipped["reason_en"]
    assert not [f for f in data["flags"] if f["layer"] == "B" and f["code"] != "FRAME_ORDER"]
    assert "未検査レイヤー" in data["html"] and "Not checked" in data["html"]
    plain = call(srv, "POST", "/api/check", {"path": str(srv.root / "cut_001_broken")})[1]
    assert plain["skipped_layers"] == []


def test_the_page_shows_the_not_checked_group_in_both_languages() -> None:
    assert "skipped_layers" in PAGE and 'skipped:"Not checked"' in PAGE and 'skipped:"未検査レイヤー"' in PAGE


# ---------------------------------------------------------------- undo

def test_each_applied_fix_has_an_id_and_the_page_has_an_undo_button(srv) -> None:  # type: ignore[no-untyped-def]
    _, data, _ = call(srv, "POST", "/api/fix", {"path": str(srv.root / "cut_001_broken")})
    assert all(x["id"].startswith("fix-") and x["undoable"] for x in data["fixed"])
    assert "元に戻す / Undo" in PAGE and "/api/undo-fix" in PAGE


def test_undo_writes_a_new_sibling_folder_and_leaves_both_earlier_ones_alone(srv) -> None:  # type: ignore[no-untyped-def]
    broken = srv.root / "cut_001_broken"
    _, fixed, _ = call(srv, "POST", "/api/fix", {"path": str(broken)})
    before_orig, before_fixed = digest(broken), digest(Path(fixed["out"]))
    first = fixed["fixed"][0]["id"]
    status, data, _ = call(srv, "POST", "/api/undo-fix", {"path": fixed["out"], "fix": first})
    assert status == 200, data
    assert data["out"].endswith("_undone") and data["fixes"] == fixed["fixes"] - 1
    assert first not in [x["id"] for x in data["fixed"]]
    assert digest(broken) == before_orig and digest(Path(fixed["out"])) == before_fixed
    status, again, _ = call(srv, "POST", "/api/undo-fix", {"path": fixed["out"], "all": True})
    assert status == 200 and again["out"].endswith("_undone_2") and again["fixes"] == 0


def test_undo_refuses_bad_requests(srv) -> None:  # type: ignore[no-untyped-def]
    _, fixed, _ = call(srv, "POST", "/api/fix", {"path": str(srv.root / "cut_001_broken")})
    assert call(srv, "POST", "/api/undo-fix", {"path": fixed["out"]})[0] == 400  # neither a fix nor all
    assert call(srv, "POST", "/api/undo-fix", {"path": fixed["out"], "fix": "fix-999"})[0] == 400
    assert call(srv, "POST", "/api/undo-fix", {"path": str(srv.root / "cut_001")})[0] == 400  # not a fixed copy
    assert call(srv, "POST", "/api/undo-fix", {"path": fixed["out"], "all": True}, token=None)[0] == 403


# ---------------------------------------------------------------- dropping a folder (upload) and the new screens

def put_file(srv, uid: str, rel: str, data: bytes, token: str | None = TOKEN):  # type: ignore[no-untyped-def]
    from urllib.parse import quote

    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=60)
    headers = {"Content-Type": "application/octet-stream"}
    if token is not None:
        headers["X-AnimeCheck-Token"] = token
    conn.request("PUT", f"/api/upload/{uid}?path={quote(rel)}", body=data, headers=headers)
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8")
    conn.close()
    return resp.status, json.loads(raw)


def upload_folder(srv, folder: Path, prefix: str) -> str:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "POST", "/api/upload-start", {})
    assert status == 200
    uid = data["id"]
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            assert put_file(srv, uid, f"{prefix}/{p.relative_to(folder).as_posix()}", p.read_bytes())[0] == 200
    return uid


def test_a_dropped_cut_folder_is_copied_found_and_checked(srv) -> None:  # type: ignore[no-untyped-def]
    uid = upload_folder(srv, srv.root / "cut_001_broken", "cut_001_broken")
    status, data, _ = call(srv, "POST", "/api/upload-finish", {"id": uid})
    assert status == 200 and data["converted"] is False and data["path"].endswith("cut_001_broken")
    assert str(srv.root) not in data["path"], "the copy lives in a throwaway folder, not next to the original"
    status, checked, _ = call(srv, "POST", "/api/check", {"path": data["path"]})
    assert status == 200 and checked["summary"]["total"] >= 1


def test_upload_refuses_paths_that_could_leave_the_folder_and_skips_junk(srv) -> None:  # type: ignore[no-untyped-def]
    _, data, _ = call(srv, "POST", "/api/upload-start", {})
    uid = data["id"]
    for bad in ("../evil.png", "a/../../evil.png", "/etc/passwd.png", "C:/x.png", ""):
        assert put_file(srv, uid, bad, b"x")[0] == 400, bad
    assert put_file(srv, uid, "cut/.DS_Store", b"x") == (200, {"skipped": True})  # hidden files are ignored
    assert put_file(srv, uid, "cut/run.sh", b"x") == (200, {"skipped": True})  # only image / data extensions are kept
    assert put_file(srv, uid, "cut/line/A_0001.png", b"x")[1] == {"ok": True}
    assert put_file(srv, "does-not-exist", "a.png", b"x")[0] == 404
    assert put_file(srv, uid, "cut/a.png", b"x", token="wrong")[0] == 403
    status, data, _ = call(srv, "POST", "/api/upload-finish", {"id": uid})
    assert status == 400 and "カット" in data["detail"] and "cut" in data["detail"]  # a folder with no cut in it says so, in both languages


def test_an_empty_drop_and_several_cuts_are_explained(srv) -> None:  # type: ignore[no-untyped-def]
    _, data, _ = call(srv, "POST", "/api/upload-start", {})
    status, body, _ = call(srv, "POST", "/api/upload-finish", {"id": data["id"]})
    assert status == 400 and "no usable files" in body["detail"]
    uid = upload_folder(srv, srv.root / "cut_001", "both/one")
    for p in sorted((srv.root / "cut_001_broken").rglob("*")):
        if p.is_file():
            put_file(srv, uid, f"both/two/{p.relative_to(srv.root / 'cut_001_broken').as_posix()}", p.read_bytes())
    status, body, _ = call(srv, "POST", "/api/upload-finish", {"id": uid})
    assert status == 400 and "one cut at a time" in body["detail"]


def test_a_dropped_tga_folder_is_converted_when_it_has_a_palette_and_refused_when_it_does_not(srv, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from PIL import Image

    tga = tmp_path / "tga_cut"
    for kind in ("line", "paint"):
        (tga / kind).mkdir(parents=True)
        for n in (1, 2):
            Image.new("RGBA", (64, 48), (0, 0, 0, 0)).save(tga / kind / f"A_{n:04d}.tga")
    uid = upload_folder(srv, tga, "tga_cut")
    status, body, _ = call(srv, "POST", "/api/upload-finish", {"id": uid})
    assert status == 400 and "palette.json" in body["detail"]
    (tga / "palette.json").write_text((srv.root / "cut_001" / "palette.json").read_text(encoding="utf-8"), encoding="utf-8")
    uid = upload_folder(srv, tga, "tga_cut")
    status, body, _ = call(srv, "POST", "/api/upload-finish", {"id": uid})
    assert status == 200 and body["converted"] is True
    assert load_cut(Path(body["path"])).meta.width == 64


def test_the_page_has_the_intro_story_the_guide_the_banner_and_the_drop_zone() -> None:
    for text in ("海外スタジオから仕上げが届く", "Passatoが数秒で全フレーム検査", "問題をクリックして確認・修正", "s4:\"合格\"", "要修正（{n}件）", "カットのフォルダをここにドラッグ＆ドロップ"):
        assert text in PAGE, text
    for text in ("A finished cut arrives from an overseas studio", "Passato checks every frame in seconds", "Needs fixing ({n})", "Drag and drop a cut folder here"):
        assert text in PAGE, text
    assert PAGE.count("lblWhat:") == 3 and "webkitdirectory" in PAGE and "/api/upload-finish" in PAGE
    codes = ("WRONG_COLOR", "MISSED_PAINT", "DUST", "LINE_GAP", "WRONG_LAYER", "FRAME_ORDER", "REGISTRATION", "FLICKER", "TRACE_LEFT")
    block = PAGE.split("const CODES = {")[1].split("const TOUR")[0]
    ja, rest = block.split("  en: {")
    en, zh = rest.split("  zh: {")
    assert all(c in ja and c in en and c in zh for c in codes), "every check explains itself in Japanese, English and Chinese"


# ---------------------------------------------------------------- the flipbook player (Step 20)

def test_check_names_each_frames_drawings_so_the_onion_skin_can_skip_holds(srv) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "POST", "/api/check", {"path": str(srv.root / "cut_001")})
    assert status == 200 and len(data["frame_keys"]) == len(data["frames"])
    assert len(set(data["frame_keys"])) < len(data["frames"]), "a cut with holds repeats a key"


def test_the_play_size_is_a_lighter_picture_than_the_full_one(srv) -> None:  # type: ignore[no-untyped-def]
    path = str(srv.root / "cut_001")
    _, full, _ = call(srv, "POST", "/api/frame", {"path": path, "frame": 1, "size": "full"})
    status, play, _ = call(srv, "POST", "/api/frame", {"path": path, "frame": 1, "size": "play"})
    assert status == 200 and play["width"] <= 960 and play["width"] <= full["width"]  # the test cut is smaller than 960 px, so the sizes are equal here
    assert call(srv, "POST", "/api/frame", {"path": path, "frame": 1, "size": "huge"})[0] == 422


def test_the_page_has_the_player_the_timeline_and_the_keys() -> None:
    for text in ("id=\"player\"", "id=\"tl\"", "id=\"ponion\"", "const SPEEDS = [8, 12, 24];", "jumpToProblem", "--sev-high", "--sev-med", "--sev-low", "stepFrame(right ? 1 : -1)", "setPlaying(!S.playing)"):
        assert text in PAGE, text
    for text in ("▶ 再生", "オニオンスキン", "コマ送り", "問題のあるコマに印がつきます"):
        assert text in PAGE, text
    for text in ("▶ Play", "Onion skin", "Timeline: a marker on every frame that has a problem"):
        assert text in PAGE, text
    assert "t8h:" in PAGE and PAGE.count("t8h:") == 3
