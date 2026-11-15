"""Demo v7, step 2: render the motion-graphics scene frame by frame on a virtual clock and encode it. Run it with the tools Python (Playwright, ffmpeg on the PATH):

    ~/Desktop/passato-data/.toolsvenv/bin/python tools/demo_v7/render.py --media ~/Desktop/passato-data/demo_v7/media --out ~/Desktop/passato-data/demo_v7/passato_demo_v7.mp4

    --stills 0.5,1,1.5   render only these times (seconds) to PNG files in <media>/stills (for review), no video
    --range 10:20        render only this stretch (seconds) to the video
    --workers 2          browser pages rendering in parallel (default 2)

Nothing here runs in real time: the scene is a pure function of time (``window.__render(t)``, no timers, no CSS animation), so frame k is always the picture at t = k / 60 and the
result is a constant 60 fps by construction. The sound is the effects list the scene itself declares (``window.__sfx``), synthesised by scripts/demo_sfx.py, plus ``music.mp3`` from the
media folder's parent if there is one (ducked under the effects). The footage's own audio is never used. Nothing is committed: the pictures are frames of the footage.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FPS = 60
PY_PROJECT = ROOT / ".venv" / "bin" / "python"
SFX = ROOT / "scripts" / "demo_sfx.py"


def app_css() -> str:
    """The app's own stylesheet, read from the studio page (so the scene uses the real components, with no copy to keep in step)."""
    src = (ROOT / "animecheck" / "web" / "studio_page.py").read_text(encoding="utf-8")
    m = re.search(r"<style>(.*?)</style>", src, re.S)
    assert m, "no <style> in studio_page.py"
    return m.group(1)


def scene_data(media: Path) -> str:
    """data5.json (written by prepare.py) plus the app's own report: the shown flags and the retake list rows (timecode, category, message), read as they are."""
    d = json.loads((media / "data5.json").read_text(encoding="utf-8"))
    rep = json.loads((media / "video_report.json").read_text(encoding="utf-8"))
    d["report_flags"] = [{"code": f["code"], "frames": f["frames"], "confidence": f["confidence"], "severity": f["severity"], "bbox": f.get("bbox")} for f in rep["flags"] if f["confidence"] >= 0.6]
    with open(media / "retake_list.csv", encoding="utf-8-sig", newline="") as fh:
        d["retake"] = [{"frame": int(r["コマ / Frame"]), "tc": r["タイムコード / Timecode"], "label": r["カテゴリ"], "msg": r["内容"]} for r in csv.DictReader(fh)]
    return json.dumps(d, ensure_ascii=False)


def build_html(media: Path) -> Path:
    data = scene_data(media)
    html = (HERE / "scene.html").read_text(encoding="utf-8").replace("/*APPCSS*/", app_css()).replace("/*DATA*/null", data)
    out = media / "scene_built_tall.html"
    out.write_text(html, encoding="utf-8")
    return out


async def open_page(browser, url: str):  # type: ignore[no-untyped-def]
    ctx = await browser.new_context(viewport={"width": 1920, "height": 1200}, device_scale_factor=1)
    page = await ctx.new_page()
    errs: list[str] = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    await page.goto(url)
    await page.wait_for_function("() => window.__ready === true", timeout=120000)
    if errs:
        print("page errors:", errs[:5], flush=True)
    return ctx, page


async def shot(page, t: float, path: Path, png: bool) -> None:  # type: ignore[no-untyped-def]
    await page.evaluate("(t) => window.__render(t)", t)
    await page.evaluate("() => Promise.all(Array.from(document.images).filter(i => !i.complete).map(i => i.decode().catch(() => 0)))")
    if png:
        await page.screenshot(path=str(path), type="png")
    else:
        await page.screenshot(path=str(path), type="jpeg", quality=96)


async def amain(a: argparse.Namespace) -> int:
    from playwright.async_api import async_playwright

    media = a.media.expanduser()
    url = build_html(media).as_uri()
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--force-device-scale-factor=1", "--allow-file-access-from-files"])
        if a.stills:
            ctx, page = await open_page(browser, url)
            d = media / "stills"
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir(parents=True)
            for t in [float(x) for x in a.stills.split(",")]:
                await shot(page, t, d / f"t{t:07.3f}.png", True)
            print(f"wrote {len(a.stills.split(','))} stills to {d}")
            await browser.close()
            return 0
        ctx0, page0 = await open_page(browser, url)
        duration = float(await page0.evaluate("() => window.__duration"))
        sfx = await page0.evaluate("() => window.__sfx")
        a0, b0 = (0.0, duration) if not a.range else tuple(float(x) for x in a.range.split(":"))
        k0, k1 = int(round(a0 * FPS)), int(round(b0 * FPS))
        frames = media / "frames_tall"
        shutil.rmtree(frames, ignore_errors=True)
        frames.mkdir()
        pages = [page0]
        for _ in range(a.workers - 1):
            pages.append((await open_page(browser, url))[1])
        total = k1 - k0
        done = 0

        async def work(w: int) -> None:
            nonlocal done
            for k in range(k0 + w, k1, a.workers):
                await shot(pages[w], k / FPS, frames / f"{k - k0:06d}.jpg", False)
                done += 1
                if done % 300 == 0:
                    print(f"{done}/{total} frames", flush=True)

        await asyncio.gather(*[work(w) for w in range(a.workers)])
        await browser.close()
    # the sound: the exact audio track of demo-v7.mp4 (same timing), copied without re-encoding; sfx.wav is not rewritten
    out = a.out.expanduser()
    src = a.audio.expanduser()
    total_s = b0 - a0
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(frames / "%06d.jpg"), "-i", str(src), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "14", "-preset", "slow",
           "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "copy", "-movflags", "+faststart", "-shortest", str(out)]
    subprocess.run(cmd, check=True)
    print(f"wrote {out} ({total_s:.1f} s, {FPS} fps, 1920x1200, audio copied from {src.name})")
    if not a.keep_frames:
        shutil.rmtree(frames, ignore_errors=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--media", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=Path.home() / "Desktop" / "passato-data" / "demo_v7" / "passato_demo_v7.mp4")
    ap.add_argument("--stills", default="")
    ap.add_argument("--range", default="")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--audio", type=Path, default=Path.home() / "Desktop" / "passato-data" / "demo" / "demo-v7.mp4")
    ap.add_argument("--keep-frames", action="store_true")
    return asyncio.run(amain(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
