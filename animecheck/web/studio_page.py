"""The studio page (/studio): the video workflow of the app on one screen. Drop a clip, watch the check run, click through the problems (the player plays a second
around each one, zooms in and shows frame n-1 against frame n with a plain sentence), mark each 正しい / 誤検出 (a 正しい goes into the リテイク表), export the list,
then drop the fixed version to verify the retake. Japanese by default, English one click away. Self-contained: no network, no library."""

STUDIO_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passato</title>
<style>
:root{--bg:#f4f3ef;--panel:#fff;--ink:#1b1d1f;--mute:#6a6d72;--line:#dcdad2;--accent:#1f6f5c;--accent2:#e6f3ee;--high:#d93a3a;--medium:#e8871e;--low:#2f78d9;--ok:#1f7a4d;--bad:#c4332f}
[hidden]{display:none!important}
body{-webkit-user-select:none;user-select:none}
*{box-sizing:border-box}html,body{height:100%}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Noto Sans JP",sans-serif;display:flex;flex-direction:column}
.top{display:flex;align-items:center;gap:18px;padding:12px 26px;background:var(--panel);border-bottom:1px solid var(--line)}
.logo{display:flex;align-items:center;gap:10px;font-size:22px}.mark{display:inline-grid;place-items:center;width:34px;height:34px;border-radius:9px;background:var(--accent);color:#fff;font-weight:800}
.clipname{color:var(--mute);flex:1}.langs button{font:inherit;border:1px solid var(--line);background:var(--panel);border-radius:8px;padding:4px 12px;cursor:pointer;margin-left:6px}.langs button.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.banner{display:flex;align-items:center;gap:22px;padding:14px 28px;min-height:84px;border-bottom:1px solid var(--line);background:var(--panel);transition:background .4s,color .4s}
.banner .big{font-size:40px;font-weight:800;letter-spacing:.02em}.banner .sub{color:var(--mute);font-size:17px}.banner.fail{background:#fdeceb}.banner.fail .big{color:var(--bad)}.banner.pass{background:#e4f5ec;min-height:120px;animation:passpop .7s cubic-bezier(.2,1.4,.4,1)}.banner.pass .big{color:var(--ok);font-size:84px;line-height:1.05}.banner.pass .sub{font-size:24px;color:#2c6b4a}@keyframes passpop{0%{transform:scale(.96);filter:brightness(1.25)}100%{transform:none;filter:none}}
.bar{flex:1;height:16px;border-radius:99px;background:#e4e2da;overflow:hidden;max-width:760px}.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,#2a9d7f,#1f6f5c);border-radius:99px;transition:width .25s linear}
.drop{flex:1;display:grid;place-items:center;padding:28px}.dz{width:min(1100px,92%);height:min(620px,72vh);border:3px dashed #b9b6aa;border-radius:26px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;background:var(--panel);transition:all .2s}
.dz.over{border-color:var(--accent);background:var(--accent2);transform:scale(1.01)}.dz .ico{font-size:72px}.dz h1{margin:0;font-size:32px}.dz p{margin:0;color:var(--mute)}
button.primary{font:inherit;font-weight:700;background:var(--accent);color:#fff;border:0;border-radius:10px;padding:10px 22px;cursor:pointer}button.ghost{font:inherit;border:1px solid var(--line);background:var(--panel);border-radius:10px;padding:8px 16px;cursor:pointer;color:var(--ink)}
.work{flex:1;min-height:0;display:grid;grid-template-columns:380px minmax(0,1fr) 420px;gap:16px;padding:16px 22px}
.col{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px;min-height:0;display:flex;flex-direction:column}.col h2{margin:2px 4px 10px;font-size:17px}
.rows{overflow:auto;display:flex;flex-direction:column;gap:7px;padding:2px}.row{display:flex;align-items:center;gap:10px;border:1.5px solid var(--line);border-radius:11px;padding:8px 10px;cursor:pointer;background:#fff;opacity:0;transform:translateY(14px);transition:opacity .35s,transform .35s,border-color .2s,background .2s}
.row.in{opacity:1;transform:none}.row:hover{border-color:#aaa}.row.sel{border-color:var(--accent);background:var(--accent2)}.row b{display:block;font-size:16px}.row small{color:var(--mute);font-size:13px}.row .txt{flex:1;min-width:0}
.sev{width:12px;height:12px;border-radius:50%;flex:none}.sev.high{background:var(--high)}.sev.medium{background:var(--medium)}.sev.low{background:var(--low)}
.st{font-size:13px;font-weight:700;border-radius:99px;padding:2px 10px;white-space:nowrap}.st.ok{background:var(--ok);color:#fff}.st.no{background:#8a8d92;color:#fff}.st.fixed{background:var(--ok);color:#fff}.st.nf{background:var(--bad);color:#fff}.st.wait{background:#f0c36a;color:#4a3300}
.center{display:flex;flex-direction:column;gap:10px;min-height:0}.stage{position:relative;background:#000;border-radius:12px;overflow:hidden;line-height:0}canvas{width:100%;height:auto;display:block}
.tl{position:relative;height:30px;background:var(--panel);border:1px solid var(--line);border-radius:9px}.tl .ph{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink)}.tl .mk{position:absolute;top:5px;width:10px;height:20px;margin-left:-5px;border-radius:3px;cursor:pointer}
.tl .mk.high{background:var(--high)}.tl .mk.medium{background:var(--medium)}.tl .mk.low{background:var(--low)}.tl .mk.sel{outline:3px solid var(--ink)}
.card{display:grid;grid-template-columns:minmax(0,1.2fr) auto auto;gap:18px;align-items:center;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 16px;min-height:178px}
.card h3{margin:0;font-size:26px}.card .meta{color:var(--mute);font-size:14px;margin:2px 0 6px}.card .what{font-size:19px}
.ba{display:flex;gap:10px}.ba figure{margin:0;text-align:center;font-size:12px;color:var(--mute)}.ba canvas{width:236px;height:132px;border-radius:8px;border:1px solid var(--line);background:#111}
.btns{display:flex;flex-direction:column;gap:8px}.btns button{font:inherit;font-weight:700;border-radius:10px;padding:10px 18px;cursor:pointer;border:2px solid var(--accent);background:#fff;color:var(--accent);min-width:150px}
.btns button:disabled{opacity:.38;cursor:default}.btns button.yes{background:var(--accent);color:#fff}.btns button.on{outline:3px solid #9ad4c2}.btns button.no.on{background:#8a8d92;color:#fff;border-color:#8a8d92}
.rt{display:flex;flex-direction:column;gap:10px}.rt .list{flex:1;overflow:auto;display:flex;flex-direction:column;gap:6px}.rtrow{display:flex;gap:10px;align-items:center;border:1px solid var(--line);border-radius:10px;padding:7px 10px;background:#fbfaf7;animation:pop .45s}
@keyframes pop{from{opacity:0;transform:translateX(26px)}to{opacity:1;transform:none}}.rtrow .n{width:26px;height:26px;border-radius:50%;background:var(--accent);color:#fff;display:grid;place-items:center;font-size:13px;font-weight:700;flex:none}
.rtrow small{color:var(--mute);display:block;font-size:12px}.vz{border:2.5px dashed #b9b6aa;border-radius:14px;padding:12px;text-align:center;color:var(--mute);transition:all .2s;font-size:15px}.vz.over{border-color:var(--accent);background:var(--accent2);color:var(--accent)}
.modal{position:fixed;inset:0;background:rgba(20,22,24,.55);display:grid;place-items:center;z-index:50;animation:fade .25s}@keyframes fade{from{opacity:0}to{opacity:1}}
.sheet{width:min(1260px,92vw);height:min(900px,90vh);background:#fff;border-radius:14px;padding:22px 28px;display:flex;flex-direction:column;box-shadow:0 20px 60px rgba(0,0,0,.35)}
.sheet h1{margin:0;font-size:28px}.sheet .sub{color:var(--mute);font-size:14px;margin-bottom:10px}.sheet .body{flex:1;overflow:auto;border:1px solid #bbb}.sheet table{border-collapse:collapse;width:100%;font-size:14px}.sheet th,.sheet td{border:1px solid #999;padding:5px 8px;text-align:left;vertical-align:top}.sheet th{background:#eee}.sheet img{max-width:330px;display:block}
.sheet .bar2{display:flex;gap:10px;margin-top:12px;align-items:center}.sheet .bar2 span{flex:1;color:var(--mute);font-size:13px}
.ph-row{height:58px;border-radius:11px;background:linear-gradient(90deg,#eceae3 25%,#f6f5f0 50%,#eceae3 75%);background-size:300% 100%;animation:sh 1.3s linear infinite}@keyframes sh{from{background-position:100% 0}to{background-position:-100% 0}}
.sp{display:inline-block;width:14px;height:14px;border:3px solid #f0c36a;border-top-color:transparent;border-radius:50%;animation:spin .8s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}
</style></head><body>
<div class="top"><div class="logo"><span class="mark">P</span><b>Passato</b></div><div class="clipname" id="clipname"></div><div class="langs"><button data-l="ja">日本語</button><button data-l="en">English</button></div></div>
<div class="banner" id="banner" hidden></div>
<main class="drop" id="drop"><div class="dz" id="dz"><div class="ico">🎞</div><h1 id="dzh"></h1><p id="dzp"></p><button class="primary" id="pick"></button><input type="file" id="file" accept=".mp4,.mov,video/mp4,video/quicktime" hidden></div></main>
<main class="work" id="work" hidden>
 <aside class="col"><h2 id="lh"></h2><div class="rows" id="rows"></div></aside>
 <section class="center"><div class="stage"><canvas id="cv" width="1280" height="720"></canvas></div><div class="tl" id="tl"></div>
  <div class="card" id="card"><div><h3 id="c_label"></h3><div class="meta" id="c_meta"></div><div class="what" id="c_what"></div></div>
   <div class="ba"><figure><canvas id="c_a" width="472" height="264"></canvas><figcaption id="c_ac"></figcaption></figure><figure><canvas id="c_b" width="472" height="264"></canvas><figcaption id="c_bc"></figcaption></figure></div>
   <div class="btns"><button class="yes" id="b_yes"></button><button class="no" id="b_no"></button></div></div></section>
 <aside class="col rt"><h2 id="rh"></h2><div class="list" id="rtlist"></div><button class="primary" id="export"></button><div class="vz" id="vz"></div></aside>
</main>
<div class="modal" id="modal" hidden><div class="sheet"><h1 id="m_title"></h1><div class="sub" id="m_sub"></div><div class="body" id="m_body"></div><div class="bar2"><span id="m_note"></span><button class="ghost" id="m_pdf"></button><button class="ghost" id="m_xlsx"></button><button class="primary" id="m_close"></button></div></div></div>
<script>
const T="__TOKEN__";
const D={ja:{drop_h:"ここに動画をドラッグ＆ドロップ",drop_p:"mp4・mov。全フレームを自動でチェックします。ファイルはこのパソコンの外に出ません。",pick:"ファイルを選ぶ",up:"アップロード中",checking:"フレーム検査中",verifying:"リテイク確認中",
 need:"要修正",cases:"件",pass:"合格",all_fixed:"全件 修正済み",problems:"問題リスト",rt:"リテイク表",rt_n:"件",export:"リテイク表を出力",vz:"修正版をここにドロップ（リテイク確認）",yes:"正しい",no:"誤検出",
 before:"前のコマ",after:"このコマ",frame:"コマ",conf:"確信度",tc:"タイムコード",fixed:"修正済み",notfixed:"未修正",wait:"確認中",pdf:"PDFを保存",xlsx:"Excelを保存",close:"閉じる",
 pdf_note:"PDF（印刷表示）のプレビューです",sel:"問題を選んでください",newp:"新たな指摘",high:"高",mid:"中",low:"低",seconds:"秒",none:"なし",other:"他の変更",done:"完了"},
 en:{drop_h:"Drag and drop a clip here",drop_p:"mp4 or mov. Every frame is checked automatically. Files never leave this computer.",pick:"Choose a file",up:"Uploading",checking:"frames being checked",verifying:"Verifying the retake",
 need:"Needs fixing:",cases:"",pass:"PASS",all_fixed:"All fixed",problems:"Problems",rt:"Retake list",rt_n:"",export:"Export the retake list",vz:"Drop the fixed version here (retake check)",yes:"Correct",no:"False alarm",
 before:"Frame before",after:"This frame",frame:"Frame",conf:"Confidence",tc:"Timecode",fixed:"Fixed",notfixed:"Not fixed",wait:"Checking",pdf:"Save PDF",xlsx:"Save Excel",close:"Close",
 pdf_note:"Preview of the PDF (print view)",sel:"Pick a problem",newp:"New problems",high:"high",mid:"medium",low:"low",seconds:"s",none:"none",other:"Other changes",done:"Done"}};
let L="ja";try{const v=localStorage.getItem("ac_lang");if(v==="en"||v==="ja")L=v}catch(e){}
const $=id=>document.getElementById(id),t=k=>D[L][k];
const S={phase:"drop",job:null,vjob:null,items:[],info:null,marks:{},sel:-1,tok:0,fps:24,VW:1920,VH:1080,N:0,name:"",auto:true,vres:null,lo:new Map(),hi:new Map()};
const cv=$("cv"),cx=cv.getContext("2d");
async function api(p,b){const r=await fetch(p,{method:"POST",headers:{"X-AnimeCheck-Token":T,"Content-Type":"application/json"},body:JSON.stringify(b||{})});if(!r.ok)throw new Error(await r.text());return r.json()}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const key=it=>it.code+"|"+it.frame+"|"+(it.bbox?it.bbox.join(","):"-");
function tcOf(f){const b=Math.max(1,Math.round(S.fps)),s=Math.floor(f/b),p=n=>String(n).padStart(2,"0");return `${p(Math.floor(s/3600))}:${p(Math.floor(s/60)%60)}:${p(s%60)}:${p(f%b)}`}
// ---- language, banner ------------------------------------------------------------------------------------------------------
function texts(){document.documentElement.lang=L;$("dzh").textContent=t("drop_h");$("dzp").textContent=t("drop_p");$("pick").textContent=t("pick");$("lh").textContent=t("problems");
 $("rh").textContent=t("rt")+" ("+Object.values(S.marks).filter(v=>v==="correct").length+t("rt_n")+")";$("export").textContent=t("export");$("vz").textContent=t("vz");$("b_yes").textContent=t("yes")+"  [1]";$("b_no").textContent=t("no")+"  [2]";
 $("c_ac").textContent=t("before");$("c_bc").textContent=t("after");$("clipname").textContent=S.name;document.querySelectorAll(".langs button").forEach(b=>b.classList.toggle("on",b.dataset.l===L));if(S.sel<0){$("c_what").textContent=t("sel");$("b_yes").disabled=$("b_no").disabled=true}}
document.querySelectorAll(".langs button").forEach(b=>b.onclick=()=>{L=b.dataset.l;try{localStorage.setItem("ac_lang",L)}catch(e){}texts();renderRows();renderRt();if(S.sel>=0)showCard(S.sel);banner()});
function setBanner(kind,big,sub,frac){const b=$("banner");b.hidden=false;b.className="banner "+kind;b.innerHTML=`<div class="big">${big}</div>`+(frac!=null?`<div class="bar"><i style="width:${Math.round(frac*100)}%"></i></div><div class="sub">${Math.round(frac*100)}%</div>`:"")+(sub?`<div class="sub">${sub}</div>`:"")}
function banner(){if(S.phase==="results"){const n=S.items.length,h=S.items.filter(i=>i.severity==="high").length,m=S.items.filter(i=>i.severity==="medium").length;
   setBanner("fail",L==="ja"?`${t("need")}（${n}${t("cases")}）`:`${t("need")} ${n}`,`${t("high")} ${h} · ${t("mid")} ${m} · ${t("low")} ${n-h-m}`)}
 else if(S.phase==="verified"){const r=S.vres,nf=r.items.filter(i=>i.status!=="fixed").length,np=r.new_problems.length;
   if(!nf&&!np)setBanner("pass","✓ "+t("pass"),`${t("all_fixed")} · ${r.items.length}/${r.items.length}`);else setBanner("fail",`${t("notfixed")} ${nf}`,np?`${t("newp")} ${np}`:"")}}
// ---- upload, check -----------------------------------------------------------------------------------------------------------
function upload(file){return new Promise((res,rej)=>{const x=new XMLHttpRequest();x.open("PUT","/api/studio/upload?name="+encodeURIComponent(file.name));x.setRequestHeader("X-AnimeCheck-Token",T);
 x.upload.onprogress=e=>{if(e.lengthComputable)setBanner("busy",`${t("up")} ${Math.round(e.loaded/e.total*100)}%`,"",e.loaded/e.total)};x.onload=()=>x.status===200?res(JSON.parse(x.responseText).upload):rej(new Error(x.responseText));x.onerror=()=>rej(new Error("upload"));x.send(file)})}
async function poll(job,label){for(;;){const s=await api("/api/studio/status",{job});if(s.state==="error")throw new Error(s.error);
  const nf=(s.frames>1?s.frames:S.N).toLocaleString();setBanner("busy",label==="check"?(L==="ja"?`${nf}${t("checking")}`:`${nf} ${t("checking")}`):t("verifying"),"",s.fraction);if(s.state==="done")return s;await sleep(250)}}
function skeleton(){const b=$("rows");b.innerHTML="";for(let i=0;i<9;i++){const d=document.createElement("div");d.className="ph-row";d.style.opacity=String(1-i*.09);b.appendChild(d)}}
async function handleFile(file){if(!file)return;if(S.phase==="drop"){S.name=file.name;$("clipname").textContent=S.name;$("drop").hidden=true;S.phase="checking";const up=await upload(file);
  const j=await api("/api/studio/check",{upload:up,name:file.name});S.job=j.job;S.N=1;$("work").hidden=false;texts();skeleton();frames([0],960).then(()=>paint(S.lo.get(0),{x:0,y:0,w:1,h:1}));const s=await poll(j.job,"check");await show(s.result)}
 else if(S.phase==="results"){S.phase="verifying";const up=await upload(file);const j=await api("/api/studio/verify",{job:S.job,upload:up});S.vjob=j.job;rowsWait();const s=await poll(j.job,"verify");await verified(s.result)}}
async function show(r){S.lo.clear();S.info=r.info;S.fps=r.info.fps;S.VW=r.info.width;S.VH=r.info.height;S.N=r.info.frame_count;S.items=r.items;cv.height=Math.round(1280*S.VH/S.VW);S.phase="results";$("work").hidden=false;texts();banner();renderTl();
 await frames([0],960);paint(S.lo.get(0),{x:0,y:0,w:1,h:1});await sleep(450);renderRows(true);renderRt()}
// ---- list, timeline ----------------------------------------------------------------------------------------------------------
function renderRows(stagger){const box=$("rows");box.innerHTML="";S.items.forEach((it,i)=>{const d=document.createElement("div");d.className="row"+(S.sel===i?" sel":"");d.dataset.i=i;const m=S.marks[key(it)];
  const v=S.vres&&S.vres.items.find(x=>x.code===it.code&&x.frame===it.frame);let chip="";if(S.phase==="verifying")chip=`<span class="st wait"><span class="sp"></span> ${t("wait")}</span>`;else if(v&&S.vshown&&S.vshown.has(i))chip=`<span class="st ${v.status==="fixed"?"fixed":"nf"}">${v.status==="fixed"?"✓ "+t("fixed"):t("notfixed")}</span>`;else if(m)chip=`<span class="st ${m==="correct"?"ok":"no"}">${m==="correct"?"✓ "+t("yes"):t("no")}</span>`;
  d.innerHTML=`<span class="sev ${it.severity}"></span><div class="txt"><b>${it.label[L]}</b><small>${it.time} · ${t("frame")} ${it.frame} · ${t("conf")} ${Math.round(it.confidence*100)}%</small></div>${chip}`;d.onclick=()=>select(i);box.appendChild(d);
  if(stagger)setTimeout(()=>d.classList.add("in"),i*170);else d.classList.add("in")})}
function rowsWait(){renderRows(false)}
function renderTl(){const tl=$("tl");tl.innerHTML='<div class="ph" id="ph"></div>';S.items.forEach((it,i)=>{const m=document.createElement("div");m.className="mk "+it.severity;m.style.left=(it.frame/Math.max(1,S.N-1)*100)+"%";m.dataset.i=i;m.onclick=()=>select(i);tl.appendChild(m)})}
function tlMark(){document.querySelectorAll(".tl .mk").forEach(m=>m.classList.toggle("sel",+m.dataset.i===S.sel))}
function renderRt(){const L2=$("rtlist");L2.innerHTML="";let n=0;S.items.forEach(it=>{if(S.marks[key(it)]==="correct"){n++;const d=document.createElement("div");d.className="rtrow";d.innerHTML=`<span class="n">${n}</span><div><b>${it.label[L]}</b><small>${it.time} · ${t("frame")} ${it.frame}</small></div>`;L2.appendChild(d)}});$("rh").textContent=t("rt")+" ("+n+t("rt_n")+")"}
// ---- frames and the player ---------------------------------------------------------------------------------------------------
async function frames(idx,w,store){const map=store||(w>1000?S.hi:S.lo);const need=idx.filter(i=>i>=0&&i<S.N&&!map.has(i));if(!need.length)return;const r=await api("/api/studio/frames",{job:S.job,indices:need.slice(0,48),width:w});
  await Promise.all(r.images.map((u,k)=>new Promise(res=>{if(!u)return res();const im=new Image();im.onload=()=>{map.set(need[k],im);res()};im.onerror=res;im.src=u})));if(map.size>260&&w<=1000)map.delete(map.keys().next().value)}
function paint(im,z){cx.fillStyle="#000";cx.fillRect(0,0,cv.width,cv.height);if(!im)return;const sx=im.naturalWidth/S.VW,sy=im.naturalHeight/S.VH;cx.drawImage(im,z.x*S.VW*sx,z.y*S.VH*sy,z.w*S.VW*sx,z.h*S.VH*sy,0,0,cv.width,cv.height)}
function outline(it,z,a){if(!it.bbox)return;const k=cv.width/(z.w*S.VW),x=(it.bbox[0]-z.x*S.VW)*k,y=(it.bbox[1]-z.y*S.VH)*k,w=it.bbox[2]*k,h=it.bbox[3]*k;cx.save();cx.globalAlpha=a;cx.strokeStyle="#ffd23f";cx.lineWidth=5;cx.shadowColor="#000";cx.shadowBlur=8;cx.strokeRect(x-8,y-8,w+16,h+16);cx.restore()}
const ease=x=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;
function target(it){const bb=it.bbox||[S.VW*.3,S.VH*.3,S.VW*.4,S.VH*.4],asp=S.VW/S.VH;let w=Math.max(bb[2]*3.0,S.VW*.2),h=w/asp;if(h<bb[3]*2.3){h=bb[3]*2.3;w=h*asp}w=Math.min(w,S.VW);h=Math.min(h,S.VH);
 let x=bb[0]+bb[2]/2-w/2,y=bb[1]+bb[3]/2-h/2;x=Math.max(0,Math.min(S.VW-w,x));y=Math.max(0,Math.min(S.VH-h,y));return{x:x/S.VW,y:y/S.VH,w:w/S.VW,h:h/S.VH}}
async function select(i){const my=++S.tok;S.sel=i;const it=S.items[i];tlMark();renderRows();document.querySelector(`.row[data-i="${i}"]`)?.scrollIntoView({block:"nearest"});showCard(i,true);
 const f=it.frame,a=Math.max(0,f-16);await Promise.all([frames(Array.from({length:f-a+5},(_,k)=>a+k),960),frames([f-1,f],1920)]);if(my!==S.tok)return;
 const full={x:0,y:0,w:1,h:1};for(let k=a;k<=f;k++){if(my!==S.tok)return;paint(S.lo.get(k)||S.hi.get(k),full);$("ph").style.left=(k/Math.max(1,S.N-1)*100)+"%";await sleep(1000/S.fps*.85)}
 const tg=target(it),im=S.hi.get(f)||S.lo.get(f),t0=performance.now(),D=650;await new Promise(res=>{const step=now=>{if(my!==S.tok)return res();const p=ease(Math.min(1,(now-t0)/D)),z={x:tg.x*p,y:tg.y*p,w:1+(tg.w-1)*p,h:1+(tg.h-1)*p};paint(im,z);outline(it,z,p);p<1?requestAnimationFrame(step):res()};requestAnimationFrame(step)});
 if(my!==S.tok)return;showCard(i,false);S.zoomDone=i}
function crop(canvas,im,it,mark){const c=canvas.getContext("2d");c.fillStyle="#111";c.fillRect(0,0,canvas.width,canvas.height);if(!im)return;const bb=it.bbox||[0,0,S.VW,S.VH],cw=Math.max(bb[2]*2.4,S.VW*.12),ch=cw*(canvas.height/canvas.width),x=bb[0]+bb[2]/2-cw/2,y=bb[1]+bb[3]/2-ch/2,k=im.naturalWidth/S.VW;
 c.drawImage(im,x*k,y*k,cw*k,ch*k,0,0,canvas.width,canvas.height);if(mark){const q=canvas.width/cw;c.strokeStyle="#ffd23f";c.lineWidth=4;c.strokeRect((bb[0]-x)*q-4,(bb[1]-y)*q-4,bb[2]*q+8,bb[3]*q+8)}}
function showCard(i,pending){const it=S.items[i];$("b_yes").disabled=$("b_no").disabled=false;if(pending)for(const c of ["c_a","c_b"]){const k=$(c).getContext("2d");k.fillStyle="#111";k.fillRect(0,0,$(c).width,$(c).height)}$("c_label").textContent=it.label[L];$("c_meta").textContent=`${t("tc")} ${it.time}  ·  ${t("frame")} ${it.frame}  ·  ${t("conf")} ${Math.round(it.confidence*100)}%`;$("c_what").textContent=it.what[L];
 const m=S.marks[key(it)];$("b_yes").classList.toggle("on",m==="correct");$("b_no").classList.toggle("on",m==="false_alarm");if(!pending){crop($("c_a"),S.hi.get(it.frame-1),it,false);crop($("c_b"),S.hi.get(it.frame),it,true)}}
async function idle(){S.tok++;S.sel=-1;tlMark();renderRows();await frames([0],960);paint(S.lo.get(0),{x:0,y:0,w:1,h:1});$("c_label").textContent="";$("c_meta").textContent="";$("c_what").textContent=Object.keys(S.marks).length?(L==="ja"?"すべて確認しました":"All reviewed"):t("sel");
 for(const c of ["c_a","c_b"]){const k=$(c).getContext("2d");k.fillStyle="#111";k.fillRect(0,0,$(c).width,$(c).height)}$("b_yes").classList.remove("on");$("b_no").classList.remove("on");$("b_yes").disabled=$("b_no").disabled=true}
async function mark(v){if(S.sel<0)return;const it=S.items[S.sel],cur=S.marks[key(it)],nv=cur===v?null:v;const r=await api("/api/studio/mark",{job:S.job,code:it.code,frame:it.frame,bbox:it.bbox,verdict:nv});S.marks={...r.marks};
 renderRows();renderRt();showCard(S.sel,false);if(S.auto&&nv){const my=S.tok;await sleep(850);if(my!==S.tok)return;if(S.sel<S.items.length-1)select(S.sel+1);else idle()}}
$("b_yes").onclick=()=>mark("correct");$("b_no").onclick=()=>mark("false_alarm");
document.addEventListener("keydown",e=>{if(S.phase!=="results")return;if(e.key==="j"||e.key==="ArrowDown"){select(Math.min(S.items.length-1,S.sel+1))}else if(e.key==="k"||e.key==="ArrowUp"){select(Math.max(0,S.sel-1))}else if(e.key==="1")mark("correct");else if(e.key==="2")mark("false_alarm")});
// ---- export --------------------------------------------------------------------------------------------------------------------
let expo=null;
$("export").onclick=async()=>{expo=await api("/api/studio/export",{job:S.job,lang:L});const m=$("modal");$("m_title").textContent=expo.title;$("m_sub").textContent=`${S.name} · ${expo.count}${t("rt_n")}`;
 const cols=[0,4,5,6,10];let h="<table><tr>"+cols.map(c=>`<th>${expo.columns[c]}</th>`).join("")+"</tr>";expo.rows.forEach(r=>{h+="<tr>"+cols.map(c=>c===10?`<td>${r.image?`<img alt="" src="${r.image}">`:""}</td>`:`<td>${r.cells[c]}</td>`).join("")+"</tr>"});$("m_body").innerHTML=h+"</table>";
 $("m_note").textContent=t("pdf_note");$("m_pdf").textContent=t("pdf");$("m_xlsx").textContent=t("xlsx");$("m_close").textContent=t("close");$("m_pdf").hidden=!expo.files.some(f=>f.endsWith(".pdf"));m.hidden=false};
$("m_close").onclick=()=>$("modal").hidden=true;
async function dl(ext){const n=expo.files.find(f=>f.endsWith(ext));if(!n)return;const r=await api("/api/studio/file",{job:S.job,name:n});const a=document.createElement("a");a.href="data:application/octet-stream;base64,"+r.data;a.download=r.name;document.body.appendChild(a);a.click();a.remove()}
$("m_pdf").onclick=()=>dl(".pdf");$("m_xlsx").onclick=()=>dl(".xlsx");
// ---- verification ----------------------------------------------------------------------------------------------------------------
async function verified(r){S.vres=r;S.phase="verified";S.vshown=new Set();$("banner").hidden=false;renderRows();setBanner("busy",t("verifying"),"",1);await sleep(400);
 const order=S.items.map((it,i)=>i);for(const i of order){S.vshown.add(i);renderRows();await sleep(330)}await sleep(350);banner();$("vz").hidden=true}
// ---- drop handling -----------------------------------------------------------------------------------------------------------------
function wire(el,cls){["dragenter","dragover"].forEach(ev=>el.addEventListener(ev,e=>{e.preventDefault();el.classList.add(cls)}));["dragleave","drop"].forEach(ev=>el.addEventListener(ev,e=>{e.preventDefault();el.classList.remove(cls)}));
 el.addEventListener("drop",e=>{const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0];if(f)handleFile(f)})}
wire($("dz"),"over");wire($("vz"),"over");window.addEventListener("dragover",e=>e.preventDefault());window.addEventListener("drop",e=>e.preventDefault());
$("pick").onclick=()=>$("file").click();$("file").onchange=e=>handleFile(e.target.files[0]);texts();
</script></body></html>
"""
