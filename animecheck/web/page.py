"""The single page served at /. Inline CSS and JS only: nothing is loaded from anywhere else."""

PAGE = r"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AnimeCheck</title>
<style>
:root { --bg:#f6f6f4; --card:#fff; --ink:#1d1d1f; --mute:#6b6b70; --line:#dddcd6; --accent:#2457c5; --accent-ink:#fff; --bad:#c62828; --ok:#2e7d32; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#161618; --card:#1f1f22; --ink:#ececee; --mute:#9a9aa2; --line:#33333a; --accent:#7aa2f7; --accent-ink:#111; --bad:#ef6b6b; --ok:#6fcf7f; }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 system-ui, "Hiragino Sans", "Yu Gothic", "Noto Sans JP", sans-serif; }
header { display:flex; align-items:center; justify-content:space-between; padding:12px 20px; border-bottom:1px solid var(--line); background:var(--card); }
header h1 { margin:0; font-size:18px; }
main { display:grid; grid-template-columns:minmax(280px, 360px) 1fr; gap:16px; padding:16px 20px; align-items:start; }
@media (max-width: 800px) { main { grid-template-columns:1fr; } }
section { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:14px; min-width:0; }
h2 { margin:0 0 10px; font-size:14px; color:var(--mute); font-weight:600; }
button { font:inherit; border:1px solid var(--line); background:var(--card); color:var(--ink); border-radius:6px; padding:6px 12px; cursor:pointer; }
button.primary { background:var(--accent); color:var(--accent-ink); border-color:var(--accent); }
button:disabled { opacity:.45; cursor:not-allowed; }
button:focus-visible, input:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
.pathrow { display:flex; gap:6px; } .pathrow input { flex:1; min-width:0; font:inherit; padding:6px 8px; border:1px solid var(--line); border-radius:6px; background:var(--bg); color:var(--ink); }
.here { margin:10px 0 6px; color:var(--mute); font-size:13px; overflow-wrap:anywhere; }
ul { list-style:none; margin:0; padding:0; max-height:55vh; overflow:auto; border-top:1px solid var(--line); }
li { display:flex; align-items:center; justify-content:space-between; gap:8px; padding:6px 2px; border-bottom:1px solid var(--line); }
li .name { flex:1; min-width:0; overflow-wrap:anywhere; text-align:left; border:0; background:none; padding:2px 0; }
.badge { font-size:11px; padding:1px 7px; border-radius:10px; background:var(--accent); color:var(--accent-ink); }
.empty { padding:10px 2px; color:var(--mute); }
.actions { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:10px; }
#status { min-height:1.5em; margin:0 0 8px; }
#status.error { color:var(--bad); } #status.ok { color:var(--ok); }
#fixbox { margin:0 0 10px; padding:8px 10px; border:1px solid var(--line); border-radius:6px; display:none; }
#fixbox p { margin:2px 0; overflow-wrap:anywhere; }
iframe { width:100%; height:78vh; min-height:480px; border:1px solid var(--line); border-radius:6px; background:#fff; }
#placeholder { color:var(--mute); padding:40px 10px; text-align:center; }
footer { padding:10px 20px 18px; color:var(--mute); font-size:12px; }
</style>
</head>
<body>
<header>
  <h1>AnimeCheck</h1>
  <button id="lang" type="button">EN</button>
</header>
<main>
  <section aria-labelledby="pick-h">
    <h2 id="pick-h" data-i18n="pick"></h2>
    <form class="pathrow" id="pathform">
      <input id="path" type="text" spellcheck="false" autocomplete="off" aria-label="folder">
      <button type="submit" data-i18n="open"></button>
    </form>
    <p class="here" id="here"></p>
    <div class="actions"><button type="button" id="up" data-i18n="up"></button>
      <button type="button" id="checkhere" class="primary" data-i18n="check" hidden></button></div>
    <ul id="list"></ul>
  </section>
  <section aria-labelledby="res-h">
    <h2 id="res-h" data-i18n="result"></h2>
    <div class="actions">
      <button type="button" id="check" class="primary" data-i18n="check" disabled></button>
      <button type="button" id="fix" data-i18n="fix" disabled></button>
      <button type="button" id="save" data-i18n="save" disabled></button>
    </div>
    <p id="status" role="status"></p>
    <div id="fixbox"></div>
    <div id="placeholder" data-i18n="placeholder"></div>
    <iframe id="report" title="report" sandbox="allow-scripts" hidden></iframe>
  </section>
</main>
<footer>AnimeCheck checks, it never draws. 検査のみ、描画はしません。</footer>
<script>
"use strict";
const TOKEN = "__TOKEN__";
const T = {
  ja: { pick:"カットのフォルダを選ぶ", open:"開く", up:"上へ", check:"検査する", fix:"修正コピーを作る", save:"レポートを保存",
        result:"結果", placeholder:"カットのフォルダを選んで「検査する」を押してください。", cutBadge:"カット", empty:"フォルダがありません",
        here:"現在のフォルダ: {p}", checking:"検査中…", fixing:"修正中…",
        summary:"{n}件の問題：要リテイク{h}、要修正{m}、確認推奨{l}（{s}秒）", lowconf:" ほか低信頼度{n}件",
        fixed:"{f}件を修正し、{u}件は人の確認用に残しました。", savedto:"保存先: {out}", checkfixed:"修正コピーを検査する",
        notcut:"このフォルダはカットではありません。" },
  en: { pick:"Pick a cut folder", open:"Open", up:"Up", check:"Check", fix:"Write fixed copy", save:"Save report",
        result:"Result", placeholder:"Pick a cut folder and press Check.", cutBadge:"cut", empty:"No folders here",
        here:"Current folder: {p}", checking:"Checking…", fixing:"Fixing…",
        summary:"{n} problems: {h} high, {m} medium, {l} low ({s}s)", lowconf:" plus {n} low-confidence",
        fixed:"{f} fixes applied, {u} left for a person.", savedto:"Saved to: {out}", checkfixed:"Check the fixed copy",
        notcut:"This folder is not a cut." }
};
let lang = "ja", here = null, selected = null, reportPath = null, lastHtml = null, lastCut = "", lastSummary = null, lastFix = null, statusKey = null;
const $ = (id) => document.getElementById(id);
function t(key, vars) { let s = T[lang][key]; for (const k in (vars || {})) s = s.replace("{" + k + "}", vars[k]); return s; }

async function api(method, url, body) {
  const headers = { "X-AnimeCheck-Token": TOKEN };
  if (body) headers["Content-Type"] = "application/json";
  const r = await fetch(url, { method, headers, body: body ? JSON.stringify(body) : undefined });
  let data = null;
  try { data = await r.json(); } catch (e) { /* not JSON */ }
  if (!r.ok) throw new Error((data && data.detail) || r.statusText);
  return data;
}

function setStatus(text, kind) { const s = $("status"); s.textContent = text || ""; s.className = kind || ""; }
function busy(on) { for (const id of ["check", "fix", "save", "checkhere", "up"]) $(id).disabled = on || (id !== "up" && id !== "checkhere" && !selected) || (id === "save" && !lastHtml); }

function renderText() {
  document.documentElement.lang = lang;
  $("lang").textContent = lang === "ja" ? "EN" : "日本語";
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  if (here) $("here").textContent = t("here", { p: here.path });
  if (lastSummary) renderSummary();
  if (lastFix) renderFix();
}

function renderSummary() {
  const s = lastSummary;
  let text = t("summary", { n: s.total, h: s.high, m: s.medium, l: s.low, s: s.seconds });
  if (s.low_confidence) text += t("lowconf", { n: s.low_confidence });
  setStatus(text, s.total === 0 ? "ok" : "");
}

function renderFix() {
  const box = $("fixbox");
  box.replaceChildren();
  const a = document.createElement("p"); a.textContent = t("fixed", { f: lastFix.fixes, u: lastFix.unfixed });
  const b = document.createElement("p"); b.textContent = t("savedto", { out: lastFix.out });
  const go = document.createElement("button"); go.type = "button"; go.textContent = t("checkfixed");
  go.addEventListener("click", () => runCheck(lastFix.out));
  box.append(a, b, go);
  box.style.display = "block";
}

async function browse(path) {
  try {
    here = await api("GET", "/api/browse" + (path ? "?path=" + encodeURIComponent(path) : ""));
  } catch (e) { setStatus(e.message, "error"); return; }
  $("path").value = here.path;
  $("here").textContent = t("here", { p: here.path });
  $("up").disabled = !here.parent;
  $("checkhere").hidden = !here.is_cut;
  const list = $("list");
  list.replaceChildren();
  if (!here.entries.length) { const d = document.createElement("li"); d.className = "empty"; d.textContent = t("empty"); list.append(d); }
  for (const e of here.entries) {
    const li = document.createElement("li");
    const name = document.createElement("button"); name.type = "button"; name.className = "name"; name.textContent = e.name;
    li.append(name);
    if (e.is_cut) {
      const badge = document.createElement("span"); badge.className = "badge"; badge.textContent = t("cutBadge");
      const go = document.createElement("button"); go.type = "button"; go.textContent = t("check");
      name.addEventListener("click", () => select(e.path));
      go.addEventListener("click", () => runCheck(e.path));
      li.append(badge, go);
    } else {
      name.addEventListener("click", () => browse(e.path));
    }
    list.append(li);
  }
}

function select(path) { selected = path; busy(false); setStatus(path); }

async function runCheck(path) {
  select(path);
  lastFix = null; $("fixbox").style.display = "none";
  busy(true); setStatus(t("checking"));
  try {
    const d = await api("POST", "/api/check", { path });
    lastHtml = d.html; lastCut = d.cut_id; lastSummary = d.summary; reportPath = d.path;
    $("report").srcdoc = d.html; $("report").hidden = false; $("placeholder").hidden = true;
    renderSummary();
  } catch (e) { lastHtml = null; lastSummary = null; reportPath = null; setStatus(e.message, "error"); }
  finally { busy(false); }
}

async function runFix() {
  busy(true); setStatus(t("fixing"));
  try {
    lastFix = await api("POST", "/api/fix", { path: selected });
    renderFix();
    if (lastSummary) renderSummary(); else setStatus("");
  } catch (e) { setStatus(e.message, "error"); }
  finally { busy(false); }
}

function saveReport() {
  if (!lastHtml) return;
  const url = URL.createObjectURL(new Blob([lastHtml], { type: "text/html" }));
  const a = document.createElement("a"); a.href = url; a.download = "report_" + lastCut + ".html";
  document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
}

// The report frame is sandboxed and cannot reach the server, so its 正しい / 誤検出 buttons ask this page to save the decision.
window.addEventListener("message", async (ev) => {
  const d = ev.data;
  if (ev.source !== $("report").contentWindow || !d || d.type !== "animecheck-feedback" || !reportPath) return;
  try {
    const r = await api("POST", "/api/feedback", { path: reportPath, verdict: d.verdict, code: d.code, layer: d.layer, drawing: d.drawing, bbox: d.bbox, confidence: d.confidence });
    ev.source.postMessage({ type: "animecheck-feedback-saved", key: d.key, verdict: r.verdict }, "*");
  } catch (e) { setStatus(e.message, "error"); }
});

$("lang").addEventListener("click", () => { lang = lang === "ja" ? "en" : "ja"; renderText(); browse(here && here.path); });
$("pathform").addEventListener("submit", (ev) => { ev.preventDefault(); browse($("path").value.trim()); });
$("up").addEventListener("click", () => here && here.parent && browse(here.parent));
$("checkhere").addEventListener("click", () => here && runCheck(here.path));
$("check").addEventListener("click", () => selected && runCheck(selected));
$("fix").addEventListener("click", runFix);
$("save").addEventListener("click", saveReport);
renderText(); busy(false); browse();
</script>
</body>
</html>
"""
