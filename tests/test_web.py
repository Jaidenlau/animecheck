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
    assert set(re.findall(r'"(/api/[a-z]+)', PAGE)) == {"/api/browse", "/api/check", "/api/feedback", "/api/fix"}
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


def test_the_page_relays_the_report_buttons_to_the_api() -> None:
    assert "animecheck-feedback" in PAGE and "/api/feedback" in PAGE and "reportPath" in PAGE
