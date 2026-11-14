"""The "plant and catch" page (Step 28): a big counter, an honest note that the mistakes were planted, and planted vs found side by side.
Japanese is the default; English is one click away. Self-contained (no network, no library). Served at /live by ``demo-live``."""

LIVE_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>仕込んで、見つける</title>
<style>
:root{--bg:#f6f5f2;--panel:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#d9d7d0;--ok:#1f7a4d;--bad:#c4332f;--warn:#c76a00;--accent:#1f6f5c}
@media (prefers-color-scheme:dark){:root{--bg:#18181b;--panel:#222226;--ink:#f1f1f3;--mute:#a0a0a8;--line:#3a3a40;--ok:#58c48a;--bad:#ff7a72;--warn:#ffa84a;--accent:#58c4a5}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic",sans-serif}
header{display:flex;justify-content:space-between;align-items:center;padding:12px 18px;border-bottom:1px solid var(--line);background:var(--panel)}
button{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:10px;padding:8px 16px;cursor:pointer}button.primary{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:600}
main{max-width:1250px;margin:0 auto;padding:18px}
.note{background:#fff4e0;color:#5a3b00;border:1px solid #f0c987;border-radius:10px;padding:10px 14px;font-size:14px}
@media (prefers-color-scheme:dark){.note{background:#3a2f1a;color:#ffd9a0;border-color:#6b5427}}
.big{text-align:center;margin:26px 0}.big .n{font-size:clamp(40px,8vw,84px);font-weight:800;letter-spacing:.02em}.big .sub{color:var(--mute);font-size:18px;margin-top:4px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media (max-width:800px){.cols{grid-template-columns:1fr}}
.col{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px}.col h2{font-size:17px;margin:0 0 4px}.col .sub{color:var(--mute);font-size:13px;margin-bottom:8px}
.row{display:flex;gap:10px;align-items:center;border:1px solid var(--line);border-radius:10px;padding:8px 10px;margin:6px 0;cursor:pointer}.row:hover{border-color:var(--accent)}
.badge{font-size:12px;font-weight:700;padding:2px 8px;border-radius:999px;white-space:nowrap}.b-ok{background:var(--ok);color:#fff}.b-miss{background:var(--bad);color:#fff}.b-fa{background:var(--warn);color:#fff}.b-hid{background:var(--line);color:var(--mute)}
.row small{color:var(--mute);display:block}.pic{margin:6px 0 2px}.pic img{max-width:100%;border-radius:8px;border:1px solid var(--line)}
.hidden{filter:blur(6px);user-select:none}
</style></head><body>
<header><div><b id="title"></b></div><div><a id="rev" href="/review" hidden style="margin-right:12px;color:var(--accent);font-weight:700"></a><button id="lang">English</button></div></header>
<main>
<div class="note" id="note"></div>
<div class="big"><div class="n" id="count">?</div><div class="sub" id="line"></div><div style="margin-top:14px"><button class="primary" id="reveal"></button></div></div>
<div class="cols">
 <div class="col"><h2 id="h1"></h2><div class="sub" id="s1"></div><div id="planted"></div></div>
 <div class="col"><h2 id="h2"></h2><div class="sub" id="s2"></div><div id="found"></div></div>
</div>
</main>
<script>
const T="__TOKEN__";
const S={ja:{title:"仕込んで、見つける",reveal:"答え合わせ（仕込んだミスを見る）",lang:"English",h1:"仕込んだミス（私たちが意図的に入れたもの）",s1:"本物のミスではありません。コピーに仕込みました。",h2:"Passatoが見つけたもの",s2:"確信度0.6以上のみ",
 hid:"答え合わせを押すまで非表示",ok:"検出",miss:"見逃し",fa:"誤検出",planted:"仕込み",none:"なし",unknown:"？"},
 en:{title:"Plant and catch",reveal:"Reveal the planted mistakes",lang:"日本語",h1:"Planted mistakes (put in by us on purpose)",s1:"Not real mistakes. Planted in a copy.",h2:"What Passato found",s2:"Confidence 0.6 or higher only",
 hid:"Hidden until you press reveal",ok:"found",miss:"missed",fa:"false alarm",planted:"planted",none:"none",unknown:"?"}};
let lang="ja";try{lang=localStorage.getItem("ac_lang")||"ja"}catch(e){}
let R=null,shown=false;const $=id=>document.getElementById(id);
async function api(p,b){const r=await fetch(p,{method:"POST",headers:{"X-AnimeCheck-Token":T,"Content-Type":"application/json"},body:JSON.stringify(b||{})});if(!r.ok)throw new Error(await r.text());return r.json()}
const label=i=>lang==="ja"?i.label_ja:i.label_en, where=i=>lang==="ja"?i.where_ja:i.where_en;
function counter(){const n=R.planted.length,m=R.matched.length;return shown?(lang==="ja"?`${n}件中${m}件検出`:`${m} of ${n} found`):S[lang].unknown}
function build(){const t=S[lang];$("rev").hidden=R.kind!=="video";$("rev").textContent=lang==="ja"?"▶ レビュー再生":"▶ Review playback";document.documentElement.lang=lang;document.title=t.title;$("title").textContent=t.title;$("lang").textContent=t.lang;$("reveal").textContent=t.reveal;$("reveal").hidden=shown;
 $("h1").textContent=t.h1;$("s1").textContent=t.s1;$("h2").textContent=t.h2;$("s2").textContent=t.s2;$("note").textContent=lang==="ja"?R.note_ja:R.note_en;
 $("count").textContent=counter();$("line").textContent=shown?(lang==="ja"?R.headline_ja:R.headline_en):(lang==="ja"?`${R.frames.toLocaleString()}フレームを検査しました`:`${R.frames.toLocaleString()} frames checked`);
 const matchedP=new Map(R.matched.map(([p,f])=>[p,f])),matchedF=new Set(R.matched.map(([p,f])=>f));
 const P=$("planted");P.innerHTML="";R.planted.forEach((it,i)=>{const d=document.createElement("div");d.className="row"+(shown?"":" hidden");
  const st=shown?(matchedP.has(i)?`<span class="badge b-ok">${t.ok}</span>`:`<span class="badge b-miss">${t.miss}</span>`):`<span class="badge b-hid">${t.planted}</span>`;
  d.innerHTML=`${st}<div><b>${shown?label(it):"■■■■"}</b><small>${shown?where(it):t.hid}</small><div class="pic"></div></div>`;
  if(shown)d.onclick=()=>pic(d,"planted",i);P.appendChild(d)});
 const F=$("found");F.innerHTML="";if(!R.found.length)F.textContent=t.none;R.found.forEach((it,i)=>{const d=document.createElement("div");d.className="row";
  const st=shown?(matchedF.has(i)?`<span class="badge b-ok">${t.ok}</span>`:`<span class="badge b-fa">${t.fa}</span>`):"";
  d.innerHTML=`${st}<div><b>${label(it)}</b><small>${where(it)} · ${Math.round((it.confidence||0)*100)}%</small><div class="pic"></div></div>`;d.onclick=()=>pic(d,"found",i);F.appendChild(d)})}
async function pic(row,side,i){const box=row.querySelector(".pic");if(box.firstChild){box.innerHTML="";return}const r=await api("/api/live/thumb",{side,index:i});const im=document.createElement("img");im.alt="";im.src=r.image;box.appendChild(im)}
$("reveal").onclick=()=>{shown=true;build()};$("lang").onclick=()=>{lang=lang==="ja"?"en":"ja";try{localStorage.setItem("ac_lang",lang)}catch(e){}build()};
(async()=>{R=await api("/api/live/result");build()})();
</script></body></html>
"""
