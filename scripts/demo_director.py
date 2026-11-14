"""Demo director v2: records a scripted product demo of the Passato studio, 1920x1080 at 60 fps, with synthesised sound effects (and your own music if you give it one).

Run it with a Python that has Playwright (and ffmpeg on the PATH), for example the tools venv:

    ~/Desktop/passato-data/.toolsvenv/bin/python scripts/demo_director.py --source CLIP.mp4 --out ~/Desktop/passato-data/demo_video

The footage is ONE parameter (--source): any clip. It cuts the busiest stretch (--seconds), plants mistakes in a copy (``animecheck demo-assets``), makes a cel cut with planted
mistakes, starts the app with both, and drives the real UI like a person: the video is already being scanned when the recording starts, the cel cut is added to the episode,
problems are clicked or keyed through (J/K/1/2) with the zoom, the colour swatches and the before/after slider, one key auto-fixes the cel, the retake list is exported, the cel is
verified, the fixed clip is dropped and verified, 合格, end card. The frames come straight from Chrome's screencast (so the app's own animation is at its real frame rate) and
are joined at 60 fps; waits that are real but slow (the check, the verification) are sped up and the speed-up is logged. The only things not from the app: a visible cursor, a click
ripple, a stand-in for the operating system's drag ghost, key caps shown while a key is pressed, the short captions, camera moves (a zoom of the page), the sound effects, the end card.
Nothing is committed: footage and the MP4 stay in --out.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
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
SFX = ROOT / "scripts" / "demo_sfx.py"
FPS = 60

INIT = r"""
(() => {
  let cur, rip, cap, chip, keys;
  const CSS = `
   body{padding-bottom:84px !important}
   #__cur{position:fixed;left:0;top:0;width:34px;height:34px;z-index:2147483647;pointer-events:none;transform:translate(-100px,-100px);filter:drop-shadow(0 2px 4px rgba(0,0,0,.6))}
   #__rip{position:fixed;z-index:2147483646;pointer-events:none;width:14px;height:14px;border-radius:50%;border:3px solid rgba(255,122,77,.95);transform:translate(-50%,-50%) scale(.4);opacity:0}
   #__rip.go{animation:rip .5s ease-out}@keyframes rip{0%{opacity:.95;transform:translate(-50%,-50%) scale(.4)}100%{opacity:0;transform:translate(-50%,-50%) scale(4.2)}}
   #__cap{position:fixed;left:50%;bottom:34px;transform:translate(-50%,14px);z-index:2147483645;background:rgba(12,10,9,.78);color:#fff;font:600 30px/1.35 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;
     border:1px solid rgba(255,255,255,.18);backdrop-filter:blur(14px);padding:10px 30px;border-radius:16px;opacity:0;transition:opacity .3s,transform .3s;pointer-events:none;white-space:nowrap;letter-spacing:.02em}
   #__cap.on{opacity:1;transform:translate(-50%,0)}
   #__keys{position:fixed;right:34px;bottom:34px;z-index:2147483645;display:flex;gap:8px;pointer-events:none}
   #__keys b{font:700 26px ui-monospace,Menlo,monospace;color:#fff;min-width:54px;height:54px;padding:0 12px;display:grid;place-items:center;border-radius:12px;background:linear-gradient(#3a3532,#26221f);
     border:1px solid rgba(255,255,255,.25);box-shadow:0 4px 0 #0c0a09,0 10px 24px rgba(0,0,0,.55);animation:kp .9s ease-out both}
   @keyframes kp{0%{transform:translateY(5px) scale(.92);opacity:0}12%{transform:none;opacity:1}80%{opacity:1}100%{opacity:0;transform:translateY(-6px)}}
   #__chip{position:fixed;left:0;top:0;z-index:2147483644;pointer-events:none;display:none;align-items:center;gap:10px;background:rgba(40,35,32,.95);border:1px solid rgba(255,255,255,.3);border-radius:10px;padding:8px 14px;
     font:600 17px system-ui,-apple-system,"Hiragino Sans",sans-serif;color:#fff;box-shadow:0 10px 26px rgba(0,0,0,.5);transform:translate(24px,18px) rotate(-2deg)}`;
  const build = () => {
    const root = document.documentElement;
    if (!root || (cur && cur.isConnected)) return;
    const st = document.createElement('style'); st.textContent = CSS; root.appendChild(st);
    const mk = (id, html) => { const e = document.createElement('div'); e.id = id; if (html) e.innerHTML = html; root.appendChild(e); return e; };
    cur = mk('__cur', '<svg viewBox="0 0 24 24" width="34" height="34"><path d="M3 2 L3 19 L8 14.5 L11.5 22 L14.5 20.6 L11.2 13.2 L18 13 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>');
    rip = mk('__rip'); cap = mk('__cap'); chip = mk('__chip'); keys = mk('__keys');
  };
  const place = (x, y) => { build(); if (!cur) return; cur.style.transform = `translate(${x - 4}px,${y - 3}px)`; chip.style.left = x + 'px'; chip.style.top = y + 'px'; };
  document.addEventListener('mousemove', e => place(e.clientX, e.clientY), true);
  document.addEventListener('mousedown', e => { build(); if (!rip) return; rip.style.left = e.clientX + 'px'; rip.style.top = e.clientY + 'px'; rip.classList.remove('go'); void rip.offsetWidth; rip.classList.add('go'); }, true);
  window.__cap = (t) => { build(); if (!cap) return; if (!t) { cap.classList.remove('on'); return; } cap.textContent = t; cap.classList.add('on'); };
  window.__chip = (name) => { build(); if (!chip) return; if (!name) { chip.style.display = 'none'; return; } chip.innerHTML = '<span style="font-size:26px">🎞</span><span>' + name + '</span>'; chip.style.display = 'flex'; };
  window.__key = (k) => { build(); if (!keys) return; const e = document.createElement('b'); e.textContent = k; keys.innerHTML = ''; keys.appendChild(e); setTimeout(() => e.remove(), 950); };
  // the camera: a smooth zoom and pan of the whole page (translate + scale in one transition)
  const cam = { s: 1, tx: 0, ty: 0 };
  window.__cam = (sel, s, ms, dy) => {
    const root = document.getElementById('root'); if (!root) return;
    const W = innerWidth, H = innerHeight; let cx = W / 2, cy = H / 2;
    if (sel) { const el = document.querySelector(sel); if (el) { const r = el.getBoundingClientRect(); cx = (r.left + r.width / 2 - cam.tx) / cam.s; cy = (r.top + r.height / 2 - cam.ty) / cam.s + (dy || 0); } }
    let tx = W / 2 - cx * s, ty = H / 2 - cy * s;
    tx = Math.min(0, Math.max(W * (1 - s), tx)); ty = Math.min(0, Math.max(H * (1 - s), ty));
    Object.assign(cam, { s, tx, ty });
    root.style.transformOrigin = '0 0'; root.style.transition = `transform ${ms}ms cubic-bezier(.45,.05,.2,1)`; root.style.transform = `translate(${tx}px,${ty}px) scale(${s})`;
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build); else build();
})();
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def log(msg: str) -> None:
    print(f"[director] {msg}", flush=True)


class Capture:
    """Chrome's screencast: every frame the page paints, with its time, written to disk. Joined at a constant 60 fps afterwards."""

    def __init__(self, cdp, folder: Path) -> None:  # type: ignore[no-untyped-def]
        self.cdp, self.folder = cdp, folder
        self.stamps: list[float] = []
        self.pending: list[asyncio.Task] = []
        folder.mkdir(parents=True, exist_ok=True)

    def on_frame(self, p: dict) -> None:
        n = len(self.stamps)
        self.stamps.append(float(p["metadata"]["timestamp"]))
        (self.folder / f"{n:06d}.jpg").write_bytes(base64.b64decode(p["data"]))
        self.pending.append(asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]})))

    async def start(self) -> None:
        self.cdp.on("Page.screencastFrame", self.on_frame)
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})

    async def stop(self) -> None:
        await self.cdp.send("Page.stopScreencast")
        await asyncio.gather(*self.pending, return_exceptions=True)


class Director:
    def __init__(self, page) -> None:  # type: ignore[no-untyped-def]
        self.page = page
        self.x, self.y = 1500.0, 960.0
        self.marks: dict[str, float] = {}
        self.events: list[dict] = []  # sound events, in real recording time
        self.t0 = 0.0  # wall clock of the first captured frame

    def now(self) -> float:
        return time.time() - self.t0

    def mark(self, name: str) -> None:
        self.marks[name] = self.now()
        log(f"{name} @ {self.marks[name]:.1f}s")

    def sfx(self, kind: str, gain: float = 1.0, at: float | None = None) -> None:
        self.events.append({"t": self.now() if at is None else at, "kind": kind, "gain": gain})

    async def wait(self, s: float) -> None:
        await asyncio.sleep(s)

    async def caption(self, text: str | None) -> None:
        await self.page.evaluate("(t) => window.__cap(t)", text)

    async def cam(self, sel: str | None, s: float, ms: int = 700, dy: float = 0, sound: bool = True) -> None:
        await self.page.evaluate("([a,b,c,d]) => window.__cam(a,b,c,d)", [sel, s, ms, dy])
        if sound and s != 1.0:
            self.sfx("whoosh", 0.45)

    async def glide(self, x: float, y: float, dur: float = 0.2) -> None:
        """A smooth cursor path (ease in-out, a slight bend), about 60 events a second."""
        x0, y0 = self.x, self.y
        n = max(6, int(dur * 60))
        bend = math.copysign(min(40, abs(x - x0) * 0.06), (x0 - x) or 1)
        t_start = time.monotonic()
        for i in range(1, n + 1):
            p = i / n
            e = p * p * (3 - 2 * p)
            await self.page.mouse.move(x0 + (x - x0) * e + math.sin(p * math.pi) * bend, y0 + (y - y0) * e - math.sin(p * math.pi) * 8)
            lag = t_start + dur * p - time.monotonic()
            if lag > 0:
                await asyncio.sleep(lag)
        self.x, self.y = x, y

    async def point(self, selector: str, fx: float = 0.5, fy: float = 0.5) -> tuple[float, float]:
        b = None
        for _ in range(40):  # the list is redrawn after a mark: wait for the element to be there again
            b = await self.page.locator(selector).first.bounding_box()
            if b:
                break
            await asyncio.sleep(0.05)
        assert b, f"no box for {selector}"
        return b["x"] + b["width"] * fx, b["y"] + b["height"] * fy

    async def click(self, selector: str, dur: float = 0.2, fx: float = 0.5, fy: float = 0.5, quiet: bool = False) -> None:
        x, y = await self.point(selector, fx, fy)
        await self.glide(x, y, dur)
        await self.wait(0.05)
        await self.page.mouse.down()
        if not quiet:
            self.sfx("click")
        await self.wait(0.05)
        await self.page.mouse.up()

    async def press(self, key: str, label: str | None = None) -> None:
        await self.page.evaluate("(k) => window.__key(k)", label or key.upper())
        self.sfx("key")
        await self.page.keyboard.press(key)

    async def drag_chip(self, name: str, to_selector: str, start: tuple[float, float] = (260, 900)) -> None:
        """A stand-in for the operating system's drag ghost: a file chip that follows the cursor to the drop area, whose real hover state the app shows."""
        await self.glide(*start, 0.25)
        await self.page.evaluate("(n) => window.__chip(n)", name)
        await self.wait(0.12)
        await self.page.mouse.down()
        self.sfx("click", 0.7)
        x, y = await self.point(to_selector)
        await self.glide(x - 120, y - 40, 0.45)
        await self.page.evaluate("(s) => { const el = document.querySelector(s); const dt = new DataTransfer(); for (const t of ['dragenter','dragover']) el.dispatchEvent(new DragEvent(t, {bubbles:true, cancelable:true, dataTransfer: dt})); }", to_selector)
        await self.glide(x + 30, y + 8, 0.25)
        await self.wait(0.25)

    async def drop_file(self, path: Path, to_selector: str) -> None:
        await self.page.mouse.up()
        self.sfx("pop")
        await self.page.evaluate("() => window.__chip(null)")
        await self.page.evaluate("(s) => { const el = document.querySelector(s); el.dispatchEvent(new DragEvent('dragleave', {bubbles:true, cancelable:true})); }", to_selector)
        await self.page.set_input_files("#file", str(path))

    async def js(self, expr: str, arg=None):  # type: ignore[no-untyped-def]
        return await self.page.evaluate(expr, arg)

    async def until(self, expr: str, timeout: float = 120.0, arg=None) -> None:  # type: ignore[no-untyped-def]
        await self.page.wait_for_function(expr, arg=arg, timeout=int(timeout * 1000), polling=50)


def prepare(source: Path, out: Path, seconds: int, seed: int, count: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    meta = out / "assets.json"
    if not ((out / "planted.mp4").is_file() and (out / "fixed.mp4").is_file() and meta.is_file()):
        cmd = [str(CLI), "demo-assets", str(source), "--out", str(out), "--seconds", str(seconds), "--seed", str(seed), "--count", str(count)]
        log("preparing footage: " + " ".join(cmd))
        subprocess.run(cmd, check=True)
    else:
        log("footage assets already there; reusing them")
    cel = out / "cel"
    if not (cel / "planted" / "cut.json").is_file():
        log("making the cel cut with planted mistakes")
        shutil.rmtree(cel, ignore_errors=True)
        cel.mkdir(parents=True)
        subprocess.run([str(CLI), "generate", "--out", str(cel / "clean"), "--seed", "11", "--width", "1280", "--height", "720", "--drawings", "8", "--preset", "hard", "--preset", "thin_lines"], check=True, capture_output=True)
        subprocess.run([str(CLI), "inject", str(cel / "clean"), "--out", str(cel / "planted"), "--errors", "8", "--seed", "5"], check=True, capture_output=True)
    return json.loads(meta.read_text(encoding="utf-8"))


async def story(page, d: Director, cap: Capture, planted: Path, fixed: Path, assets: dict) -> int:  # type: ignore[no-untyped-def]
    pf = {f for e in assets.get("planted", []) for f in e["frames"]}
    # ---- the recording starts with the clip already being scanned ----------------------------------------------------------------------------------
    await cap.start()
    while not cap.stamps:
        await asyncio.sleep(0.01)
    d.t0 = cap.stamps[0]
    d.mark("intro")
    seen = {"n": 0}

    async def watch_live() -> None:  # a tick for every problem that arrives while a scan is on screen
        while True:
            n = await page.evaluate("() => T && T.phase === 'scan' ? T.live.length : -1")
            if n > seen["n"] and n >= 0:
                d.sfx("tick", 0.8)
            seen["n"] = max(seen["n"], n) if n >= 0 else seen["n"]
            await asyncio.sleep(0.08)

    ticker = asyncio.ensure_future(watch_live())
    await d.cam(".strip", 1.07, 2000, sound=False)
    await d.caption("全フレームをチェック中。問題は見つかった順に出ます")
    await d.wait(1.9)
    # ---- the cel cut joins the episode -----------------------------------------------------------------------------------------------------------------
    await d.cam(None, 1.0, 600)
    await d.caption("カットも同じ画面で")
    await d.click(".tab:last-child", 0.2)
    await d.wait(0.3)
    await d.click(".tray .item", 0.22)
    d.sfx("whoosh", 0.6)
    await d.until("() => TABS.length === 2")
    d.mark("scan_start")
    await d.wait(1.2)
    await d.until("() => TABS[1].phase === 'results'", 120)
    await d.caption(None)
    d.mark("cel_done")
    await d.until("() => TABS[0].phase === 'results'", 240)
    d.mark("scan_end")
    d.mark("check_end")
    ticker.cancel()
    # ---- review: video problems, mixed depth and mixed input -------------------------------------------------------------------------------------------------
    await d.click(".tab:nth-child(1)", 0.22)
    d.sfx("whoosh", 0.5)
    await d.wait(0.7)
    await d.caption("J / K で移動、1 で「正しい」、2 で「誤検出」")
    items = await d.js("() => TABS[0].items.map(i => i.frames)")
    real = [bool(pf & set(fr)) for fr in items]
    n_video = len(items)
    d.mark("review_start")

    # the app moves to the next problem by itself after a mark; the director takes over with a click where the plan says so (a click cancels the pending move)
    for i, deep in ((0, True), (1, False), (2, False), (3, False)):
        if i == 0:
            await d.press("j")
        elif i == 2:
            await d.click(f'.row[data-i="{i}"]', 0.18)
        await decide(d, real, i, deep, 0)
    # ---- the cel: swatches, one key auto-fix, before/after, undo ------------------------------------------------------------------------------------------------------
    await d.js("() => { TABS[0].tok++ }")
    await d.click(".tab:nth-child(2)", 0.22)
    d.sfx("whoosh", 0.5)
    await d.wait(0.6)
    await d.caption("色の指定違いは、期待色と実際の色で確認")
    labels = await d.js("() => TABS[1].items.map(i => i.code)")
    ci = {c: [k for k, v in enumerate(labels) if v == c] for c in set(labels)}
    first_color = (ci.get("WRONG_COLOR") or [0])[0]
    await d.click(f'.row[data-i="{first_color}"]', 0.2)
    await d.until("(i) => TABS[1].zoomDone === i", 40, first_color)
    await d.cam(".card", 1.12, 500, dy=-220)
    await d.wait(0.9)
    await d.press("1")
    await d.js("() => { TABS[1].tok++ }")
    await d.cam(None, 1.0, 450, sound=False)
    await d.caption("決まった直し方だけを、キー1つで自動修正")
    await d.wait(0.5)
    await d.press("f")
    d.sfx("zap", 1.0)
    await d.until("() => TABS[1].fixes.length > 0", 60)
    await d.wait(0.8)
    dust = (ci.get("DUST") or [0])
    await d.click(f'.row[data-i="{dust[0]}"]', 0.2)
    await d.until("() => !document.getElementById('slider').hidden", 40)
    await d.cam("#slider", 1.18, 650, dy=-60)
    await d.caption("修正前 / 修正後")
    sx, sy = await d.point("#slider", 0.5, 0.5)
    await d.glide(sx, sy, 0.2)
    await d.page.mouse.down()
    await d.glide(sx - 110, sy, 0.35)
    await d.glide(sx + 120, sy, 0.5)
    await d.page.mouse.up()
    await d.wait(0.5)
    await d.press("1")
    await d.js("() => { TABS[1].tok++ }")
    await d.wait(0.2)
    await d.caption("やり直しはいつでも Z")
    await d.press("z")
    await d.until("() => TABS[1].fixes.length < 2", 30)
    await d.wait(0.5)
    await d.press("f")
    d.sfx("zap", 0.9)
    await d.until("() => TABS[1].fixes.length > 1", 60)
    await d.cam(None, 1.0, 450, sound=False)
    if len(dust) > 1:
        await d.click(f'.row[data-i="{dust[1]}"]', 0.18)
        await d.wait(0.5)
        await d.press("1")
        await d.js("() => { TABS[1].tok++ }")
    await d.caption("直したかは、自動で確認")
    await d.press("v")
    d.mark("cverify_start")
    await d.until("() => TABS[1].phase === 'verified' && TABS[1].vshown && TABS[1].vshown.size >= TABS[1].items.length", 90)
    d.mark("cverify_end")
    await d.wait(0.6)
    d.mark("cel_end")
    # ---- back to the clip: the rest of the problems -------------------------------------------------------------------------------------------------------------------
    await d.caption(None)
    await d.click(".tab:nth-child(1)", 0.22)
    d.sfx("whoosh", 0.5)
    await d.wait(0.6)
    rest = list(range(4, n_video))
    for k, i in enumerate(rest):
        await d.click(f'.row[data-i="{i}"]', 0.17 + 0.03 * (k % 3))
        await decide(d, real, i, k == 2, 0)
        await d.js("() => { TABS[0].tok++ }")
        await d.wait(0.12)
    d.mark("review_end")
    # ---- the retake list -------------------------------------------------------------------------------------------------------------------------------------------------
    await d.caption("リテイク表をキー1つで出力")
    await d.press("e")
    await page.wait_for_selector("#modal:not([hidden]) table", timeout=60000)
    d.sfx("pop")
    await d.wait(0.9)
    body = page.locator("#m_body")
    for k in range(1):
        await body.evaluate("(el, k) => el.scrollTo({top: k * 300, behavior: 'smooth'})", k)
        await d.wait(0.8)
    d.mark("export_end")
    await d.click("#m_close", 0.2)
    await d.wait(0.3)
    # ---- the fixed version arrives ---------------------------------------------------------------------------------------------------------------------------------------------
    await d.caption("修正版が届いたら、ドロップするだけ")
    await d.cam("#vz", 1.15, 600, dy=-120)
    await d.drag_chip(fixed.name, "#vz")
    d.mark("verify_start")
    await d.drop_file(fixed, "#vz")
    await d.caption("直ったかを、全フレームで自動確認")
    await d.until("() => TABS[0].phase === 'verified'", 400)
    d.mark("verify_end")
    await d.cam(None, 1.0, 500, sound=False)
    await d.until("() => TABS[0].vshown && TABS[0].vshown.size === TABS[0].items.length", 60)
    await d.wait(0.3)
    await d.caption(None)
    d.sfx("chime")
    await d.cam(None, 1.04, 2200, sound=False)
    await d.wait(2.4)
    d.mark("pass_end")
    # ---- the end card -------------------------------------------------------------------------------------------------------------------------------------------------------------
    await d.cam(None, 1.0, 100, sound=False)
    await page.set_content("""<!doctype html><meta charset=utf-8><style>html,body{margin:0;height:100%;background:radial-gradient(900px 600px at 50% 40%,#2a110c,#0c0a09);color:#fff;font-family:system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif}
      .c{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:26px;animation:f 1s ease-out}@keyframes f{from{opacity:0;transform:scale(.97)}to{opacity:1;transform:none}}
      .m{width:150px;height:150px;border-radius:38px;background:linear-gradient(135deg,#ff4a2b,#ff7a4d);display:grid;place-items:center;font-size:92px;font-weight:800;box-shadow:0 0 90px rgba(255,74,43,.55)}.n{font-size:92px;font-weight:800;letter-spacing:.06em}.t{font-size:42px;color:#e9c9bf;letter-spacing:.08em}</style>
      <div class=c><div class=m>P</div><div class=n>Passato</div><div class=t>全フレーム、納品前に合格へ。</div></div>""")
    d.sfx("end", 0.9)
    d.mark("endcard")
    await d.wait(2.4)
    d.mark("end")
    await cap.stop()
    return n_video + 3


async def decide(d: Director, real: list[bool], i: int, deep: bool, tab: int) -> None:
    """Problem ``i`` of the clip is on its way to the screen: wait for the zoom when it is a close look, then mark it 正しい or 誤検出."""
    await d.until(f"(i) => TABS[{tab}].sel === i", 30, i)  # a mark before the app has moved on would undo the previous one
    if deep:
        await d.until(f"(i) => TABS[{tab}].zoomDone === i", 30, i)
        await d.cam("#cv", 1.06, 500, sound=False)
        await d.wait(0.6)
    else:
        await d.wait(0.5)
    if real[i]:
        await d.press("1")
    else:
        await d.caption("検出が違うときは「誤検出」。リテイク表には入りません")
        await d.wait(0.6)
        await d.press("2")
        await d.wait(0.9)
        await d.caption(None)
    if deep:
        await d.cam(None, 1.0, 450, sound=False)


def speedups(marks: dict[str, float]) -> list[tuple[float, float, float]]:
    """(start, end, speed) of the real waits that are slow (the check, the verification), each sped up to about six seconds. Nothing else is touched."""
    segs: list[tuple[float, float, float]] = []
    for a, b, goal, least in (("check_start", "check_end", 6.0, 8.0), ("scan_start", "scan_end", 3.0, 8.0), ("cverify_start", "cverify_end", 2.0, 4.0), ("verify_start", "verify_end", 4.0, 8.0)):
        if a in marks and b in marks and marks[b] - marks[a] > least:
            segs.append((marks[a] + 1.2, marks[b] - 0.4, max(1.0, (marks[b] - marks[a]) / goal)))
    return segs


def retime(t: float, segs: list[tuple[float, float, float]]) -> float:
    """A time in the recording as a time in the final video after the speed-ups."""
    out, cursor = 0.0, 0.0
    for s, e, k in segs:
        if t <= s:
            break
        if t >= e:
            out += (s - cursor) + (e - s) / k
            cursor = e
        else:
            return out + (s - cursor) + (t - s) / k
    return out + (t - cursor)


def filter_for(segs: list[tuple[float, float, float]], fps: int = FPS) -> str:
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
    return ";".join(parts) + f";{''.join(labels)}concat=n={len(labels)}:v=1:a=0,fps={fps},format=yuv420p[out]"


def join_frames(folder: Path, stamps: list[float], out: Path) -> dict:
    """The screencast frames (each with its time) as one constant-60-fps video. Returns how many distinct frames Chrome painted per second."""
    lst = folder / "frames.txt"
    lines = []
    for n, t in enumerate(stamps):
        dur = (stamps[n + 1] - t) if n + 1 < len(stamps) else 0.05
        lines.append(f"file '{(folder / f'{n:06d}.jpg').as_posix()}'\nduration {max(dur, 0.001):.5f}")
    lst.write_text("\n".join(lines) + f"\nfile '{(folder / f'{len(stamps) - 1:06d}.jpg').as_posix()}'\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", f"fps={FPS},scale=1920:1080:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-crf", "10", "-preset", "veryfast", str(out)], check=True)
    span = max(1e-6, stamps[-1] - stamps[0])
    return {"painted_frames": len(stamps), "seconds": round(span, 1), "painted_fps": round(len(stamps) / span, 1)}


def build_audio(events: list[dict], segs: list[tuple[float, float, float]], total: float, out_wav: Path) -> None:
    ev = [{**e, "t": retime(e["t"], segs)} for e in events]
    tmp = out_wav.with_suffix(".json")
    tmp.write_text(json.dumps(ev), encoding="utf-8")
    subprocess.run([str(PY), str(SFX), str(tmp), str(out_wav), "--seconds", f"{total:.2f}"], check=True)
    tmp.unlink(missing_ok=True)


def encode(video: Path, final: Path, marks: dict[str, float], events: list[dict], music: Path | None) -> dict:
    """The joined 60 fps video with the speed-ups of ``speedups``, the sound effects, and the music (ducked under the effects) if there is one."""
    segs = speedups(marks)
    log("sped up: " + (", ".join(f"{s:.1f}-{e:.1f}s x{k:.1f}" for s, e, k in segs) or "nothing"))
    total = retime(marks.get("end", 0.0), segs)
    wav = final.with_suffix(".sfx.wav")
    build_audio(events, segs, total, wav)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(wav)]
    fc = filter_for(segs)
    if music is not None:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        fc += f";[2:a]atrim=0:{total:.2f},volume=0.5,afade=t=in:d=1.5,afade=t=out:st={max(0.0, total - 2.5):.2f}:d=2.5[m];[m][1:a]sidechaincompress=threshold=0.04:ratio=6:attack=15:release=350[md];[md][1:a]amix=inputs=2:duration=first:normalize=0[a]"
    else:
        fc += ";[1:a]anull[a]"
    cmd += ["-filter_complex", fc, "-map", "[out]", "-map", "[a]", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{total:.2f}", str(final)]
    subprocess.run(cmd, check=True)
    wav.unlink(missing_ok=True)
    return {"seconds": round(total, 1), "speedups": [list(s) for s in segs], "music": str(music) if music else None}


async def amain(args: argparse.Namespace) -> int:
    out: Path = args.out.expanduser()
    assets = prepare(args.source.expanduser(), out, args.seconds, args.seed, args.count)
    planted, fixed = out / "planted.mp4", out / "fixed.mp4"
    port = free_port()
    srv = subprocess.Popen(["nice", "-n", "19", str(CLI), "studio", "--no-open", "--port", str(port), "--cut", str(out / "cel" / "planted")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}/studio"
    import urllib.request

    for _ in range(100):
        try:
            urllib.request.urlopen(url, timeout=1).read()
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    from playwright.async_api import async_playwright

    frames = out / "frames"
    shutil.rmtree(frames, ignore_errors=True)
    d: Director | None = None
    cap: Capture | None = None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=not args.headful, args=["--autoplay-policy=no-user-gesture-required", "--force-device-scale-factor=1", "--disable-frame-rate-limit"])
            ctx = await browser.new_context(viewport={"width": 1920, "height": 1080}, bypass_csp=True, device_scale_factor=1)
            await ctx.add_init_script(INIT)
            page = await ctx.new_page()
            await page.goto(url)
            await page.evaluate("() => { try { localStorage.setItem('ac_lang', 'ja') } catch (e) {} }")
            await page.reload()
            await page.wait_for_timeout(600)
            # before the recording: the clip is dropped and its scan is under way (the video opens mid-scan)
            await page.set_input_files("#file", str(planted))
            await page.wait_for_function("() => T && T.phase === 'scan' && T.N > 1 && T.scanned / T.N > 0.30", timeout=120000, polling=50)
            cdp = await ctx.new_cdp_session(page)
            cap = Capture(cdp, frames)
            d = Director(page)
            try:
                n = await story(page, d, cap, planted, fixed, assets)
            except BaseException:
                await page.screenshot(path=str(out / "director_fail.png"))
                raise
            await ctx.close()
            await browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:  # noqa: BLE001
            srv.kill()
    assert cap is not None and d is not None and cap.stamps, "no frames were captured"
    joined = out / "joined60.mp4"
    stats = join_frames(frames, cap.stamps, joined)
    log(f"Chrome painted {stats['painted_frames']} frames in {stats['seconds']} s ({stats['painted_fps']} per second); joined at {FPS} fps")
    music = args.music.expanduser() if args.music else (out / "music.mp3")
    final = out / args.name
    info = encode(joined, final, d.marks, d.events, music if music.is_file() else None)
    (out / "director_log.json").write_text(json.dumps({"marks": d.marks, "problems_reviewed": n, "painted": stats, "encode": info, "events": len(d.events)}, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.keep_raw:
        shutil.rmtree(frames, ignore_errors=True)
        joined.unlink(missing_ok=True)
    log(f"wrote {final} ({info['seconds']} s, music: {'yes' if info['music'] else 'no, effects only'})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, type=Path, help="The footage (any clip; the busiest --seconds are used).")
    ap.add_argument("--out", type=Path, default=Path.home() / "Desktop" / "passato-data" / "demo_video")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--count", type=int, default=8, help="Planted mistakes (7 or 8).")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--name", default="passato_demo_v2.mp4")
    ap.add_argument("--music", type=Path, default=None, help="Music to mix under the effects (default: <out>/music.mp3 if it exists).")
    ap.add_argument("--headful", action="store_true", help="Record in a visible Chrome window (uses the GPU: smoother than the headless software renderer).")
    ap.add_argument("--keep-raw", action="store_true", help="Keep the screencast frames and the joined 60 fps video.")
    args = ap.parse_args()
    return asyncio.run(amain(args))


if __name__ == "__main__":
    sys.exit(main())
