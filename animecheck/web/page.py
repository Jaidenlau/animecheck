"""The single page served at /. Inline CSS, JS and fonts only: nothing is loaded from anywhere else, so it works offline.

Passato look: warm paper, ink, one red accent, serif headings (Instrument Serif, bundled in ``assets/``), square corners and
1px rules. The page is built with DOM methods only (no markup from folder names or flag text ever reaches innerHTML-style APIs).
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
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passato</title>
<style>
@font-face { font-family:"Instrument Serif"; font-style:normal; font-weight:400; font-display:swap; src:url("__FONT_REGULAR__") format("woff2"); }
@font-face { font-family:"Instrument Serif"; font-style:italic; font-weight:400; font-display:swap; src:url("__FONT_ITALIC__") format("woff2"); }
:root { --paper:#f4f1ea; --paper2:#ebe6da; --ink:#17140f; --mute:#6b655a; --soft:rgba(23,20,15,.18); --red:#d9381e;
  --serif:"Instrument Serif","Hiragino Mincho ProN","Yu Mincho","Noto Serif JP",Georgia,serif;
  --sans:system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Noto Sans JP",sans-serif; }
* { box-sizing:border-box; border-radius:0; }
[hidden] { display:none !important; }  /* element rules that set display must not defeat the hidden attribute */
html, body { height:100%; }
body { margin:0; background:var(--paper); color:var(--ink); font:14px/1.45 var(--sans); display:grid; grid-template-rows:56px minmax(0,1fr) 132px; height:100vh; overflow:hidden; }
button { font:inherit; color:var(--ink); background:transparent; border:1px solid var(--ink); padding:5px 14px; cursor:pointer; }
button:hover:not(:disabled) { background:var(--ink); color:var(--paper); }
button.primary { background:var(--red); border-color:var(--red); color:var(--paper); }
button.primary:hover:not(:disabled) { background:var(--ink); border-color:var(--ink); }
button:disabled { opacity:.35; cursor:not-allowed; }
button:focus-visible, input:focus-visible, summary:focus-visible, [tabindex]:focus-visible { outline:2px solid var(--red); outline-offset:2px; }
h1, h2, h3 { font-family:var(--serif); font-weight:400; margin:0; }

/* top bar */
.top { display:flex; align-items:center; gap:20px; padding:0 20px; border-bottom:1px solid var(--ink); min-width:0; }
.wordmark { font:400 32px/1 var(--serif); letter-spacing:.005em; white-space:nowrap; }
.wordmark i { color:var(--red); font-style:normal; }
.cutname { font:italic 400 22px/1 var(--serif); padding-left:20px; border-left:1px solid var(--ink); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; max-width:34vw; }
.cutname:empty { display:none; }
.summary { margin-left:auto; color:var(--mute); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }
.summary.error { color:var(--red); } .summary b { color:var(--ink); font-weight:600; }
.tools { display:flex; gap:8px; flex:none; }

/* stage: viewer | flags */
.stage { display:grid; grid-template-columns:minmax(0,1fr) 392px; min-height:0; }
.viewer { position:relative; display:grid; grid-template-rows:auto minmax(0,1fr); min-width:0; min-height:0; border-right:1px solid var(--ink); }
.vbar { display:flex; align-items:baseline; gap:16px; padding:10px 20px; border-bottom:1px solid var(--soft); min-height:44px; }
.vbar h2 { font-size:24px; } .vbar .meta { color:var(--mute); } .vbar .sp { margin-left:auto; }
.vbar button { padding:2px 10px; font-size:13px; }
.canvaswrap { position:relative; min-height:0; min-width:0; overflow:hidden; display:flex; align-items:center; justify-content:center; padding:20px; }
.canvas { position:relative; background:#fff; border:1px solid var(--ink); flex:none; }
.canvas img.frame { display:block; width:100%; height:100%; }
.box { position:absolute; border:2px solid var(--red); cursor:pointer; }
.box.sel { border-width:3px; z-index:2; }
.box.pulse { animation:pulse 1.1s ease-out 2; }
@keyframes pulse { 0% { box-shadow:0 0 0 0 rgba(217,56,30,.75); } 100% { box-shadow:0 0 0 22px rgba(217,56,30,0); } }
@media (prefers-reduced-motion: reduce) { .box.pulse { animation:none; outline:3px solid var(--red); outline-offset:3px; } }
.empty { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; color:var(--mute); text-align:center; padding:40px; }
.empty h2 { font-size:34px; color:var(--ink); }
.empty .loading { font:italic 22px/1 var(--serif); }

/* before / after */
.cmp { position:absolute; inset:0; overflow:hidden; background:#fff; z-index:3; }
.cmp img { position:absolute; inset:0; width:100%; height:100%; display:block; }
.cmp .before { clip-path:inset(0 calc(100% - var(--x,50%)) 0 0); }
.cmp .handle { position:absolute; top:0; bottom:0; left:var(--x,50%); width:0; border-left:2px solid var(--red); pointer-events:none; }
.cmp .handle::after { content:"⇔"; position:absolute; top:50%; left:-17px; width:32px; height:32px; margin-top:-16px; background:var(--red); color:var(--paper); display:flex; align-items:center; justify-content:center; font-size:18px; }
.cmp .tag { position:absolute; top:8px; background:var(--ink); color:var(--paper); padding:1px 8px; font-size:12px; letter-spacing:.04em; }
.cmp .tag.l { left:8px; } .cmp .tag.r { right:8px; background:var(--red); }
.cmp input[type=range] { position:absolute; inset:0; width:100%; height:100%; opacity:0; cursor:ew-resize; margin:0; }

/* picker (shown over the viewer when no cut is open) */
.picker { position:absolute; inset:0; background:var(--paper); z-index:6; display:flex; flex-direction:column; padding:24px 28px; gap:10px; min-height:0; }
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

/* flags */
.flags { display:grid; grid-template-rows:auto minmax(0,1fr) auto; min-height:0; min-width:0; }
.fhead { display:flex; align-items:baseline; justify-content:space-between; padding:10px 20px; border-bottom:1px solid var(--ink); min-height:44px; }
.fhead h2 { font-size:24px; } .fhead span { color:var(--mute); }
.flist { overflow:auto; min-height:0; }
.grp > h3 { display:flex; justify-content:space-between; align-items:baseline; font-size:19px; padding:8px 20px 6px; background:var(--paper2); border-bottom:1px solid var(--ink); border-top:1px solid var(--ink); position:sticky; top:0; z-index:1; }
.grp:first-child > h3 { border-top:0; }
.grp > h3 small { font:12px var(--sans); color:var(--mute); }
.grp.high > h3::before { content:""; width:9px; height:9px; background:var(--red); margin-right:8px; align-self:center; }
.grp.medium > h3::before { content:""; width:9px; height:9px; border:2px solid var(--red); margin-right:8px; align-self:center; }
.grp.low > h3::before { content:""; width:9px; height:9px; border:1px solid var(--ink); margin-right:8px; align-self:center; }
.grp > h3 .t { margin-right:auto; display:flex; }
.f { padding:9px 20px 10px 17px; border-left:3px solid transparent; border-bottom:1px solid var(--soft); cursor:pointer; }
.f:hover { background:var(--paper2); }
.f.sel { background:var(--paper2); border-left-color:var(--red); }
.f .l1 { display:flex; align-items:baseline; gap:8px; }
.f .ja { font-weight:600; } .f .en { color:var(--mute); } .f .fr { margin-left:auto; font-variant-numeric:tabular-nums; white-space:nowrap; }
.f .msg { color:var(--mute); font-size:13px; margin:2px 0 6px; overflow-wrap:anywhere; }
.f .fb { display:flex; gap:6px; }
.f .fb button { padding:1px 10px; font-size:12px; }
.f .fb button.on { background:var(--ink); color:var(--paper); }
.f .fb button.on.bad { background:var(--red); border-color:var(--red); }
.f .fb button .sub { margin-left:5px; opacity:.7; }
details.lowbox > summary { cursor:pointer; padding:10px 20px; border-top:1px solid var(--ink); border-bottom:1px solid var(--ink); font:19px var(--serif); background:var(--paper2); }
.fnone { padding:28px 20px; color:var(--mute); }
.skipbox { border-top:1px solid var(--ink); }
.skipbox > h3 { font-size:19px; padding:8px 20px 6px; background:var(--paper2); border-bottom:1px solid var(--ink); }
.skipbox .s { padding:9px 20px 10px; border-bottom:1px solid var(--soft); }
.skipbox .s b { margin-right:8px; } .skipbox .s .why { display:block; color:var(--mute); font-size:13px; margin-top:2px; overflow-wrap:anywhere; }
.fnone h3 { font-size:26px; color:var(--ink); margin-bottom:4px; }
.hint { border-top:1px solid var(--ink); padding:8px 20px; color:var(--mute); font-size:12px; }
kbd { font:12px var(--sans); border:1px solid var(--ink); padding:0 5px; }
.fixbox { padding:10px 20px; border-top:1px solid var(--ink); background:var(--paper2); font-size:13px; }
.fixbox p { margin:0 0 6px; overflow-wrap:anywhere; } .fixbox button { font-size:12px; padding:2px 10px; }
.fixlist { list-style:none; margin:0 0 8px; padding:0; max-height:150px; overflow:auto; }
.fixlist li { display:flex; gap:8px; align-items:center; padding:2px 0; } .fixlist .what { flex:1; min-width:0; overflow-wrap:anywhere; }

/* filmstrip */
.strip { border-top:1px solid var(--ink); display:flex; gap:0; overflow-x:auto; overflow-y:hidden; padding:0; background:var(--paper); }
.cell { flex:none; width:150px; display:flex; flex-direction:column; border:0; border-right:1px solid var(--soft); padding:8px 8px 6px; position:relative; background:transparent; align-items:stretch; }
.cell:hover:not(:disabled) { background:var(--paper2); color:var(--ink); }
.cell .th { height:78px; background:var(--paper2); border:1px solid var(--soft); overflow:hidden; display:flex; align-items:center; justify-content:center; }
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

@media (max-width:1000px) {
  body { grid-template-rows:auto minmax(0,1fr) 132px; overflow:auto; height:auto; min-height:100vh; }
  .stage { grid-template-columns:1fr; grid-template-rows:60vh auto; } .viewer { border-right:0; border-bottom:1px solid var(--ink); }
  .top { flex-wrap:wrap; padding:10px 14px; height:auto; } .summary { margin-left:0; flex-basis:100%; }
  .flist { max-height:50vh; }
}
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
    <button type="button" id="lang" lang="en"></button>
  </div>
</header>
<main class="stage">
  <section class="viewer" aria-label="frame viewer">
    <div class="vbar"><h2 id="vtitle"></h2><span class="meta" id="vmeta"></span><span class="sp"></span><button type="button" id="cmpbtn" hidden></button></div>
    <div class="canvaswrap" id="wrap">
      <div class="canvas" id="canvas" hidden><img class="frame" id="frameimg" alt=""><div id="boxes"></div><div class="cmp" id="cmp" hidden></div></div>
      <div class="empty" id="empty"></div>
      <div class="picker" id="picker" hidden></div>
    </div>
  </section>
  <aside class="flags" aria-label="flags">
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
<script>
"use strict";
const TOKEN = "__TOKEN__";
const DEMO = __DEMO__;
const DEMO_ALT = __DEMO_ALT__;  // --demo: the second cut (the passing one) the button switches to
const T = {
  en: { open:"Open…", check:"Check", fix:"Fix", report:"Full report", save:"Save report", close:"Close", lang:"日本語",
    pickTitle:"Open a cut", go:"Go", up:"Up", checkHere:"Check this folder", cutTag:"cut", noFolders:"No folders here", here:"Current folder: {p}",
    emptyTitle:"No cut open", emptyBody:"Open a cut folder to see its frames and flags.", checking:"Checking…", fixing:"Fixing…", loading:"Loading…",
    summary:"{n} flags — {h} high, {m} medium, {l} low · {s}s", summaryNone:"No flags · {s}s", lowconf:" · {n} low confidence",
    frame:"Frame {n} of {t}", noFrame:"No frame", drawing:"{layer}_{d}", flags:"Flags", flagCount:"{n} shown", skipped:"Not checked",
    high:"Retake", medium:"Fix", low:"Review", lowbox:"Low confidence ({n})", noflags:"Pass · 合格", noflagsBody:"Nothing at or above the display threshold.", demoPass:"See the passing cut", demoFlagged:"Back to the cut with flags",
    correct:"Correct", falseAlarm:"False alarm", frameShort:"F{n}", frameNone:"—",
    hint:"<kbd>↑</kbd><kbd>↓</kbd> or <kbd>←</kbd><kbd>→</kbd> next flag · <kbd>Shift</kbd>+arrows next frame",
    hintPlain:"Arrow keys: next / previous flag. Shift + arrows: next / previous frame.",
    fixedDone:"{f} fixes applied, {u} left for a person.", fixedTo:"Saved to: {out}", checkFixed:"Check the fixed copy", undo:"元に戻す / Undo", undone:"Fix taken back. New folder: {out}",
    before:"Before", after:"After", compare:"Before / after", hideCompare:"Hide before / after", slider:"Before and after",
    reportTitle:"Full report", noCut:"Open a cut first.", thumbs:"Frames", noFrames:"This cut has no frames." },
  ja: { open:"開く…", check:"検査", fix:"修正", report:"レポート全体", save:"レポートを保存", close:"閉じる", lang:"English",
    pickTitle:"カットを開く", go:"移動", up:"上へ", checkHere:"このフォルダを検査", cutTag:"カット", noFolders:"フォルダがありません", here:"現在のフォルダ: {p}",
    emptyTitle:"カットが開かれていません", emptyBody:"カットのフォルダを開くと、コマと指摘が表示されます。", checking:"検査中…", fixing:"修正中…", loading:"読み込み中…",
    summary:"指摘{n}件 — 要リテイク{h}・要修正{m}・確認推奨{l} · {s}秒", summaryNone:"指摘なし · {s}秒", lowconf:" · 低信頼度{n}件",
    frame:"{n} / {t} コマ", noFrame:"コマなし", drawing:"{layer}_{d}", flags:"指摘", flagCount:"{n}件", skipped:"未検査レイヤー",
    high:"要リテイク", medium:"要修正", low:"確認推奨", lowbox:"低信頼度（{n}）", noflags:"合格", noflagsBody:"表示基準以上の指摘はありません。", demoPass:"合格のカットを見る", demoFlagged:"指摘のあるカットに戻る",
    correct:"正しい", falseAlarm:"誤検出", frameShort:"{n}コマ", frameNone:"—",
    hint:"<kbd>↑</kbd><kbd>↓</kbd> または <kbd>←</kbd><kbd>→</kbd> で次の指摘 · <kbd>Shift</kbd>+矢印で次のコマ",
    hintPlain:"矢印キー: 次/前の指摘。Shift+矢印: 次/前のコマ。",
    fixedDone:"{f}件を修正し、{u}件は人の確認用に残しました。", fixedTo:"保存先: {out}", checkFixed:"修正コピーを検査する", undo:"元に戻す / Undo", undone:"修正を元に戻しました。新しいフォルダ: {out}",
    before:"修正前", after:"修正後", compare:"修正前 / 修正後", hideCompare:"修正前 / 修正後を隠す", slider:"修正前と修正後",
    reportTitle:"レポート全体", noCut:"先にカットを開いてください。", thumbs:"コマ", noFrames:"このカットにはコマがありません。" }
};
const SEVERITIES = ["high", "medium", "low"];
const $ = (id) => document.getElementById(id);
let lang = "en";
try { const s = localStorage.getItem("passato-lang"); if (s === "ja" || s === "en") lang = s; } catch (e) { /* storage may be blocked */ }
if (DEMO) lang = "ja";  // the demo always opens in Japanese, whatever this browser remembers
const S = { here: null, path: null, cut: null, flags: [], frame: 1, sel: -1, fixed: null, compare: true, showLow: false, busy: "", html: null, summary: null, pickerOpen: false, error: "" };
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

/* ---------------------------------------------------------------- picking a cut */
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
      li.append(h("span", { class: "tag-cut", text: t("cutTag") }), h("button", { type: "button", text: t("check"), onclick: () => openCut(e.path) }));
    } else name.addEventListener("click", () => browse(e.path));
    list.append(li);
  }
  const form = h("form", { class: "pathrow", onsubmit: (ev) => { ev.preventDefault(); browse(input.value.trim()); } }, input, h("button", { type: "submit", text: t("go") }));
  box.append(h("h2", { text: t("pickTitle") }), form, h("p", { class: "here", text: t("here", { p: here.path }) }),
    h("div", { class: "row" },
      h("button", { type: "button", text: t("up"), disabled: !here.parent, onclick: () => here.parent && browse(here.parent) }),
      here.is_cut ? h("button", { type: "button", class: "primary", text: t("checkHere"), onclick: () => openCut(here.path) }) : null,
      S.cut ? h("button", { type: "button", text: t("close"), onclick: () => { S.pickerOpen = false; renderAll(); } }) : null),
    list);
}

/* ---------------------------------------------------------------- opening and checking a cut */
async function openCut(path) {
  S.pickerOpen = false; S.path = path; S.fixed = null; S.busy = "checking"; S.error = ""; renderAll();
  try {
    const d = await api("POST", "/api/check", { path });
    imgCache.clear(); thumbs.clear(); thumbQueue = [];
    S.cut = d; S.flags = d.flags; S.html = d.html; S.summary = d.summary; S.frame = d.frames[0] || 1; S.sel = -1; S.showLow = false;
    S.busy = "";
    buildStrip(); renderAll();
    // open on the first flag that has a box to look at, else the first flag: the viewer is never empty when there is something to show
    let first = S.flags.findIndex((f) => !f.low && f.bbox && f.frames.length);
    if (first < 0) first = S.flags.findIndex((f) => !f.low);
    if (first >= 0) selectFlag(first); else showFrame(S.frame);
  } catch (e) { S.busy = ""; S.cut = null; S.flags = []; S.html = null; S.summary = null; S.error = e.message; renderAll(); }
}

/* ---------------------------------------------------------------- top bar and language */
function renderTop() {
  $("open").textContent = t("open"); $("check").textContent = t("check"); $("fix").textContent = t("fix");
  $("report").textContent = t("report"); $("lang").textContent = t("lang"); $("save").textContent = t("save"); $("mclose").textContent = t("close");
  $("open").hidden = !!DEMO;
  $("demoalt").hidden = !(DEMO && DEMO_ALT); $("demoalt").textContent = t(S.path === DEMO ? "demoPass" : "demoFlagged"); $("demoalt").disabled = !!S.busy;
  $("check").className = "primary"; $("check").disabled = !S.path || !!S.busy; $("fix").disabled = !S.cut || !!S.busy; $("report").disabled = !S.html;
  $("cutname").textContent = S.cut ? S.cut.cut_name : "";
  const el = $("summary"); el.className = "summary" + (S.error ? " error" : "");
  clear(el);
  if (S.error) el.textContent = S.error;
  else if (S.busy) el.textContent = t(S.busy);
  else if (S.summary) {
    const s = S.summary;
    let text = s.total ? t("summary", { n: s.total, h: s.high, m: s.medium, l: s.low, s: s.seconds }) : t("summaryNone", { s: s.seconds });
    if (s.low_confidence) text += t("lowconf", { n: s.low_confidence });
    el.textContent = text;
  }
  document.documentElement.lang = lang;
}
function setLang(next) {
  lang = next;
  try { localStorage.setItem("passato-lang", lang); } catch (e) { /* storage may be blocked */ }
  renderAll(); renderPicker();
}

/* ---------------------------------------------------------------- flags */
function frameLabel(f) {
  if (!f.frames.length) return t("frameNone");
  return t("frameShort", { n: f.frames.length > 1 ? f.frames[0] + "–" + f.frames[f.frames.length - 1] : f.frames[0] });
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
  const idx = S.flags.indexOf(f);
  const msg = lang === "ja" ? f.message_ja : f.message_en;
  const btn = (verdict, bad) => {
    const on = f.verdict === verdict;
    const b = h("button", { type: "button", class: (on ? "on" : "") + (on && bad ? " bad" : ""), "aria-pressed": String(on),
      title: verdict === "correct" ? "Correct" : "False alarm", onclick: (ev) => { ev.stopPropagation(); setVerdict(f, on ? null : verdict); } }, verdict === "correct" ? "正しい" : "誤検出");
    if (lang === "en") b.append(h("span", { class: "sub", text: verdict === "correct" ? T.en.correct : T.en.falseAlarm }));
    return b;
  };
  return h("div", { class: "f" + (idx === S.sel ? " sel" : ""), "data-i": String(idx), tabindex: "-1", onclick: () => selectFlag(idx) },
    h("div", { class: "l1" }, h("span", { class: "ja", text: f.code_ja }), h("span", { class: "en", text: f.code_en }), h("span", { class: "fr", text: frameLabel(f) })),
    h("div", { class: "msg", text: msg }),
    h("div", { class: "fb" }, btn("correct", false), btn("false_alarm", true)));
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
  imgCache.set(key, d); while (imgCache.size > 24) imgCache.delete(imgCache.keys().next().value);
  return d;
}
function fitCanvas() {
  if (!S.cut) return;
  const wrap = $("wrap"), r = S.cut.width / S.cut.height;
  const aw = wrap.clientWidth - 40, ah = wrap.clientHeight - 40;
  if (aw <= 0 || ah <= 0) return;
  const w = Math.min(aw, ah * r), c = $("canvas");
  c.style.width = Math.floor(w) + "px"; c.style.height = Math.floor(w / r) + "px";
}
async function showFrame(n, pulse) {
  S.frame = n; const mine = ++frameToken;
  renderVbar(); markStrip();
  if (!S.cut) return;
  const fixedHere = S.fixed && S.fixed.frames.includes(n);
  try {
    const main = await frameImage(S.path, n, "full");
    let after = null;
    if (fixedHere) after = await frameImage(S.fixed.out, n, "full");
    if (mine !== frameToken) return;
    $("canvas").hidden = false; $("empty").hidden = true; fitCanvas();
    const img = $("frameimg"); img.src = main.image; img.alt = t("frame", { n, t: S.cut.frames.length });
    renderBoxes(!(fixedHere && S.compare), pulse);
    renderCompare(after ? { before: main.image, after: after.image } : null);
  } catch (e) { if (mine === frameToken) { S.error = e.message; renderTop(); } }
}
function renderVbar() {
  $("vtitle").textContent = S.cut ? t("frame", { n: S.frame, t: S.cut.frames.length }) : "";
  const row = S.cut ? (S.cut.frames.includes(S.frame) ? "" : "") : "";
  const f = S.sel >= 0 ? S.flags[S.sel] : null;
  $("vmeta").textContent = f ? t("drawing", { layer: f.layer, d: f.drawing }) + "  ·  " + (lang === "ja" ? f.code_ja : f.code_en) : row;
  const fixedHere = S.fixed && S.fixed.frames.includes(S.frame);
  const b = $("cmpbtn"); b.hidden = !fixedHere; b.textContent = S.compare ? t("hideCompare") : t("compare");
}
function renderBoxes(visible, pulse) {
  const box = clear($("boxes"));
  if (!visible || !S.cut) return;
  S.flags.forEach((f, i) => {
    if (!f.bbox || !f.frames.includes(S.frame) || (f.low && i !== S.sel)) return;
    const [x, y, w, hh] = f.bbox, W = S.cut.width, H = S.cut.height;
    const e = h("div", { class: "box" + (i === S.sel ? " sel" : ""), title: (lang === "ja" ? f.code_ja : f.code_en), onclick: () => selectFlag(i) });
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
  e.hidden = !!S.cut && !S.busy;
  if (S.busy) e.append(h("div", { class: "loading", text: t(S.busy) }));
  else if (!S.cut) e.append(h("h2", { text: t("emptyTitle") }), h("div", { text: t("emptyBody") }));
  if (!S.cut) $("canvas").hidden = true;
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
    if (flagged.has(n)) cell.append(h("span", { class: "dot", title: "flags" }));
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

/* ---------------------------------------------------------------- fix, report, keys */
async function runFix() {
  if (!S.cut) return;
  S.busy = "fixing"; S.error = ""; renderTop(); renderEmpty();
  try {
    const d = await api("POST", "/api/fix", { path: S.path });
    S.fixed = { out: d.out, frames: d.fixed_frames || [], fixes: d.fixes, unfixed: d.unfixed, list: d.fixed || [] };
    S.compare = true; S.busy = ""; renderAll();
    const first = S.fixed.frames[0];
    if (first) { S.sel = -1; renderFlags(); showFrame(first); }
  } catch (e) { S.busy = ""; S.error = e.message; renderAll(); }
}
async function undoFix(id) {
  if (!S.fixed || S.busy) return;
  S.busy = "fixing"; S.error = ""; renderTop(); renderEmpty();
  try {
    const d = await api("POST", "/api/undo-fix", { path: S.fixed.out, fix: id });
    S.fixed = { out: d.out, frames: d.fixed_frames || [], fixes: d.fixes, unfixed: d.unfixed, list: d.fixed || [], note: t("undone", { out: d.out }) };
    S.busy = ""; renderAll(); showFrame(S.frame);
  } catch (e) { S.busy = ""; S.error = e.message; renderAll(); }
}
function renderFix() {
  const box = clear($("fixbox"));
  box.hidden = !S.fixed;
  if (!S.fixed) return;
  box.append(h("p", { text: t("fixedDone", { f: S.fixed.fixes, u: S.fixed.unfixed }) }), h("p", { text: t("fixedTo", { out: S.fixed.out }) }));
  if (S.fixed.note) box.append(h("p", { text: S.fixed.note }));
  const ul = h("ul", { class: "fixlist" });
  for (const x of S.fixed.list || []) {
    const li = h("li", {}, h("span", { class: "what", text: (lang === "ja" ? x.code_ja : x.code_en) + " · " + x.layer + "_" + x.drawing }));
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

document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") { closeReport(); if (S.cut) { S.pickerOpen = false; renderAll(); } return; }
  const tag = ev.target && ev.target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || ev.ctrlKey || ev.metaKey || ev.altKey || $("modal").classList.contains("open") || S.pickerOpen) return;
  const next = ev.key === "ArrowDown" || ev.key === "ArrowRight", prev = ev.key === "ArrowUp" || ev.key === "ArrowLeft";
  if (!next && !prev && ev.key !== "Home" && ev.key !== "End") return;
  ev.preventDefault();
  if (ev.shiftKey && (next || prev) && S.cut) {
    const i = S.cut.frames.indexOf(S.frame), j = Math.min(S.cut.frames.length - 1, Math.max(0, i + (next ? 1 : -1)));
    S.sel = -1; renderFlags(); showFrame(S.cut.frames[j]); return;
  }
  if (ev.key === "Home") { const k = S.flags.findIndex((f) => !f.low); if (k >= 0) selectFlag(k); }
  else if (ev.key === "End") { for (let k = S.flags.length - 1; k >= 0; k--) if (!S.flags[k].low) { selectFlag(k); break; } }
  else stepFlag(next ? 1 : -1);
});
window.addEventListener("resize", fitCanvas);
$("lang").addEventListener("click", () => setLang(lang === "en" ? "ja" : "en"));
$("open").addEventListener("click", () => { S.pickerOpen = true; renderPicker(); renderEmpty(); if (!S.here) browse(S.path ? S.path.replace(/[\\/][^\\/]*$/, "") : null); });
$("check").addEventListener("click", () => S.path && openCut(S.path));
$("fix").addEventListener("click", runFix);
$("demoalt").addEventListener("click", () => openCut(S.path === DEMO ? DEMO_ALT : DEMO));
$("report").addEventListener("click", openReport);
$("save").addEventListener("click", saveReport);
$("mclose").addEventListener("click", closeReport);
$("cmpbtn").addEventListener("click", () => { S.compare = !S.compare; showFrame(S.frame); });
$("modal").addEventListener("click", (ev) => { if (ev.target === $("modal")) closeReport(); });

function renderAll() { renderTop(); renderFlags(); renderVbar(); renderEmpty(); renderFix(); renderPicker(); fitCanvas(); }
renderAll();
if (DEMO) {
  // The demo server (and the Passato app that started it) stops when this page is closed; a reload pings again within seconds.
  const tell = (what, keepalive) => { try { fetch("/api/" + what, { method: "POST", headers: { "X-AnimeCheck-Token": TOKEN, "Content-Type": "application/json" }, body: "{}", keepalive }).catch(() => {}); } catch (e) { /* server already gone */ } };
  window.addEventListener("pageshow", () => tell("ping", false));
  window.addEventListener("pagehide", () => tell("bye", true));
  openCut(DEMO);
}
else { S.pickerOpen = true; browse(); }
</script>
</body>
</html>
"""

PAGE = _SHELL.replace("__FONT_REGULAR__", _font("InstrumentSerif-Regular.woff2")).replace(
    "__FONT_ITALIC__", _font("InstrumentSerif-Italic.woff2")
)
