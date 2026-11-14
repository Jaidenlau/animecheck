"""The episode dashboard page (/episode): drop an episode (a clip, or a folder path), watch it being checked, and read which cuts or shots are 合格 and which need fixing.

A table you can sort (click a heading) and filter (all / 要修正 / 合格), a progress bar and the time that is left, a big result when it is done. Japanese by default, English and Chinese one click
away. A cut row opens the cut in the checker. Self-contained: no network, no library."""

EPISODE_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passato</title>
<style>
:root{--bg:#0c0a09;--glass:rgba(255,255,255,.055);--edge:rgba(255,255,255,.12);--ink:#f4efe9;--mute:#a69d94;--red:#ff4a2b;--red2:#ff7a4d;--ok:#3ddc97;--high:#ff4a2b;--medium:#ffb02e;--low:#5aa9ff}
[hidden]{display:none!important}*{box-sizing:border-box}
html,body{margin:0;min-height:100%}body{background:radial-gradient(1200px 700px at 80% -10%,rgba(255,74,43,.16),transparent 60%),var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Noto Sans JP","PingFang SC",sans-serif}
.top{display:flex;align-items:center;gap:14px;padding:12px 24px;border-bottom:1px solid var(--edge)}.logo{display:flex;align-items:center;gap:10px;font-size:20px}.mark{display:inline-grid;place-items:center;width:32px;height:32px;border-radius:9px;background:linear-gradient(135deg,var(--red),var(--red2));color:#fff;font-weight:800}
.sp{flex:1}.langs button{font:inherit;border:1px solid var(--edge);background:var(--glass);color:var(--mute);border-radius:8px;padding:3px 10px;cursor:pointer;margin-left:5px}.langs button.on{background:var(--red);color:#fff;border-color:var(--red)}
main{max-width:1280px;margin:0 auto;padding:22px 24px 60px}
.glass{background:var(--glass);border:1px solid var(--edge);border-radius:16px}
.home{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:18px}.dz{min-height:300px;border:2px dashed rgba(255,255,255,.25);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;text-align:center;padding:24px;transition:all .2s}
.dz.over{border-color:var(--red);background:rgba(255,74,43,.1)}.dz .ico{font-size:56px}.dz h1{margin:0;font-size:26px}.dz p{margin:0;color:var(--mute)}
.side{padding:18px;display:flex;flex-direction:column;gap:10px}.side h2{margin:0;font-size:18px}.side p{margin:0;color:var(--mute);font-size:13.5px}
input[type=text]{width:100%;font:inherit;color:var(--ink);background:rgba(0,0,0,.35);border:1px solid var(--edge);border-radius:10px;padding:9px 12px}
button.primary{font:inherit;font-weight:700;background:linear-gradient(135deg,var(--red),var(--red2));color:#fff;border:0;border-radius:11px;padding:9px 20px;cursor:pointer}button.primary:disabled{opacity:.4;cursor:default}
button.ghost{font:inherit;border:1px solid var(--edge);background:var(--glass);color:var(--ink);border-radius:10px;padding:6px 14px;cursor:pointer}button.ghost:hover{border-color:rgba(255,255,255,.4)}
.list{max-height:170px;overflow:auto;border:1px solid var(--edge);border-radius:10px}.list div{padding:6px 12px;cursor:pointer;border-top:1px solid var(--edge)}.list div:first-child{border-top:0}.list div:hover{background:rgba(255,255,255,.07)}.list .cut{color:var(--ok)}
.err{color:#ff9d8a}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:14px}.stat{padding:12px 18px}.stat small{color:var(--mute);letter-spacing:.06em}.stat b{display:block;font-size:40px;line-height:1.1;font-variant-numeric:tabular-nums}.stat .red{color:var(--red2)}.stat .green{color:var(--ok)}
.prog{padding:14px 18px;display:flex;flex-direction:column;gap:8px;margin-bottom:14px}.bar{height:12px;border-radius:99px;background:rgba(255,255,255,.1);overflow:hidden}.bar i{display:block;height:100%;width:0;border-radius:99px;background:linear-gradient(90deg,var(--red),var(--medium));transition:width .3s}
.bar.done i{background:linear-gradient(90deg,#3ddc97,#9af0c8)}.prog .line{display:flex;justify-content:space-between;gap:12px;color:var(--mute)}.prog .line b{color:var(--ink)}
.result{padding:16px 22px;margin-bottom:14px;font-size:28px;font-weight:800;display:flex;gap:14px;align-items:center}.result.pass{color:var(--ok);border-color:rgba(61,220,151,.5);background:rgba(61,220,151,.08)}.result.fail{color:var(--red2);border-color:rgba(255,74,43,.5);background:rgba(255,74,43,.08)}.result small{font-size:15px;font-weight:500;color:var(--mute)}
.bar2{display:flex;gap:8px;align-items:center;margin-bottom:10px;flex-wrap:wrap}.bar2 .grow{flex:1}.bar2 button.on{background:var(--red);border-color:var(--red);color:#fff}
table{width:100%;border-collapse:collapse}th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--edge);white-space:nowrap}th{color:var(--mute);font-weight:600;cursor:pointer;user-select:none;position:sticky;top:0;background:#14110f}th:hover{color:var(--ink)}th.sorted{color:var(--ink)}th .ar{color:var(--red2);margin-left:4px}
td.num{text-align:right;font-variant-numeric:tabular-nums}th.num{text-align:right}tbody tr{transition:background .2s}tbody tr.go{cursor:pointer}tbody tr.go:hover{background:rgba(255,255,255,.06)}
.chip{display:inline-block;border-radius:99px;padding:1px 12px;font-size:13px;font-weight:700}.chip.pass{background:rgba(61,220,151,.2);color:var(--ok)}.chip.fail{background:rgba(255,74,43,.22);color:#ffb8a8}.chip.run{background:rgba(255,176,46,.2);color:var(--medium)}.chip.queue{background:rgba(255,255,255,.1);color:var(--mute)}.chip.error{background:#7a1d12;color:#fff}
.sev{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}.sev.high{background:var(--high)}.sev.medium{background:var(--medium)}.sev.low{background:var(--low)}
.tw{max-height:62vh;overflow:auto;padding:0 4px}.nm{max-width:360px;overflow:hidden;text-overflow:ellipsis}
@media (max-width:820px){.home{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,1fr)}}
</style></head><body>
<div class="top"><div class="logo"><span class="mark">P</span><b>Passato</b></div><span id="title" class="mute"></span><div class="sp"></div><div class="langs"><button data-l="ja">日本語</button><button data-l="en">English</button><button data-l="zh">中文</button></div></div>
<main>
<section class="home" id="home">
 <div class="dz glass" id="dz"><div class="ico">🎞</div><h1 id="dzh"></h1><p id="dzp"></p><button class="primary" id="pick"></button><input type="file" id="file" accept=".mp4,.mov,video/mp4,video/quicktime" hidden></div>
 <div class="side glass"><h2 id="fh"></h2><p id="fp"></p><input type="text" id="path" spellcheck="false" autocomplete="off"><div style="display:flex;gap:8px"><button class="primary" id="go"></button><button class="ghost" id="browse"></button></div>
  <div class="list" id="list" hidden></div><div class="err" id="err"></div></div>
</section>
<section id="dash" hidden>
 <div class="stats"><div class="stat glass"><small id="s1"></small><b class="green" id="n1">0</b></div><div class="stat glass"><small id="s2"></small><b class="red" id="n2">0</b></div><div class="stat glass"><small id="s3"></small><b id="n3">0</b></div><div class="stat glass"><small id="s4"></small><b id="n4">0</b></div></div>
 <div class="prog glass"><div class="bar" id="bar"><i id="fill"></i></div><div class="line"><span id="pl"></span><span id="eta"></span></div></div>
 <div class="result glass" id="result" hidden><span id="rt"></span><small id="rs"></small></div>
 <div class="bar2"><button class="ghost" data-f="all"></button><button class="ghost" data-f="needs"></button><button class="ghost" data-f="pass"></button><span class="grow"></span><button class="ghost" id="again"></button></div>
 <div class="glass tw"><table><thead id="thead"></thead><tbody id="tbody"></tbody></table></div>
</section>
</main>
<script>
const TK="__TOKEN__";
const D={ja:{title:"エピソードの検査",dz_h:"ここに動画をドラッグ＆ドロップ",dz_p:"mp4・mov。ショットごとに、合格か要修正かを一覧にします。",pick:"ファイルを選ぶ",fh:"エピソードのフォルダ",fp:"カットのフォルダが入ったフォルダのパスを入力するか、「参照」で選んでください。",ph:"/Users/…/エピソード",go:"検査する",browse:"参照…",use:"このフォルダを検査",up:"↑ 上へ",
 s1:"合格",s2:"要修正",s3:"検査中・待機",s4:"エラー",progress:"{d} / {t} {u}",eta:"残り 約{x}",etaw:"計算中…",done:"完了",took:"{s}秒で完了",cutu:"カット",shotu:"ショット",
 all:"すべて",needs:"要修正",pass:"合格",again:"別のエピソード",idx:"#",name:"名前",kind:"種別",status:"状態",res:"結果",high:"重大",medium:"修正",low:"確認",secs:"秒",frames:"コマ",range:"範囲",
 cut:"カット",shot:"ショット",queued:"待機",running:"検査中",ok:"合格",need:"要修正 {n}件",err:"エラー",allpass:"全て合格",somefail:"要修正のカットがあります",somefailshot:"要修正のショットがあります",resultsub:"合格 {p} · 要修正 {n}",open:"クリックでカットを開く",hidden:"表示基準未満 {n}件"},
 en:{title:"Episode check",dz_h:"Drag and drop a clip here",dz_p:"mp4 or mov. Every shot is listed as pass or needs fixing.",pick:"Choose a file",fh:"Episode folder",fp:"Type the path of the folder that holds the cut folders, or press Browse.",ph:"/Users/…/episode",go:"Check",browse:"Browse…",use:"Check this folder",up:"↑ Up",
 s1:"PASS",s2:"NEEDS FIXING",s3:"CHECKING / WAITING",s4:"ERRORS",progress:"{d} / {t} {u}",eta:"about {x} left",etaw:"estimating…",done:"Done",took:"done in {s} s",cutu:"cuts",shotu:"shots",
 all:"All",needs:"Needs fixing",pass:"Pass",again:"Another episode",idx:"#",name:"Name",kind:"Type",status:"Status",res:"Result",high:"Critical",medium:"Fix",low:"Review",secs:"s",frames:"Frames",range:"Range",
 cut:"cut",shot:"shot",queued:"Waiting",running:"Checking",ok:"Pass",need:"{n} to fix",err:"Error",allpass:"All passed",somefail:"Some cuts need fixing",somefailshot:"Some shots need fixing",resultsub:"{p} pass · {n} need fixing",open:"Click to open the cut",hidden:"{n} below the line"},
 zh:{title:"整集检查",dz_h:"把视频拖放到这里",dz_p:"mp4、mov。按镜头列出合格或需要修改。",pick:"选择文件",fh:"整集文件夹",fp:"输入包含各镜头文件夹的文件夹路径，或点击“浏览”。",ph:"/Users/…/整集",go:"开始检查",browse:"浏览…",use:"检查此文件夹",up:"↑ 上一级",
 s1:"合格",s2:"需要修改",s3:"检查中 / 等待",s4:"错误",progress:"{d} / {t} {u}",eta:"剩余约 {x}",etaw:"计算中…",done:"完成",took:"用时 {s} 秒完成",cutu:"个镜头",shotu:"个分镜",
 all:"全部",needs:"需要修改",pass:"合格",again:"检查另一集",idx:"#",name:"名称",kind:"类型",status:"状态",res:"结果",high:"严重",medium:"需修改",low:"建议确认",secs:"秒",frames:"帧数",range:"范围",
 cut:"镜头",shot:"分镜",queued:"等待",running:"检查中",ok:"合格",need:"{n} 处需修改",err:"错误",allpass:"全部合格",somefail:"有需要修改的镜头",somefailshot:"有需要修改的分镜",resultsub:"合格 {p} · 需修改 {n}",open:"点击打开该镜头",hidden:"低于标准 {n} 条"}};
let L="ja";try{const v=localStorage.getItem("passato-lang");if(D[v])L=v}catch(e){}
const $=id=>document.getElementById(id),t=(k,v)=>{let s=D[L][k];for(const a in v||{})s=s.split("{"+a+"}").join(v[a]);return s};
const S={job:null,st:null,sort:{key:"idx",dir:1},filter:"all"};
async function api(m,p,b){const r=await fetch(p,{method:m,headers:{"X-AnimeCheck-Token":TK,"Content-Type":"application/json"},body:b?JSON.stringify(b):undefined});let d=null;try{d=await r.json()}catch(e){}if(!r.ok)throw new Error((d&&d.detail)||r.statusText);return d}
const fmtT=s=>{s=Math.round(s);const m=Math.floor(s/60),x=s%60;return L==="ja"?(m?`${m}分${x}秒`:`${x}秒`):L==="zh"?(m?`${m} 分 ${x} 秒`:`${x} 秒`):(m?`${m} min ${x} s`:`${x} s`)};
function texts(){document.documentElement.lang=L;$("title").textContent=t("title");$("dzh").textContent=t("dz_h");$("dzp").textContent=t("dz_p");$("pick").textContent=t("pick");$("fh").textContent=t("fh");$("fp").textContent=t("fp");$("path").placeholder=t("ph");$("go").textContent=t("go");$("browse").textContent=t("browse");
 $("s1").textContent=t("s1");$("s2").textContent=t("s2");$("s3").textContent=t("s3");$("s4").textContent=t("s4");$("again").textContent=t("again");document.querySelectorAll(".langs button").forEach(b=>b.classList.toggle("on",b.dataset.l===L));
 document.querySelectorAll("[data-f]").forEach(b=>{b.textContent=t(b.dataset.f);b.classList.toggle("on",b.dataset.f===S.filter)})}
document.querySelectorAll(".langs button").forEach(b=>b.onclick=()=>{L=b.dataset.l;try{localStorage.setItem("passato-lang",L)}catch(e){}texts();render()});
document.querySelectorAll("[data-f]").forEach(b=>b.onclick=()=>{S.filter=b.dataset.f;texts();render()});
// ---- starting
async function start(path){$("err").textContent="";try{const r=await api("POST","/api/episode/start",{path});S.job=r.job;S.st=null;$("home").hidden=true;$("dash").hidden=false;poll()}catch(e){$("err").textContent=e.message}}
function upload(file){return new Promise((res,rej)=>{const x=new XMLHttpRequest();x.open("PUT","/api/episode/upload?name="+encodeURIComponent(file.name));x.setRequestHeader("X-AnimeCheck-Token",TK);x.onload=()=>x.status===200?res(JSON.parse(x.responseText).path):rej(new Error(x.responseText));x.onerror=()=>rej(new Error("upload"));x.send(file)})}
async function handleFile(f){if(!f)return;$("err").textContent="";try{$("dzp").textContent="…";start(await upload(f))}catch(e){$("err").textContent=e.message;$("dzp").textContent=t("dz_p")}}
$("go").onclick=()=>{const p=$("path").value.trim();if(p)start(p)};$("path").addEventListener("keydown",e=>{if(e.key==="Enter")$("go").click()});
$("pick").onclick=()=>$("file").click();$("file").onchange=e=>handleFile(e.target.files[0]);
const dz=$("dz");["dragenter","dragover"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.add("over")}));["dragleave","drop"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.remove("over")}));
dz.addEventListener("drop",e=>{const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0];if(f)handleFile(f)});window.addEventListener("dragover",e=>e.preventDefault());window.addEventListener("drop",e=>e.preventDefault());
// ---- a small folder browser
async function browse(p){try{const r=await api("GET","/api/browse"+(p?"?path="+encodeURIComponent(p):""));const l=$("list");l.hidden=false;l.innerHTML="";$("path").value=r.path;
 if(r.parent){const u=document.createElement("div");u.textContent=t("up");u.onclick=()=>browse(r.parent);l.appendChild(u)}
 const use=document.createElement("div");use.className="cut";use.textContent="▶ "+t("use");use.onclick=()=>start(r.path);l.appendChild(use);
 r.entries.forEach(e=>{const d=document.createElement("div");d.textContent=(e.is_cut?"✎ ":"📁 ")+e.name;if(e.is_cut)d.className="cut";d.onclick=()=>browse(e.path);l.appendChild(d)})}catch(e){$("err").textContent=e.message}}
$("browse").onclick=()=>browse($("path").value.trim()||null);
$("again").onclick=()=>{S.job=null;S.st=null;$("dash").hidden=true;$("home").hidden=false;$("err").textContent=""};
// ---- the dashboard
async function poll(){const me=S.job;while(S.job===me){try{S.st=await api("POST","/api/episode/status",{job:me});render();if(S.st.state!=="running")return}catch(e){$("err").textContent=e.message;return}await new Promise(r=>setTimeout(r,600))}}
const COLS=[["idx","idx","num"],["name","name",""],["kind","kind",""],["status","status",""],["total","res",""],["high","high","num"],["medium","medium","num"],["low","low","num"],["frames","frames","num"],["seconds","secs","num"]];
function val(r,k){if(k==="idx")return r.id;if(k==="name")return r.kind==="cut"?r.name.toLowerCase():r.id;if(k==="kind")return r.kind;if(k==="status")return {error:0,running:1,queued:2,done:3}[r.status];if(k==="total")return r.status==="done"?r.total:-1;return r[k]}
function render(){const st=S.st;if(!st)return;const c=st.counts;$("n1").textContent=c.pass;$("n2").textContent=c.needs;$("n3").textContent=c.running+c.queued+(st.kind==="video"&&st.state==="running"?1:0);$("n4").textContent=c.error;
 const running=st.state==="running",unit=t(st.kind==="video"?"shotu":"cutu"),doneN=c.pass+c.needs+c.error;
 $("bar").classList.toggle("done",!running);$("fill").style.width=Math.round(st.fraction*100)+"%";
 $("pl").innerHTML=running?(st.kind==="video"?Math.round(st.fraction*100)+"%":"<b>"+doneN+"</b> / "+c.all+" "+unit):t("took",{s:st.elapsed});
 $("eta").textContent=running?(st.eta==null?t("etaw"):t("eta",{x:fmtT(st.eta)})):t("done");
 const rs=$("result");rs.hidden=running||st.state==="error";if(!rs.hidden){const ok=c.needs===0&&c.error===0;rs.className="result glass "+(ok?"pass":"fail");$("rt").textContent=ok?"✓ "+t("allpass"):t(st.kind==="video"?"somefailshot":"somefail");$("rs").textContent=t("resultsub",{p:c.pass,n:c.needs})}
 if(st.state==="error"){$("err").textContent=st.error}
 const head=$("thead");head.innerHTML="";const tr=document.createElement("tr");COLS.forEach(([k,lab,cls])=>{const th=document.createElement("th");th.className=cls+(S.sort.key===k?" sorted":"");th.textContent=t(lab);if(S.sort.key===k){const a=document.createElement("span");a.className="ar";a.textContent=S.sort.dir>0?"▲":"▼";th.appendChild(a)}th.onclick=()=>{S.sort={key:k,dir:S.sort.key===k?-S.sort.dir:1};render()};tr.appendChild(th)});head.appendChild(tr);
 let rows=st.rows.filter(r=>S.filter==="all"||(S.filter==="needs"&&r.status==="done"&&r.total>0)||(S.filter==="pass"&&r.status==="done"&&r.total===0));
 rows=rows.slice().sort((a,b)=>{const x=val(a,S.sort.key),y=val(b,S.sort.key);return (x<y?-1:x>y?1:a.id-b.id)*S.sort.dir});
 const tb=$("tbody");tb.innerHTML="";rows.forEach(r=>{const tr=document.createElement("tr");const go=r.kind==="cut"&&r.status==="done";if(go){tr.className="go";tr.title=t("open");tr.onclick=()=>window.open("/#open="+encodeURIComponent(r.path),"_blank")}
  const name=r.kind==="cut"?r.name:(t("shot")+" "+(r.id+1)+(r.start?"  "+r.start+" – "+r.end:""));
  let chip;if(r.status==="done")chip=r.total===0?`<span class="chip pass">✓ ${t("ok")}</span>`:`<span class="chip fail">${t("need",{n:r.total})}</span>`;else if(r.status==="running")chip=`<span class="chip run">${t("running")}</span>`;else if(r.status==="error")chip=`<span class="chip error" title="${(r.error||"").replace(/"/g,"'")}">${t("err")}</span>`;else chip=`<span class="chip queue">${t("queued")}</span>`;
  const stt=r.status==="done"?t("ok"):t(r.status==="error"?"err":r.status);
  tr.innerHTML=`<td class="num">${r.id+1}</td><td class="nm">${name.replace(/[<&]/g,m=>m==="<"?"&lt;":"&amp;")}</td><td>${t(r.kind)}</td><td>${r.status==="done"?"":stt}</td><td>${chip}${r.hidden?` <small style="color:var(--mute)" title="${t("hidden",{n:r.hidden})}">+${r.hidden}</small>`:""}</td>
  <td class="num">${r.status==="done"?`<span class="sev high"></span>${r.high}`:""}</td><td class="num">${r.status==="done"?`<span class="sev medium"></span>${r.medium}`:""}</td><td class="num">${r.status==="done"?`<span class="sev low"></span>${r.low}`:""}</td><td class="num">${r.frames||""}</td><td class="num">${r.status==="done"||r.status==="error"?r.seconds.toFixed(1):""}</td>`;tb.appendChild(tr)})}
texts();
const q=new URLSearchParams(location.search).get("job");if(q){S.job=q;$("home").hidden=true;$("dash").hidden=false;poll()}
</script></body></html>
"""
