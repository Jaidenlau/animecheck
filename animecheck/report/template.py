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
footer { color:var(--mute); text-align:center; padding:24px 16px 40px; }
@media (max-width:520px) { img.thumb { width:84px; } }
</style>
<style>{{ image_css }}</style>
</head>
<body>
<header>
  <h1>{{ bi(ui.title) }} — {{ report.cut_id }}</h1>
  <button id="lang" type="button">{{ bi(ui.toggle) }}</button>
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
    </div>
  </summary>
  <div class="pad"><div class="full full-{{ f.layer }}-{{ f.drawing }}" style="aspect-ratio:{{ width }}/{{ height }}">
    {% if f.box %}<div class="box" style="left:{{ f.box.left }};top:{{ f.box.top }};width:{{ f.box.width }};height:{{ f.box.height }}"></div>{% endif %}
  </div></div>
</details>
{% endmacro %}
"""
