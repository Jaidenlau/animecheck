"""The two buttons of the web page (SPEC 17): 更新ファイルから更新 and サポート用データを書き出す, against a real server on a loopback port."""

from __future__ import annotations

import http.client
import io
import json
import socket
import threading
import time
import zipfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from animecheck import config, ed25519, licence, support, updates  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.page import PAGE  # noqa: E402

TOKEN = "t"
SEED = bytes(range(32))


@pytest.fixture()
def srv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv(updates.ENV_DIR, str(tmp_path / "settings"))
    monkeypatch.setenv("ANIMECHECK_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setattr(licence, "PUBLIC_KEY_HEX", ed25519.public_key(SEED).hex())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token=TOKEN, start_dir=tmp_path), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    yield SimpleNamespace(port=port, root=tmp_path)
    updates.reset()
    server.should_exit = True
    thread.join(10)


def call(srv, method: str, path: str, body: bytes | None = None, token: str | None = TOKEN):  # type: ignore[no-untyped-def]
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=60)
    headers = {"X-AnimeCheck-Token": token} if token is not None else {}
    if body is not None:
        headers["Content-Type"] = "application/octet-stream"
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    return resp.status, raw, {k.lower(): v for k, v in resp.getheaders()}


def package(tmp_path: Path, serial: int = 1) -> bytes:
    info = updates.UpdateInfo(id=f"u{serial}", serial=serial, issued=date(2026, 11, 15), notes={"ja": "調整", "en": "tuned"})
    return updates.issue(SEED, info, {"config_overrides.json": b'{"VARIANT_MIN_SHARE": 0.7}'}, tmp_path / f"u{serial}.passato-update").read_bytes()


def test_the_page_has_both_buttons_in_both_languages_and_calls_only_this_server() -> None:
    assert "setupdate" in PAGE and "setsupport" in PAGE and "updfile" in PAGE
    assert "更新ファイルから更新" in PAGE and "サポート用データを書き出す" in PAGE and "Update from file" in PAGE and "Write support data" in PAGE
    assert "http://" not in PAGE and "https://" not in PAGE and "innerHTML" not in PAGE


def test_both_endpoints_need_the_token(srv) -> None:  # type: ignore[no-untyped-def]
    for tok in (None, "", "wrong"):
        assert call(srv, "GET", "/api/support-bundle", token=tok)[0] == 403
        assert call(srv, "POST", "/api/update-install", b"x", token=tok)[0] == 403


def test_the_support_bundle_downloads_as_a_zip_of_the_allowed_files(srv) -> None:  # type: ignore[no-untyped-def]
    status, raw, headers = call(srv, "GET", "/api/support-bundle")
    assert status == 200 and headers["content-type"] == "application/zip" and "attachment" in headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
    assert set(names) >= {"README.txt", "system.json", "settings.json", "updates.json"}
    assert all(n in support.ALLOWED or n.startswith(support.LOG_PREFIX) for n in names)


def test_a_signed_update_installs_through_the_page_and_takes_effect(srv) -> None:  # type: ignore[no-untyped-def]
    before = config.VARIANT_MIN_SHARE
    status, raw, _ = call(srv, "POST", "/api/update-install", package(srv.root))
    body = json.loads(raw)
    assert status == 200 and body["ok"] and body["serial"] == 1 and set(body["message"]) == {"ja", "en", "zh"}
    assert config.VARIANT_MIN_SHARE == 0.7 and before != 0.7
    assert updates.active_serial() == 1


def test_a_bad_update_is_refused_with_the_reason_and_nothing_is_installed(srv) -> None:  # type: ignore[no-untyped-def]
    status, raw, _ = call(srv, "POST", "/api/update-install", b"not a zip")
    detail = json.loads(raw)["detail"]
    assert status == 400 and "更新ファイル" in detail and "cannot be opened" in detail
    forged = bytearray(package(srv.root))
    forged[len(forged) // 2] ^= 0xFF
    assert call(srv, "POST", "/api/update-install", bytes(forged))[0] == 400
    assert updates.installed() == []
    status, _, _ = call(srv, "POST", "/api/update-install", b"x" * (updates.MAX_TOTAL_BYTES + 10))
    assert status == 413
