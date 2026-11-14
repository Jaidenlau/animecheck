"""Review playback (the plant-and-catch demo on a clip): the clip plays on a canvas; at every found problem it pauses, zooms in, outlines the problem and shows a
label card (type, frame, timecode, confidence, one plain sentence, a small before/after of frame n-1 and n), holds, zooms out and plays on. A corner counter,
a summary at the end, space / right arrow, five languages, and a button that records the canvas (MediaRecorder, no library) as MP4 (WebM where the browser
cannot write MP4). Everything is drawn on the canvas so the recording has it all. No network, no library. Served at /review by ``demo-live``."""

REVIEW_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>レビュー再生</title>
<style>
:root{--bg:#101012;--panel:#1b1b1f;--ink:#f1f1f3;--mute:#a0a0a8;--line:#3a3a40;--accent:#58c4a5}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Malgun Gothic","Microsoft YaHei",sans-serif}
.wrap{max-width:1320px;margin:0 auto;padding:12px}
canvas{width:100%;height:auto;display:block;background:#000;border-radius:10px}
.bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0}
button,select{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:8px;padding:6px 12px;cursor:pointer}
button.primary{background:var(--accent);color:#08231a;border-color:var(--accent);font-weight:700}button.rec.on{background:#c4332f;border-color:#c4332f;color:#fff}
label{color:var(--mute);font-size:13px;display:flex;align-items:center;gap:6px}input[type=range]{width:120px}
.hint{color:var(--mute);font-size:12px}
</style></head><body><div class="wrap">
<canvas id="cv" width="1280" height="720"></canvas>
<div class="bar">
 <button class="primary" id="play"></button><button id="next"></button><button id="restart"></button>
 <label><span id="holdlbl"></span><input type="range" id="hold" min="1" max="8" step="0.5" value="3"><b id="holdv">3</b>s</label>
 <button class="rec" id="rec"></button><span class="hint" id="recnote"></span>
 <span style="flex:1"></span><select id="lang"></select>
</div>
<div class="hint" id="keys"></div>
</div>
<script>
const T="__TOKEN__";
const LANGS=["ja","en","zh","ko","vi"],NAMES={ja:"日本語",en:"English",zh:"中文",ko:"한국어",vi:"Tiếng Việt"};
const S={
 ja:{title:"レビュー再生",found:"検出",elapsed:"経過",play:"▶ 再生",pause:"❚❚ 一時停止",next:"次の問題へ →",restart:"↺ 最初から",hold:"停止の長さ",rec:"⏺ 録画（MP4）",stop:"■ 録画を止めて保存",
  keys:"スペース：一時停止/再開　→：次の問題へ",frame:"コマ",tc:"タイムコード",conf:"確信度",before:"前のコマ",now:"このコマ",ok:"仕込みを検出",fa:"誤検出",
  note:"※実演：仕込んだミスです（本物の納品物ではありません）",done:"完了",planted:"仕込んだミス",foundN:"検出",falseN:"誤検出",frames:"検査したコマ",took:"検査にかかった時間",loading:"読み込み中…",
  mp4:"このブラウザーはMP4で保存できます",webm:"このブラウザーはMP4で保存できないため、WebMで保存します",cases:"件",sec:"秒"},
 en:{title:"Review playback",found:"Found",elapsed:"Elapsed",play:"▶ Play",pause:"❚❚ Pause",next:"Next problem →",restart:"↺ Restart",hold:"Hold",rec:"⏺ Record (MP4)",stop:"■ Stop and save",
  keys:"Space: pause/resume   →: next problem",frame:"Frame",tc:"Timecode",conf:"Confidence",before:"Frame before",now:"This frame",ok:"Planted, found",fa:"False alarm",
  note:"Demonstration: the mistakes were planted (not a real delivery)",done:"Done",planted:"Planted",foundN:"Found",falseN:"False alarms",frames:"Frames checked",took:"Time taken",loading:"Loading…",
  mp4:"This browser can save MP4",webm:"This browser cannot save MP4, so it saves WebM",cases:"",sec:"s"},
 zh:{title:"回放审阅",found:"检出",elapsed:"用时",play:"▶ 播放",pause:"❚❚ 暂停",next:"下一个问题 →",restart:"↺ 从头开始",hold:"停留时长",rec:"⏺ 录制（MP4）",stop:"■ 停止并保存",
  keys:"空格：暂停/继续　→：下一个问题",frame:"帧",tc:"时间码",conf:"置信度",before:"前一帧",now:"当前帧",ok:"检出（已植入）",fa:"误检",
  note:"演示：这些错误是我们特意植入的（并非真实交付物）",done:"完成",planted:"植入的错误",foundN:"检出",falseN:"误检",frames:"检查的帧数",took:"检查用时",loading:"加载中…",
  mp4:"此浏览器可保存为MP4",webm:"此浏览器无法保存MP4，将保存为WebM",cases:"项",sec:"秒"},
 ko:{title:"리뷰 재생",found:"검출",elapsed:"경과",play:"▶ 재생",pause:"❚❚ 일시정지",next:"다음 문제 →",restart:"↺ 처음부터",hold:"정지 시간",rec:"⏺ 녹화(MP4)",stop:"■ 녹화 종료 및 저장",
  keys:"스페이스: 일시정지/재개　→: 다음 문제",frame:"프레임",tc:"타임코드",conf:"신뢰도",before:"이전 프레임",now:"이 프레임",ok:"심어둔 오류 검출",fa:"오검출",
  note:"시연: 일부러 심어둔 오류입니다(실제 납품물이 아닙니다)",done:"완료",planted:"심어둔 오류",foundN:"검출",falseN:"오검출",frames:"검사한 프레임",took:"검사 소요 시간",loading:"불러오는 중…",
  mp4:"이 브라우저는 MP4로 저장할 수 있습니다",webm:"이 브라우저는 MP4로 저장할 수 없어 WebM으로 저장합니다",cases:"건",sec:"초"},
 vi:{title:"Xem lại tự động",found:"Phát hiện",elapsed:"Đã chạy",play:"▶ Phát",pause:"❚❚ Tạm dừng",next:"Lỗi tiếp theo →",restart:"↺ Từ đầu",hold:"Thời gian dừng",rec:"⏺ Ghi hình (MP4)",stop:"■ Dừng và lưu",
  keys:"Phím cách: tạm dừng/tiếp tục   →: lỗi tiếp theo",frame:"Khung hình",tc:"Timecode",conf:"Độ tin cậy",before:"Khung trước",now:"Khung này",ok:"Lỗi cài sẵn, đã phát hiện",fa:"Báo nhầm",
  note:"Trình diễn: các lỗi do chúng tôi cố ý cài vào (không phải bản giao thật)",done:"Hoàn tất",planted:"Lỗi đã cài",foundN:"Phát hiện",falseN:"Báo nhầm",frames:"Số khung hình đã kiểm tra",took:"Thời gian kiểm tra",loading:"Đang tải…",
  mp4:"Trình duyệt này có thể lưu MP4",webm:"Trình duyệt này không lưu được MP4 nên sẽ lưu WebM",cases:"",sec:"giây"}};
let lang="ja";try{const v=localStorage.getItem("ac_lang");if(LANGS.includes(v))lang=v}catch(e){}
const $=id=>document.getElementById(id);
const cv=$("cv"),ctx=cv.getContext("2d");
let R=null,I=null,probs=[],okSet=new Set(),fps=24,VW=1920,VH=1080,N=0;
const cache=new Map(),imgs=new Map(),hi=new Map();let pending=false;
const st={mode:"load",play:0,next:0,t0:0,last:0,user:false,elapsed:0,count:0,zoom:{x:0,y:0,w:1,h:1},holdMs:3000,ZOOM:900,from:null,rec:null};
async function api(p,b){const r=await fetch(p,{method:"POST",headers:{"X-AnimeCheck-Token":T,"Content-Type":"application/json"},body:JSON.stringify(b||{})});if(!r.ok)throw new Error(await r.text());return r.json()}
function tcOf(f){const b=Math.max(1,Math.round(fps)),s=Math.floor(f/b),p=n=>String(n).padStart(2,"0");return `${p(Math.floor(s/3600))}:${p(Math.floor(s/60)%60)}:${p(s%60)}:${p(f%b)}`}
const mmss=ms=>{const s=Math.floor(ms/1000);return String(Math.floor(s/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0")};
const lab=c=>(I.labels[lang]||I.labels.en)[c]||c, what=c=>(I.what[lang]||I.what.en)[c]||"";
// -- frames ---------------------------------------------------------------------------------------------------------
async function fetchFrames(idx,width){const need=idx.filter(i=>i>=0&&i<N&&!(width>1000?hi:cache).has(i));if(!need.length)return;
  const r=await api("/api/live/frames",{indices:need.slice(0,48),width});r.images.forEach((u,k)=>{if(u)(width>1000?hi:cache).set(need[k],u)})}
async function prefetch(from){if(pending)return;pending=true;try{const idx=[];for(let i=from;i<Math.min(N,from+48);i++)idx.push(i);await fetchFrames(idx,960)}finally{pending=false}}
function imgOf(map,i){const u=map.get(i);if(!u)return null;let im=imgs.get(u);if(!im){im=new Image();im.src=u;imgs.set(u,im);if(imgs.size>160)imgs.delete(imgs.keys().next().value)}return im.complete&&im.naturalWidth?im:null}
// -- drawing ---------------------------------------------------------------------------------------------------------
function view(z){return{x:z.x*VW,y:z.y*VH,w:z.w*VW,h:z.h*VH}}
function blit(im,z){if(!im)return false;const v=view(z),sx=im.naturalWidth/VW,sy=im.naturalHeight/VH;ctx.drawImage(im,v.x*sx,v.y*sy,v.w*sx,v.h*sy,0,0,cv.width,cv.height);return true}
const ease=t=>t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2, lerp=(a,b,t)=>a+(b-a)*t;
function target(p){const bb=p.bbox||[VW*.3,VH*.3,VW*.4,VH*.4];const asp=VW/VH;let w=Math.max(bb[2]*3.2,VW*.16),h=w/asp;if(h<bb[3]*2.4){h=bb[3]*2.4;w=h*asp}w=Math.min(w,VW);h=Math.min(h,VH);
  // the problem sits up and to the right of the middle, so the label card (bottom left) never covers it
  let x=bb[0]+bb[2]/2-w*0.62,y=bb[1]+bb[3]/2-h*0.40;x=Math.max(0,Math.min(VW-w,x));y=Math.max(0,Math.min(VH-h,y));return{x:x/VW,y:y/VH,w:w/VW,h:h/VH}}
function wrap(text,maxW,font){ctx.font=font;const out=[];let line="";for(const ch of text){const t=line+ch;if(ctx.measureText(t).width>maxW&&line){out.push(line);line=ch}else line=t}if(line)out.push(line);return out}
function rr(x,y,w,h,r){ctx.beginPath();ctx.roundRect?ctx.roundRect(x,y,w,h,r):ctx.rect(x,y,w,h)}
function card(p,alpha){const t=S[lang],W=cv.width,H=cv.height,pw=Math.min(560,W*.46),px=24,py=H-24;ctx.save();ctx.globalAlpha=alpha;
  const lines=wrap(what(p.code),pw-32,"20px sans-serif"),ph=24+34+30+lines.length*26+10+152;rr(px,py-ph,pw,ph,14);ctx.fillStyle="rgba(16,16,18,.92)";ctx.fill();ctx.strokeStyle=p.ok?"#58c4a5":"#ffa84a";ctx.lineWidth=3;ctx.stroke();
  let y=py-ph+18;ctx.fillStyle=p.ok?"#58c4a5":"#ffa84a";rr(px+16,y,ctx.measureText?(ctx.font="700 14px sans-serif",ctx.measureText(p.ok?t.ok:t.fa).width+20):120,24,12);ctx.fill();
  ctx.fillStyle="#08231a";ctx.font="700 14px sans-serif";ctx.fillText(p.ok?t.ok:t.fa,px+26,y+17);y+=34;
  ctx.fillStyle="#fff";ctx.font="700 28px sans-serif";ctx.fillText(lab(p.code),px+16,y+22);y+=34;
  ctx.fillStyle="#c9c9d0";ctx.font="15px sans-serif";ctx.fillText(`${t.frame} ${p.frame}  ·  ${t.tc} ${tcOf(p.frame)}  ·  ${t.conf} ${Math.round((p.confidence||0)*100)}%`,px+16,y+12);y+=26;
  ctx.fillStyle="#f1f1f3";ctx.font="20px sans-serif";lines.forEach((l,i)=>ctx.fillText(l,px+16,y+20+i*26));y+=lines.length*26+10;
  const a=imgOf(hi,p.frame-1),b=imgOf(hi,p.frame),bb=p.bbox||[0,0,VW,VH],cw=Math.max(bb[2]*2.2,160),ch=cw*(110/180),cx=bb[0]+bb[2]/2-cw/2,cy=bb[1]+bb[3]/2-ch/2;
  [[a,t.before,px+16],[b,t.now,px+16+196]].forEach(([im,cap,x])=>{rr(x,y,180,110,6);ctx.save();ctx.clip();ctx.fillStyle="#222";ctx.fillRect(x,y,180,110);
    if(im){const k=im.naturalWidth/VW;ctx.drawImage(im,cx*k,cy*k,cw*k,ch*k,x,y,180,110)}ctx.restore();ctx.fillStyle="#a0a0a8";ctx.font="12px sans-serif";ctx.fillText(cap,x,y+124)});
  ctx.restore()}
function outline(p,z,pulse){if(!p.bbox)return;const v=view(z),k=cv.width/v.w,x=(p.bbox[0]-v.x)*k,y=(p.bbox[1]-v.y)*k,w=p.bbox[2]*k,h=p.bbox[3]*k;ctx.save();ctx.strokeStyle=p.ok?"#ff7a45":"#ffd23f";ctx.lineWidth=3+2*pulse;ctx.shadowColor="#000";ctx.shadowBlur=6;ctx.strokeRect(x-6,y-6,w+12,h+12);ctx.restore()}
function hud(){const t=S[lang],W=cv.width;ctx.save();ctx.fillStyle="rgba(0,0,0,.55)";rr(16,16,250,64,12);ctx.fill();ctx.fillStyle="#fff";ctx.font="700 34px sans-serif";ctx.fillText(`${t.found} ${st.count}/${R.planted.length}`,30,60);
  ctx.fillStyle="rgba(0,0,0,.55)";rr(cv.width-190,16,174,40,10);ctx.fill();ctx.fillStyle="#fff";ctx.font="20px sans-serif";ctx.fillText(`${t.elapsed} ${mmss(st.elapsed)}`,cv.width-176,44);
  ctx.fillStyle="rgba(0,0,0,.55)";const nt=t.note;ctx.font="13px sans-serif";const tw=ctx.measureText(nt).width+20;rr(cv.width-tw-16,cv.height-44,tw,28,8);ctx.fill();ctx.fillStyle="#ffd9a0";ctx.fillText(nt,cv.width-tw-6,cv.height-25);ctx.restore()}
function summary(){const t=S[lang],W=cv.width,H=cv.height;ctx.fillStyle="rgba(8,8,10,.92)";ctx.fillRect(0,0,W,H);const n=R.planted.length,m=R.matched.length,fa=R.false_alarms.length;
  ctx.textAlign="center";ctx.fillStyle="#58c4a5";ctx.font="700 30px sans-serif";ctx.fillText(t.done,W/2,H*.2);ctx.fillStyle="#fff";ctx.font="700 "+Math.round(H*.12)+"px sans-serif";ctx.fillText(`${m} / ${n}`,W/2,H*.40);
  ctx.font="22px sans-serif";ctx.fillStyle="#c9c9d0";const rows=[[t.planted,n],[t.foundN,m],[t.falseN,fa],[t.frames,R.frames.toLocaleString()],[t.took,mmss(R.check_seconds*1000)]];
  rows.forEach(([k,v],i)=>{ctx.textAlign="right";ctx.fillStyle="#a0a0a8";ctx.fillText(k,W/2-12,H*.52+i*36);ctx.textAlign="left";ctx.fillStyle="#fff";ctx.fillText(String(v),W/2+12,H*.52+i*36)});
  ctx.textAlign="center";ctx.fillStyle="#ffd9a0";ctx.font="15px sans-serif";ctx.fillText(t.note,W/2,H*.93);ctx.textAlign="left"}
// -- the loop --------------------------------------------------------------------------------------------------------
function enterProblem(p,now){st.mode="loadhi";st.cur=p;Promise.all([fetchFrames([p.frame-1,p.frame],1920)]).then(()=>{st.mode="zoomin";st.t0=performance.now();st.from={x:0,y:0,w:1,h:1}})}
function tick(now){const dt=Math.min(100,now-(st.last||now));st.last=now;const t=S[lang];
  if(st.mode!=="done"&&!st.user&&st.mode!=="load")st.elapsed+=dt;
  ctx.fillStyle="#000";ctx.fillRect(0,0,cv.width,cv.height);
  if(st.mode==="load"){ctx.fillStyle="#fff";ctx.font="24px sans-serif";ctx.fillText(t.loading,40,60)}
  else if(st.mode==="play"){if(!st.user)st.play+=dt*fps/1000;let f=Math.floor(st.play);const p=probs[st.next];
    if(p&&f>=p.frame){st.play=p.frame;enterProblem(p,now)}else if(f>=N){st.mode="done"}
    else{const im=imgOf(cache,f);if(im)blit(im,{x:0,y:0,w:1,h:1});else{ctx.fillStyle="#fff";ctx.font="20px sans-serif";ctx.fillText(t.loading,40,60)}if(!cache.has(f+24))prefetch(f)}}
  else if(st.mode==="loadhi"){const im=imgOf(cache,st.cur.frame);if(im)blit(im,{x:0,y:0,w:1,h:1})}
  else if(st.mode==="zoomin"||st.mode==="hold"||st.mode==="zoomout"){const p=st.cur,tg=target(p),a=st.mode==="zoomin"?{x:0,y:0,w:1,h:1}:st.mode==="zoomout"?tg:tg;
    let pr=1;if(st.mode==="zoomin")pr=ease(Math.min(1,(now-st.t0)/st.ZOOM));if(st.mode==="zoomout")pr=1-ease(Math.min(1,(now-st.t0)/st.ZOOM));
    const z={x:lerp(0,tg.x,pr),y:lerp(0,tg.y,pr),w:lerp(1,tg.w,pr),h:lerp(1,tg.h,pr)};
    blit(imgOf(hi,p.frame)||imgOf(cache,p.frame),z);outline(p,z,.5+.5*Math.sin(now/180));card(p,st.mode==="zoomin"?pr:st.mode==="zoomout"?pr:1);
    if(!st.user){if(st.mode==="zoomin"&&now-st.t0>=st.ZOOM){st.mode="hold";st.t0=now;if(p.ok)st.count++}
      else if(st.mode==="hold"&&now-st.t0>=st.holdMs){st.mode="zoomout";st.t0=now}
      else if(st.mode==="zoomout"&&now-st.t0>=st.ZOOM){st.next++;st.play=p.frame+1;st.mode="play"}}
    else st.t0+=dt}
  if(st.mode==="done"){summary()}else if(st.mode!=="load")hud();
  requestAnimationFrame(tick)}
function skip(){const now=performance.now();if(st.mode==="play"){const p=probs[st.next];if(p)st.play=Math.max(0,p.frame-0.2);else st.mode="done"}
  else if(st.mode==="zoomin"){st.mode="hold";st.t0=now-st.holdMs;if(st.cur.ok)st.count++}else if(st.mode==="hold"){st.mode="zoomout";st.t0=now}}
function restart(){st.mode="play";st.play=0;st.next=0;st.count=0;st.elapsed=0;st.user=false;$("play").textContent=S[lang].pause}
function togglePause(){st.user=!st.user;$("play").textContent=st.user?S[lang].play:S[lang].pause}
// -- recording -------------------------------------------------------------------------------------------------------
function recType(){const c=["video/mp4;codecs=avc1.42E01E","video/mp4;codecs=avc1","video/mp4","video/webm;codecs=vp9","video/webm"];return window.MediaRecorder?c.find(t=>MediaRecorder.isTypeSupported(t)):null}
function toggleRec(){const t=S[lang];if(st.rec){st.rec.stop();return}const mt=recType();if(!mt){$("recnote").textContent="MediaRecorder: n/a";return}
  const chunks=[],rec=new MediaRecorder(cv.captureStream(30),{mimeType:mt,videoBitsPerSecond:8e6});rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
  rec.onstop=()=>{const blob=new Blob(chunks,{type:mt}),a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="passato-review."+(mt.includes("mp4")?"mp4":"webm");document.body.appendChild(a);a.click();a.remove();st.rec=null;$("rec").classList.remove("on");$("rec").textContent=S[lang].rec};
  rec.start(1000);st.rec=rec;$("rec").classList.add("on");$("rec").textContent=t.stop;$("recnote").textContent=mt.includes("mp4")?t.mp4:t.webm}
// -- ui --------------------------------------------------------------------------------------------------------------
function ui(){const t=S[lang];document.documentElement.lang=lang;document.title=t.title;$("play").textContent=st.user?t.play:t.pause;$("next").textContent=t.next;$("restart").textContent=t.restart;$("holdlbl").textContent=t.hold;
  $("rec").textContent=st.rec?t.stop:t.rec;$("keys").textContent=t.keys;$("recnote").textContent=recType()?(recType().includes("mp4")?t.mp4:t.webm):""}
$("lang").innerHTML=LANGS.map(l=>`<option value="${l}">${NAMES[l]}</option>`).join("");$("lang").value=lang;
$("lang").onchange=e=>{lang=e.target.value;try{localStorage.setItem("ac_lang",lang)}catch(_){}ui()};
$("play").onclick=togglePause;$("next").onclick=skip;$("restart").onclick=restart;$("rec").onclick=toggleRec;
$("hold").oninput=e=>{st.holdMs=+e.target.value*1000;$("holdv").textContent=e.target.value};
document.addEventListener("keydown",e=>{if(e.key===" "){e.preventDefault();togglePause()}else if(e.key==="ArrowRight"){e.preventDefault();skip()}});
(async()=>{R=await api("/api/live/result");I=await api("/api/live/i18n");fps=R.fps||24;VW=R.width||1920;VH=R.height||1080;N=R.frames;cv.height=Math.round(1280*VH/VW);
  const okF=new Set(R.matched.map(m=>m[1]));probs=R.found.map((it,i)=>({...it,idx:i,ok:okF.has(i)})).filter(p=>p.frame!=null).sort((a,b)=>a.frame-b.frame);
  ui();await fetchFrames([...Array(48).keys()],960);st.mode="play";requestAnimationFrame(tick)})();
</script></body></html>
"""
