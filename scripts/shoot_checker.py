"""Screenshot every screen of the checker UI (home with recent cuts, settings, shortcuts, result, report, picker) in Japanese, English and Chinese (SPEC Step 33).

Playwright is not a project dependency. Run this with a Python that has it, for example the tools venv:

    ~/Desktop/passato-data/.toolsvenv/bin/python scripts/shoot_checker.py --out ~/Desktop/passato-data/ui_shots

It starts ``animecheck serve --demo`` on a throwaway copy of demo/ with its own empty settings folder (the real settings are never touched), seeds two recent cuts, drives the page like a
person would (including the keyboard shortcuts) and writes ``<width>x<height>_<lang>_<NN>_<name>.png``. Nothing here changes the app; it only looks at it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIZES = [(1440, 900), (1280, 720)]
LANGS = ["ja", "en", "zh"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def start_server(python: str, port: int, settings: Path) -> subprocess.Popen:
    env = {**os.environ, "ANIMECHECK_SETTINGS_DIR": str(settings)}
    proc = subprocess.Popen([python, "-c", "from animecheck.cli import app; app()", "serve", "--demo", "--no-open", "--port", str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1).read()
            return proc
        except OSError:
            time.sleep(0.2)
    proc.terminate()
    raise SystemExit("the demo server did not start")


def shoot(page, out: Path, size: tuple[int, int], lang: str, counter: list[int], name: str) -> None:  # type: ignore[no-untyped-def]
    counter[0] += 1
    page.wait_for_timeout(350)
    page.screenshot(path=str(out / f"{size[0]}x{size[1]}_{lang}_{counter[0]:02d}_{name}.png"))


def run(python: str, out: Path) -> None:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    settings = Path(tempfile.mkdtemp(prefix="passato-shoot-"))
    demo = settings / "demo"
    shutil.copytree(ROOT / "demo", demo)  # the recent cuts are a throwaway copy: marking a problem writes feedback.json next to the cut, never into the repository
    now = datetime.now(timezone.utc)
    recent = [{"path": str(demo / "cut_flagged"), "name": "C-012_cut_flagged", "when": (now - timedelta(hours=2)).isoformat(timespec="seconds"), "shown": 9, "seconds": 3.1},
              {"path": str(demo / "cut_pass"), "name": "C-013_cut_pass", "when": (now - timedelta(days=1)).isoformat(timespec="seconds"), "shown": 0, "seconds": 2.4}]
    (settings / "recent.json").write_text(json.dumps(recent), encoding="utf-8")
    port = free_port()
    server = start_server(python, port, settings)
    base = f"http://127.0.0.1:{port}/"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for size in SIZES:
                for lang in LANGS:
                    (settings / "settings.json").unlink(missing_ok=True)
                    ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=1)
                    ctx.add_init_script(f"try {{ localStorage.setItem('passato-lang', '{lang}'); }} catch (e) {{}}")
                    page = ctx.new_page()
                    errors: list[str] = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    n = [0]
                    page.goto(base)
                    page.wait_for_selector(".recent .rc")
                    shoot(page, out, size, lang, n, "home")
                    page.keyboard.press("?")
                    shoot(page, out, size, lang, n, "shortcuts")
                    page.keyboard.press("Escape")
                    page.keyboard.press("s")
                    page.wait_for_selector("#settings:not([hidden]) .setrow")
                    shoot(page, out, size, lang, n, "settings")
                    page.locator('.setrow[data-code="DUST"] button[data-level="high"]').click()
                    page.locator('.setrow[data-code="LINE_GAP"] button[data-level="low"]').click()
                    shoot(page, out, size, lang, n, "settings_changed")
                    page.keyboard.press("Escape")
                    page.evaluate("() => { const dt = new DataTransfer(); dt.items.add(new File(['x'], 'a.png')); window.dispatchEvent(new DragEvent('dragenter', { dataTransfer: dt, bubbles: true, cancelable: true })); }")
                    shoot(page, out, size, lang, n, "drop_veil")
                    page.evaluate("() => { dragDepth = 0; document.getElementById('veil').hidden = true; }")
                    page.locator(".recent .rc").first.click()
                    page.wait_for_selector("#banner.fail")
                    shoot(page, out, size, lang, n, "result_flagged")
                    page.keyboard.press("j")
                    page.keyboard.press("j")
                    shoot(page, out, size, lang, n, "result_second_problem_keys")
                    page.keyboard.press("1")
                    page.wait_for_timeout(300)
                    shoot(page, out, size, lang, n, "marked_correct")
                    page.keyboard.press("r")
                    page.wait_for_timeout(600)
                    shoot(page, out, size, lang, n, "report")
                    page.keyboard.press("Escape")
                    page.keyboard.press("o")
                    page.wait_for_selector("#intro:not([hidden])")
                    shoot(page, out, size, lang, n, "home_with_cut_open")
                    page.click("#introclose")
                    page.keyboard.press("l")
                    page.wait_for_timeout(300)
                    shoot(page, out, size, lang, n, "next_language")
                    ctx.close()
                    if errors:
                        print(f"page errors ({size}, {lang}):", errors[:3], file=sys.stderr)
            browser.close()
    finally:
        server.terminate()
        server.wait(10)
        shutil.rmtree(settings, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path.home() / "Desktop" / "passato-data" / "ui_shots")
    ap.add_argument("--python", default=str(ROOT / ".venv" / "bin" / "python"), help="Python that can import animecheck (to start the demo server)")
    args = ap.parse_args()
    try:
        import playwright  # noqa: F401
    except ImportError:
        raise SystemExit("this script needs playwright; run it with the tools venv: ~/Desktop/passato-data/.toolsvenv/bin/python scripts/shoot_checker.py")
    run(args.python, args.out.expanduser())
    print(f"Wrote screenshots to {args.out}")


if __name__ == "__main__":
    main()
    sys.exit(0)
