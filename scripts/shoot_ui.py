"""Screenshot every screen of the demo UI at 1440x900 and 1280x720, in Japanese and English (SPEC Step 15).

Playwright is not a project dependency. Run this with a Python that has it, for example the tools venv:

    ~/Desktop/passato-data/.toolsvenv/bin/python scripts/shoot_ui.py --out docs/ui

It starts ``animecheck serve --demo`` itself (on a throwaway copy of demo/, local only), drives the page like a person would, and
writes ``<width>x<height>_<lang>_<NN>_<name>.png``. Nothing here changes the app; it only looks at it.
"""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIZES = [(1440, 900), (1280, 720)]
LANGS = ["ja", "en"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(python: str, port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [python, "-c", "from animecheck.cli import app; app()", "serve", "--demo", "--no-open", "--port", str(port)],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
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
    port = free_port()
    server = start_server(python, port)
    base = f"http://127.0.0.1:{port}/"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for size in SIZES:
                for lang in LANGS:
                    ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=1)
                    ctx.add_init_script(f"try {{ localStorage.setItem('passato-lang', '{lang}'); }} catch (e) {{}}")
                    page = ctx.new_page()
                    n = [0]
                    page.goto(base)
                    page.wait_for_selector("#startdemo")
                    shoot(page, out, size, lang, n, "intro")
                    page.evaluate("() => { const dt = new DataTransfer(); dt.items.add(new File(['x'], 'a.png')); window.dispatchEvent(new DragEvent('dragenter', { dataTransfer: dt, bubbles: true, cancelable: true })); }")
                    shoot(page, out, size, lang, n, "drop_veil")
                    page.evaluate("() => { dragDepth = 0; document.getElementById('veil').hidden = true; showProgress(t('upTitle'), t('upDetail', { d: 42, n: 120 }), 0.35); }")
                    shoot(page, out, size, lang, n, "upload_progress")
                    page.evaluate("() => hideProgress()")
                    page.click("#startdemo")
                    page.wait_for_selector("#tour:not([hidden])")
                    step = 0
                    while not page.locator("#tour").is_hidden():
                        step += 1
                        shoot(page, out, size, lang, n, f"tour_{step}")
                        label = page.locator("#tournext").inner_text()
                        page.click("#tournext")
                        if label in ("完了", "Done"):
                            break
                    page.wait_for_selector("#banner.fail")
                    shoot(page, out, size, lang, n, "result_flagged")
                    page.locator(".f").nth(2).click()
                    shoot(page, out, size, lang, n, "result_second_problem")
                    page.click("#ponion")
                    page.locator(".cell").nth(6).click()
                    shoot(page, out, size, lang, n, "player_onion_skin")
                    page.click("#ponion")
                    page.locator("#speeds button").nth(2).click()
                    page.click("#pplay")
                    page.wait_for_selector("#pplay:has-text('❚❚')", timeout=60000)
                    page.wait_for_timeout(900)
                    shoot(page, out, size, lang, n, "player_playing")
                    page.click("#pplay")
                    page.locator("#tl .mk").nth(1).click()
                    shoot(page, out, size, lang, n, "timeline_marker_opens_problem")
                    page.click("#fix")
                    page.wait_for_selector("#fixbox:not([hidden])", timeout=120000)
                    shoot(page, out, size, lang, n, "after_fix")
                    page.click("#report")
                    page.wait_for_timeout(600)
                    shoot(page, out, size, lang, n, "report")
                    page.click("#mclose")
                    page.click("#demoalt")
                    page.wait_for_selector("#banner.pass")
                    shoot(page, out, size, lang, n, "result_pass")
                    page.click("#open")
                    shoot(page, out, size, lang, n, "open_screen_with_cut")
                    page.click(".linkbtn")
                    page.wait_for_selector("#picker:not([hidden]) ul")
                    shoot(page, out, size, lang, n, "path_picker")
                    ctx.close()
            browser.close()
    finally:
        server.terminate()
        server.wait(10)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "ui")
    ap.add_argument("--python", default=str(ROOT / ".venv" / "bin" / "python"), help="Python that can import animecheck (to start the demo server)")
    args = ap.parse_args()
    try:
        import playwright  # noqa: F401
    except ImportError:
        raise SystemExit("this script needs playwright; run it with the tools venv: ~/Desktop/passato-data/.toolsvenv/bin/python scripts/shoot_ui.py")
    run(args.python, args.out)
    print(f"Wrote screenshots to {args.out}")


if __name__ == "__main__":
    main()
    sys.exit(0)
