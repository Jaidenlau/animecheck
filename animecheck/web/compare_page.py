"""The version compare page (/compare): two versions of a cut (cut folders) or of a shot (video files), side by side, as an overlay, blinking, or as a difference picture, with the
changed frames listed and the changes boxed. Both versions are only read. Japanese by default, English and Chinese on the switch."""

COMPARE_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passato</title>
<style>
:root{--paper:#f4f1ea;--ink:#17140f;--mute:#6b655a;--red:#d9381e;--ok:#2b7a4b}
[hidden]{display:none!important}*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.55 system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Noto Sans JP","PingFang SC",sans-serif}
button{font:inherit;color:var(--ink);background:transparent;border:1px solid var(--ink);padding:5px 14px;cursor:pointer}button:hover:not(:disabled){background:var(--ink);color:var(--paper)}button:disabled{opacity:.4;cursor:default}
button.on{background:var(--ink);color:var(--paper)}
input{font:inherit;color:var(--ink);background:#fff;border:1px solid var(--ink);padding:5px 8px;max-width:100%}
.top{display:flex;align-items:center;gap:20px;padding:12px 24px;border-bottom:1px solid var(--ink)}.wm{font:400 26px/1 Georgia,"Times New Roman",serif}.wm i{color:var(--red);font-style:normal}.sp{flex:1}
main{max-width:1500px;margin:0 auto;padding:18px 24px 50px}h1{font:400 30px/1.2 Georgia,serif;margin:0 0 6px}.lead{color:var(--mute);margin:0 0 14px}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:10px 0}.row input.path{flex:1;min-width:240px}
.layout{display:grid;grid-template-columns:230px 1fr;gap:16px}@media(max-width:900px){.layout{grid-template-columns:1fr}}
.list{border:1px solid var(--ink);background:#fff;max-height:640px;overflow:auto}.list button{display:flex;justify-content:space-between;width:100%;border:0;border-bottom:1px solid rgba(23,20,15,.18);text-align:left;padding:6px 10px}
.list button.cur{background:var(--ink);color:var(--paper)}.list small{opacity:.7}
.stage{border:1px solid var(--ink);background:#fff;padding:10px;min-height:300px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:10px}.pair.one{grid-template-columns:1fr}
.pic{position:relative;line-height:0}.pic img{width:100%;height:auto;display:block;border:1px solid rgba(23,20,15,.25)}.pic .box{position:absolute;border:2px solid #ff00c8;pointer-events:none}.pic .tag{position:absolute;left:6px;top:6px;line-height:1.3;background:var(--ink);color:var(--paper);padding:1px 8px;font-size:12px}
.ov{position:relative}.ov .top2{position:absolute;inset:0}.ov .top2 img{border:0}
.msg{color:var(--mute);padding:20px}.err{color:var(--red)}.langs button{margin-left:4px}.hint{color:var(--mute);font-size:12.5px;margin-top:8px}
</style></head><body>
<div class="top"><span class="wm">Passato<i>.</i></span><span id="sub"></span><span class="sp"></span><span class="langs"><button data-l="ja">日本語</button><button data-l="en">EN</button><button data-l="zh">中文</button></span></div>
<main>
<h1 id="h1"></h1><p class="lead" id="lead"></p>
<div class="row"><input class="path" id="pa"><input class="path" id="pb"><button id="go"></button></div>
<div id="status" class="msg" hidden></div>
<div class="layout" id="work" hidden>
 <div><div class="row"><b id="lh"></b></div><div class="list" id="list"></div></div>
 <div>
  <div class="row"><span id="modes"></span><span class="sp"></span><span id="pos"></span><button id="prev">←</button><button id="next">→</button></div>
  <div class="row" id="ovrow" hidden><span id="ovl"></span><input type="range" id="slider" min="0" max="100" value="50" style="width:260px"></div>
  <div class="stage" id="stage"></div>
  <div class="hint" id="hint"></div>
 </div>
</div>
</main>
<script>
const TOKEN="__TOKEN__";
const TX={
ja:{h1:"バージョン比較",lead:"同じカット（またはショット）の2つのバージョンを並べて、重ねて、点滅させて、違いを探します。どちらのファイルも書き換えません。",a:"バージョンA（カットフォルダか動画ファイルのパス）",b:"バージョンB",go:"比べる",
 side:"並べる",overlay:"重ねる",blink:"点滅",diff:"差分",lh:"違いのあるコマ",none:"違いは見つかりませんでした",only_a:"Aだけにあるコマ",only_b:"Bだけにあるコマ",pos:"コマ",scan:"比べています…",
 hint:"← → コマ送り / S 並べる / O 重ねる / B 点滅 / D 差分。ピンクの枠が違いのある場所です。",missing:"このバージョンにはこのコマがありません",both:"AとBの両方を入力してください",chg:"違いのあるコマ："},
en:{h1:"Version compare",lead:"Two versions of the same cut (or shot), side by side, overlaid, blinking, with the differences found. Neither file is changed.",a:"Version A (path of a cut folder or a video file)",b:"Version B",go:"Compare",
 side:"Side by side",overlay:"Overlay",blink:"Blink",diff:"Difference",lh:"Frames that differ",none:"No differences found",only_a:"Only in A",only_b:"Only in B",pos:"Frame",scan:"Comparing…",
 hint:"← → step / S side by side / O overlay / B blink / D difference. Pink boxes mark where they differ.",missing:"This version has no such frame",both:"Enter both A and B",chg:"Frames that differ: "},
zh:{h1:"版本对比",lead:"把同一镜头（或片段）的两个版本并排、叠加、闪烁对比，找出差异。不会修改任何文件。",a:"版本A（镜头文件夹或视频文件的路径）",b:"版本B",go:"对比",
 side:"并排",overlay:"叠加",blink:"闪烁",diff:"差异",lh:"有差异的帧",none:"没有发现差异",only_a:"仅A有",only_b:"仅B有",pos:"帧",scan:"正在对比…",
 hint:"← → 逐帧 / S 并排 / O 叠加 / B 闪烁 / D 差异。粉色框是差异所在。",missing:"此版本没有这一帧",both:"请填写A和B",chg:"有差异的帧："}};
let L=(localStorage.getItem("ac_lang")||"ja"),S={cmp:null,cur:null,mode:"side",data:null,blink:null,phase:0};
const $=id=>document.getElementById(id),t=k=>TX[L][k];
function api(path,body){return fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-AnimeCheck-Token":TOKEN},body:JSON.stringify(body)}).then(async r=>{const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.detail||r.status);return j})}
function paint(){document.documentElement.lang=L;for(const k of["h1","lead","lh","hint"])$(k).textContent=t(k);$("pa").placeholder=t("a");$("pb").placeholder=t("b");$("go").textContent=t("go");
 document.querySelectorAll(".langs button").forEach(b=>b.classList.toggle("on",b.dataset.l===L));
 $("modes").innerHTML="";for(const m of["side","overlay","blink","diff"]){const b=document.createElement("button");b.textContent=t(m);b.className=S.mode===m?"on":"";b.onclick=()=>{S.mode=m;paint();show()};$("modes").append(b);}
 $("ovrow").hidden=S.mode!=="overlay";$("ovl").textContent="A ⟷ B";
 if(S.cmp)list()}
function list(){const box=$("list");box.innerHTML="";if(!S.cmp.changes.length){box.innerHTML='<div class="msg">'+t("none")+'</div>';return}
 for(const c of S.cmp.changes){const b=document.createElement("button");b.className=c.frame===S.cur?"cur":"";const tag=c.only_in?(c.only_in==="a"?t("only_a"):t("only_b")):Math.round(c.share*1000)/10+"%";
  b.innerHTML="<span>"+t("pos")+" "+c.frame+"</span><small>"+tag+"</small>";b.onclick=()=>go(c.frame);box.append(b)}}
async function go(f){S.cur=f;list();$("pos").textContent=t("pos")+" "+f;stopBlink();
 try{S.data=await api("/api/compare/frame",{a:$("pa").value,b:$("pb").value,frame:f})}catch(e){$("stage").innerHTML='<div class="msg err">'+e.message+'</div>';return}show()}
function boxes(){const c=S.cmp.changes.find(x=>x.frame===S.cur);return c&&c.boxes?c.boxes:[]}
function pic(src,tag,withBoxes){if(!src)return'<div class="msg">'+t("missing")+'</div>';let h='<div class="pic"><img src="'+src+'"><span class="tag">'+tag+'</span>';if(withBoxes)for(const b of boxes())h+='<i class="box" style="left:'+b[0]*100+'%;top:'+b[1]*100+'%;width:'+b[2]*100+'%;height:'+b[3]*100+'%"></i>';return h+"</div>"}
function stopBlink(){if(S.blink){clearInterval(S.blink);S.blink=null}}
function show(){if(!S.data)return;stopBlink();const d=S.data,st=$("stage");
 if(S.mode==="side")st.innerHTML='<div class="pair">'+pic(d.a,"A",false)+pic(d.b,"B",true)+"</div>";
 else if(S.mode==="diff")st.innerHTML='<div class="pair one">'+pic(d.diff||d.b||d.a,"A→B",true)+"</div>";
 else if(S.mode==="overlay"){const v=$("slider").value;st.innerHTML='<div class="pic ov"><img src="'+(d.a||d.b)+'"><div class="top2" style="opacity:'+v/100+'"><img src="'+(d.b||d.a)+'"></div><span class="tag">A '+(100-v)+"% · B "+v+"%</span></div>";}
 else{S.phase=0;const draw=()=>{st.innerHTML='<div class="pair one">'+pic(S.phase?d.b:d.a,S.phase?"B":"A",S.phase===1)+"</div>";S.phase^=1};draw();S.blink=setInterval(draw,650)}}
async function start(){if(!$("pa").value||!$("pb").value){$("status").hidden=false;$("status").textContent=t("both");return}
 $("status").hidden=false;$("status").className="msg";$("status").textContent=t("scan");$("work").hidden=true;
 try{S.cmp=await api("/api/compare/open",{a:$("pa").value,b:$("pb").value})}catch(e){$("status").className="msg err";$("status").textContent=e.message;return}
 $("status").hidden=true;$("work").hidden=false;S.cur=null;list();const f=S.cmp.changes.length?S.cmp.changes[0].frame:S.cmp.frames[0];if(f!==undefined)go(f);else $("stage").innerHTML=""}
function step(d){if(!S.cmp)return;const fr=S.cmp.changes.length?S.cmp.changes.map(c=>c.frame):S.cmp.frames;let i=fr.indexOf(S.cur);i=Math.min(fr.length-1,Math.max(0,i+d));go(fr[i])}
$("go").onclick=start;$("prev").onclick=()=>step(-1);$("next").onclick=()=>step(1);$("slider").oninput=()=>show();
document.querySelectorAll(".langs button").forEach(b=>b.onclick=()=>{L=b.dataset.l;try{localStorage.setItem("ac_lang",L)}catch(e){}paint();show()});
document.addEventListener("keydown",e=>{if(e.target.tagName==="INPUT"&&e.target.type!=="range")return;const k=e.key.toLowerCase();
 if(k==="arrowright")step(1);else if(k==="arrowleft")step(-1);else if(k==="s"||k==="o"||k==="b"||k==="d"){S.mode={s:"side",o:"overlay",b:"blink",d:"diff"}[k];paint();show()}});
const h=new URLSearchParams(location.hash.slice(1));if(h.get("a"))$("pa").value=h.get("a");if(h.get("b"))$("pb").value=h.get("b");
paint();if($("pa").value&&$("pb").value)start();
</script></body></html>
"""
