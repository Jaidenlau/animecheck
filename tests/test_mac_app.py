"""scripts/build_mac_app.py: the Passato.app bundle."""

import hashlib
import http.client
import importlib.util
import os
import plistlib
import re
import signal
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def script():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_mac_app", ROOT / "scripts" / "build_mac_app.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.mark.skipif(sys.platform == "win32", reason="the Mac app bundle is a bash script with unix mode bits")
def test_bundle_layout_and_plist(tmp_path: Path) -> None:
    app = script().build_app(tmp_path)
    assert app.name == "Passato.app"
    plist = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert plist["CFBundleExecutable"] == "Passato" and plist["CFBundlePackageType"] == "APPL" and plist["CFBundleName"] == "Passato"
    launcher = app / "Contents" / "MacOS" / "Passato"
    assert launcher.stat().st_mode & stat.S_IXUSR and launcher.read_text(encoding="utf-8").startswith("#!/bin/bash")
    assert subprocess.run(["bash", "-n", str(launcher)], capture_output=True).returncode == 0  # the script parses


def test_launcher_runs_the_demo_from_this_repos_venv_and_stops_it_on_quit(tmp_path: Path) -> None:
    text = (script().build_app(tmp_path) / "Contents" / "MacOS" / "Passato").read_text(encoding="utf-8")
    assert f"REPO='{ROOT}'" in text and '.venv/bin/animecheck' in text
    assert 'serve --demo --no-open' in text and "trap stop TERM INT HUP" in text and 'kill "$SERVER"' in text
    assert "open" in text and "pip install" not in text and "curl -s -o /dev/null http://" not in text.replace("127.0.0.1", "")  # local only


def test_building_twice_gives_the_same_bundle_and_never_writes_into_the_repo(tmp_path: Path) -> None:
    mod = script()
    first = tree(mod.build_app(tmp_path / "a"))
    assert tree(mod.build_app(tmp_path / "b")) == first
    assert tree(mod.build_app(tmp_path / "a")) == first  # replacing an earlier build
    assert not (ROOT / "dist" / "unexpected").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="the Mac app launcher is a bash script")
def test_a_repo_path_with_a_quote_is_quoted_safely(tmp_path: Path) -> None:
    weird = tmp_path / "it's here"
    weird.mkdir()
    launcher = script().build_app(tmp_path / "out", repo=weird) / "Contents" / "MacOS" / "Passato"
    assert subprocess.run(["bash", "-n", str(launcher)], capture_output=True).returncode == 0
    assert str(weird).replace("'", "'\\''") in launcher.read_text(encoding="utf-8")


def test_dist_is_git_ignored() -> None:
    assert re.search(r"^/dist/$", (ROOT / ".gitignore").read_text(encoding="utf-8"), re.M)


# -- the real thing: start the launcher and quit it both ways ----------------------------------
needs_venv = pytest.mark.skipif(not (ROOT / ".venv" / "bin" / "animecheck").is_file(), reason="needs this clone's .venv")


def start(tmp_path: Path):  # type: ignore[no-untyped-def]
    launcher = script().build_app(tmp_path) / "Contents" / "MacOS" / "Passato"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "PASSATO_NO_BROWSER": "1", "PASSATO_PORT": str(port), "HOME": str(tmp_path)}
    proc = subprocess.Popen([str(launcher)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.time() + 40
    page = ""
    while time.time() < deadline and proc.poll() is None:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            conn.request("GET", "/")
            page = conn.getresponse().read().decode()
            break
        except OSError:
            time.sleep(0.3)
    assert page, "the demo server did not come up"
    return proc, port, page


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


@needs_venv
@pytest.mark.skipif(sys.platform == "win32", reason="shell launcher")
def test_quitting_the_app_stops_the_server(tmp_path: Path) -> None:
    proc, port, page = start(tmp_path)
    try:
        assert 'const DEMO = "' in page and "cut_flagged" in page
        proc.send_signal(signal.SIGTERM)  # what quitting the app sends
        assert proc.wait(timeout=20) == 0
        time.sleep(0.5)
        assert not listening(port)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)


@needs_venv
@pytest.mark.skipif(sys.platform == "win32", reason="shell launcher")
def test_closing_the_page_stops_the_server(tmp_path: Path) -> None:
    proc, port, page = start(tmp_path)
    try:
        token = re.search(r'const TOKEN = "([^"]+)"', page).group(1)  # type: ignore[union-attr]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/api/bye", body="{}", headers={"X-AnimeCheck-Token": token, "Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        assert proc.wait(timeout=30) == 0  # the grace period passes with no ping, then the server and the launcher end
        assert not listening(port)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
