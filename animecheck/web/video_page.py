"""The video view (SPEC 15.7): play and pause, frame stepping, a timeline with a marker per problem, and frames n-1, n and n+1 side by side
with the problem outlined. One self-contained page (no network, no library); Japanese is the default. Served at /video by ``serve-video``."""

VIDEO_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>動画チェック</title>
<style>
:root{--bg:#f6f5f2;--panel:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#d9d7d0;--high:#d93a3a;--medium:#e8871e;--low:#2f78d9;--accent:#1f6f5c}
@media (prefers-color-scheme:dark){:root{--bg:#18181b;--panel:#222226;--ink:#f1f1f3;--mute:#a0a0a8;--line:#3a3a40;--accent:#58c4a5}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic",sans-serif}
header{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid var(--line);background:var(--panel)}
h1{font-size:17px;margin:0}.sub{color:var(--mute);font-size:13px}
button{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:8px;padding:6px 12px;cursor:pointer}
button:hover{border-color:var(--accent)}button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
main{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:16px;padding:16px;max-width:1500px;margin:0 auto}
@media (max-width:900px){main{grid-template-columns:1fr}}
.stage{position:relative;background:#000;border-radius:10px;overflow:hidden;line-height:0}
.stage img{width:100%;height:auto;display:block}.ov{position:absolute;border:3px solid var(--high);pointer-events:none;box-shadow:0 0 0 1px #fff8}
.bar{display:flex;gap:8px;align-items:center;margin:10px 0;flex-wrap:wrap}.tc{font-variant-numeric:tabular-nums;font-weight:600}
.tl{position:relative;height:34px;background:var(--panel);border:1px solid var(--line);border-radius:8px;cursor:pointer;margin-top:6px}
.tl .shot{position:absolute;top:0;bottom:0;width:1px;background:var(--mute);opacity:.5}.tl .head{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink)}
.tl .mk{position:absolute;top:6px;width:10px;height:22px;margin-left:-5px;border-radius:3px;border:0;padding:0}
.mk.high{background:var(--high)}.mk.medium{background:var(--medium)}.mk.low{background:var(--low)}.mk.dim{opacity:.45}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px}
.list{display:flex;flex-direction:column;gap:6px;max-height:70vh;overflow:auto}
.item{display:block;text-align:left;width:100%;border-left:5px solid var(--low)}.item.high{border-left-color:var(--high)}.item.medium{border-left-color:var(--medium)}
.item small{display:block;color:var(--mute)}.tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:12px}
.tile{position:relative;line-height:0;background:#000;border-radius:8px;overflow:hidden}.tile img{width:100%;display:block}
.tile b{position:absolute;left:6px;top:6px;background:#000a;color:#fff;font-size:12px;padding:1px 6px;border-radius:4px;line-height:1.4}
.fb{display:flex;gap:8px;margin-top:8px;align-items:center}.fb button.on{background:var(--accent);color:#fff;border-color:var(--accent)}.fb button.bad.on{background:var(--high);border-color:var(--high)}.mark{margin-left:6px;font-weight:700}
.note{color:var(--mute);font-size:12px;margin-top:10px}.ok{color:var(--accent);font-weight:600}
</style></head><body>
<header><div><h1 id="title"></h1><div class="sub" id="meta"></div></div><div><button id="lang">English</button></div></header>
<main>
<section>
  <div class="stage"><img id="frame" alt=""><div class="ov" id="ov" hidden></div></div>
  <div class="bar"><button id="prev">◀</button><button id="play" class="primary"></button><button id="next">▶</button>
    <button id="pprev">▲</button><button id="pnext">▼</button><span class="tc" id="tc"></span><span class="sub" id="shotlbl"></span></div>
  <div class="tl" id="tl"></div>
  <div class="panel" id="detail" style="margin-top:12px" hidden><div id="dmsg"></div><div class="tiles" id="tiles"></div></div>
  <div class="note" id="keys"></div><div class="note" id="credit"></div>
</section>
<aside class="panel"><div id="count" style="font-weight:600;margin-bottom:8px"></div><div class="list" id="list"></div></aside>
</main>
<script>
const T="__TOKEN__";
const S={ja:{title:"動画チェック",play:"▶ 再生",pause:"❚❚ 一時停止",keys:"スペース：再生/停止　←→：コマ送り　↑↓：問題へ移動　タイムラインをクリック：その位置へ",shot:"ショット",problems:n=>n?`問題 ${n}件`:"問題は見つかりませんでした（合格）",
 low:"低確信",expect:"期待",found:"実際",frames:"前のコマ・このコマ・次のコマ",lang:"English",loading:"読み込み中…",none:"問題はありません",right:"正しい",wrong:"誤検出",judge:"この指摘は？",nosave:"（この画面では保存先がありません）"},
 en:{title:"Video check",play:"▶ Play",pause:"❚❚ Pause",keys:"Space: play/pause   ←→: step a frame   ↑↓: previous/next problem   click the timeline to jump",shot:"Shot",problems:n=>n?`${n} problem(s)`:"No problems found (pass)",
 low:"low confidence",expect:"Expected",found:"Found",frames:"Frames before, at and after",lang:"日本語",loading:"Loading…",none:"No problems",right:"Correct",wrong:"False alarm",judge:"Is this flag right?",nosave:"(no place to save here)"}};
let lang="ja";try{lang=localStorage.getItem("ac_lang")||"ja"}catch(e){}
let info=null,rep=null,labels=null,sevs=null,cur=0,timer=null,sel=-1,fb={},canSave=false;const cache=new Map();
const $=id=>document.getElementById(id);
async function api(path,body){const r=await fetch(path,{method:"POST",headers:{"X-AnimeCheck-Token":T,"Content-Type":"application/json"},body:JSON.stringify(body||{})});if(!r.ok)throw new Error(await r.text());return r.json()}
function tc(f){const b=Math.max(1,Math.round(info.fps)),s=Math.floor(f/b),p=n=>String(n).padStart(2,"0");return `${p(Math.floor(s/3600))}:${p(Math.floor(s/60)%60)}:${p(s%60)}:${p(f%b)}`}
function shown(f){return f.confidence>=0.6}
function fkey(f){return f.code+"|"+f.frame+"|"+(f.bbox?f.bbox.join(","):"-")}
async function judge(f,v){if(!canSave)return;const cur_=fb[fkey(f)];const verdict=cur_===v?null:v;const r=await api("/api/video/feedback",{code:f.code,frame:f.frame,bbox:f.bbox,verdict});fb=r.feedback;build();if(sel>=0)open_(sel)}
async function frames(idx,width){const need=idx.filter(i=>i>=0&&i<info.frame_count&&!cache.has(i+":"+width));
  if(need.length){const r=await api("/api/video/frames",{indices:need,width});r.images.forEach((u,k)=>cache.set(need[k]+":"+width,u));
  while(cache.size>400)cache.delete(cache.keys().next().value)}
  return idx.map(i=>cache.get(i+":"+width)||"")}
async function show(i){cur=Math.max(0,Math.min(info.frame_count-1,i));const [u]=await frames([cur],640);if(u)$("frame").src=u;draw()}
function draw(){const t=S[lang];$("tc").textContent=tc(cur)+"  #"+cur;const sh=rep.shots.find(s=>cur>=s.start&&cur<=s.end);$("shotlbl").textContent=sh?`${t.shot} ${sh.index+1} / ${rep.shots.length}`:"";
  $("tl").querySelector(".head").style.left=(cur/Math.max(1,info.frame_count-1)*100)+"%";
  const f=rep.flags.find(x=>x.frames.includes(cur)&&true),ov=$("ov");
  if(f&&f.bbox){const im=$("frame"),k=im.clientWidth/info.width;ov.hidden=false;ov.style.cssText=`left:${f.bbox[0]*k}px;top:${f.bbox[1]*k}px;width:${f.bbox[2]*k}px;height:${f.bbox[3]*k}px`}else ov.hidden=true}
function build(){const t=S[lang];document.documentElement.lang=lang;document.title=t.title;$("title").textContent=t.title;$("lang").textContent=t.lang;$("keys").textContent=t.keys;
  $("meta").textContent=`${info.name} · ${info.width}×${info.height} · ${info.fps} fps · ${info.frame_count}`;$("play").textContent=timer?t.pause:t.play;
  const tl=$("tl");tl.innerHTML='<div class="head"></div>';const n=Math.max(1,info.frame_count-1);
  rep.shots.slice(1).forEach(s=>{const d=document.createElement("div");d.className="shot";d.style.left=(s.start/n*100)+"%";d.title=`${t.shot} ${s.index+1}  ${s.start_tc}`;tl.appendChild(d)});
  rep.flags.forEach((f,k)=>{const b=document.createElement("button");b.className=`mk ${f.severity}`+(shown(f)?"":" dim");b.style.left=(f.frame/n*100)+"%";b.title=`${f.time}  ${labels[lang][f.code]}`;b.onclick=e=>{e.stopPropagation();open_(k)};tl.appendChild(b)});
  const sh=rep.flags.filter(shown);$("count").textContent=t.problems(sh.length);const L=$("list");L.innerHTML="";
  rep.flags.forEach((f,k)=>{const b=document.createElement("button");b.className=`item ${f.severity}`;const m=fb[fkey(f)];b.innerHTML=`<b>${f.time}</b> ${labels[lang][f.code]} <span class="sub">${Math.round(f.confidence*100)}%${shown(f)?"":" · "+t.low}</span>${m?`<span class="mark">${m==="correct"?"✓":"✗"}</span>`:""}<small>${lang==="ja"?f.message_ja:f.message_en}</small>`;b.onclick=()=>open_(k);L.appendChild(b)});
  draw()}
async function open_(k){sel=k;const f=rep.flags[k],t=S[lang];await show(f.frame);const ids=[f.frames[0]-1,f.frames[0],f.frames[f.frames.length-1]+1];const u=await frames(ids,480);
  $("detail").hidden=false;$("dmsg").innerHTML=`<b>${f.time}</b> · ${labels[lang][f.code]} <span class="sub">(${Math.round(f.confidence*100)}%)</span><div>${lang==="ja"?f.message_ja:f.message_en}</div><div class="sub">${t.expect}: ${f.expected} / ${t.found}: ${f.found}</div><div class="fb"><span class="sub">${t.judge}</span><button id="fbok" class="${fb[fkey(f)]==="correct"?"on":""}">${t.right}</button><button id="fbno" class="bad ${fb[fkey(f)]==="false_alarm"?"on":""}">${t.wrong}</button>${canSave?"":`<span class="sub">${t.nosave}</span>`}</div>`;
  $("fbok").onclick=()=>judge(f,"correct");$("fbno").onclick=()=>judge(f,"false_alarm");
  const tiles=$("tiles");tiles.innerHTML="";ids.forEach((i,j)=>{const d=document.createElement("div");d.className="tile";d.innerHTML=`<img alt=""><b>${i>=0&&i<info.frame_count?tc(i)+" #"+i:"—"}</b>`;d.querySelector("img").src=u[j];
    if(f.bbox){const o=document.createElement("div");o.className="ov";o.style.borderColor=j===1?"var(--high)":"#3c3";o.style.left=(f.bbox[0]/info.width*100)+"%";o.style.top=(f.bbox[1]/info.height*100)+"%";o.style.width=(f.bbox[2]/info.width*100)+"%";o.style.height=(f.bbox[3]/info.height*100)+"%";d.appendChild(o)}tiles.appendChild(d)})}
function stop(){if(timer){clearInterval(timer);timer=null}$("play").textContent=S[lang].play}
async function prefetch(){const idx=[];for(let i=cur;i<Math.min(info.frame_count,cur+48);i++)if(!cache.has(i+":640"))idx.push(i);if(idx.length)await frames(idx,640)}
async function play(){if(timer){stop();return}$("play").textContent=S[lang].loading;await prefetch();$("play").textContent=S[lang].pause;let busy=false;
  timer=setInterval(async()=>{if(busy)return;if(cur>=info.frame_count-1){stop();return}busy=true;if(!cache.has((cur+12)+":640"))prefetch();await show(cur+1);busy=false},1000/info.fps)}
function jump(dir){const fs=rep.flags.map((f,k)=>[f.frame,k]).sort((a,b)=>a[0]-b[0]);const c=dir>0?fs.find(x=>x[0]>cur):[...fs].reverse().find(x=>x[0]<cur);if(c)open_(c[1])}
$("prev").onclick=()=>{stop();show(cur-1)};$("next").onclick=()=>{stop();show(cur+1)};$("play").onclick=play;$("pprev").onclick=()=>{stop();jump(-1)};$("pnext").onclick=()=>{stop();jump(1)};
$("tl").onclick=e=>{const r=$("tl").getBoundingClientRect();stop();show(Math.round((e.clientX-r.left)/r.width*(info.frame_count-1)))};
$("lang").onclick=()=>{lang=lang==="ja"?"en":"ja";try{localStorage.setItem("ac_lang",lang)}catch(e){}build();if(sel>=0)open_(sel)};
document.addEventListener("keydown",e=>{if(e.key===" "){e.preventDefault();play()}else if(e.key==="ArrowLeft"){stop();show(cur-1)}else if(e.key==="ArrowRight"){stop();show(cur+1)}else if(e.key==="ArrowUp"){e.preventDefault();stop();jump(-1)}else if(e.key==="ArrowDown"){e.preventDefault();stop();jump(1)}});
window.addEventListener("resize",draw);
(async()=>{const r=await api("/api/video/info");info=r.info;rep=r.report;labels=r.labels;fb=r.feedback||{};canSave=!!r.can_save;$("credit").textContent=r.credit||"";await show(0);build();if(rep.flags.length){const k=rep.flags.findIndex(shown);open_(k>=0?k:0)}})();
</script></body></html>
"""
