"""The single page served at /. Inline CSS, JS and fonts only: nothing is loaded from anywhere else, so it works offline.

Passato look: warm paper, ink, one red accent, serif headings (Instrument Serif, bundled in ``assets/``), square corners and
1px rules. Japanese first, English one click away. The page is built with DOM methods only (no markup from folder names or
flag text ever reaches innerHTML-style APIs).

Screens: the intro (what Passato does, the four-step story, a drop zone), the result (a big 合格 / 要修正 banner, the problem
list in plain words, the frame viewer with numbered boxes, the filmstrip) and a guided walkthrough that points at each part.
"""

from __future__ import annotations

import base64
from pathlib import Path

_ASSETS = Path(__file__).parent / "assets"


def _font(name: str) -> str:
    """A bundled font as a data URI; empty if the file is missing (the page then falls back to a system serif)."""
    try:
        return "data:font/woff2;base64," + base64.b64encode((_ASSETS / name).read_bytes()).decode("ascii")
    except OSError:
        return ""


_SHELL = r"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passato</title>
<style>
@font-face { font-family:"Instrument Serif"; font-style:normal; font-weight:400; font-display:swap; src:url("__FONT_REGULAR__") format("woff2"); }
@font-face { font-family:"Instrument Serif"; font-style:italic; font-weight:400; font-display:swap; src:url("__FONT_ITALIC__") format("woff2"); }
:root { --paper:#f4f1ea; --paper2:#ebe6da; --ink:#17140f; --mute:#6b655a; --soft:rgba(23,20,15,.18); --red:#d9381e; --sev-high:#d9381e; --sev-med:#e08a1e; --sev-low:#3b6ea8; --ok:#2b7a4b; --okbg:#e0eddf; --badbg:#f6dcd4;
  --serif:"Instrument Serif","Hiragino Mincho ProN","Yu Mincho","Noto Serif JP",Georgia,serif;
  --sans:system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Noto Sans JP",sans-serif; }
* { box-sizing:border-box; border-radius:0; }
[hidden] { display:none !important; }  /* element rules that set display must not defeat the hidden attribute */
html, body { height:100%; }
body { margin:0; background:var(--paper); color:var(--ink); font:14px/1.5 var(--sans); display:flex; flex-direction:column; height:100vh; overflow:hidden; }
button { font:inherit; color:var(--ink); background:transparent; border:1px solid var(--ink); padding:5px 14px; cursor:pointer; }
button:hover:not(:disabled) { background:var(--ink); color:var(--paper); }
button.primary { background:var(--red); border-color:var(--red); color:var(--paper); }
button.primary:hover:not(:disabled) { background:var(--ink); border-color:var(--ink); }
button.big { font-size:17px; padding:11px 26px; }
button:disabled { opacity:.35; cursor:not-allowed; }
button:focus-visible, input:focus-visible, summary:focus-visible, [tabindex]:focus-visible { outline:2px solid var(--red); outline-offset:2px; }
h1, h2, h3 { font-family:var(--serif); font-weight:400; margin:0; }

/* top bar */
.top { flex:none; height:56px; display:flex; align-items:center; gap:20px; padding:0 20px; border-bottom:1px solid var(--ink); min-width:0; }
.wordmark { font:400 32px/1 var(--serif); letter-spacing:.005em; white-space:nowrap; }
.wordmark i { color:var(--red); font-style:normal; }
.cutname { font:italic 400 22px/1 var(--serif); padding-left:20px; border-left:1px solid var(--ink); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; max-width:30vw; }
.cutname:empty { display:none; }
.summary { margin-left:auto; color:var(--mute); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }
.summary.error { color:var(--red); }
.tools { display:flex; gap:8px; flex:none; }

/* result banner */
.banner { flex:none; display:flex; align-items:center; gap:28px; padding:10px 20px; border-bottom:1px solid var(--ink); min-height:84px; }
.banner.pass { background:var(--okbg); } .banner.fail { background:var(--badbg); }
.banner .verdict { font:400 58px/1 var(--serif); white-space:nowrap; }
.banner.pass .verdict { color:var(--ok); } .banner.fail .verdict { color:var(--red); }
.banner .stamp { width:54px; height:54px; border:3px solid currentColor; display:flex; align-items:center; justify-content:center; font:400 34px/1 var(--serif); flex:none; }
.banner.pass .stamp { color:var(--ok); } .banner.fail .stamp { color:var(--red); }
.banner .sub { color:var(--ink); min-width:0; } .banner .sub b { font-weight:600; } .banner .sub span { display:block; color:var(--mute); font-size:13px; }
.banner .chips { margin-left:auto; display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end; }
.chip { border:1px solid var(--ink); padding:2px 10px; font-size:13px; white-space:nowrap; background:var(--paper); }
.chip.high { background:var(--sev-high); border-color:var(--sev-high); color:var(--paper); }
.chip.medium { background:var(--sev-med); border-color:var(--sev-med); color:var(--ink); }
.chip.low { background:var(--sev-low); border-color:var(--sev-low); color:var(--paper); }

/* stage: viewer | flags */
.stage { flex:1; display:grid; grid-template-columns:minmax(0,1fr) 420px; min-height:0; }
.viewer { position:relative; display:grid; grid-template-rows:auto minmax(0,1fr) auto; min-width:0; min-height:0; border-right:1px solid var(--ink); }
.vbar { display:flex; align-items:baseline; gap:16px; padding:8px 20px; border-bottom:1px solid var(--soft); min-height:42px; }
.vbar h2 { font-size:24px; } .vbar .meta { color:var(--mute); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; min-width:0; } .vbar .sp { margin-left:auto; }
.vbar button { padding:2px 10px; font-size:13px; }
.canvaswrap { position:relative; min-height:0; min-width:0; overflow:hidden; display:flex; align-items:center; justify-content:center; padding:16px; }
.canvas { position:relative; background:#fff; border:1px solid var(--ink); flex:none; }
.canvas img.frame { display:block; width:100%; height:100%; }
.box { position:absolute; border:2px solid var(--sev-high); cursor:pointer; box-shadow:0 0 0 2px rgba(255,255,255,.85); }
.box.sel { border-width:3px; z-index:2; }
.box.medium { border-color:var(--sev-med); } .box.low { border-color:var(--sev-low); }
.box .badge { position:absolute; left:-3px; top:-22px; min-width:20px; height:20px; padding:0 5px; background:var(--sev-high); color:var(--paper); font:600 12px/20px var(--sans); text-align:center; }
.box .badge.below { top:calc(100% + 2px); }
.box.pulse { animation:pulse 1.1s ease-out 2; }
@keyframes pulse { 0% { box-shadow:0 0 0 0 rgba(217,56,30,.75); } 100% { box-shadow:0 0 0 22px rgba(217,56,30,0); } }
@media (prefers-reduced-motion: reduce) { .box.pulse { animation:none; outline:3px solid var(--red); outline-offset:3px; } }
.empty { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; color:var(--mute); text-align:center; padding:40px; }
.empty h2 { font-size:34px; color:var(--ink); }

/* flipbook player: controls and a timeline with a marker on every frame that has a problem */
.onion { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }
.player { display:flex; align-items:center; gap:14px; padding:6px 20px 8px; border-top:1px solid var(--soft); min-width:0; }
.player .pctl { display:flex; gap:4px; flex:none; align-items:center; }
.player button { padding:3px 10px; font-size:13px; min-width:34px; }
.player button.on { background:var(--ink); color:var(--paper); }
.player .play { min-width:86px; background:var(--ink); color:var(--paper); }
.player .play:hover:not(:disabled) { background:var(--red); border-color:var(--red); }
.player .seg { display:flex; } .player .seg button { border-right-width:0; } .player .seg button:last-child { border-right-width:1px; }
.player .lbl { color:var(--mute); font-size:12px; white-space:nowrap; }
.tl { position:relative; flex:1; min-width:120px; height:40px; cursor:pointer; touch-action:none; }
.tl .rail { position:absolute; left:0; right:0; top:22px; height:2px; background:var(--soft); }
.tl .tick { position:absolute; top:19px; width:1px; height:8px; background:var(--soft); }
.tl .tick.hold { background:transparent; }
.tl .mk { position:absolute; top:2px; width:12px; min-width:0; height:30px; margin-left:-6px; padding:0; border:2px solid var(--paper); background:var(--sev-high); }
.tl .mk.medium { background:var(--sev-med); } .tl .mk.low { background:var(--sev-low); }
.tl .mk:hover:not(:disabled) { outline:2px solid var(--ink); background:inherit; }
.tl .mk.on { outline:2px solid var(--ink); }
.tl .mk .n { position:absolute; left:50%; top:-1px; transform:translateX(-50%); font:600 10px/10px var(--sans); color:var(--paper); pointer-events:none; }
.tl .mk.medium .n { color:var(--ink); }
.tl .head { position:absolute; top:0; bottom:0; width:0; border-left:2px solid var(--ink); pointer-events:none; z-index:2; }
.tl .head::before { content:""; position:absolute; left:-6px; top:-1px; border:6px solid transparent; border-top-color:var(--ink); border-bottom:0; }
.tl .num { position:absolute; top:28px; font-size:11px; color:var(--mute); transform:translateX(-50%); font-variant-numeric:tabular-nums; pointer-events:none; }

/* before / after */
.cmp { position:absolute; inset:0; overflow:hidden; background:#fff; z-index:3; }
.cmp img { position:absolute; inset:0; width:100%; height:100%; display:block; }
.cmp .before { clip-path:inset(0 calc(100% - var(--x,50%)) 0 0); }
.cmp .handle { position:absolute; top:0; bottom:0; left:var(--x,50%); width:0; border-left:2px solid var(--red); pointer-events:none; }
.cmp .handle::after { content:"⇔"; position:absolute; top:50%; left:-17px; width:32px; height:32px; margin-top:-16px; background:var(--red); color:var(--paper); display:flex; align-items:center; justify-content:center; font-size:18px; }
.cmp .tag { position:absolute; top:8px; background:var(--ink); color:var(--paper); padding:1px 8px; font-size:12px; letter-spacing:.04em; }
.cmp .tag.l { left:8px; } .cmp .tag.r { right:8px; background:var(--red); }
.cmp input[type=range] { position:absolute; inset:0; width:100%; height:100%; opacity:0; cursor:ew-resize; margin:0; }

/* problem list */
.flags { display:grid; grid-template-rows:auto minmax(0,1fr) auto; min-height:0; min-width:0; }
.fhead { display:flex; align-items:baseline; justify-content:space-between; padding:8px 20px; border-bottom:1px solid var(--ink); min-height:42px; }
.fhead h2 { font-size:24px; } .fhead span { color:var(--mute); }
.flist { overflow:auto; min-height:0; }
.grp > h3 { display:flex; justify-content:space-between; align-items:baseline; font-size:18px; padding:6px 20px 4px; background:var(--paper2); border-bottom:1px solid var(--ink); border-top:1px solid var(--ink); position:sticky; top:0; z-index:1; }
.grp:first-child > h3 { border-top:0; }
.grp > h3 small { font:12px var(--sans); color:var(--mute); }
.grp > h3 .t { margin-right:auto; display:flex; align-items:center; gap:8px; }
.grp > h3 .t::before { content:""; width:9px; height:9px; flex:none; }
.grp.high > h3 .t::before { background:var(--sev-high); }
.grp.medium > h3 .t::before { background:var(--sev-med); }
.grp.low > h3 .t::before { background:var(--sev-low); }
.f { padding:9px 20px 10px 17px; border-left:3px solid transparent; border-bottom:1px solid var(--soft); cursor:pointer; }
.f:hover { background:var(--paper2); }
.f.sel { background:var(--paper2); border-left-color:var(--red); }
.f .l1 { display:flex; align-items:center; gap:9px; }
.f .num { flex:none; width:22px; height:22px; background:var(--sev-high); color:var(--paper); font:600 12px/22px var(--sans); text-align:center; }
.f .num.medium, .box .badge.medium { background:var(--sev-med); color:var(--ink); } .f .num.low, .box .badge.low { background:var(--sev-low); }
.f.sel .num { outline:2px solid var(--ink); outline-offset:1px; }
.f .ja { font-weight:600; font-size:15px; } .f .en { color:var(--mute); font-size:12px; } .f .fr { margin-left:auto; font-variant-numeric:tabular-nums; white-space:nowrap; color:var(--mute); font-size:13px; }
.f .brief { color:var(--mute); font-size:12.5px; margin:2px 0 0 31px; overflow-wrap:anywhere; }
.f .detail { margin:8px 0 0 31px; display:grid; grid-template-columns:auto minmax(0,1fr); gap:5px 12px; font-size:13px; }
.f .detail dt { color:var(--mute); white-space:nowrap; font-size:12px; padding-top:1px; } .f .detail dd { margin:0; overflow-wrap:anywhere; }
.f .detail dd .tech { display:block; color:var(--mute); font-size:12px; margin-top:1px; }
.sure { display:inline-flex; align-items:center; gap:7px; }
.meter { display:inline-flex; gap:2px; } .meter i { width:11px; height:9px; border:1px solid var(--ink); } .meter i.on { background:var(--ink); }
.f .fb { display:flex; gap:6px; margin:9px 0 0 31px; align-items:center; }
.f .fb .q { color:var(--mute); font-size:12px; margin-right:2px; }
.f .fb button { padding:1px 10px; font-size:12px; }
.f .fb button.on { background:var(--ink); color:var(--paper); }
.f .fb button.on.bad { background:var(--red); border-color:var(--red); }
.f .fb button .sub { margin-left:5px; opacity:.7; }
details.lowbox > summary { cursor:pointer; padding:9px 20px; border-top:1px solid var(--ink); border-bottom:1px solid var(--ink); font:18px var(--serif); background:var(--paper2); }
.fnone { padding:34px 24px; color:var(--mute); }
.fnone h3 { font-size:34px; color:var(--ok); margin-bottom:6px; }
.skipbox { border-top:1px solid var(--ink); }
.skipbox > h3 { font-size:18px; padding:6px 20px 4px; background:var(--paper2); border-bottom:1px solid var(--ink); }
.skipbox .s { padding:8px 20px 9px; border-bottom:1px solid var(--soft); }
.skipbox .s b { margin-right:8px; } .skipbox .s .why { display:block; color:var(--mute); font-size:13px; margin-top:2px; overflow-wrap:anywhere; }
.hint { border-top:1px solid var(--ink); padding:7px 20px; color:var(--mute); font-size:12px; }
kbd { font:12px var(--sans); border:1px solid var(--ink); padding:0 5px; }
.fixbox { max-height:34vh; overflow:auto; padding:10px 20px; border-top:1px solid var(--ink); background:var(--paper2); font-size:13px; }
.fixbox p { margin:0 0 6px; overflow-wrap:anywhere; } .fixbox button { font-size:12px; padding:2px 10px; }
.fixlist { list-style:none; margin:0 0 8px; padding:0; max-height:120px; overflow:auto; }
.fixlist li { display:flex; gap:8px; align-items:center; padding:2px 0; } .fixlist .what { flex:1; min-width:0; overflow-wrap:anywhere; }

/* filmstrip */
.strip { flex:none; height:128px; border-top:1px solid var(--ink); display:flex; overflow-x:auto; overflow-y:hidden; background:var(--paper); }
.cell { flex:none; width:150px; display:flex; flex-direction:column; border:0; border-right:1px solid var(--soft); padding:8px 8px 6px; position:relative; background:transparent; align-items:stretch; }
.cell:hover:not(:disabled) { background:var(--paper2); color:var(--ink); }
.cell .th { height:76px; background:var(--paper2); border:1px solid var(--soft); overflow:hidden; display:flex; align-items:center; justify-content:center; }
.cell .th img { width:100%; height:100%; object-fit:contain; display:block; background:#fff; }
.cell .n { font-variant-numeric:tabular-nums; margin-top:5px; font-size:12px; color:var(--mute); text-align:left; }
.cell.cur { background:var(--paper2); }
.cell.cur::before { content:""; position:absolute; left:0; right:0; top:0; height:3px; background:var(--ink); }
.cell.cur .n { color:var(--ink); font-weight:600; }
.cell .dot { position:absolute; top:12px; right:12px; width:11px; height:11px; border-radius:50%; background:var(--red); border:2px solid var(--paper); }
.strip .nostrip { padding:18px 20px; color:var(--mute); }

/* full report (sandboxed frame) */
.modal { position:fixed; inset:0; background:rgba(23,20,15,.55); z-index:20; display:none; padding:4vh 4vw; }
.modal.open { display:block; }
.modal .sheet { background:var(--paper); border:1px solid var(--ink); height:100%; display:grid; grid-template-rows:auto minmax(0,1fr); }
.modal .mbar { display:flex; justify-content:space-between; align-items:center; padding:10px 16px; border-bottom:1px solid var(--ink); }
.modal .mbar h2 { font-size:24px; }
.modal iframe { width:100%; height:100%; border:0; background:#fff; }

/* intro and open screen */
.intro { position:fixed; inset:0; z-index:30; background:var(--paper); display:flex; flex-direction:column; overflow:auto; }
.intro .ibar { flex:none; display:flex; align-items:center; justify-content:space-between; padding:14px 28px; }
.intro .body { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:26px; padding:8px 40px 30px; text-align:center; min-height:0; }
.intro h1 { font-size:76px; line-height:1; } .intro h1 i { color:var(--red); font-style:normal; }
.intro .tag { font:400 25px/1.5 var(--serif); max-width:860px; margin:0; }
html[lang="ja"] .intro .tag { font-family:"Hiragino Mincho ProN","Yu Mincho","Noto Serif JP",var(--serif); font-size:21px; }
.story { display:flex; align-items:stretch; gap:0; max-width:1120px; width:100%; }
.story .st { flex:1; border:1px solid var(--ink); background:#fff; padding:14px 14px 16px; display:flex; flex-direction:column; align-items:center; gap:10px; min-width:0; }
.story .st.last { border-color:var(--ok); }
.story .st svg { width:84px; height:56px; flex:none; }
.story .st .n { font:400 15px/1 var(--serif); color:var(--mute); letter-spacing:.06em; }
.story .st .tx { font-size:15px; font-weight:600; line-height:1.4; }
.story .ar { flex:none; width:34px; display:flex; align-items:center; justify-content:center; font-size:22px; color:var(--red); }
.entry { display:flex; gap:22px; align-items:stretch; justify-content:center; width:100%; max-width:1000px; }
.entry .demo { flex:none; display:flex; flex-direction:column; justify-content:center; gap:8px; align-items:center; }
.drop { flex:1; min-width:0; border:2px dashed var(--ink); background:rgba(255,255,255,.55); padding:16px 18px; cursor:pointer; display:flex; flex-direction:column; gap:3px; align-items:center; justify-content:center; font-size:16px; }
.drop small { color:var(--mute); font-size:12.5px; }
.drop:hover, .drop.over { background:#fff; border-color:var(--red); }
.intro .err { color:var(--red); margin:0; }
.linkbtn { border:0; padding:2px 4px; text-decoration:underline; color:var(--mute); font-size:13px; }
.linkbtn:hover:not(:disabled) { background:transparent; color:var(--red); }

/* path picker (kept for big data that is already on this computer) */
.picker { position:fixed; inset:0; background:var(--paper); z-index:34; display:flex; flex-direction:column; padding:24px 28px; gap:10px; min-height:0; }
.picker h2 { font-size:34px; }
.pathrow { display:flex; gap:8px; } .pathrow input { flex:1; min-width:0; font:inherit; padding:6px 10px; border:1px solid var(--ink); background:#fff; color:var(--ink); }
.picker .here { color:var(--mute); overflow-wrap:anywhere; margin:0; }
.picker .row { display:flex; gap:8px; }
.picker ul { list-style:none; margin:0; padding:0; overflow:auto; border-top:1px solid var(--ink); flex:1; min-height:0; }
.picker li { display:flex; align-items:center; gap:10px; padding:7px 2px; border-bottom:1px solid var(--soft); }
.picker li .name { flex:1; min-width:0; text-align:left; border:0; padding:2px 0; overflow-wrap:anywhere; }
.picker li .name:hover:not(:disabled) { background:transparent; color:var(--red); }
.tag-cut { font-size:11px; border:1px solid var(--red); color:var(--red); padding:0 7px; letter-spacing:.05em; }
.picker .none { padding:10px 2px; color:var(--mute); }

/* drop veil and progress */
.veil { position:fixed; inset:0; z-index:40; background:rgba(244,241,234,.92); display:flex; align-items:center; justify-content:center; border:6px dashed var(--red); font:400 44px/1.3 var(--serif); text-align:center; padding:30px; pointer-events:none; }
.prog { position:fixed; inset:0; z-index:38; background:rgba(23,20,15,.45); display:flex; align-items:center; justify-content:center; }
.prog .card { background:var(--paper); border:1px solid var(--ink); padding:24px 28px; width:min(480px,86vw); display:flex; flex-direction:column; gap:12px; }
.prog h2 { font-size:30px; } .prog .det { color:var(--mute); min-height:1.5em; }
.bar { height:12px; border:1px solid var(--ink); background:#fff; position:relative; overflow:hidden; }
.bar > i { position:absolute; left:0; top:0; bottom:0; width:0; background:var(--red); transition:width .15s linear; }
.bar.ind > i { width:32%; animation:slide 1.1s ease-in-out infinite alternate; transition:none; }
@keyframes slide { from { left:0; } to { left:68%; } }
@media (prefers-reduced-motion: reduce) { .bar.ind > i { animation:none; width:100%; opacity:.5; } }

/* guided walkthrough */
.tour { position:fixed; inset:0; z-index:36; }
.tour .hole { position:absolute; box-shadow:0 0 0 100vmax rgba(23,20,15,.62); outline:3px solid var(--red); outline-offset:0; pointer-events:none; transition:left .2s, top .2s, width .2s, height .2s; }
.tour .tip { position:absolute; width:340px; background:var(--paper); border:1px solid var(--ink); padding:14px 16px 12px; box-shadow:6px 6px 0 var(--ink); }
.tour .tip .st { color:var(--red); font-size:12px; letter-spacing:.06em; margin-bottom:2px; }
.tour .tip h3 { font-size:24px; margin-bottom:4px; } .tour .tip p { margin:0 0 12px; font-size:14px; }
.tour .tip .row { display:flex; gap:8px; align-items:center; } .tour .tip .row .sp { margin-left:auto; }

@media (max-width:1000px) {
  body { overflow:auto; height:auto; min-height:100vh; }
  .stage { grid-template-columns:1fr; grid-template-rows:60vh auto; flex:none; } .viewer { border-right:0; border-bottom:1px solid var(--ink); }
  .top { flex-wrap:wrap; padding:10px 14px; height:auto; } .summary { margin-left:0; flex-basis:100%; }
  .flist { max-height:50vh; } .banner { flex-wrap:wrap; gap:10px; } .banner .chips { margin-left:0; }
  .story { flex-direction:column; } .story .ar { width:auto; height:28px; transform:rotate(90deg); } .entry { flex-direction:column; } .intro h1 { font-size:54px; }
}
@media (max-height:800px) {
  .banner { min-height:68px; padding:6px 20px; } .banner .verdict { font-size:46px; } .banner .stamp { width:44px; height:44px; font-size:28px; }
  .strip { height:104px; } .cell .th { height:56px; } .cell { width:120px; }
  .intro h1 { font-size:56px; } .intro .body { gap:16px; padding-bottom:16px; } .story .st svg { width:64px; height:42px; } .story .st { padding:10px; gap:6px; }
  .intro .tag { font-size:19px; } html[lang="ja"] .intro .tag { font-size:17px; }
}

/* home screen, settings, shortcuts */
.intro .body.home { gap:20px; }
.drop.big { min-height:250px; flex:none; width:100%; max-width:1000px; gap:10px; padding:30px 24px; border-width:3px; }
.drop.big b { font:400 34px/1.2 var(--serif); }
.drop.big small { font-size:15px; }
.dropicon svg { width:84px; height:62px; }
.recent { width:100%; max-width:1000px; text-align:left; }
.recent h2 { font-size:22px; margin:0 0 8px; }
.recent ul { list-style:none; margin:0; padding:0; border:1px solid var(--ink); background:#fff; }
.recent li + li { border-top:1px solid var(--soft); }
.recent .rc { width:100%; display:grid; grid-template-columns:minmax(0,1fr) minmax(0,2fr) auto auto; gap:14px; align-items:center; text-align:left; border:0; padding:10px 14px; }
.recent .rc .nm { font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.recent .rc .pt { color:var(--mute); font-size:12.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.recent .res { font-size:13px; padding:1px 10px; border:1px solid; white-space:nowrap; }
.recent .res.pass { color:var(--ok); border-color:var(--ok); } .recent .res.fail { color:var(--red); border-color:var(--red); }
.recent .tm { color:var(--mute); font-size:12.5px; white-space:nowrap; }
.recent .none { color:var(--mute); margin:6px 0; }
.recent .rc:hover:not(:disabled) .pt, .recent .rc:hover:not(:disabled) .tm { color:var(--paper); }
.pop { position:fixed; inset:0; z-index:30; background:rgba(23,20,15,.55); display:flex; align-items:flex-start; justify-content:center; padding:5vh 4vw; overflow:auto; }
.pop[hidden] { display:none; }
.pop .card { background:var(--paper); border:1px solid var(--ink); width:min(880px,100%); max-height:90vh; display:flex; flex-direction:column; }
.pop .sbody { overflow:auto; min-height:0; flex:1 1 auto; }
.pop .mbar, .pop .foot, .pop .lead { flex:none; }
.pop .mbar { display:flex; justify-content:space-between; align-items:center; padding:10px 16px; border-bottom:1px solid var(--ink); }
.pop .mbar h2 { font-size:24px; margin:0; }
.pop .lead { padding:12px 16px; margin:0; }
.setrow { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:2px 16px; padding:10px 16px; border-top:1px solid var(--soft); align-items:center; }
.setrow .nm { font-weight:600; font-size:15px; } .setrow .wh { color:var(--mute); font-size:12.5px; }
.setrow .lvl { grid-row:1 / span 2; grid-column:2; display:flex; }
.setrow .lvl button { border-left-width:0; padding:5px 12px; } .setrow .lvl button:first-child { border-left-width:1px; } .setrow .lvl button.on { background:var(--ink); color:var(--paper); }
.setrow .ds { grid-column:1 / -1; color:var(--mute); font-size:12.5px; }
.pop .foot { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:12px 16px; border-top:1px solid var(--ink); }
.pop .foot span { color:var(--mute); font-size:13px; }
.keys { width:100%; border-collapse:collapse; }
.keys td { padding:7px 16px; border-top:1px solid var(--soft); }
.keys td:first-child { width:240px; white-space:nowrap; }
.keys kbd { font-size:13px; padding:1px 8px; }
@media (max-width:760px) { .recent .rc { grid-template-columns:1fr auto; } .recent .rc .pt, .recent .rc .tm { display:none; } .setrow { grid-template-columns:1fr; } .setrow .lvl { grid-row:auto; grid-column:1; } }
  .maint { display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:12px 0; } .maint h3 { flex:1 0 100%; margin:0; font-size:14px; } .maint .lead { flex:1 0 100%; margin:4px 0 0; }
</style>
</head>
<body>
<header class="top">
  <h1 class="wordmark">Passato<i>.</i></h1>
  <div class="cutname" id="cutname"></div>
  <div class="summary" id="summary" role="status"></div>
  <div class="tools">
    <button type="button" id="demoalt" hidden></button>
    <button type="button" id="open"></button>
    <button type="button" id="check"></button>
    <button type="button" id="fix"></button>
    <button type="button" id="report"></button>
    <button type="button" id="guide"></button>
    <button type="button" id="settingsbtn"></button>
    <button type="button" id="helpbtn">?</button>
    <button type="button" id="lang" lang="en"></button>
  </div>
</header>
<section class="banner" id="banner" hidden aria-live="polite"></section>
<main class="stage">
  <section class="viewer" aria-label="frame viewer">
    <div class="vbar"><h2 id="vtitle"></h2><span class="meta" id="vmeta"></span><span class="sp"></span><button type="button" id="cmpbtn" hidden></button></div>
    <div class="canvaswrap" id="wrap">
      <div class="canvas" id="canvas" hidden><img class="frame" id="frameimg" alt=""><img class="onion prev" id="oprev" alt="" hidden><img class="onion next" id="onext" alt="" hidden><div id="boxes"></div><div class="cmp" id="cmp" hidden></div></div>
      <div class="empty" id="empty"></div>
    </div>
    <div class="player" id="player" hidden aria-label="flipbook">
      <div class="pctl">
        <button type="button" id="pprev"></button><button type="button" class="play" id="pplay"></button><button type="button" id="pnext"></button>
      </div>
      <div class="pctl"><span class="lbl" id="speedlbl"></span><span class="seg" id="speeds" role="group"></span></div>
      <button type="button" id="ponion" aria-pressed="false"></button>
      <div class="tl" id="tl" role="slider" tabindex="0"></div>
    </div>
  </section>
  <aside class="flags" aria-label="problems">
    <div class="fhead"><h2 id="ftitle"></h2><span id="fcount"></span></div>
    <div class="flist" id="flist"></div>
    <div><div class="fixbox" id="fixbox" hidden></div><div class="hint" id="hint"></div></div>
  </aside>
</main>
<nav class="strip" id="strip" aria-label="filmstrip"></nav>
<div class="modal" id="modal" role="dialog" aria-modal="true">
  <div class="sheet"><div class="mbar"><h2 id="mtitle"></h2><span><button type="button" id="save"></button> <button type="button" id="mclose"></button></span></div>
  <iframe id="rframe" title="report" sandbox="allow-scripts"></iframe></div>
</div>
<div class="intro" id="intro" hidden></div>
<div class="picker" id="picker" hidden></div>
<div class="pop" id="settings" hidden></div>
<input type="file" id="updfile" accept=".passato-update,.zip" hidden>
<div class="pop" id="help" hidden></div>
<div class="veil" id="veil" hidden></div>
<div class="prog" id="prog" hidden role="status"><div class="card"><h2 id="progtitle"></h2><div class="bar" id="progbar"><i id="progfill"></i></div><div class="det" id="progdet"></div></div></div>
<div class="tour" id="tour" hidden role="dialog" aria-modal="true"><div class="hole" id="hole"></div><div class="tip" id="tip"></div></div>
<input type="file" id="pickfolder" webkitdirectory multiple hidden>
<script>
"use strict";
const TOKEN = "__TOKEN__";
const DEMO = __DEMO__;
const DEMO_ALT = __DEMO_ALT__;  // --demo: the second cut (the passing one) the button switches to
const T = {
  en: { open:"Open…", check:"Check again", checkBtn:"Check", fix:"Fix", report:"Full report", save:"Save report", close:"Close", lang:"中文", guide:"Guide",
    pickTitle:"Open a cut by path", go:"Go", up:"Up", checkHere:"Check this folder", cutTag:"cut", noFolders:"No folders here", here:"Current folder: {p}",
    emptyTitle:"No cut open", emptyBody:"Drop a cut folder on this window, or press Open.",
    introTag:"Passato checks a finished anime cel (line, paint, shadow and highlight layers) in seconds, every frame, and points out finishing mistakes such as missed paint and wrong colours.",
    s1:"A finished cut arrives from an overseas studio", s2:"Passato checks every frame in seconds", s3:"Click a problem to review and fix it", s4:"Pass",
    startDemo:"Start the guided demo", dropMain:"Drag and drop a cut folder here", dropSub:"or click to choose a folder (a Passato cut, or a folder of TGA / PSD files)", byPath:"Open by typing a path (for big data already on this computer)", introClose:"Back to the cut",
    dropVeil:"Drop the cut folder here",
    upTitle:"Sending the folder…", upDetail:"{d} of {n} files", upDone:"Opening the cut…", checking:"Checking every frame…", fixing:"Fixing…", loading:"Loading…", noFiles:"Nothing usable in that drop. Drop a folder, not single files.",
    pass:"Pass", fail:"Needs fixing ({n})", passSub:"Nothing at or above the 60% confidence line.", failSub:"Review each numbered problem below.",
    bannerSub:"{t} frames checked in {s} seconds", lowconf:"{n} more are below the confidence line and hidden",
    chipHigh:"Retake {n}", chipMedium:"Fix {n}", chipLow:"Review {n}",
    frame:"Frame {n} of {t}", noFrame:"No frame", drawing:"{layer}_{d}", flags:"Problems", flagCount:"{n} shown", skipped:"Not checked",
    high:"Retake", medium:"Fix", low:"Review", lowbox:"Low confidence ({n})", noflags:"Pass", noflagsBody:"No problem at or above the display threshold.", demoPass:"See the passing cut", demoFlagged:"Back to the cut with problems",
    lblWhat:"What", lblWhere:"Where", lblSure:"Confidence", lblTodo:"What to do",
    sureHigh:"High", sureMid:"Fairly high", sureLow:"Check by eye", layerWord:"Layer {l}", drawingWord:"drawing {d}", frameWord:"frame {n}", framesWord:"frames {n}", wholeDrawing:"the whole drawing",
    correct:"Correct", falseAlarm:"False alarm", askVerdict:"Is this right?", frameShort:"F{n}", frameNone:"—",
    hint:"<kbd>←</kbd><kbd>→</kbd> frame · <kbd>↑</kbd><kbd>↓</kbd> problem · <kbd>Space</kbd> play",
    hintPlain:"Left / right arrow: previous / next frame. Up / down arrow: previous / next problem. Space: play or pause.",
    play:"▶ Play", pause:"❚❚ Pause", framePrev:"Previous frame", frameNext:"Next frame", speed:"Speed", onion:"Onion skin", onionTip:"Show the drawings before (red) and after (blue) the current one", loadingFrames:"Loading {d}/{n}", tlLabel:"Timeline: a marker on every frame that has a problem", tlFrame:"Frame {n}: {c} problem(s)", fpsUnit:"{n} fps",
    fixedDone:"{f} fixed automatically, {u} left for a person.", fixedTo:"Saved as a new folder next to the original: {out}", checkFixed:"Check the fixed copy", undo:"元に戻す / Undo", undone:"Fix taken back. New folder: {out}",
    before:"Before", after:"After", compare:"Before / after", hideCompare:"Hide before / after", slider:"Before and after",
    reportTitle:"Full report", noCut:"Open a cut first.", thumbs:"Frames", noFrames:"This cut has no frames.",
    tourStep:"Step {n} of {t}", next:"Next", back:"Back", done:"Done", skip:"Skip the guide",
    t1h:"The result, at a glance", t1:"Green Pass means nothing to fix. Red Needs fixing shows how many problems there are. This demo cut has one of every kind.",
    t2h:"Every problem, in plain words", t2:"Each one says what is wrong, where, how sure Passato is, and what to do. Click a problem to open its details and jump to the frame.",
    t3h:"The red box is the spot", t3:"The numbered red box marks the problem on the frame, matching the number in the list. Click a box to select its problem.",
    t4h:"Move between frames", t4:"Frames that contain a problem have a red dot. Click any frame, or use the arrow keys.",
    t5h:"Fix what can be fixed safely", t5:"Fix removes dust, and fills a missed cell only when it is certain, in a new folder, never touching the original. Everything else is left for a person. Each fix can be taken back with Undo.",
    t6h:"Save the report", t6:"The full report has a close-up of every problem and can be saved as a PDF.",
    t8h:"Play the cut", t8:"Play it like a flipbook at 8, 12 or 24 frames a second, step with the arrow keys, and turn on the onion skin to see the motion. Every frame with a problem has a marker, coloured by how serious it is; click one to jump there and open the problem.",
    t7h:"See a passing cut", t7:"Switch to the clean cut to see what 合格 looks like.",
    tFinal:"That is the whole tour. Click a problem, or drop your own cut folder on the window." },
  ja: { open:"開く…", check:"再検査", checkBtn:"検査", fix:"修正", report:"レポート全体", save:"レポートを保存", close:"閉じる", lang:"English", guide:"ガイド",
    pickTitle:"パスを指定して開く", go:"移動", up:"上へ", checkHere:"このフォルダを検査", cutTag:"カット", noFolders:"フォルダがありません", here:"現在のフォルダ: {p}",
    emptyTitle:"カットが開かれていません", emptyBody:"カットのフォルダをこの画面にドロップするか、「開く…」を押してください。",
    introTag:"Passatoは、仕上げ済みのセル画（線・色・影・ハイライト）を数秒で全フレーム検査し、塗り残しや色違いなどの仕上げのミスを見つけて知らせます。",
    s1:"海外スタジオから仕上げが届く", s2:"Passatoが数秒で全フレーム検査", s3:"問題をクリックして確認・修正", s4:"合格",
    startDemo:"デモを始める（ガイド付き）", dropMain:"カットのフォルダをここにドラッグ＆ドロップ", dropSub:"またはクリックしてフォルダを選ぶ（Passatoのカット、またはTGA / PSDのフォルダ）", byPath:"パスを入力して開く（このパソコン上の大きなデータ向け）", introClose:"カットに戻る",
    dropVeil:"カットのフォルダをここにドロップ",
    upTitle:"フォルダを読み込み中…", upDetail:"{d} / {n} ファイル", upDone:"カットを開いています…", checking:"全フレームを検査中…", fixing:"修正中…", loading:"読み込み中…", noFiles:"取り込めるものがありません。ファイルではなくフォルダをドロップしてください。",
    pass:"合格", fail:"要修正（{n}件）", passSub:"確度60%以上の問題はありません。", failSub:"番号つきの問題を一つずつ確認してください。",
    bannerSub:"全{t}コマを{s}秒で検査", lowconf:"確度が低く非表示の指摘が{n}件あります",
    chipHigh:"要リテイク {n}", chipMedium:"要修正 {n}", chipLow:"確認推奨 {n}",
    frame:"{n} / {t} コマ", noFrame:"コマなし", drawing:"{layer}_{d}", flags:"問題", flagCount:"{n}件", skipped:"未検査レイヤー",
    high:"要リテイク", medium:"要修正", low:"確認推奨", lowbox:"低信頼度（{n}）", noflags:"合格", noflagsBody:"表示基準以上の問題はありません。", demoPass:"合格のカットを見る", demoFlagged:"問題のあるカットに戻る",
    lblWhat:"何が", lblWhere:"どこ", lblSure:"確かさ", lblTodo:"対処",
    sureHigh:"高い", sureMid:"やや高い", sureLow:"目で確認", layerWord:"{l}層", drawingWord:"原画{d}", frameWord:"{n}コマ", framesWord:"{n}コマ", wholeDrawing:"絵全体",
    correct:"正しい", falseAlarm:"誤検出", askVerdict:"この指摘は？", frameShort:"{n}コマ", frameNone:"—",
    hint:"<kbd>←</kbd><kbd>→</kbd> コマ送り · <kbd>↑</kbd><kbd>↓</kbd> 問題 · <kbd>Space</kbd> 再生",
    hintPlain:"左右の矢印: 前/次のコマ。上下の矢印: 前/次の問題。スペース: 再生/一時停止。",
    play:"▶ 再生", pause:"❚❚ 停止", framePrev:"前のコマ", frameNext:"次のコマ", speed:"速さ", onion:"オニオンスキン", onionTip:"今のコマの前（赤）と後（青）の絵を重ねて表示します", loadingFrames:"読み込み {d}/{n}", tlLabel:"タイムライン: 問題のあるコマに印がつきます", tlFrame:"{n}コマ: 問題{c}件", fpsUnit:"{n}コマ/秒",
    fixedDone:"{f}件を自動で修正し、{u}件は人の確認用に残しました。", fixedTo:"元のフォルダの隣に新しいフォルダとして保存: {out}", checkFixed:"修正コピーを検査する", undo:"元に戻す / Undo", undone:"修正を元に戻しました。新しいフォルダ: {out}",
    before:"修正前", after:"修正後", compare:"修正前 / 修正後", hideCompare:"修正前 / 修正後を隠す", slider:"修正前と修正後",
    reportTitle:"レポート全体", noCut:"先にカットを開いてください。", thumbs:"コマ", noFrames:"このカットにはコマがありません。",
    tourStep:"{n} / {t}", next:"次へ", back:"戻る", done:"完了", skip:"ガイドを終了",
    t1h:"結果がひと目でわかる", t1:"緑の「合格」は直す箇所なし。赤の「要修正」は問題の件数です。このデモのカットには、全9種類の問題が1つずつ入っています。",
    t2h:"問題は、やさしい言葉で", t2:"それぞれ「何が・どこが・どれくらい確かか・どう直すか」を書いています。クリックすると詳細が開き、そのコマへ移動します。",
    t3h:"赤い枠が問題の場所", t3:"コマの上の番号つき赤枠が問題の場所で、リストの番号と対応しています。枠をクリックしても選べます。",
    t4h:"コマを移動する", t4:"問題のあるコマには赤い点がつきます。好きなコマをクリックするか、矢印キーで移動できます。",
    t5h:"安全に直せるものは自動で修正", t5:"「修正」はゴミの除去（と、確実な塗り残しの塗りつぶし）だけを自動で行い、新しいフォルダに保存します。元のファイルには触れません。それ以外は人が直します。「元に戻す」で1件ずつ取り消せます。",
    t6h:"レポートを保存", t6:"レポート全体には問題ごとの拡大図がつき、PDFとして保存できます。",
    t8h:"カットを再生する", t8:"パラパラ漫画のように、毎秒8・12・24コマで再生できます。矢印キーでコマ送り、オニオンスキンで動きも確認できます。問題のあるコマには重大さの色つきの印があり、クリックするとそのコマへ移動して問題を開きます。",
    t7h:"合格のカットも見てみる", t7:"きれいなカットに切り替えると、「合格」がどう表示されるかわかります。",
    tFinal:"ガイドは以上です。問題をクリックしてみるか、ご自分のカットのフォルダをこの画面にドロップしてください。" },
  zh: { open:"打开…", check:"重新检查", checkBtn:"检查", fix:"修正", report:"完整报告", save:"保存报告", close:"关闭", lang:"日本語", guide:"指南",
    pickTitle:"按路径打开", go:"前往", up:"上一级", checkHere:"检查此文件夹", cutTag:"镜头", noFolders:"这里没有文件夹", here:"当前文件夹：{p}",
    emptyTitle:"尚未打开镜头", emptyBody:"把镜头文件夹拖到此窗口，或点击“打开…”。",
    introTag:"Passato 数秒内逐帧检查完成的赛璐珞（线条、上色、阴影、高光），指出漏涂、颜色错误等收尾失误。",
    s1:"海外工作室交来完成稿", s2:"Passato 数秒内逐帧检查", s3:"点击问题，确认并修正", s4:"合格",
    startDemo:"开始演示（带引导）", dropMain:"把镜头文件夹拖放到这里", dropSub:"或点击选择文件夹（Passato 镜头，或 TGA / PSD 文件夹）", byPath:"输入路径打开（适合这台电脑上的大数据）", introClose:"回到镜头",
    dropVeil:"把镜头文件夹放在这里",
    upTitle:"正在读取文件夹…", upDetail:"{d} / {n} 个文件", upDone:"正在打开镜头…", checking:"正在逐帧检查…", fixing:"正在修正…", loading:"正在加载…", noFiles:"没有可导入的内容。请拖入文件夹，而不是单个文件。",
    pass:"合格", fail:"需要修改（{n} 处）", passSub:"没有置信度达到标准以上的问题。", failSub:"请逐个确认带编号的问题。",
    bannerSub:"{t} 帧，用时 {s} 秒检查完毕", lowconf:"另有 {n} 条置信度低，已隐藏",
    chipHigh:"需重拍 {n}", chipMedium:"需修改 {n}", chipLow:"建议确认 {n}",
    frame:"第 {n} / {t} 帧", noFrame:"无画面", drawing:"{layer}_{d}", flags:"问题", flagCount:"{n} 条", skipped:"未检查的图层",
    high:"需重拍", medium:"需修改", low:"建议确认", lowbox:"低置信度（{n}）", noflags:"合格", noflagsBody:"没有达到显示标准的问题。", demoPass:"查看合格的镜头", demoFlagged:"回到有问题的镜头",
    lblWhat:"问题", lblWhere:"位置", lblSure:"把握", lblTodo:"处理",
    sureHigh:"高", sureMid:"较高", sureLow:"请目视确认", layerWord:"{l}层", drawingWord:"原画{d}", frameWord:"第{n}帧", framesWord:"第{n}帧", wholeDrawing:"整幅画面",
    correct:"属实", falseAlarm:"误报", askVerdict:"这条提示对吗？", frameShort:"{n}帧", frameNone:"—",
    hint:"<kbd>←</kbd><kbd>→</kbd> 逐帧 · <kbd>↑</kbd><kbd>↓</kbd> 问题 · <kbd>Space</kbd> 播放",
    hintPlain:"左右方向键：上一帧/下一帧。上下方向键：上一个/下一个问题。空格：播放/暂停。",
    play:"▶ 播放", pause:"❚❚ 暂停", framePrev:"上一帧", frameNext:"下一帧", speed:"速度", onion:"洋葱皮", onionTip:"叠显当前画面之前（红）和之后（蓝）的画", loadingFrames:"加载 {d}/{n}", tlLabel:"时间轴：有问题的帧会有标记", tlFrame:"第 {n} 帧：{c} 个问题", fpsUnit:"{n} 帧/秒",
    fixedDone:"已自动修正 {f} 处，{u} 处留给人工处理。", fixedTo:"已另存为原文件夹旁的新文件夹：{out}", checkFixed:"检查修正后的副本", undo:"撤销", undone:"已撤销修正。新文件夹：{out}",
    before:"修正前", after:"修正后", compare:"修正前 / 修正后", hideCompare:"隐藏修正前 / 修正后", slider:"修正前与修正后",
    reportTitle:"完整报告", noCut:"请先打开镜头。", thumbs:"帧", noFrames:"此镜头没有画面。",
    tourStep:"{n} / {t}", next:"下一步", back:"上一步", done:"完成", skip:"结束引导",
    t1h:"结果一目了然", t1:"绿色“合格”表示无需修改。红色“需要修改”显示问题数量。这个演示镜头每种问题各有一处。",
    t2h:"每个问题都用平实的话说明", t2:"每条都写明“什么问题、在哪里、有多大把握、怎么处理”。点击即可展开并跳到那一帧。",
    t3h:"红框就是问题所在", t3:"画面上带编号的红框标出问题位置，与列表中的编号对应。点击红框也可选中。",
    t4h:"在帧之间移动", t4:"有问题的帧带红点。点击任意一帧，或用方向键移动。",
    t5h:"能安全修正的自动修正", t5:"“修正”只自动去除杂点（以及确定无疑的漏涂填充），并保存到新文件夹，不动原文件。其余留给人工。每处修正都可用“撤销”取消。",
    t6h:"保存报告", t6:"完整报告附有每个问题的放大图，可保存为 PDF。",
    t8h:"播放镜头", t8:"像翻动画册一样以每秒 8、12、24 帧播放，用方向键逐帧，打开洋葱皮可看出动作。有问题的帧按严重程度带有彩色标记，点击即跳转并展开问题。",
    t7h:"也看看合格的镜头", t7:"切换到干净的镜头，看“合格”是什么样子。",
    tFinal:"引导到此结束。点击一个问题试试，或把您自己的镜头文件夹拖到窗口里。" }
};
const SEVERITIES = ["high", "medium", "low"];
const T2 = {
  ja: { maintTitle:"メンテナンス", updateBtn:"更新ファイルから更新…", supportBtn:"サポート用データを書き出す", maintNote:"どちらもこのパソコンの中だけで行います。何も送信されません。", updating:"更新をインストールしています…", updated:"更新をインストールしました。次回の起動から有効です。", updateFailed:"更新をインストールできませんでした。", supportDone:"サポート用データを保存しました。送信はされていません。送るかどうかはご自身で決めてください。", recent:"最近のカット", recentNone:"まだ最近のカットはありません。上の枠にフォルダをドロップしてください。", recentFail:"要修正 {n}件", settingsBtn:"設定", helpBtn:"ショートカット",
    setTitle:"検査の感度", setIntro:"チェックごとに、どこまで知らせるかを選べます。「標準」がおすすめです。感度を上げると見逃しは減りますが、間違った指摘（誤検出）が増えます。",
    setReset:"すべて標準に戻す", setNote:"変えたあとは、カットを自動で検査し直します。", setHow:"この感度では、確かさ{n}%以上の指摘を表示します。",
    helpTitle:"キーボードショートカット", helpNote:"文字を入力しているときは使えません。",
    kPlay:"再生 / 一時停止", kFrame:"前 / 次のコマ", kFlag:"前 / 次の問題", kRight:"「正しい」", kWrong:"「誤検出」", kEnds:"最初 / 最後の問題", kOpen:"カットを開く（最初の画面）", kCheck:"再検査", kFix:"修正", kReport:"レポートを開く", kSet:"設定", kLang:"言語を切り替え", kHelp:"この一覧", kEsc:"閉じる", setupBtn:"色指定表・スタジオ設定" },
  en: { maintTitle:"Maintenance", updateBtn:"Update from file…", supportBtn:"Write support data", maintNote:"Both happen on this computer only. Nothing is sent.", updating:"Installing the update…", updated:"Update installed. It takes effect the next time the app starts.", updateFailed:"The update was not installed. ", supportDone:"The support data was saved. Nothing was sent; you decide whether to send it.", recent:"Recent cuts", recentNone:"No recent cuts yet. Drop a folder in the box above.", recentFail:"{n} to fix", settingsBtn:"Settings", helpBtn:"Shortcuts",
    setTitle:"Sensitivity of each check", setIntro:"For each check you can choose how much it reports. Standard is recommended. A higher sensitivity misses less but gives more false alarms.",
    setReset:"Reset all to Standard", setNote:"After a change the cut is checked again automatically.", setHow:"At this setting, findings with {n}% confidence or more are shown.",
    helpTitle:"Keyboard shortcuts", helpNote:"They are off while you are typing in a box.",
    kPlay:"Play / pause", kFrame:"Previous / next frame", kFlag:"Previous / next problem", kRight:"Mark “Correct”", kWrong:"Mark “False alarm”", kEnds:"First / last problem", kOpen:"Open a cut (the first screen)", kCheck:"Check again", kFix:"Fix", kReport:"Open the report", kSet:"Settings", kLang:"Change language", kHelp:"This list", kEsc:"Close", setupBtn:"Colour sheet & studio profile" },
  zh: { maintTitle:"维护", updateBtn:"从文件更新…", supportBtn:"导出支持数据", maintNote:"两者都只在这台电脑上进行，不会发送任何内容。", updating:"正在安装更新…", updated:"更新已安装，下次启动应用时生效。", updateFailed:"未能安装更新。", supportDone:"支持数据已保存。没有发送任何内容，是否发送由您决定。", recent:"最近的镜头", recentNone:"还没有最近的镜头。请把文件夹拖到上面的框里。", recentFail:"{n} 处需修改", settingsBtn:"设置", helpBtn:"快捷键",
    setTitle:"各项检查的灵敏度", setIntro:"可以为每一项检查选择提示到什么程度。推荐“标准”。灵敏度越高漏报越少，但误报越多。",
    setReset:"全部恢复为标准", setNote:"更改后会自动重新检查镜头。", setHow:"在此灵敏度下，显示置信度 {n}% 以上的提示。",
    helpTitle:"键盘快捷键", helpNote:"在输入框里打字时不可用。",
    kPlay:"播放 / 暂停", kFrame:"上一帧 / 下一帧", kFlag:"上一个 / 下一个问题", kRight:"标记“属实”", kWrong:"标记“误报”", kEnds:"第一个 / 最后一个问题", kOpen:"打开镜头（首页）", kCheck:"重新检查", kFix:"修正", kReport:"打开报告", kSet:"设置", kLang:"切换语言", kHelp:"本列表", kEsc:"关闭", setupBtn:"色指定表与工作室设置" }
};
for (const l of ["ja", "en", "zh"]) Object.assign(T[l], T2[l]);
const LANG_ORDER = ["ja", "en", "zh"];
function nextLang() { return LANG_ORDER[(LANG_ORDER.indexOf(lang) + 1) % LANG_ORDER.length]; }
function lx(ja, en, zh) { return lang === "ja" ? ja : lang === "zh" ? (zh != null ? zh : en) : en; }
function nameOf(f) { return lang === "ja" ? f.code_ja : lang === "zh" ? (f.code_zh || f.code_en) : f.code_en; }
function altNameOf(f) { return lang === "ja" ? f.code_en : lang === "zh" ? f.code_en : f.code_ja; }

/* what each check found, in plain words, and what to do about it (nothing here is a measurement; the numbers come from the check) */
const CODES = {
  ja: {
    WRONG_COLOR: { what:"塗った色が、色指定とずれています。", todo:"色指定（パレット）の色で塗り直してください。" },
    MISSED_PAINT: { what:"線で囲まれた範囲に、色が塗られていません。", todo:"その範囲を塗ってください。「修正」で自動で塗れる場合があります。" },
    DUST: { what:"絵と関係のない小さな点（ゴミ）が残っています。", todo:"消してください。「修正」で自動で消せます。" },
    LINE_GAP: { what:"線が途切れていて、色が漏れるおそれがあります。", todo:"切れた線を描き足して閉じてください（自動修正はしません）。" },
    WRONG_LAYER: { what:"本来と違うレイヤーに塗られています。", todo:"正しいレイヤーへ移してください。" },
    FRAME_ORDER: { what:"タイムシートと動画番号が合っていません。", todo:"タイムシートと動画番号を見比べて、番号か並びを直してください。" },
    REGISTRATION: { what:"前後の動画から、位置がずれています。", todo:"前後の動画に合わせて位置を直してください。" },
    FLICKER: { what:"同じカットの中で、色が急に変わっています。", todo:"前後の動画と同じ色にそろえてください。" },
    TRACE_LEFT: { what:"色トレスの線（赤・青・緑）が残っています。", todo:"色トレス線を消すか、正しい線の色に直してください。" },
    SEMI_TRANSPARENT: { what:"塗りが一部、半透明になっています。", todo:"その範囲を不透明度100%で塗り直してください。" },
    LINE_COLOR: { what:"色指定にない色の線があります。", todo:"線の色を、指定された線の色（または色トレスの色）に直してください。" },
    ALPHA_HOLE: { what:"塗りの中に透けた穴があるか、輪郭の外に塗りだけが残っています。", todo:"穴は塗りつぶし、はみ出した塗りは消してください。" },
    CANVAS_SPEC: { what:"画像の大きさ・ビット深度・解像度が納品規格と違います。", todo:"規格どおりのキャンバスで書き出し直してください。" },
    NAMING: { what:"ファイル名またはレイヤー名が、スタジオの命名規則に合っていません。", todo:"規則に合う名前に直してください。" },
    LAYER_COUNT: { what:"レイヤーの数が、タイムシートの列や画像ファイルと合っていません。", todo:"タイムシートと画像のレイヤーをそろえてください。" },
    SHAPE_JUMP: { what:"影やハイライトの形・位置が、この動画だけ前後と違っています。", todo:"前後の動画と見比べて、意図した動きでなければ形をそろえてください。" },
    WRONG_VARIANT: { what:"このカットで指定された色変え（例：夜・夕方）と違う色セットで塗られています。", todo:"カットに指定された色変えの色指定で塗り直してください。" },
    REUSE_MISMATCH: { what:"他のカットと兼用するセルが、元のセルと同じではありません。", todo:"元のカットのセルと照らし合わせ、兼用のはずなら元と同じものに差し替えてください。" },
    HOLD_BROKEN: { what:"タイムシートで止め（動かさない指定）になっている間に、絵が変わっています。", todo:"止めの間は同じ絵のままにするか、動かすならタイムシートの指定を直してください。" },
    OFF_MODEL: { what:"キャラクターの一部の形が、この動画だけ前後の動画と大きく違っています（他の線は一致しています）。", todo:"前後の動画と見比べて、意図した作画でなければ形を直してください。ポーズや表情の変化なら問題ありません。" },
    TIMING_MISMATCH: { what:"納品されたコマで絵が切り替わるタイミングが、タイムシートと合っていません。", todo:"タイムシートと納品フレームを見比べて、絵の長さ（コマ数）をそろえてください。" }
  },
  en: {
    WRONG_COLOR: { what:"A painted colour differs from the colour model.", todo:"Repaint it with the colour from the colour model." },
    MISSED_PAINT: { what:"An area enclosed by lines has no paint.", todo:"Paint it. Fix can fill it automatically in some cases." },
    DUST: { what:"A small stray speck (dust) is left on the drawing.", todo:"Remove it. Fix can remove it automatically." },
    LINE_GAP: { what:"A line is broken, so paint could leak through.", todo:"Draw the missing piece to close the line (this is never fixed automatically)." },
    WRONG_LAYER: { what:"It is painted on a different layer than it should be.", todo:"Move it to the correct layer." },
    FRAME_ORDER: { what:"The drawings do not match the timing sheet.", todo:"Compare the timing sheet with the drawing numbers and fix the number or the order." },
    REGISTRATION: { what:"The drawing is shifted from its neighbours.", todo:"Move it back into register with the drawings around it." },
    FLICKER: { what:"A colour changes suddenly inside the same cut.", todo:"Match it to the colour in the drawings around it." },
    TRACE_LEFT: { what:"A coloured trace line (red, blue or green) is still there.", todo:"Erase it, or change it to the proper line colour." },
    SEMI_TRANSPARENT: { what:"Part of the paint is semi-transparent.", todo:"Repaint that area at 100% opacity." },
    LINE_COLOR: { what:"A line has a colour the colour model does not allow.", todo:"Change it to the specified line colour (or one of the coloured-line colours)." },
    ALPHA_HOLE: { what:"The paint has a see-through hole, or a patch of paint lies outside the outline.", todo:"Fill the hole; erase the stray paint." },
    CANVAS_SPEC: { what:"The image size, bit depth or resolution differs from the delivery spec.", todo:"Export again with the specified canvas." },
    NAMING: { what:"A file or layer name does not follow the studio's naming rule.", todo:"Rename it to match the rule." },
    LAYER_COUNT: { what:"The number of layers does not match the timesheet columns or the drawing files.", todo:"Make the layers on the sheet and in the files agree." },
    SHAPE_JUMP: { what:"A shadow or highlight differs from the drawings before and after, in this drawing only.", todo:"Compare with the neighbours and match the shape unless the change is intended." },
    WRONG_VARIANT: { what:"It is painted with a different colour variant (for example night or sunset) than the one this cut calls for.", todo:"Repaint it with the colour set of the variant the cut specifies." },
    REUSE_MISMATCH: { what:"A cel shared with another cut is not the same as the original cel.", todo:"Compare it with the original cut's cel and replace it with the original if it is meant to be shared." },
    HOLD_BROKEN: { what:"The picture changes while the timesheet says it is held still.", todo:"Keep the same picture for the whole hold, or correct the timesheet if it is meant to move." },
    OFF_MODEL: { what:"Part of the character's shape is very different in this drawing only; the rest of the line art matches.", todo:"Compare with the drawings before and after and correct the shape unless the change is intended (a pose or expression change is fine)." },
    TIMING_MISMATCH: { what:"The frames where the picture changes in the delivery do not match the timesheet.", todo:"Compare the timesheet with the delivered frames and make each drawing last as many frames as the sheet says (or correct the sheet)." }
  },
  zh: {
    WRONG_COLOR: { what:"所涂的颜色与色指定不符。", todo:"请用色指定（调色板）里的颜色重新上色。" },
    MISSED_PAINT: { what:"线条围起来的范围内没有上色。", todo:"请把该范围涂上色。部分情况可用“修正”自动填涂。" },
    DUST: { what:"画面上残留着与画面无关的小点（杂点）。", todo:"请擦掉。可用“修正”自动去除。" },
    LINE_GAP: { what:"线条断开了，颜色可能会漏出去。", todo:"请补画断开的线把它封闭（不会自动修正）。" },
    WRONG_LAYER: { what:"画在了不该画的图层上。", todo:"请移到正确的图层。" },
    FRAME_ORDER: { what:"摄影表与动画编号对不上。", todo:"请对照摄影表和动画编号，修正编号或顺序。" },
    REGISTRATION: { what:"与前后的动画相比位置偏移了。", todo:"请对齐到前后动画的位置。" },
    FLICKER: { what:"同一镜头内颜色突然变了。", todo:"请调成与前后动画相同的颜色。" },
    TRACE_LEFT: { what:"残留着色描线（红、蓝、绿）。", todo:"请擦掉色描线，或改成正确的线条颜色。" },
    SEMI_TRANSPARENT: { what:"部分上色是半透明的。", todo:"请用 100% 不透明度重新涂该范围。" },
    LINE_COLOR: { what:"有色指定中没有的线条颜色。", todo:"请改成指定的线条颜色（或色描线的颜色）。" },
    ALPHA_HOLE: { what:"上色里有透明的洞，或有上色溢出轮廓之外。", todo:"请把洞补上，把溢出的上色擦掉。" },
    CANVAS_SPEC: { what:"图像尺寸、位深或分辨率与交付规格不符。", todo:"请按规格的画布重新导出。" },
    NAMING: { what:"文件名或图层名不符合工作室的命名规则。", todo:"请改成符合规则的名称。" },
    LAYER_COUNT: { what:"图层数量与摄影表的列或图像文件对不上。", todo:"请让摄影表与图像里的图层一致。" },
    SHAPE_JUMP: { what:"阴影或高光的形状、位置只在这一张动画里与前后不同。", todo:"请与前后的动画对比，若不是有意的变化，请把形状对齐。" },
    WRONG_VARIANT: { what:"上色使用的换色方案（如夜晚、黄昏）与本镜头指定的不一致。", todo:"请按本镜头指定的换色方案的色指定重新上色。" },
    REUSE_MISMATCH: { what:"与其他镜头共用的赛璐珞，与原始赛璐珞不一致。", todo:"请与原镜头的赛璐珞对照；如应共用，请替换为原件。" },
    HOLD_BROKEN: { what:"摄影表指定为定格（不动）期间，画面发生了变化。", todo:"请在定格期间保持同一画面；如应有动作，请修正摄影表。" },
    OFF_MODEL: { what:"角色部分形状仅在这一张与前后动画差异很大（其余线条一致）。", todo:"请与前后动画对照；如非有意为之，请修正形状（姿势或表情的变化则没有问题）。" },
    TIMING_MISMATCH: { what:"交付帧中画面切换的时间点与摄影表不一致。", todo:"请对照摄影表与交付帧，使每张动画的持续帧数一致（或修正摄影表）。" }
  }
};
const TOUR = [
  { sel:"#banner", n:1, order:["below"] }, { sel:"#flist", n:2, order:["left", "below"] }, { sel:"#wrap", n:3, order:["inside"] },
  { sel:"#player", n:8, order:["above"] }, { sel:"#strip", n:4, order:["above"] }, { sel:"#fix", n:5, order:["below"] }, { sel:"#report", n:6, order:["below"] }, { sel:"#demoalt", n:7, order:["below"] },
];
const $ = (id) => document.getElementById(id);
let lang = "ja";
try { const s = localStorage.getItem("passato-lang"); if (s === "ja" || s === "en" || s === "zh") lang = s; } catch (e) { /* storage may be blocked */ }
const SEV_RANK = { high: 0, medium: 1, low: 2 };
const S = { playing: false, fps: 12, onion: false, loadedFrames: 0, here: null, path: null, cut: null, flags: [], frame: 1, sel: -1, fixed: null, compare: true, showLow: false, busy: "", html: null, summary: null, pickerOpen: false, introOpen: true, tour: -1, error: "", prog: null };
const imgCache = new Map(), thumbs = new Map();
let frameToken = 0, thumbQueue = [], thumbActive = 0;

function t(key, vars) { let s = T[lang][key]; for (const k in (vars || {})) s = s.split("{" + k + "}").join(vars[k]); return s; }
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const k in (props || {})) {
    const v = props[k];
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const kid of kids) if (kid != null) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return e;
}
function svg(tag, attrs, ...kids) {
  const e = document.createElementNS("http:" + "//www.w3.org/2000/svg", tag)  /* a namespace name, not a request */;
  for (const k in (attrs || {})) e.setAttribute(k, attrs[k]);
  for (const kid of kids) if (kid) e.append(kid);
  return e;
}
function clear(el) { el.replaceChildren(); return el; }

async function api(method, url, body) {
  const headers = { "X-AnimeCheck-Token": TOKEN };
  if (body) headers["Content-Type"] = "application/json";
  const r = await fetch(url, { method, headers, body: body ? JSON.stringify(body) : undefined });
  let data = null;
  try { data = await r.json(); } catch (e) { /* not JSON */ }
  if (!r.ok) throw new Error((data && typeof data.detail === "string" && data.detail) || r.statusText);
  return data;
}
function say(text) { const el = $("summary"); el.className = "summary"; el.textContent = text || ""; }

/* ---------------------------------------------------------------- progress card */
function showProgress(title, detail, value) {
  S.prog = { title, detail, value };
  renderProgress();
}
function hideProgress() { S.prog = null; renderProgress(); }
function renderProgress() {
  const p = S.prog;
  $("prog").hidden = !p;
  if (!p) return;
  $("progtitle").textContent = p.title; $("progdet").textContent = p.detail || "";
  $("progbar").className = "bar" + (p.value == null ? " ind" : "");
  $("progfill").style.width = p.value == null ? "" : Math.round(p.value * 100) + "%";
}

/* ---------------------------------------------------------------- intro */
const ICONS = {
  1: () => svg("svg", { viewBox: "0 0 84 56", "aria-hidden": "true" },
    svg("rect", { x: 14, y: 20, width: 40, height: 28, fill: "none", stroke: "#17140f", "stroke-width": 2 }),
    svg("path", { d: "M14 20 L34 6 L54 20", fill: "none", stroke: "#17140f", "stroke-width": 2 }),
    svg("path", { d: "M58 30 H78 M72 24 L78 30 L72 36", fill: "none", stroke: "#d9381e", "stroke-width": 3 })),
  2: () => svg("svg", { viewBox: "0 0 84 56", "aria-hidden": "true" },
    svg("rect", { x: 8, y: 14, width: 18, height: 26, fill: "none", stroke: "#17140f", "stroke-width": 2 }),
    svg("rect", { x: 33, y: 14, width: 18, height: 26, fill: "none", stroke: "#17140f", "stroke-width": 2 }),
    svg("rect", { x: 58, y: 14, width: 18, height: 26, fill: "none", stroke: "#17140f", "stroke-width": 2 }),
    svg("circle", { cx: 42, cy: 28, r: 12, fill: "rgba(244,241,234,.9)", stroke: "#d9381e", "stroke-width": 3 }),
    svg("path", { d: "M51 37 L62 49", stroke: "#d9381e", "stroke-width": 4 })),
  3: () => svg("svg", { viewBox: "0 0 84 56", "aria-hidden": "true" },
    svg("rect", { x: 10, y: 8, width: 64, height: 40, fill: "none", stroke: "#17140f", "stroke-width": 2 }),
    svg("rect", { x: 30, y: 20, width: 18, height: 14, fill: "none", stroke: "#d9381e", "stroke-width": 3 }),
    svg("path", { d: "M44 28 L44 50 L50 44 L55 54 L59 52 L54 42 L62 42 Z", fill: "#17140f" })),
  4: () => svg("svg", { viewBox: "0 0 84 56", "aria-hidden": "true" },
    svg("rect", { x: 20, y: 6, width: 44, height: 44, fill: "none", stroke: "#2b7a4b", "stroke-width": 4 }),
    svg("path", { d: "M30 28 L40 38 L56 18", fill: "none", stroke: "#2b7a4b", "stroke-width": 5 })),
};
function whenText(iso) {
  try { return new Date(iso).toLocaleString(lx("ja-JP", "en-GB", "zh-CN"), { dateStyle: "medium", timeStyle: "short" }); } catch (e) { return ""; }
}
async function loadRecent() { try { S.recent = await api("GET", "/api/recent"); } catch (e) { S.recent = []; } renderIntro(); }
function renderIntro() {
  const box = clear($("intro"));
  box.hidden = !S.introOpen;
  if (!S.introOpen) return;
  const folder = svg("svg", { viewBox: "0 0 84 62", "aria-hidden": "true" },
    svg("path", { d: "M6 14 H32 L38 22 H78 V56 H6 Z", fill: "none", stroke: "#17140f", "stroke-width": 2.5 }),
    svg("path", { d: "M42 48 V30 M34 38 L42 30 L50 38", fill: "none", stroke: "#d9381e", "stroke-width": 4 }));
  const drop = h("div", { class: "drop big", id: "dropzone", role: "button", tabindex: "0", onclick: () => $("pickfolder").click(),
    onkeydown: (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); $("pickfolder").click(); } } },
    h("div", { class: "dropicon" }, folder), h("b", { text: t("dropMain") }), h("small", { text: t("dropSub") }));
  const recent = h("section", { class: "recent", "aria-label": t("recent") }, h("h2", { text: t("recent") }));
  const items = S.recent || [];
  if (!items.length) recent.append(h("p", { class: "none", text: t("recentNone") }));
  else {
    const ul = h("ul");
    for (const r of items) ul.append(h("li", null, h("button", { type: "button", class: "rc", onclick: () => openCut(r.path), title: r.path },
      h("span", { class: "nm", text: r.name }), h("span", { class: "pt", text: r.path }),
      h("span", { class: "res " + (r.shown ? "fail" : "pass"), text: r.shown ? t("recentFail", { n: r.shown }) : t("pass") }), h("span", { class: "tm", text: whenText(r.when) }))));
    recent.append(ul);
  }
  const demo = DEMO ? h("div", { class: "demo" }, h("button", { type: "button", class: "primary big", id: "startdemo", text: t("startDemo"), onclick: startDemo })) : null;
  box.append(
    h("div", { class: "ibar" }, h("span", { class: "wordmark" }, "Passato", h("i", { text: "." })),
      h("span", { class: "tools" }, S.cut ? h("button", { type: "button", id: "introclose", text: t("introClose"), onclick: () => { S.introOpen = false; renderAll(); } }) : null,
        h("button", { type: "button", id: "introsetup", text: t("setupBtn"), onclick: () => { location.href = "/setup"; } }), h("button", { type: "button", id: "introset", text: t("settingsBtn"), onclick: openSettings }), h("button", { type: "button", id: "introhelp", text: "?", title: t("helpTitle"), onclick: () => toggleHelp(true) }),
        h("button", { type: "button", id: "introlang", lang: nextLang(), text: t("lang"), onclick: () => setLang(nextLang()) }))),
    h("div", { class: "body home" }, h("h1", null, "Passato", h("i", { text: "." })), h("p", { class: "tag", text: t("introTag") }), demo, drop, recent,
      S.error ? h("p", { class: "err", role: "alert", text: S.error }) : null,
      h("button", { type: "button", class: "linkbtn", text: t("byPath"), onclick: () => { S.pickerOpen = true; renderPicker(); if (!S.here) browse(S.path ? S.path.replace(/[\\/][^\\/]*$/, "") : null); } })));
}

/* ---------------------------------------------------------------- settings: how sure a check must be before it is shown */
async function openSettings() {
  try { S.settings = await api("GET", "/api/settings"); } catch (e) { S.error = e.message; renderTop(); return; }
  S.setOpen = true; S.setDirty = false; renderSettings();
}
function closeSettings() {
  S.setOpen = false; renderSettings();
  if (S.setDirty && S.path && S.cut) { S.setDirty = false; openCut(S.path); }
}
async function saveLevels(sens) {
  try { const r = await api("POST", "/api/settings", { sensitivity: sens, lang }); S.settings.sensitivity = r.sensitivity; S.setDirty = true; } catch (e) { S.error = e.message; renderTop(); }
  renderSettings();
}
/* offline update from a file, and the support data: both are the person's own action; nothing leaves this computer */
function maintSay(text) { const m = $("maintmsg"); if (m) m.textContent = text; }
async function installUpdate(file) {
  maintSay(t("updating"));
  try {
    const r = await fetch("/api/update-install", { method: "POST", headers: { "X-AnimeCheck-Token": TOKEN, "Content-Type": "application/octet-stream" }, body: await file.arrayBuffer() });
    const data = await r.json().catch(() => null);
    if (!r.ok) throw new Error((data && data.detail) || r.statusText);
    maintSay(t("updated") + " " + (data.message[lang] || data.message.ja));
  } catch (e) { maintSay(t("updateFailed") + e.message); }
}
async function downloadSupport() {
  try {
    const r = await fetch("/api/support-bundle", { headers: { "X-AnimeCheck-Token": TOKEN } });
    if (!r.ok) throw new Error(r.statusText);
    const url = URL.createObjectURL(await r.blob());
    const a = h("a", { href: url, download: "passato-support.zip" }); document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    maintSay(t("supportDone"));
  } catch (e) { maintSay(e.message); }
}
function renderSettings() {
  const box = clear($("settings"));
  box.hidden = !S.setOpen;
  if (!S.setOpen || !S.settings) return;
  const st = S.settings, card = h("div", { class: "card", role: "dialog", "aria-modal": "true", "aria-label": t("setTitle") });
  card.append(h("div", { class: "mbar" }, h("h2", { text: t("setTitle") }), h("button", { type: "button", id: "setclose", text: t("close"), onclick: closeSettings })), h("p", { class: "lead", text: t("setIntro") }));
  const rows = h("div", { class: "sbody" });
  for (const c of st.codes) {
    const cur = st.sensitivity[c.code] || "standard", row = h("div", { class: "setrow", "data-code": c.code });
    row.append(h("span", { class: "nm", text: lx(c.ja, c.en, c.zh) }), h("span", { class: "wh", text: (CODES[lang][c.code] || { what: "" }).what }));
    const seg = h("span", { class: "lvl", role: "group", "aria-label": lx(c.ja, c.en, c.zh) });
    for (const lv of st.levels) seg.append(h("button", { type: "button", class: lv.id === cur ? "on" : "", "aria-pressed": String(lv.id === cur), "data-level": lv.id, text: st.level_text[lang][lv.id][0],
      onclick: () => { const next = Object.assign({}, st.sensitivity); if (lv.id === "standard") delete next[c.code]; else next[c.code] = lv.id; saveLevels(next); } }));
    row.append(seg, h("span", { class: "ds", text: st.level_text[lang][cur][1] + "  " + t("setHow", { n: Math.round(st.levels.find((x) => x.id === cur).confidence * 100) }) }));
    rows.append(row);
  }
  card.append(rows, h("div", { class: "maint" }, h("h3", { text: t("maintTitle") }),
    h("button", { type: "button", id: "setupdate", text: t("updateBtn"), onclick: () => $("updfile").click() }),
    h("button", { type: "button", id: "setsupport", text: t("supportBtn"), onclick: downloadSupport }), h("p", { class: "lead", id: "maintmsg", text: t("maintNote") })), h("div", { class: "foot" }, h("span", { text: t("setNote") }), h("button", { type: "button", id: "setreset", text: t("setReset"), onclick: () => saveLevels({}) })));
  box.append(card);
}

/* ---------------------------------------------------------------- the list of keyboard shortcuts */
function toggleHelp(on) { S.helpOpen = on === undefined ? !S.helpOpen : on; renderHelp(); }
function renderHelp() {
  const box = clear($("help"));
  box.hidden = !S.helpOpen;
  if (!S.helpOpen) return;
  const rows = [["Space", "kPlay"], ["← →", "kFrame"], ["↑ ↓  /  J K", "kFlag"], ["1", "kRight"], ["2", "kWrong"], ["Home / End", "kEnds"], ["O", "kOpen"], ["C", "kCheck"], ["F", "kFix"], ["R", "kReport"], ["S", "kSet"], ["L", "kLang"], ["?", "kHelp"], ["Esc", "kEsc"]];
  const tbl = h("table", { class: "keys" });
  for (const [k, label] of rows) tbl.append(h("tr", null, h("td", null, ...k.split(" ").map((x) => (x === "/" || x === "") ? x + " " : h("kbd", { text: x }))), h("td", { text: t(label) })));
  box.append(h("div", { class: "card", role: "dialog", "aria-modal": "true", "aria-label": t("helpTitle") },
    h("div", { class: "mbar" }, h("h2", { text: t("helpTitle") }), h("button", { type: "button", id: "helpclose", text: t("close"), onclick: () => toggleHelp(false) })), tbl, h("p", { class: "lead", text: t("helpNote") })));
}

/* ---------------------------------------------------------------- picking a cut by path */
async function browse(path) {
  try { S.here = await api("GET", "/api/browse" + (path ? "?path=" + encodeURIComponent(path) : "")); }
  catch (e) { S.error = e.message; renderTop(); return; }
  S.error = ""; renderPicker(); renderTop();
}
function renderPicker() {
  const box = clear($("picker")), here = S.here;
  box.hidden = !S.pickerOpen;
  if (!S.pickerOpen || !here) return;
  const input = h("input", { type: "text", id: "path", spellcheck: "false", autocomplete: "off", "aria-label": "folder", value: here.path });
  const list = h("ul");
  if (!here.entries.length) list.append(h("li", { class: "none", text: t("noFolders") }));
  for (const e of here.entries) {
    const name = h("button", { type: "button", class: "name", text: e.name });
    const li = h("li", null, name);
    if (e.is_cut) {
      name.addEventListener("click", () => openCut(e.path));
      li.append(h("span", { class: "tag-cut", text: t("cutTag") }), h("button", { type: "button", text: t("checkBtn"), onclick: () => openCut(e.path) }));
    } else name.addEventListener("click", () => browse(e.path));
    list.append(li);
  }
  const form = h("form", { class: "pathrow", onsubmit: (ev) => { ev.preventDefault(); browse(input.value.trim()); } }, input, h("button", { type: "submit", text: t("go") }));
  box.append(h("h2", { text: t("pickTitle") }), form, h("p", { class: "here", text: t("here", { p: here.path }) }),
    h("div", { class: "row" },
      h("button", { type: "button", text: t("up"), disabled: !here.parent, onclick: () => here.parent && browse(here.parent) }),
      here.is_cut ? h("button", { type: "button", class: "primary", text: t("checkHere"), onclick: () => openCut(here.path) }) : null,
      h("button", { type: "button", text: t("close"), onclick: () => { S.pickerOpen = false; renderPicker(); } })),
    list);
}

/* ---------------------------------------------------------------- dropping and choosing a folder */
async function collectEntries(entries) {
  const out = [];
  async function walk(entry, prefix) {
    if (entry.name.startsWith(".")) return;
    if (entry.isFile) {
      const file = await new Promise((res, rej) => entry.file(res, rej));
      out.push({ file, path: prefix + entry.name });
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      for (;;) {
        const batch = await new Promise((res, rej) => reader.readEntries(res, rej));
        if (!batch.length) break;
        for (const e of batch) await walk(e, prefix + entry.name + "/");
      }
    }
  }
  for (const e of entries) await walk(e, "");
  return out;
}
async function uploadAndOpen(files) {
  if (!files.length) { S.error = t("noFiles"); renderTop(); return; }
  S.introOpen = false; S.pickerOpen = false; S.error = ""; renderAll();
  const total = files.reduce((a, f) => a + f.file.size, 0) || 1;
  let sent = 0, done = 0, failed = null;
  showProgress(t("upTitle"), t("upDetail", { d: 0, n: files.length }), 0);
  try {
    const { id } = await api("POST", "/api/upload-start", {});
    let next = 0;
    const worker = async () => {
      while (next < files.length && !failed) {
        const f = files[next++];
        const r = await fetch("/api/upload/" + id + "?path=" + encodeURIComponent(f.path), { method: "PUT", headers: { "X-AnimeCheck-Token": TOKEN, "Content-Type": "application/octet-stream" }, body: f.file });
        if (!r.ok) { let d = null; try { d = await r.json(); } catch (e) { /* not JSON */ } failed = new Error((d && d.detail) || r.statusText); return; }
        sent += f.file.size; done++;
        showProgress(t("upTitle"), t("upDetail", { d: done, n: files.length }), sent / total);
      }
    };
    await Promise.all([worker(), worker(), worker(), worker()]);
    if (failed) throw failed;
    showProgress(t("upDone"), "", null);
    const fin = await api("POST", "/api/upload-finish", { id });
    hideProgress();
    await openCut(fin.path);
  } catch (e) { hideProgress(); S.error = e.message; S.introOpen = !S.cut; renderAll(); }
}
async function handleDrop(dt) {
  const entries = [];
  for (const item of dt.items || []) { const e = item.webkitGetAsEntry && item.webkitGetAsEntry(); if (e) entries.push(e); }
  uploadAndOpen(entries.length ? await collectEntries(entries) : [...(dt.files || [])].map((f) => ({ file: f, path: f.name })));
}
let dragDepth = 0;
function hasFiles(ev) { return ev.dataTransfer && [...(ev.dataTransfer.types || [])].includes("Files"); }
window.addEventListener("dragenter", (ev) => { if (!hasFiles(ev)) return; ev.preventDefault(); dragDepth++; $("veil").textContent = t("dropVeil"); $("veil").hidden = false; });
window.addEventListener("dragover", (ev) => { if (hasFiles(ev)) ev.preventDefault(); });
window.addEventListener("dragleave", (ev) => { if (!hasFiles(ev)) return; dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) $("veil").hidden = true; });
window.addEventListener("drop", (ev) => { if (!hasFiles(ev)) return; ev.preventDefault(); dragDepth = 0; $("veil").hidden = true; handleDrop(ev.dataTransfer); });
$("pickfolder").addEventListener("change", (ev) => {
  const files = [...ev.target.files].filter((f) => !f.webkitRelativePath.split("/").some((p) => p.startsWith("."))).map((f) => ({ file: f, path: f.webkitRelativePath || f.name }));
  ev.target.value = "";
  uploadAndOpen(files);
});

/* ---------------------------------------------------------------- opening and checking a cut */
async function openCut(path) {
  stopTimer(); S.playing = false; S.loading = false;
  S.pickerOpen = false; S.introOpen = false; S.path = path; S.fixed = null; S.busy = "checking"; S.error = ""; renderAll();
  showProgress(t("checking"), "", null);
  try {
    const d = await api("POST", "/api/check", { path });
    imgCache.clear(); thumbs.clear(); thumbQueue = [];
    S.cut = d; S.flags = d.flags; S.html = d.html; S.summary = d.summary; S.frame = d.frames[0] || 1; S.sel = -1; S.showLow = false;
    S.busy = ""; hideProgress();
    buildStrip(); renderAll(); buildTimeline();
    // open on the first problem that has a box to look at, else the first one: the viewer is never empty when there is something to show
    let first = S.flags.findIndex((f) => !f.low && f.bbox && f.frames.length);
    if (first < 0) first = S.flags.findIndex((f) => !f.low);
    if (first >= 0) selectFlag(first); else showFrame(S.frame);
  } catch (e) { S.busy = ""; hideProgress(); S.cut = null; S.flags = []; S.html = null; S.summary = null; S.error = e.message; S.introOpen = true; renderAll(); }
}

/* ---------------------------------------------------------------- top bar, banner and language */
function renderTop() {
  $("open").textContent = t("open"); $("check").textContent = t("check"); $("fix").textContent = t("fix");
  $("report").textContent = t("report"); $("lang").textContent = t("lang"); $("save").textContent = t("save"); $("mclose").textContent = t("close"); $("guide").textContent = t("guide"); $("settingsbtn").textContent = t("settingsBtn"); $("helpbtn").title = t("helpTitle"); $("helpbtn").setAttribute("aria-label", t("helpTitle"));
  $("demoalt").hidden = !(DEMO && DEMO_ALT && S.cut); $("demoalt").textContent = t(S.path === DEMO ? "demoPass" : "demoFlagged"); $("demoalt").disabled = !!S.busy;
  $("check").hidden = !S.cut; $("fix").hidden = !S.cut; $("report").hidden = !S.cut; $("guide").hidden = !(DEMO && S.cut);
  $("check").disabled = !S.path || !!S.busy; $("fix").disabled = !S.cut || !!S.busy; $("report").disabled = !S.html;
  $("cutname").textContent = S.cut ? S.cut.cut_name : "";
  const el = $("summary"); el.className = "summary" + (S.error ? " error" : "");
  el.textContent = S.error || "";
  document.documentElement.lang = lang;
}
function renderBanner() {
  const b = clear($("banner"));
  if (!S.cut || !S.summary || S.busy) { b.hidden = true; return; }
  const sm = S.summary, ok = sm.total === 0;
  b.hidden = false; b.className = "banner " + (ok ? "pass" : "fail");
  b.append(h("div", { class: "stamp", "aria-hidden": "true", text: ok ? "✓" : "!" }),
    h("div", { class: "verdict", text: ok ? t("pass") : t("fail", { n: sm.total }) }),
    h("div", { class: "sub" }, h("b", { text: t("bannerSub", { t: S.cut.frames.length, s: sm.seconds }) }),
      h("span", { text: (ok ? t("passSub") : t("failSub")) + (sm.low_confidence ? "  " + t("lowconf", { n: sm.low_confidence }) : "") })));
  if (!ok) {
    const chips = h("div", { class: "chips" });
    for (const [sev, key] of [["high", "chipHigh"], ["medium", "chipMedium"], ["low", "chipLow"]]) if (sm[sev]) chips.append(h("span", { class: "chip " + sev, text: t(key, { n: sm[sev] }) }));
    b.append(chips);
  }
}
function setLang(next) {
  lang = next;
  try { localStorage.setItem("passato-lang", lang); } catch (e) { /* storage may be blocked */ }
  renderAll(); buildTimeline();
  if (S.tour >= 0) renderTour();
}

/* ---------------------------------------------------------------- problems */
function frameLabel(f) {
  if (!f.frames.length) return t("frameNone");
  return t("frameShort", { n: f.frames.length > 1 ? f.frames[0] + "–" + f.frames[f.frames.length - 1] : f.frames[0] });
}
function whereText(f) {
  const parts = [t("layerWord", { l: f.layer }), t("drawingWord", { d: f.drawing })];
  if (f.frames.length) parts.push(t(f.frames.length > 1 ? "framesWord" : "frameWord", { n: f.frames.length > 1 ? f.frames[0] + "–" + f.frames[f.frames.length - 1] : f.frames[0] }));
  let pos = "";
  if (f.bbox && S.cut) {
    const cx = (f.bbox[0] + f.bbox[2] / 2) / S.cut.width, cy = (f.bbox[1] + f.bbox[3] / 2) / S.cut.height;
    const col = cx < 0.34 ? 0 : cx < 0.66 ? 1 : 2, row = cy < 0.34 ? 0 : cy < 0.66 ? 1 : 2;
    if (lang === "ja") {
      const v = ["上", "中央", "下"][row], hz = ["左", "中央", "右"][col];
      pos = v === "中央" && hz === "中央" ? "画面の中央" : v === "中央" ? "画面の" + hz + "寄り" : hz === "中央" ? "画面の" + v + "寄り" : "画面の" + hz + v;
    } else if (lang === "zh") {
      const v = ["上方", "中间", "下方"][row], hz = ["左", "中", "右"][col];
      pos = row === 1 && col === 1 ? "画面正中" : row === 1 ? "画面" + hz + "侧" : col === 1 ? "画面" + v : "画面" + hz + v;
    } else {
      const v = ["upper", "middle", "lower"][row], hz = ["left", "centre", "right"][col];
      pos = v === "middle" && hz === "centre" ? "centre of the frame" : v === "middle" ? hz + " of the frame" : hz === "centre" ? v + " part of the frame" : v + " " + hz + " of the frame";
    }
  } else pos = t("wholeDrawing");
  parts.push(pos);
  return parts.join(" · ");
}
function sureNode(f) {
  const pct = Math.round(f.confidence * 100), on = Math.max(1, Math.min(4, Math.round(f.confidence * 4)));
  const meter = h("span", { class: "meter", "aria-hidden": "true" });
  for (let i = 0; i < 4; i++) meter.append(h("i", { class: i < on ? "on" : "" }));
  return h("span", { class: "sure" }, meter, h("span", { text: t(f.confidence >= 0.9 ? "sureHigh" : f.confidence >= 0.75 ? "sureMid" : "sureLow") + "（" + pct + "%）" }));
}
function renderFlags() {
  const list = clear($("flist")), shown = S.flags.filter((f) => !f.low), low = S.flags.filter((f) => f.low);
  $("ftitle").textContent = t("flags");
  $("fcount").textContent = S.cut ? t("flagCount", { n: shown.length }) : "";
  const hint = clear($("hint")); hint.title = t("hintPlain");
  for (const part of t("hint").split(/(<kbd>.*?<\/kbd>)/)) {
    const m = part.match(/^<kbd>(.*)<\/kbd>$/);
    hint.append(m ? h("kbd", { text: m[1] }) : document.createTextNode(part));
  }
  if (!S.cut) return;
  if (!shown.length) list.append(h("div", { class: "fnone" }, h("h3", { text: t("noflags") }), h("div", { text: t("noflagsBody") })));
  for (const sev of SEVERITIES) {
    const items = shown.filter((f) => f.severity === sev);
    if (!items.length) continue;
    const grp = h("section", { class: "grp " + sev }, h("h3", null, h("span", { class: "t", text: t(sev) }), h("small", { text: String(items.length) })));
    for (const f of items) grp.append(flagRow(f));
    list.append(grp);
  }
  if (low.length) {
    const box = h("details", { class: "lowbox" }, h("summary", { text: t("lowbox", { n: low.length }) }));
    box.open = S.showLow;
    box.addEventListener("toggle", () => { S.showLow = box.open; });
    const grp = h("section", { class: "grp low" });
    for (const f of low) grp.append(flagRow(f));
    box.append(grp); list.append(box);
  }
  if (S.cut.skipped_layers && S.cut.skipped_layers.length) {  // nothing is silently ignored: say which layers were not checked, and why
    const box = h("section", { class: "skipbox" }, h("h3", { text: t("skipped") }));
    for (const s of S.cut.skipped_layers) {
      box.append(h("div", { class: "s" }, h("b", { text: (s.layer ? s.layer + " · " : "") + s.name }), h("span", { class: "why", text: lang === "ja" ? s.reason_ja : s.reason_en })));
    }
    list.append(box);
  }
  const cur = list.querySelector(".f.sel"); if (cur) cur.scrollIntoView({ block: "nearest" });
}
function flagRow(f) {
  const idx = S.flags.indexOf(f), sel = idx === S.sel, code = CODES[lang][f.code] || { what: "", todo: "" };
  const msg = lang === "ja" ? f.message_ja : lang === "zh" ? (f.message_zh || f.message_en) : f.message_en;
  const btn = (verdict, bad) => {
    const on = f.verdict === verdict;
    const b = h("button", { type: "button", class: (on ? "on" : "") + (on && bad ? " bad" : ""), "aria-pressed": String(on),
      title: verdict === "correct" ? "Correct" : "False alarm", onclick: (ev) => { ev.stopPropagation(); setVerdict(f, on ? null : verdict); } }, verdict === "correct" ? lx("正しい", "正しい", "属实") : lx("誤検出", "誤検出", "误报"));
    if (lang === "en") b.append(h("span", { class: "sub", text: verdict === "correct" ? T.en.correct : T.en.falseAlarm }));
    return b;
  };
  const row = h("div", { class: "f" + (sel ? " sel" : ""), "data-i": String(idx), tabindex: "-1", onclick: () => selectFlag(idx) },
    h("div", { class: "l1" }, h("span", { class: "num " + f.severity, text: String(idx + 1) }), h("span", { class: "ja", text: nameOf(f) }), h("span", { class: "en", text: altNameOf(f) }), h("span", { class: "fr", text: frameLabel(f) })));
  if (!sel) { row.append(h("div", { class: "brief", text: whereText(f) })); return row; }
  row.append(h("dl", { class: "detail" },
    h("dt", { text: t("lblWhat") }), h("dd", null, code.what, h("span", { class: "tech", text: msg })),
    h("dt", { text: t("lblWhere") }), h("dd", { text: whereText(f) }),
    h("dt", { text: t("lblSure") }), h("dd", null, sureNode(f)),
    h("dt", { text: t("lblTodo") }), h("dd", { text: code.todo })),
  h("div", { class: "fb" }, h("span", { class: "q", text: t("askVerdict") }), btn("correct", false), btn("false_alarm", true)));
  return row;
}
async function setVerdict(f, verdict) {
  try {
    await api("POST", "/api/feedback", { path: S.path, verdict, code: f.code, layer: f.layer, drawing: f.drawing, bbox: f.bbox, confidence: f.confidence });
    f.verdict = verdict; renderFlags();
  } catch (e) { S.error = e.message; renderTop(); }
}
function selectFlag(i) {
  if (i < 0 || i >= S.flags.length) return;
  S.sel = i;
  const f = S.flags[i];
  if (f.low && !S.showLow) S.showLow = true;
  renderFlags();
  if (f.low) { const d = document.querySelector("details.lowbox"); if (d) d.open = true; }
  const n = f.frames.length && !f.frames.includes(S.frame) ? f.frames[0] : S.frame;
  showFrame(n, true);
}
function stepFlag(d) {
  const ok = S.flags.map((f, i) => i).filter((i) => !S.flags[i].low || S.showLow);
  if (!ok.length) return;
  const at = ok.indexOf(S.sel);
  selectFlag(ok[at < 0 ? (d > 0 ? 0 : ok.length - 1) : Math.min(ok.length - 1, Math.max(0, at + d))]);
}

/* ---------------------------------------------------------------- viewer */
function frameKey(path, n, size) { return path + "|" + n + "|" + size; }
async function frameImage(path, n, size) {
  const key = frameKey(path, n, size);
  if (imgCache.has(key)) { const v = imgCache.get(key); imgCache.delete(key); imgCache.set(key, v); return v; }
  const d = await api("POST", "/api/frame", { path, frame: n, size });
  imgCache.set(key, d); while (imgCache.size > 160) imgCache.delete(imgCache.keys().next().value);
  return d;
}
function fitCanvas() {
  if (!S.cut) return;
  const wrap = $("wrap"), r = S.cut.width / S.cut.height;
  const aw = wrap.clientWidth - 32, ah = wrap.clientHeight - 32;
  if (aw <= 0 || ah <= 0) return;
  const w = Math.min(aw, ah * r), c = $("canvas");
  c.style.width = Math.floor(w) + "px"; c.style.height = Math.floor(w / r) + "px";
}
async function showFrame(n, pulse, size) {
  S.frame = n; const mine = ++frameToken;
  size = size || "full";
  renderVbar(); markStrip(); markPlayhead();
  if (!S.cut) return;
  const fixedHere = S.fixed && S.fixed.frames.includes(n);
  try {
    const main = await frameImage(S.path, n, size);
    let after = null;
    if (fixedHere) after = await frameImage(S.fixed.out, n, "full");
    if (mine !== frameToken) return;
    $("canvas").hidden = false; $("empty").hidden = true; fitCanvas();
    const img = $("frameimg"); img.src = main.image; img.alt = t("frame", { n, t: S.cut.frames.length });
    renderBoxes(!(fixedHere && S.compare), pulse);
    renderCompare(after ? { before: main.image, after: after.image } : null);
    await renderOnion(n, mine);
    if (S.tour >= 0) positionTour();
  } catch (e) { if (mine === frameToken) { S.error = e.message; renderTop(); } }
}
function renderVbar() {
  $("vtitle").textContent = S.cut ? t("frame", { n: S.frame, t: S.cut.frames.length }) : "";
  const f = S.sel >= 0 ? S.flags[S.sel] : null;
  $("vmeta").textContent = f ? "#" + (S.sel + 1) + "  " + (nameOf(f)) + "  ·  " + t("drawing", { layer: f.layer, d: f.drawing }) : "";
  const fixedHere = S.fixed && S.fixed.frames.includes(S.frame);
  const b = $("cmpbtn"); b.hidden = !fixedHere; b.textContent = S.compare ? t("hideCompare") : t("compare");
}
function renderBoxes(visible, pulse) {
  const box = clear($("boxes"));
  if (!visible || !S.cut) return;
  S.flags.forEach((f, i) => {
    if (!f.bbox || !f.frames.includes(S.frame) || (f.low && i !== S.sel)) return;
    const [x, y, w, hh] = f.bbox, W = S.cut.width, H = S.cut.height;
    const e = h("div", { class: "box " + f.severity + (i === S.sel ? " sel" : ""), title: (nameOf(f)), onclick: () => selectFlag(i) },
      h("span", { class: "badge " + f.severity + (y / H < 0.06 ? " below" : ""), text: String(i + 1) }));
    e.style.left = (x / W * 100) + "%"; e.style.top = (y / H * 100) + "%";
    e.style.width = Math.max(w / W * 100, .6) + "%"; e.style.height = Math.max(hh / H * 100, .9) + "%";
    box.append(e);
    if (i === S.sel && pulse) { void e.offsetWidth; e.classList.add("pulse"); }
  });
}
function renderCompare(pair) {
  const c = clear($("cmp"));
  c.hidden = !(pair && S.compare);
  if (c.hidden) return;
  const before = h("img", { class: "before", alt: t("before") }), after = h("img", { class: "after", alt: t("after") });
  before.src = pair.before; after.src = pair.after;
  const range = h("input", { type: "range", min: "0", max: "100", value: "50", "aria-label": t("slider") });
  range.addEventListener("input", () => c.style.setProperty("--x", range.value + "%"));
  c.style.setProperty("--x", "50%");
  c.append(after, before, h("div", { class: "handle" }), h("span", { class: "tag l", text: t("before") }), h("span", { class: "tag r", text: t("after") }), range);
}
function renderEmpty() {
  const e = clear($("empty"));
  e.hidden = !!S.cut;
  if (!S.cut) { e.append(h("h2", { text: t("emptyTitle") }), h("div", { text: t("emptyBody") })); $("canvas").hidden = true; }
}

/* ---------------------------------------------------------------- flipbook player */
const SPEEDS = [8, 12, 24];
let playTimer = null;
function frameIdx(n) { return S.cut ? S.cut.frames.indexOf(n) : -1; }
function otherFrame(n, dir) {  // the nearest frame before / after n that shows a different picture (a hold repeats the same drawings)
  const keys = (S.cut && S.cut.frame_keys) || [], i = frameIdx(n);
  for (let j = i + dir; j >= 0 && j < S.cut.frames.length; j += dir) if (keys[j] !== keys[i]) return S.cut.frames[j];
  return null;
}
const tintCache = new Map();
function tint(dataUri, rgb) {  // the drawing's dark pixels in one colour, its white paper transparent (so it can lie over the current frame)
  const key = rgb.join(",") + dataUri.length + dataUri.slice(-40);
  if (tintCache.has(key)) return Promise.resolve(tintCache.get(key));
  return new Promise((res, rej) => {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement("canvas"); c.width = im.naturalWidth; c.height = im.naturalHeight;
      const g = c.getContext("2d"); g.drawImage(im, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height), px = d.data;
      for (let i = 0; i < px.length; i += 4) {
        const ink = 1 - Math.min(px[i], px[i + 1], px[i + 2]) / 255;  // 0 on white paper, up to 1 on dark line or paint
        px[i] = rgb[0]; px[i + 1] = rgb[1]; px[i + 2] = rgb[2]; px[i + 3] = Math.round(Math.min(1, ink * 1.4) * 110);
      }
      g.putImageData(d, 0, 0);
      const out = c.toDataURL("image/png");
      tintCache.set(key, out); if (tintCache.size > 40) tintCache.delete(tintCache.keys().next().value);
      res(out);
    };
    im.onerror = rej; im.src = dataUri;
  });
}
async function renderOnion(n, mine) {
  const p = $("oprev"), q = $("onext");
  p.hidden = true; q.hidden = true;
  if (!S.onion || S.playing || !S.cut || (S.fixed && S.fixed.frames.includes(n) && S.compare)) return;
  const a = otherFrame(n, -1), b = otherFrame(n, 1);
  try {
    if (a != null) { const d = await frameImage(S.path, a, "play"); const src = await tint(d.image, [217, 56, 30]); if (mine !== frameToken) return; p.src = src; p.hidden = false; }
    if (b != null) { const d = await frameImage(S.path, b, "play"); const src = await tint(d.image, [48, 96, 190]); if (mine !== frameToken) return; q.src = src; q.hidden = false; }
  } catch (e) { /* the onion layers are a convenience: the frame itself is already shown */ }
}
async function prefetchPlay() {
  const frames = S.cut.frames, path = S.path;
  let next = 0, done = 0;
  const worker = async () => {
    while (next < frames.length && path === S.path) {
      const n = frames[next++];
      try { await frameImage(path, n, "play"); } catch (e) { /* a frame that cannot be drawn is skipped when it comes up */ }
      done++; S.loadedFrames = done; renderPlayer();
    }
  };
  await Promise.all([worker(), worker(), worker(), worker()]);
}
function startTimer() {
  if (playTimer) clearInterval(playTimer);
  playTimer = setInterval(() => {
    if (!S.cut) return;
    const i = frameIdx(S.frame), next = S.cut.frames[(i + 1) % S.cut.frames.length];
    showFrame(next, false, "play");
  }, 1000 / S.fps);
}
function stopTimer() { if (playTimer) { clearInterval(playTimer); playTimer = null; } }
async function setPlaying(on) {
  if (!S.cut || !S.cut.frames.length || on === S.playing) return;
  if (!on) { stopTimer(); S.playing = false; S.loading = false; renderPlayer(); showFrame(S.frame); return; }
  S.playing = true; S.loading = true; S.loadedFrames = 0; S.sel = -1; renderFlags(); renderPlayer();
  $("oprev").hidden = true; $("onext").hidden = true;
  await prefetchPlay();
  if (!S.playing) return;
  S.loading = false; renderPlayer(); startTimer();
}
function pausePlayback() { if (S.playing) { stopTimer(); S.playing = false; S.loading = false; renderPlayer(); } }
function stepFrame(d) {
  if (!S.cut) return;
  pausePlayback();
  const i = frameIdx(S.frame), j = Math.min(S.cut.frames.length - 1, Math.max(0, i + d));
  S.sel = -1; renderFlags(); showFrame(S.cut.frames[j]);
}
function jumpToProblem(n) {  // a timeline marker: go to that frame and open its most serious problem
  pausePlayback();
  let best = -1;
  S.flags.forEach((f, idx) => { if (!f.low && f.frames.includes(n) && (best < 0 || SEV_RANK[f.severity] < SEV_RANK[S.flags[best].severity])) best = idx; });
  S.frame = n;
  if (best >= 0) selectFlag(best); else showFrame(n);
}
function setSpeed(fps) { S.fps = fps; if (playTimer) startTimer(); renderPlayer(); }
function tlPos(i) { const N = S.cut.frames.length; return N === 1 ? 50 : (i + 0.5) / N * 100; }
function buildTimeline() {
  const tl = clear($("tl"));
  if (!S.cut || !S.cut.frames.length) return;
  tl.setAttribute("aria-label", t("tlLabel"));
  const frames = S.cut.frames, N = frames.length, keys = S.cut.frame_keys || [];
  tl.append(h("div", { class: "rail" }));
  frames.forEach((n, i) => {
    const tk = h("div", { class: "tick" + (i > 0 && keys[i] === keys[i - 1] ? " hold" : "") }); tk.style.left = tlPos(i) + "%"; tl.append(tk);
    const step = N <= 24 ? 4 : N <= 48 ? 6 : 12;
    if (i === 0 || n % step === 0) { const lab = h("div", { class: "num", text: String(n) }); lab.style.left = tlPos(i) + "%"; tl.append(lab); }
  });
  const byFrame = new Map();
  S.flags.forEach((f, idx) => {
    if (f.low) return;
    for (const n of f.frames) {
      const e = byFrame.get(n) || { sev: "low", count: 0 };
      e.count++; if (SEV_RANK[f.severity] < SEV_RANK[e.sev]) e.sev = f.severity;
      byFrame.set(n, e);
    }
  });
  for (const [n, e] of byFrame) {
    const i = frameIdx(n); if (i < 0) continue;
    const b = h("button", { type: "button", class: "mk " + e.sev, "data-n": String(n), title: t("tlFrame", { n, c: e.count }), "aria-label": t("tlFrame", { n, c: e.count }),
      onclick: (ev) => { ev.stopPropagation(); jumpToProblem(n); } }, e.count > 1 ? h("span", { class: "n", text: String(e.count) }) : null);
    b.style.left = tlPos(i) + "%"; tl.append(b);
  }
  tl.append(h("div", { class: "head", id: "head" }));
  markPlayhead();
}
function markPlayhead() {
  const head = $("head"); if (!head || !S.cut) return;
  const i = frameIdx(S.frame); if (i < 0) return;
  head.style.left = tlPos(i) + "%";
  for (const m of $("tl").querySelectorAll(".mk")) m.classList.toggle("on", m.dataset.n === String(S.frame));
  $("tl").setAttribute("aria-valuenow", String(S.frame)); $("tl").setAttribute("aria-valuemin", String(S.cut.frames[0])); $("tl").setAttribute("aria-valuemax", String(S.cut.frames[S.cut.frames.length - 1]));
}
function scrub(ev) {
  if (!S.cut) return;
  const r = $("tl").getBoundingClientRect(), N = S.cut.frames.length;
  const i = Math.min(N - 1, Math.max(0, Math.floor((ev.clientX - r.left) / r.width * N)));
  if (S.cut.frames[i] !== S.frame) { pausePlayback(); S.sel = -1; renderFlags(); showFrame(S.cut.frames[i]); }
}
function renderPlayer() {
  $("player").hidden = !S.cut;
  if (!S.cut) return;
  $("pprev").textContent = "◀"; $("pprev").title = t("framePrev"); $("pprev").setAttribute("aria-label", t("framePrev"));
  $("pnext").textContent = "▶|"; $("pnext").title = t("frameNext"); $("pnext").setAttribute("aria-label", t("frameNext"));
  const play = $("pplay");
  play.textContent = S.loading ? t("loadingFrames", { d: S.loadedFrames, n: S.cut.frames.length }) : S.playing ? t("pause") : t("play");
  $("speedlbl").textContent = t("speed");
  const seg = clear($("speeds"));
  for (const f of SPEEDS) seg.append(h("button", { type: "button", class: f === S.fps ? "on" : "", "aria-pressed": String(f === S.fps), title: t("fpsUnit", { n: f }), text: String(f), onclick: () => setSpeed(f) }));
  const on = $("ponion"); on.textContent = t("onion"); on.title = t("onionTip"); on.className = S.onion ? "on" : ""; on.setAttribute("aria-pressed", String(S.onion));
}

/* ---------------------------------------------------------------- filmstrip */
function buildStrip() {
  const strip = clear($("strip"));
  if (!S.cut) return;
  if (!S.cut.frames.length) { strip.append(h("div", { class: "nostrip", text: t("noFrames") })); return; }
  const flagged = new Set();
  for (const f of S.flags) if (!f.low) for (const n of f.frames) flagged.add(n);
  for (const n of S.cut.frames) {
    const th = h("div", { class: "th" });
    const cell = h("button", { type: "button", class: "cell", "data-n": String(n), "aria-label": t("frame", { n, t: S.cut.frames.length }), onclick: () => { S.sel = -1; renderFlags(); showFrame(n); } },
      th, h("div", { class: "n", text: String(n) }));
    if (flagged.has(n)) cell.append(h("span", { class: "dot", title: "!" }));
    strip.append(cell); thumbQueue.push(n);
  }
  pumpThumbs(); markStrip();
}
function pumpThumbs() {
  while (thumbActive < 3 && thumbQueue.length) {
    const n = thumbQueue.shift(), path = S.path;
    thumbActive++;
    api("POST", "/api/frame", { path, frame: n, size: "thumb" }).then((d) => {
      if (path !== S.path) return;
      const cell = $("strip").querySelector('[data-n="' + n + '"] .th');
      if (cell) { const im = h("img", { alt: "" }); im.src = d.image; clear(cell).append(im); }
    }).catch(() => {}).finally(() => { thumbActive--; pumpThumbs(); });
  }
}
function markStrip() {
  for (const c of $("strip").querySelectorAll(".cell")) c.classList.toggle("cur", c.dataset.n === String(S.frame));
  const cur = $("strip").querySelector(".cell.cur"); if (cur) cur.scrollIntoView({ block: "nearest", inline: "center" });
}

/* ---------------------------------------------------------------- fix, report */
async function runFix() {
  if (!S.cut) return;
  S.busy = "fixing"; S.error = ""; renderTop(); showProgress(t("fixing"), "", null);
  try {
    const d = await api("POST", "/api/fix", { path: S.path });
    S.fixed = { out: d.out, frames: d.fixed_frames || [], fixes: d.fixes, unfixed: d.unfixed, list: d.fixed || [] };
    S.compare = true; S.busy = ""; hideProgress(); renderAll();
    const first = S.fixed.frames[0];
    if (first) { S.sel = -1; renderFlags(); showFrame(first); }
  } catch (e) { S.busy = ""; hideProgress(); S.error = e.message; renderAll(); }
}
async function undoFix(id) {
  if (!S.fixed || S.busy) return;
  S.busy = "fixing"; S.error = ""; renderTop(); showProgress(t("fixing"), "", null);
  try {
    const d = await api("POST", "/api/undo-fix", { path: S.fixed.out, fix: id });
    S.fixed = { out: d.out, frames: d.fixed_frames || [], fixes: d.fixes, unfixed: d.unfixed, list: d.fixed || [], note: t("undone", { out: d.out }) };
    S.busy = ""; hideProgress(); renderAll(); showFrame(S.frame);
  } catch (e) { S.busy = ""; hideProgress(); S.error = e.message; renderAll(); }
}
function renderFix() {
  const box = clear($("fixbox"));
  box.hidden = !S.fixed;
  if (!S.fixed) return;
  box.append(h("p", { text: t("fixedDone", { f: S.fixed.fixes, u: S.fixed.unfixed }) }), h("p", { text: t("fixedTo", { out: S.fixed.out.split(/[\\/]/).pop() }) }));
  if (S.fixed.note) box.append(h("p", { text: S.fixed.note }));
  const ul = h("ul", { class: "fixlist" });
  for (const x of S.fixed.list || []) {
    const li = h("li", {}, h("span", { class: "what", text: (nameOf(x)) + " · " + x.layer + "_" + x.drawing }));
    if (x.undoable) li.append(h("button", { type: "button", class: "undo", text: t("undo"), onclick: () => undoFix(x.id) }));
    ul.append(li);
  }
  box.append(ul, h("button", { type: "button", text: t("checkFixed"), onclick: () => openCut(S.fixed.out) }));
}
function saveReport() {
  if (!S.html) return;
  const url = URL.createObjectURL(new Blob([S.html], { type: "text/html" }));
  const a = h("a", { download: "report_" + (S.cut ? S.cut.cut_id : "cut") + ".html" }); a.href = url;
  document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
}
function openReport() { if (!S.html) return; $("mtitle").textContent = t("reportTitle"); $("rframe").srcdoc = S.html; $("modal").classList.add("open"); }
function closeReport() { $("modal").classList.remove("open"); $("rframe").srcdoc = ""; }

/* ---------------------------------------------------------------- guided walkthrough */
async function startDemo() {
  S.introOpen = false; renderAll();
  if (!S.cut || S.path !== DEMO) await openCut(DEMO);
  startTour();
}
function tourSteps() { return TOUR.filter((s) => { const el = document.querySelector(s.sel); return el && !el.hidden && el.getBoundingClientRect().width > 0; }); }
function startTour() { S.tour = 0; renderTour(); }
function endTour() { S.tour = -1; $("tour").hidden = true; }
function renderTour() {
  const steps = tourSteps();
  if (S.tour < 0 || !steps.length) { endTour(); return; }
  if (S.tour >= steps.length) { endTour(); return; }
  $("tour").hidden = false;
  const step = steps[S.tour], last = S.tour === steps.length - 1;
  const tip = clear($("tip"));
  tip.append(h("div", { class: "st", text: t("tourStep", { n: S.tour + 1, t: steps.length }) }), h("h3", { text: t("t" + step.n + "h") }),
    h("p", { text: t("t" + step.n) + (last ? " " + t("tFinal") : "") }),
    h("div", { class: "row" },
      h("button", { type: "button", id: "tourback", text: t("back"), disabled: S.tour === 0, onclick: () => { S.tour--; renderTour(); } }),
      h("button", { type: "button", id: "tournext", class: "primary", text: last ? t("done") : t("next"), onclick: () => { if (last) endTour(); else { S.tour++; renderTour(); } } }),
      h("button", { type: "button", id: "tourskip", class: "linkbtn sp", text: t("skip"), onclick: endTour })));
  positionTour();
}
function positionTour() {
  const steps = tourSteps();
  if (S.tour < 0 || S.tour >= steps.length) return;
  const step = steps[S.tour], el = document.querySelector(step.sel), r = el.getBoundingClientRect(), pad = 4;
  const hole = $("hole");
  hole.style.left = (r.left - pad) + "px"; hole.style.top = (r.top - pad) + "px"; hole.style.width = (r.width + 2 * pad) + "px"; hole.style.height = (r.height + 2 * pad) + "px";
  const tip = $("tip"), tw = 340, th = tip.offsetHeight, vw = window.innerWidth, vh = window.innerHeight, gap = 16;
  let left, top;
  for (const place of step.order.concat(["below", "above", "inside"])) {
    if (place === "below" && r.bottom + gap + th < vh - 8) { top = r.bottom + gap; left = Math.min(Math.max(8, r.left), vw - tw - 8); break; }
    if (place === "above" && r.top - gap - th > 8) { top = r.top - gap - th; left = Math.min(Math.max(8, r.left), vw - tw - 8); break; }
    if (place === "left" && r.left - gap - tw > 8) { left = r.left - gap - tw; top = Math.min(Math.max(8, r.top + 8), vh - th - 8); break; }
    if (place === "inside") { left = Math.min(Math.max(8, r.left + 24), vw - tw - 8); top = Math.min(Math.max(8, r.bottom - th - 24), vh - th - 8); break; }
  }
  tip.style.left = left + "px"; tip.style.top = top + "px";
}

/* ---------------------------------------------------------------- keys and wiring */
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    if (S.setOpen) { closeSettings(); return; }
    if (S.helpOpen) { toggleHelp(false); return; }
    if (S.tour >= 0) { endTour(); return; }
    if (S.pickerOpen) { S.pickerOpen = false; renderPicker(); return; }
    closeReport(); if (S.cut && S.introOpen) { S.introOpen = false; renderAll(); } return;
  }
  const tag = ev.target && ev.target.tagName;
  if (S.tour >= 0 && (ev.key === "ArrowRight" || ev.key === "ArrowLeft")) { ev.preventDefault(); $(ev.key === "ArrowRight" ? "tournext" : "tourback").click(); return; }
  if (tag !== "INPUT" && tag !== "TEXTAREA" && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {  // the letter shortcuts
    const k = ev.key.length === 1 ? ev.key.toLowerCase() : ev.key;
    if (k === "?") { ev.preventDefault(); toggleHelp(); return; }
    if (!S.setOpen && !S.helpOpen && !S.pickerOpen && S.tour < 0 && !$("modal").classList.contains("open")) {
      if (k === "o") { S.introOpen = true; renderIntro(); loadRecent(); return; }
      if (k === "s") { openSettings(); return; }
      if (k === "l") { setLang(nextLang()); return; }
      if (S.cut && !S.introOpen && tag !== "BUTTON") {
        if (k === "c" && S.path && !S.busy) { openCut(S.path); return; }
        if (k === "f" && !S.busy) { runFix(); return; }
        if (k === "r" && S.html) { openReport(); return; }
        if (k === "j" || k === "k") { pausePlayback(); stepFlag(k === "j" ? 1 : -1); return; }
        if (k === "1" || k === "2") { const f = S.flags[S.sel]; if (f) { const v = k === "1" ? "correct" : "false_alarm"; setVerdict(f, f.verdict === v ? null : v); } return; }
      }
    }
  }
  if (tag === "INPUT" || tag === "TEXTAREA" || ev.ctrlKey || ev.metaKey || ev.altKey || $("modal").classList.contains("open") || S.pickerOpen || S.setOpen || S.helpOpen || S.introOpen || S.tour >= 0) return;
  if (ev.key === " " && tag !== "BUTTON" && S.cut) { ev.preventDefault(); setPlaying(!S.playing); return; }
  const left = ev.key === "ArrowLeft", right = ev.key === "ArrowRight", up = ev.key === "ArrowUp", down = ev.key === "ArrowDown";
  if (!left && !right && !up && !down && ev.key !== "Home" && ev.key !== "End") return;
  ev.preventDefault();
  if (left || right) { stepFrame(right ? 1 : -1); return; }
  pausePlayback();
  if (ev.key === "Home") { const k = S.flags.findIndex((f) => !f.low); if (k >= 0) selectFlag(k); }
  else if (ev.key === "End") { for (let k = S.flags.length - 1; k >= 0; k--) if (!S.flags[k].low) { selectFlag(k); break; } }
  else stepFlag(down ? 1 : -1);
});
window.addEventListener("resize", () => { fitCanvas(); if (S.tour >= 0) positionTour(); });
$("lang").addEventListener("click", () => setLang(nextLang()));
$("open").addEventListener("click", () => { S.introOpen = true; renderIntro(); });
$("guide").addEventListener("click", startTour);
$("settingsbtn").addEventListener("click", openSettings);
$("updfile").addEventListener("change", () => { const f = $("updfile").files[0]; $("updfile").value = ""; if (f) installUpdate(f); });
$("helpbtn").addEventListener("click", () => toggleHelp(true));
$("check").addEventListener("click", () => S.path && openCut(S.path));
$("fix").addEventListener("click", runFix);
$("demoalt").addEventListener("click", () => openCut(S.path === DEMO ? DEMO_ALT : DEMO));
$("report").addEventListener("click", openReport);
$("save").addEventListener("click", saveReport);
$("mclose").addEventListener("click", closeReport);
$("pprev").addEventListener("click", () => stepFrame(-1));
$("pnext").addEventListener("click", () => stepFrame(1));
$("pplay").addEventListener("click", () => setPlaying(!S.playing));
$("ponion").addEventListener("click", () => { S.onion = !S.onion; renderPlayer(); if (S.cut) showFrame(S.frame); });
$("tl").addEventListener("pointerdown", (ev) => { if (ev.target.closest(".mk")) return; $("tl").setPointerCapture(ev.pointerId); scrub(ev); });
$("tl").addEventListener("pointermove", (ev) => { if (ev.buttons & 1 && !ev.target.closest(".mk")) scrub(ev); });
$("cmpbtn").addEventListener("click", () => { S.compare = !S.compare; showFrame(S.frame); });
$("modal").addEventListener("click", (ev) => { if (ev.target === $("modal")) closeReport(); });

function renderAll() { renderTop(); renderBanner(); renderFlags(); renderVbar(); renderEmpty(); renderFix(); renderPicker(); renderIntro(); renderProgress(); renderPlayer(); if (S.cut && !$("tl").children.length) buildTimeline(); fitCanvas(); }
renderAll();
loadRecent();
if (DEMO) {
  // The demo server (and the Passato app that started it) stops when this page is closed; a reload pings again within seconds.
  const tell = (what, keepalive) => { try { fetch("/api/" + what, { method: "POST", headers: { "X-AnimeCheck-Token": TOKEN, "Content-Type": "application/json" }, body: "{}", keepalive }).catch(() => {}); } catch (e) { /* server already gone */ } };
  window.addEventListener("pageshow", () => tell("ping", false));
  window.addEventListener("pagehide", () => tell("bye", true));
}
/* #cut opens the demo cut with no intro and no guide (a reload while editing the page); #guide opens it with the guide running */
if (DEMO && location.hash === "#cut") openCut(DEMO);
else if (DEMO && location.hash === "#guide") startDemo();
else if (location.hash.indexOf("#open=") === 0) { S.introOpen = false; openCut(decodeURIComponent(location.hash.slice(6))); }  /* a cut row of the episode dashboard */
</script>
</body>
</html>
"""

PAGE = _SHELL.replace("__FONT_REGULAR__", _font("InstrumentSerif-Regular.woff2")).replace(
    "__FONT_ITALIC__", _font("InstrumentSerif-Italic.woff2")
)
