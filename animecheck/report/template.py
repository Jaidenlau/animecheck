"""The single Jinja2 template for report.html (SPEC 9). One file, offline, no framework."""

TEMPLATE = """<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AnimeCheck {{ report.cut_id }}</title>
<style>
:root { --ink:#1d1d1f; --mute:#6b6b70; --line:#dcdce0; --bg:#f6f6f8; --card:#fff; --mag:#ff00ff;
  --high:#c62828; --medium:#d97706; --low:#2e7d32; }
* { box-sizing:border-box; }
body { margin:0; font:15px/1.5 "Hiragino Sans","Yu Gothic","Meiryo",system-ui,sans-serif; color:var(--ink); background:var(--bg); }
html[lang=ja] .en, html[lang=en] .ja { display:none; }
header, main, footer { max-width:960px; margin:0 auto; padding:16px; }
header { display:flex; flex-wrap:wrap; gap:8px 24px; align-items:center; justify-content:space-between; }
h1 { margin:0; font-size:22px; } h2 { font-size:17px; margin:24px 0 8px; }
button#lang { font:inherit; padding:4px 12px; border:1px solid var(--line); background:var(--card); border-radius:6px; cursor:pointer; }
dl.meta { display:flex; flex-wrap:wrap; gap:4px 20px; margin:0; color:var(--mute); }
dl.meta div { display:flex; gap:6px; } dl.meta dt { font-weight:600; } dl.meta dd { margin:0; }
.summary { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:12px 16px; }
details.flag, details.low { background:var(--card); border:1px solid var(--line); border-radius:8px; margin:8px 0; }
details.low > summary { padding:10px 16px; cursor:pointer; font-weight:600; }
details.flag > summary { display:flex; gap:12px; padding:8px; cursor:pointer; list-style:none; }
details.flag > summary::-webkit-details-marker { display:none; }
img.thumb { width:120px; height:auto; flex:none; border:1px solid var(--line); background:#fff; align-self:flex-start; }
.info { min-width:0; flex:1; } .info p { margin:2px 0; overflow-wrap:anywhere; }
.code { font-weight:700; } .where { color:var(--mute); }
.badge { display:inline-block; padding:0 8px; border-radius:10px; font-size:12px; color:#fff; margin-right:6px; }
.badge.high { background:var(--high); } .badge.medium { background:var(--medium); } .badge.low { background:var(--low); }
.conf { color:var(--mute); font-size:13px; }
.full { position:relative; width:100%; background-size:100% 100%; background-color:#fff; margin:0 auto; }
.full .box { position:absolute; border:2px solid var(--mag); box-shadow:0 0 0 1px #fff; }
.pad { padding:0 8px 8px; }
ul.skipped { list-style:none; margin:0; padding:0; background:var(--card); border:1px solid var(--line); border-radius:8px; }
ul.skipped li { padding:10px 16px; border-bottom:1px solid var(--line); } ul.skipped li:last-child { border-bottom:0; }
ul.skipped .lname { font-weight:700; margin-right:10px; } ul.skipped .why { color:var(--mute); overflow-wrap:anywhere; }
.fb { display:flex; gap:8px; margin:6px 0 2px; }
.fb button { font:inherit; font-size:13px; padding:2px 12px; border:1px solid var(--line); background:var(--card); border-radius:6px; cursor:pointer; }
.fb button.on[data-verdict=correct] { background:#2e7d32; border-color:#2e7d32; color:#fff; }
.fb button.on[data-verdict=false_alarm] { background:#c62828; border-color:#c62828; color:#fff; }
html.static .fb { display:none; }
footer { color:var(--mute); text-align:center; padding:24px 16px 40px; }
.closeup { display:flex; flex-wrap:wrap; gap:12px; margin:0 0 10px; }
.closeup figure { margin:0; flex:1 1 240px; min-width:0; }
.closeup figcaption { font-size:13px; color:var(--mute); margin-top:2px; }
img.zoom { display:block; width:100%; max-width:480px; height:auto; image-rendering:pixelated; border:1px solid var(--line); background:#fff; }
.swatches { display:flex; gap:12px; }
.swatch { flex:1 1 0; min-width:0; } .swatch .chip { height:96px; border:1px solid var(--line); }
.swatch p { margin:2px 0; font-size:13px; overflow-wrap:anywhere; } .swatch .role { color:var(--mute); }
.tools { display:flex; gap:8px; align-items:center; }
button#savepdf { font:inherit; padding:4px 12px; border:1px solid var(--line); background:var(--card); border-radius:6px; cursor:pointer; }
@media (max-width:520px) { img.thumb { width:84px; } }
@page { size:A4; margin:16mm 12mm 14mm; @top-center { content:"{{ print_head }}"; font-size:8pt; color:#444; }
  @bottom-right { content:counter(page) " / " counter(pages); font-size:8pt; color:#444; } }
@media print {
  body { background:#fff; font-size:10pt; }
  header, main, footer { max-width:none; padding:0; }
  header { margin-bottom:6mm; }
  .tools, .fb, button#lang, button#savepdf { display:none !important; }
  details.flag { break-inside:avoid; page-break-inside:avoid; margin:0 0 5mm; border-color:#999; }
  details.flag > summary { padding:3mm; }
  .pad { padding:0 3mm 3mm; }
  img.thumb { display:none; }
  .closeup { flex-wrap:nowrap; gap:4mm; } .closeup figure { flex:1 1 0; }
  img.zoom { max-width:100%; }
  .full { max-width:90mm; margin:0; }
  .badge, .full, .full .box, .swatch .chip, img.zoom { -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  .summary { border-color:#999; }
  h2 { break-after:avoid; page-break-after:avoid; }
}
</style>
<style>{{ image_css }}</style>
</head>
<body>
<header>
  <h1>{{ bi(ui.title) }} — {{ report.cut_id }}</h1>
  <div class="tools"><button id="lang" type="button">{{ bi(ui.toggle) }}</button>
    <button id="savepdf" type="button">{{ save_pdf[0] }} / {{ save_pdf[1] }}</button></div>
  <dl class="meta">
    <div><dt>{{ bi(ui.cut) }}</dt><dd>{{ report.cut_id }}</dd></div>
    <div><dt>{{ bi(ui.frames) }}</dt><dd>{{ report.frame_count }}</dd></div>
    <div><dt>{{ bi(ui.drawings) }}</dt><dd>{{ report.drawing_count }}</dd></div>
    <div><dt>{{ bi(ui.time) }}</dt><dd>{{ '%.1f'|format(report.seconds) }} {{ bi(ui.seconds) }}</dd></div>
    <div><dt>{{ bi(ui.version) }}</dt><dd>{{ report.version }}</dd></div>
    <div><dt>{{ bi(ui.date) }}</dt><dd>{{ report.created }}</dd></div>
  </dl>
</header>
<main>
  <section id="summary">
    <h2>{{ bi(ui.summary) }}</h2>
    <p class="summary">{{ bi(summary) }}</p>
  </section>
  <section id="flags">
    <h2>{{ bi(ui.flags) }}</h2>
    {% for f in rows %}{{ row(f) }}{% endfor %}
  </section>
  {% if skipped %}
  <section id="skipped">
    <h2>{{ bi(ui.skipped) }}</h2>
    <ul class="skipped">
      {% for s in skipped %}<li><span class="lname">{% if s.layer %}{{ s.layer }} · {% endif %}{{ s.name }}</span>
        <span class="why"><span class="ja">{{ s.reason_ja }}</span><span class="en">{{ s.reason_en }}</span></span></li>
      {% endfor %}
    </ul>
  </section>
  {% endif %}
  {% if low_rows %}
  <section>
    <details class="low" id="low-confidence">
      <summary>{{ bi(ui.low_confidence) }} ({{ low_rows|length }})</summary>
      <div class="pad">{% for f in low_rows %}{{ row(f) }}{% endfor %}</div>
    </details>
  </section>
  {% endif %}
</main>
<footer>AnimeCheck checks, it never draws. 検査のみ、描画はしません。</footer>
<script>
document.getElementById("lang").addEventListener("click", function () {
  var r = document.documentElement;
  r.lang = r.lang === "ja" ? "en" : "ja";
});
// Save as PDF = the browser's print dialog (choose "Save as PDF"). Every flag is opened for printing, then put back.
var openedForPrint = [];
window.addEventListener("beforeprint", function () {
  openedForPrint = [].filter.call(document.querySelectorAll("details"), function (d) { return !d.open; });
  openedForPrint.forEach(function (d) { d.open = true; });
});
window.addEventListener("afterprint", function () {
  openedForPrint.forEach(function (d) { d.open = false; });
  openedForPrint = [];
});
document.getElementById("savepdf").addEventListener("click", function () { window.print(); });
{% if feedback %}
// Feedback buttons: the page that holds this report saves the decision locally (feedback.json); this frame cannot reach the server.
if (window.parent === window) document.documentElement.classList.add("static");
document.addEventListener("click", function (ev) {
  var b = ev.target.closest && ev.target.closest(".fb button");
  if (!b) return;
  ev.preventDefault(); ev.stopPropagation();
  var box = b.parentNode, verdict = b.dataset.verdict;
  if (b.classList.contains("on")) verdict = null;  // clicking the chosen button again takes the decision back
  window.parent.postMessage({ type: "animecheck-feedback", key: box.dataset.key, verdict: verdict, code: box.dataset.code,
    layer: box.dataset.layer, drawing: box.dataset.drawing, bbox: box.dataset.bbox ? box.dataset.bbox.split(",").map(Number) : null,
    confidence: Number(box.dataset.conf) }, "*");
});
window.addEventListener("message", function (ev) {
  if (ev.source !== window.parent || !ev.data || ev.data.type !== "animecheck-feedback-saved") return;
  var boxes = document.querySelectorAll(".fb");
  for (var i = 0; i < boxes.length; i++) {
    if (boxes[i].dataset.key !== ev.data.key) continue;
    var bs = boxes[i].querySelectorAll("button");
    for (var j = 0; j < bs.length; j++) bs[j].classList.toggle("on", bs[j].dataset.verdict === ev.data.verdict);
  }
});
{% endif %}
</script>
</body>
</html>
"""

# Macros are defined on the environment as globals in html.py; kept here as separate sources.
MACROS = """
{% macro bi(pair) %}<span class="ja">{{ pair[0] }}</span><span class="en">{{ pair[1] }}</span>{% endmacro %}
{% macro row(f) %}
<details class="flag">
  <summary>
    <img class="thumb" alt="{{ f.code }} {{ f.layer }}_{{ f.drawing }}" src="{{ f.thumb }}">
    <div class="info">
      <p><span class="badge {{ f.severity }}">{{ bi(f.severity_word) }}</span><span class="code">{{ bi(f.code_label) }}</span></p>
      <p class="where">{{ f.layer }}_{{ f.drawing }} · {{ bi(f.frames_text) }}</p>
      <p>{{ bi(f.message) }}</p>
      <p>{{ bi(ui.found) }}: {{ f.found }}</p>
      <p>{{ bi(ui.expected) }}: {{ f.expected }}</p>
      <p class="conf">{{ bi(f.conf_word) }} ({{ '%.2f'|format(f.confidence) }})</p>
      {% if feedback %}<div class="fb" data-key="{{ f.key }}" data-code="{{ f.code }}" data-layer="{{ f.layer }}" data-drawing="{{ f.drawing }}" data-bbox="{{ f.bbox_text }}" data-conf="{{ f.confidence }}">
        <button type="button" data-verdict="correct" class="{{ 'on' if f.verdict == 'correct' }}">{{ bi(ui.fb_correct) }}</button>
        <button type="button" data-verdict="false_alarm" class="{{ 'on' if f.verdict == 'false_alarm' }}">{{ bi(ui.fb_false) }}</button>
      </div>{% endif %}
    </div>
  </summary>
  <div class="pad">
  {% if f.closeup %}<div class="closeup">
    <figure><img class="zoom" alt="{{ f.code }} {{ f.layer }}_{{ f.drawing }} 4x" src="{{ f.closeup.found }}"><figcaption>{{ bi(f.closeup.found_caption) }}</figcaption></figure>
    <figure>
      {% if f.closeup.kind == 'swatches' %}<div class="swatches">{% for s in f.closeup.swatches %}
        <div class="swatch"><div class="chip" style="background:{{ s.hex }}"></div>
          <p class="role">{{ bi(s.role) }}</p><p>{{ bi(s.name) }}</p><p>{{ s.rgb }}</p></div>{% endfor %}</div>
      {% elif f.closeup.expected %}<img class="zoom" alt="{{ f.code }} {{ f.layer }}_{{ f.drawing }} expected" src="{{ f.closeup.expected }}">{% endif %}
      <figcaption>{{ bi(f.closeup.expected_caption) }}</figcaption>
    </figure>
  </div>{% endif %}
  <div class="full full-{{ f.layer }}-{{ f.drawing }}" style="aspect-ratio:{{ width }}/{{ height }}">
    {% if f.box %}<div class="box" style="left:{{ f.box.left }};top:{{ f.box.top }};width:{{ f.box.width }};height:{{ f.box.height }}"></div>{% endif %}
  </div></div>
</details>
{% endmacro %}
"""
