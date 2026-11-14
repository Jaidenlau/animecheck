"""Demo director: records a scripted product demo of the Passato studio (the video workflow of the app), 1920x1080 MP4.

Run it with a Python that has Playwright (and ffmpeg on the PATH for the final encode), for example the tools venv:

    ~/Desktop/passato-data/.toolsvenv/bin/python scripts/demo_director.py --source CLIP.mp4 --out ~/Desktop/passato-data/demo_video

The footage is ONE parameter (--source): any clip. It cuts the busiest stretch (--seconds), plants eight obvious mistakes in a copy (``animecheck demo-assets``),
starts the app, and drives the real UI like a person: drop the clip, the check runs with real progress, click through the problems (each plays a second around
the frame, zooms in, shows frame n-1 against n, a plain sentence), mark each into the リテイク表, export it, drop the fixed version (the same stretch without
the mistakes), verify the retake, 合格, end card. Waits that are real but slow (the check, the verification) are sped up in the final encode and the speed-up is
logged. The only things not from the app: a visible cursor, a click ripple, a stand-in for the operating system's drag ghost, the short captions, the end card.
Nothing is committed: footage and the MP4 stay in --out.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / ".venv" / "bin" / "python"
CLI = ROOT / ".venv" / "bin" / "animecheck"

INIT = r"""
(() => {
  let cur, rip, cap, chip;
  const CSS = `
   body{padding-bottom:92px !important}
   #__cur{position:fixed;left:0;top:0;width:34px;height:34px;z-index:2147483647;pointer-events:none;transform:translate(-100px,-100px);filter:drop-shadow(0 2px 3px rgba(0,0,0,.45))}
   #__rip{position:fixed;z-index:2147483646;pointer-events:none;width:14px;height:14px;border-radius:50%;border:3px solid rgba(31,111,92,.9);transform:translate(-50%,-50%) scale(.4);opacity:0}
   #__rip.go{animation:rip .55s ease-out}@keyframes rip{0%{opacity:.95;transform:translate(-50%,-50%) scale(.4)}100%{opacity:0;transform:translate(-50%,-50%) scale(4.2)}}
   #__cap{position:fixed;left:50%;bottom:22px;transform:translate(-50%,16px);z-index:2147483645;background:rgba(20,24,26,.9);color:#fff;font:600 34px/1.35 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;
     padding:12px 34px;border-radius:18px;opacity:0;transition:opacity .35s,transform .35s;pointer-events:none;white-space:nowrap;letter-spacing:.02em}
   #__cap.on{opacity:1;transform:translate(-50%,0)}
   #__chip{position:fixed;left:0;top:0;z-index:2147483644;pointer-events:none;display:none;align-items:center;gap:10px;background:#fff;border:1px solid #bbb;border-radius:10px;padding:8px 14px;
     font:600 17px system-ui,-apple-system,"Hiragino Sans",sans-serif;color:#222;box-shadow:0 10px 26px rgba(0,0,0,.28);transform:translate(24px,18px) rotate(-2deg)}`;
  const build = () => {
    const root = document.documentElement;
    if (!root || (cur && cur.isConnected)) return;
    const st = document.createElement('style'); st.textContent = CSS; root.appendChild(st);
    const mk = (id, html) => { const e = document.createElement('div'); e.id = id; if (html) e.innerHTML = html; root.appendChild(e); return e; };
    cur = mk('__cur', '<svg viewBox="0 0 24 24" width="34" height="34"><path d="M3 2 L3 19 L8 14.5 L11.5 22 L14.5 20.6 L11.2 13.2 L18 13 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>');
    rip = mk('__rip'); cap = mk('__cap'); chip = mk('__chip');
  };
  const place = (x, y) => { build(); if (!cur) return; cur.style.transform = `translate(${x - 4}px,${y - 3}px)`; chip.style.left = x + 'px'; chip.style.top = y + 'px'; };
  document.addEventListener('mousemove', e => place(e.clientX, e.clientY), true);
  document.addEventListener('mousedown', e => { build(); if (!rip) return; rip.style.left = e.clientX + 'px'; rip.style.top = e.clientY + 'px'; rip.classList.remove('go'); void rip.offsetWidth; rip.classList.add('go'); }, true);
  window.__cap = (t) => { build(); if (!cap) return; if (!t) { cap.classList.remove('on'); return; } cap.textContent = t; cap.classList.add('on'); };
  window.__chip = (name) => { build(); if (!chip) return; if (!name) { chip.style.display = 'none'; return; } chip.innerHTML = '<span style="font-size:26px">🎞</span><span>' + name + '</span>'; chip.style.display = 'flex'; };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build); else build();
})();
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def log(msg: str) -> None:
    print(f"[director] {msg}", flush=True)


class Director:
    def __init__(self, page, t0: float) -> None:  # type: ignore[no-untyped-def]
        self.page, self.t0 = page, t0
        self.x, self.y = 960.0, 1000.0
        self.marks: dict[str, float] = {}

    def now(self) -> float:
        return time.monotonic() - self.t0

    def mark(self, name: str) -> None:
        self.marks[name] = self.now()
        log(f"{name} @ {self.marks[name]:.1f}s")

    def wait(self, s: float) -> None:
        time.sleep(s)

    def caption(self, text: str | None, hold: float = 0.0) -> None:
        self.page.evaluate("(t) => window.__cap(t)", text)
        if hold:
            self.wait(hold)

    def glide(self, x: float, y: float, dur: float = 0.55) -> None:
        """A smooth, slightly curved cursor path (ease in-out) of about 60 events a second."""
        x0, y0 = self.x, self.y
        n = max(8, int(dur * 60))
        bend = (y - y0) * 0.0 + math.copysign(min(40, abs(x - x0) * 0.06), (x0 - x) or 1)
        for i in range(1, n + 1):
            p = i / n
            e = p * p * (3 - 2 * p)
            self.page.mouse.move(x0 + (x - x0) * e + math.sin(p * math.pi) * bend, y0 + (y - y0) * e - math.sin(p * math.pi) * 12)
            time.sleep(dur / n)
        self.x, self.y = x, y

    def box(self, selector: str) -> tuple[float, float, float, float]:
        b = self.page.locator(selector).first.bounding_box()
        assert b, f"no box for {selector}"
        return b["x"], b["y"], b["width"], b["height"]

    def point(self, selector: str, fx: float = 0.5, fy: float = 0.5) -> tuple[float, float]:
        x, y, w, h = self.box(selector)
        return x + w * fx, y + h * fy

    def click(self, selector: str, dur: float = 0.55, fx: float = 0.5, fy: float = 0.5) -> None:
        x, y = self.point(selector, fx, fy)
        self.glide(x, y, dur)
        self.wait(0.12)
        self.page.mouse.down()
        self.wait(0.07)
        self.page.mouse.up()

    def drag_chip(self, name: str, to_selector: str, start: tuple[float, float] = (260, 880)) -> None:
        """A stand-in for the operating system's drag ghost: a file chip that follows the cursor to the drop area, whose real hover state the app shows."""
        self.glide(*start, 0.5)
        self.page.evaluate("(n) => window.__chip(n)", name)
        self.wait(0.25)
        self.page.mouse.down()
        x, y = self.point(to_selector)
        self.glide(x - 120, y - 40, 0.9)
        self.page.evaluate("(s) => { const el = document.querySelector(s); const dt = new DataTransfer(); for (const t of ['dragenter','dragover']) el.dispatchEvent(new DragEvent(t, {bubbles:true, cancelable:true, dataTransfer: dt})); }", to_selector)
        self.glide(x + 40, y + 10, 0.4)
        self.wait(0.5)

    def drop_file(self, path: Path, to_selector: str) -> None:
        self.page.mouse.up()
        self.page.evaluate("() => window.__chip(null)")
        self.page.evaluate("(s) => { const el = document.querySelector(s); el.dispatchEvent(new DragEvent('dragleave', {bubbles:true, cancelable:true})); }", to_selector)
        self.page.set_input_files("#file", str(path))


def prepare(source: Path, out: Path, seconds: int, seed: int, count: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    meta = out / "assets.json"
    if (out / "planted.mp4").is_file() and (out / "fixed.mp4").is_file() and meta.is_file():
        log("assets already there; reusing them")
        return json.loads(meta.read_text(encoding="utf-8"))
    cmd = [str(CLI), "demo-assets", str(source), "--out", str(out), "--seconds", str(seconds), "--seed", str(seed), "--count", str(count)]
    log("preparing footage: " + " ".join(cmd))
    subprocess.run(cmd, check=True)
    return json.loads(meta.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, type=Path, help="The footage (any clip; the busiest --seconds are used).")
    ap.add_argument("--out", type=Path, default=Path.home() / "Desktop" / "passato-data" / "demo_video")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--count", type=int, default=8, help="Planted mistakes (7 or 8).")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--name", default="passato_demo.mp4")
    ap.add_argument("--keep-raw", action="store_true", help="Keep the raw Playwright recording next to the MP4.")
    ap.add_argument("--shots", action="store_true", help="Save a screenshot at every beat into <out>/beats/ for review.")
    args = ap.parse_args()
    out: Path = args.out.expanduser()
    assets = prepare(args.source.expanduser(), out, args.seconds, args.seed, args.count)
    planted, fixed = out / "planted.mp4", out / "fixed.mp4"
    port = free_port()
    srv = subprocess.Popen([str(CLI), "studio", "--no-open", "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}/studio"
    for _ in range(100):
        try:
            import urllib.request

            urllib.request.urlopen(url, timeout=1).read()
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    from playwright.sync_api import sync_playwright

    raw_dir = out / "raw"
    shutil.rmtree(raw_dir, ignore_errors=True)
    beats = out / "beats"
    if args.shots:
        shutil.rmtree(beats, ignore_errors=True)
        beats.mkdir(parents=True)
    marks: dict[str, float] = {}
    n_items = 0
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--force-device-scale-factor=1"])
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(raw_dir), record_video_size={"width": 1920, "height": 1080}, bypass_csp=True, device_scale_factor=1)
            ctx.add_init_script(INIT)
            page = ctx.new_page()
            t0 = time.monotonic()
            d = Director(page, t0)

            def shot(name: str) -> None:
                if args.shots:
                    page.screenshot(path=str(beats / f"{len(list(beats.glob('*.png'))):02d}_{name}.png"))

            page.goto(url)
            page.evaluate("() => { try { localStorage.setItem('ac_lang', 'ja') } catch (e) {} }")
            page.reload()
            d.wait(0.8)
            d.mark("intro")
            d.caption("Passato：動画をドロップするだけ", 1.6)
            shot("landing")
            # ---- 1. drop the clip ---------------------------------------------------------------------------------------
            d.drag_chip(planted.name, "#dz")
            shot("drag_hover")
            d.mark("drop")
            d.drop_file(planted, "#dz")
            d.caption("全フレームを自動でチェック", 0.0)
            d.mark("check_start")
            page.wait_for_function("() => S.phase === 'results'", timeout=600000)
            d.mark("check_end")
            shot("results_banner")
            d.wait(0.4)
            d.caption("問題が一覧に出ます", 0.0)
            n_items = page.evaluate("() => S.items.length")
            page.wait_for_function("() => document.querySelectorAll('.row.in').length === S.items.length", timeout=60000)
            d.wait(0.9)
            shot("list_full")
            # ---- 2. click through the problems ----------------------------------------------------------------------------
            d.mark("review_start")
            for i in range(n_items):
                if i == 0:
                    d.caption("クリックで該当コマへ。拡大して前後を比較", 0.0)
                elif i == 2:
                    d.caption("正しければ「正しい」。リテイク表に追加", 0.0)
                elif i == 5:
                    d.caption(None)
                d.click(f'.row[data-i="{i}"]', 0.5 if i else 0.9)
                page.wait_for_function("(i) => S.zoomDone === i", arg=i, timeout=30000)
                d.wait(0.55 if i else 1.1)
                if i in (0, 3):
                    shot(f"problem_{i}")
                planted_frames = {f for e in assets.get("planted", []) for f in e["frames"]}
                frames_i = page.evaluate("(i) => S.items[i].frames", i)
                real = bool(planted_frames & set(frames_i))
                if not real:
                    d.caption("検出が違うときは「誤検出」。表には入りません", 0.0)
                d.click("#b_yes" if real else "#b_no", 0.42)
                d.wait(0.3 if real else 1.4)
                # the app moves on by itself after a mark; the next loop turn clicks the row so the cursor stays in charge
                # (not after the last one: the app then tidies the stage by itself)
                if i < n_items - 1:
                    page.evaluate("() => { S.tok++ }")
            page.wait_for_function("() => S.sel === -1", timeout=15000)
            d.wait(1.2)
            d.mark("review_end")
            shot("all_marked")
            # ---- 3. export the retake list --------------------------------------------------------------------------------
            d.caption("リテイク表をPDF・Excelに出力", 0.0)
            d.click("#export", 0.7)
            page.wait_for_selector("#modal:not([hidden]) table", timeout=60000)
            d.wait(0.8)
            shot("export_modal")
            body = page.locator("#m_body")
            for k in range(3):
                body.evaluate("(el, k) => el.scrollTo({top: k * 260, behavior: 'smooth'})", k)
                d.wait(0.9)
            d.mark("export_end")
            d.click("#m_close", 0.6)
            d.wait(0.5)
            # ---- 4. the fixed version arrives -------------------------------------------------------------------------------
            d.caption("修正版が届きました", 0.0)
            d.mark("fixed_arrives")
            d.drag_chip(fixed.name, "#vz", start=(260, 880))
            d.wait(0.2)
            d.mark("verify_start")
            d.drop_file(fixed, "#vz")
            d.caption("リテイク確認：直ったかを自動でチェック", 0.0)
            page.wait_for_function("() => S.phase === 'verified'", timeout=600000)
            d.mark("verify_end")
            page.wait_for_function("() => S.vshown && S.vshown.size === S.items.length", timeout=60000)
            d.wait(0.5)
            shot("verified")
            d.caption("全件 修正済み → 合格", 2.2)
            d.mark("pass_end")
            # ---- 5. the end card -----------------------------------------------------------------------------------------------
            d.caption(None)
            d.wait(0.4)
            page.evaluate("() => window.__cap(null)")
            page.set_content("""<!doctype html><meta charset=utf-8><style>html,body{margin:0;height:100%;background:#0f2a24;color:#fff;font-family:system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif}
              .c{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:26px;animation:f 1.2s ease-out}@keyframes f{from{opacity:0;transform:scale(.97)}to{opacity:1;transform:none}}
              .m{width:150px;height:150px;border-radius:36px;background:#1f9d7f;display:grid;place-items:center;font-size:92px;font-weight:800}.n{font-size:92px;font-weight:800;letter-spacing:.04em}.t{font-size:44px;color:#bfe7da;letter-spacing:.06em}</style>
              <div class=c><div class=m>P</div><div class=n>Passato</div><div class=t>全フレーム、納品前に合格へ。</div></div>""")
            d.mark("endcard")
            d.wait(3.6)
            shot("endcard")
            d.mark("end")
            ctx.close()
            browser.close()
            marks = d.marks
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:  # noqa: BLE001
            srv.kill()
    raws = sorted(raw_dir.glob("*.webm"))
    assert raws, "no recording"
    final = out / args.name
    encode(raws[0], final, marks)
    (out / "director_log.json").write_text(json.dumps({"marks": marks, "problems": n_items, "assets": assets}, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.keep_raw:
        shutil.rmtree(raw_dir, ignore_errors=True)
    log(f"wrote {final}")
    return 0


def speedups(marks: dict[str, float]) -> list[tuple[float, float, float]]:
    """(start, end, speed) of the real waits that are slow (the check, the verification), each sped up to about six seconds. Nothing else is touched."""
    segs: list[tuple[float, float, float]] = []
    for a, b in (("check_start", "check_end"), ("verify_start", "verify_end")):
        if a in marks and b in marks and marks[b] - marks[a] > 8:
            segs.append((marks[a] + 1.2, marks[b] - 0.4, max(1.0, (marks[b] - marks[a]) / 6.0)))
    return segs


def filter_for(segs: list[tuple[float, float, float]]) -> str:
    """The ffmpeg filter graph: the recording cut at the sped-up stretches and joined again."""
    parts, labels, cursor, idx = [], [], 0.0, 0
    for s, e, k in segs + [(1e9, 1e9, 1.0)]:
        if s > cursor:
            end = min(s, 1e6)
            parts.append(f"[0:v]trim=start={cursor:.3f}" + (f":end={end:.3f}" if s < 1e8 else "") + f",setpts=PTS-STARTPTS[v{idx}]")
            labels.append(f"[v{idx}]")
            idx += 1
        if s < 1e8:
            parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=(PTS-STARTPTS)/{k:.3f}[v{idx}]")
            labels.append(f"[v{idx}]")
            idx += 1
            cursor = e
    return ";".join(parts) + f";{''.join(labels)}concat=n={len(labels)}:v=1:a=0,fps=25,format=yuv420p[out]"


def encode(raw: Path, final: Path, marks: dict[str, float]) -> None:
    """webm -> mp4 (H.264, 1920x1080, 25 fps) with the speed-ups of ``speedups``; the speed-up is part of the log."""
    segs = speedups(marks)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-filter_complex", filter_for(segs), "-map", "[out]", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-movflags", "+faststart", str(final)]
    log("encoding: sped up " + ", ".join(f"{s:.1f}-{e:.1f}s x{k:.1f}" for s, e, k in segs))
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    sys.exit(main())
