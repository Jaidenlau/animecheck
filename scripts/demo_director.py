"""Demo director v3: records a scripted product demo of the Passato studio, 1920x1080 at 60 fps, with synthesised sound effects (and your own music if you give it one).

Run it with a Python that has Playwright (and ffmpeg on the PATH), for example the tools venv:

    ~/Desktop/passato-data/.toolsvenv/bin/python scripts/demo_director.py --source CLIP.mp4 --out ~/Desktop/passato-data/demo_video_v3

The footage is ONE parameter (--source): any clip. It cuts the busiest stretch (--seconds), plants bold mistakes in a copy (``animecheck demo-assets --bold``), starts the app,
and drives the real UI like a person, in chapters each opened by a short caption card: ① the clip is already being scanned when the recording starts; ② the problems are found
and shown one at a time (the app's presentation mode: the player pauses on the frame, zooms slowly into the mistake with a big outline, a large label with a plain sentence, and
frame n-1 against frame n); ③ one 正しい and one 誤検出 are shown, the rest are marked at a fast-forward; ④ the retake list is exported and held on screen; ⑤ the fixed clip is
dropped, every problem ticks to 修正済み one by one, 合格. The recording ends on the end card and leaves 12 seconds for a voice-over. The frames come straight from Chrome's
screencast (so the app's own animation is at its real frame rate) and are joined at 60 fps; waits that are real but slow (the check, the verification, the bulk marking) are sped up and the
speed-up is logged. The only things not from the app: a visible cursor, a click ripple, a stand-in for the operating system's drag ghost, key caps shown while a key is pressed, the
chapter cards and short captions, camera moves (a zoom of the page), the sound effects, the end card. The footage's own audio is never used (the recording has none).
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
VOICE_GAP = 12.0  # seconds of the end card left at the end of the video for a voice-over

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
   #__card{position:fixed;inset:0;z-index:2147483640;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:24px;text-align:center;
     background:radial-gradient(900px 600px at 50% 40%,rgba(255,74,43,.26),rgba(12,10,9,.97));font-family:system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;animation:cin .45s ease-out both}
   #__card.out{animation:cout .3s ease-in both}@keyframes cin{from{opacity:0;transform:scale(1.03)}to{opacity:1;transform:none}}@keyframes cout{to{opacity:0}}
   #__card .n{font:800 170px/1 system-ui;color:#ff7a4d;text-shadow:0 0 80px rgba(255,74,43,.7)}#__card .t{font-size:104px;font-weight:800;color:#fff;letter-spacing:.04em}#__card .s{font-size:44px;color:#ecd0c6;letter-spacing:.03em}
   #__chap{position:fixed;left:50%;top:76px;transform:translateX(-50%);z-index:2147483641;padding:8px 28px;font:700 32px system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;color:#fff;border-radius:99px;
     background:rgba(255,74,43,.22);border:1px solid rgba(255,74,43,.75);backdrop-filter:blur(10px);white-space:nowrap}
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
  window.__card = (n, t, sub) => { build(); const old = document.getElementById('__card'); if (old) { old.classList.add('out'); setTimeout(() => old.remove(), 320); } if (!t) return;
    const e = document.createElement('div'); e.id = '__card'; e.innerHTML = '<div class="n">' + n + '</div><div class="t">' + t + '</div><div class="s">' + (sub || '') + '</div>'; document.documentElement.appendChild(e); };
  window.__chap = (t) => { build(); let e = document.getElementById('__chap'); if (!t) { if (e) e.remove(); return; } if (!e) { e = document.createElement('div'); e.id = '__chap'; document.documentElement.appendChild(e); } e.textContent = t; };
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

    async def card(self, num: str, title: str, sub: str, hold: float = 1.1) -> None:
        """A chapter card over the whole screen: the number, the title, one line."""
        await self.page.evaluate("([n,t,s]) => window.__card(n,t,s)", [num, title, sub])
        self.sfx("whoosh", 0.5)
        await self.wait(hold)
        await self.page.evaluate("() => window.__card(null)")
        await self.wait(0.4)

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
        cmd = [str(CLI), "demo-assets", str(source), "--out", str(out), "--seconds", str(seconds), "--seed", str(seed), "--count", str(count), "--bold"]
        log("preparing footage: " + " ".join(cmd))
        subprocess.run(cmd, check=True)
    else:
        log("footage assets already there; reusing them")
    return json.loads(meta.read_text(encoding="utf-8"))


async def story(page, d: Director, cap: Capture, planted: Path, fixed: Path, assets: dict) -> int:  # type: ignore[no-untyped-def]
    planted_at = [(e["code"], set(range(e["frames"][0] - 1, e["frames"][-1] + 2))) for e in assets.get("planted", [])]  # what was planted: the check's code and the frames around it
    # ---- ① the recording starts with the clip already being scanned (kept as it was) ---------------------------------------------------------------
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
    await page.evaluate("() => window.__chap('① 全フレームを自動チェック')")
    await d.cam(".strip", 1.07, 2000, sound=False)
    await d.caption("全フレームをチェック中。問題は見つかった順に出ます")
    await d.wait(1.9)
    d.mark("scan_start")
    await d.until("() => TABS[0].phase === 'results'", 240)
    d.mark("scan_end")
    ticker.cancel()
    await d.caption(None)
    await page.evaluate("() => window.__chap(null)")
    await d.cam(None, 1.0, 500, sound=False)
    items = await d.js("() => TABS[0].items.map(i => [i.code, i.frames])")
    real = [any(code == c and bool(fr & set(frames)) for c, fr in planted_at) for code, frames in items]  # a second flag on the same patch, or a false alarm, is not one of the planted
    show = [i for i, r in enumerate(real) if r][:5]
    fa = next((i for i, r in enumerate(real) if not r), None)
    n_items = len(items)
    # ---- ② the problems, one at a time -------------------------------------------------------------------------------------------------------------
    await d.card("②", "問題を発見", "見つかった問題を、1つずつ確認します")
    d.mark("found")
    await d.wait(1.0)  # the list on screen
    await d.js("() => window.__present(true)")
    d.sfx("whoosh", 0.4)
    await d.wait(0.2)
    d.mark("review_start")
    for i in show:
        while (await d.js("() => TABS[0].sel")) < i:
            await d.press("j")
            await d.wait(0.14)
        await d.until("(i) => TABS[0].zoomDone === i", 30, i)
        await d.wait(1.4)
    await d.js("() => window.__present(false)")
    d.sfx("whoosh", 0.4)
    await d.wait(0.5)
    # ---- ③ what 正しい and 誤検出 do (shown once); the rest are marked at a fast-forward -----------------------------------------------------------------
    await d.card("③", "確認して振り分け", "正しい → リテイク表へ　誤検出 → 表には入れない")
    await d.click(f'.row[data-i="{show[0]}"]', 0.35)
    await d.until("(i) => TABS[0].zoomDone === i", 30, show[0])
    await d.caption("本当の問題なら「正しい」。リテイク表に入ります")
    await d.wait(0.6)
    await d.click("#b_yes", 0.35)
    await d.wait(1.4)
    if fa is not None:
        await d.click(f'.row[data-i="{fa}"]', 0.35)
        await d.until("(i) => TABS[0].zoomDone === i", 30, fa)
        await d.caption("検出が違うときは「誤検出」。表には入りません")
        await d.wait(0.6)
        await d.click("#b_no", 0.35)
        await d.wait(1.4)
    await d.caption("残りも同じように振り分け（早送り）")
    d.mark("mark_start")
    for i in [k for k, r in enumerate(real) if r and k != show[0]]:
        await d.click(f'.row[data-i="{i}"]', 0.25)
        await d.wait(0.7)
        await d.press("1")
        await d.js("() => { TABS[0].tok++ }")
        await d.wait(0.35)
    await d.wait(0.5)
    d.mark("mark_end")
    await d.caption(None)
    d.mark("review_end")
    # ---- ④ the retake list --------------------------------------------------------------------------------------------------------------------------------
    await d.card("④", "リテイク表を出力", "PDF・Excelに、見つけた場所の画像つきで出力します")
    await d.click("#export", 0.4)
    await page.wait_for_selector("#modal:not([hidden]) table", timeout=60000)
    d.sfx("pop")
    await d.wait(2.1)
    d.mark("export_end")
    await d.click("#m_close", 0.3)
    await d.wait(0.4)
    # ---- ⑤ the fixed version arrives, every problem ticks to 修正済み, 合格 ----------------------------------------------------------------------------------
    await d.card("⑤", "修正版を照合 → 合格", "直ったかを、全フレームで自動確認します")
    await d.caption("修正版をドロップ")
    await d.drag_chip(fixed.name, "#vz")
    d.mark("verify_start")
    await d.drop_file(fixed, "#vz")
    await d.caption("直ったかを、全フレームで自動確認")
    await d.until("() => TABS[0].phase === 'verified'", 400)
    d.mark("verify_end")
    await d.until("() => TABS[0].vshown && TABS[0].vshown.size === TABS[0].items.length", 60)
    await d.wait(0.4)
    await d.caption(None)
    d.sfx("chime")
    await d.cam(None, 1.05, 1800, sound=False)
    await d.wait(2.2)
    d.mark("pass_end")
    # ---- the end card, then 12 seconds left for a voice-over -------------------------------------------------------------------------------------------
    await d.cam(None, 1.0, 100, sound=False)
    await page.set_content("""<!doctype html><meta charset=utf-8><style>html,body{margin:0;height:100%;background:radial-gradient(900px 600px at 50% 40%,#2a110c,#0c0a09);color:#fff;font-family:system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif}
      .c{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:26px;animation:f 1s ease-out}@keyframes f{from{opacity:0;transform:scale(.97)}to{opacity:1;transform:none}}
      .m{width:150px;height:150px;border-radius:38px;background:linear-gradient(135deg,#ff4a2b,#ff7a4d);display:grid;place-items:center;font-size:92px;font-weight:800;box-shadow:0 0 90px rgba(255,74,43,.55)}.n{font-size:92px;font-weight:800;letter-spacing:.06em}.t{font-size:42px;color:#e9c9bf;letter-spacing:.08em}</style>
      <div class=c><div class=m>P</div><div class=n>Passato</div><div class=t>全フレーム、納品前に合格へ。</div></div>""")
    d.sfx("end", 0.9)
    d.mark("endcard")
    await d.wait(VOICE_GAP)
    d.mark("end")
    await cap.stop()
    return n_items


def speedups(marks: dict[str, float]) -> list[tuple[float, float, float]]:
    """(start, end, speed) of the real waits that are slow (the check, the verification), each sped up to about six seconds. Nothing else is touched."""
    segs: list[tuple[float, float, float]] = []
    for a, b, goal, least in (("check_start", "check_end", 6.0, 8.0), ("scan_start", "scan_end", 6.0, 8.0), ("mark_start", "mark_end", 2.5, 4.0), ("verify_start", "verify_end", 4.0, 8.0)):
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


def join_frames(folder: Path, stamps: list[float], out: Path, end_at: float | None = None) -> dict:
    """The screencast frames (each with its time) as one constant-60-fps video. Returns how many distinct frames Chrome painted per second."""
    lst = folder / "frames.txt"
    lines = []
    for n, t in enumerate(stamps):
        dur = (stamps[n + 1] - t) if n + 1 < len(stamps) else max(0.05, (end_at - t) if end_at else 0.05)  # the last picture stays until the recording ends (the end card, the voice-over gap)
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
    srv = subprocess.Popen(["nice", "-n", "19", str(CLI), "studio", "--no-open", "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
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
    stats = join_frames(frames, cap.stamps, joined, d.t0 + d.marks.get("end", 0.0))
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
    ap.add_argument("--out", type=Path, default=Path.home() / "Desktop" / "passato-data" / "demo_video_v3")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--count", type=int, default=6, help="Planted mistakes.")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--name", default="passato_demo_v3.mp4")
    ap.add_argument("--music", type=Path, default=None, help="Music to mix under the effects (default: <out>/music.mp3 if it exists).")
    ap.add_argument("--headful", action="store_true", help="Record in a visible Chrome window (uses the GPU: smoother than the headless software renderer).")
    ap.add_argument("--keep-raw", action="store_true", help="Keep the screencast frames and the joined 60 fps video.")
    args = ap.parse_args()
    return asyncio.run(amain(args))


if __name__ == "__main__":
    sys.exit(main())
