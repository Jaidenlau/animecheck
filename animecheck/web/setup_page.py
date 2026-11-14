"""The setup page (/setup): bring in a studio's 色指定表 (CSV or Excel) as palette.json, and a wizard for the studio's profile (studio_profile.json).

Both only ever write a new file next to a cut (never into a cut's drawings), and refuse to replace one that is there unless you say so. Japanese by default, English and Chinese one click away. Self-contained."""

SETUP_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passato</title>
<style>
:root{--paper:#f4f1ea;--ink:#17140f;--mute:#6b655a;--soft:rgba(23,20,15,.18);--red:#d9381e;--ok:#2b7a4b;--warn:#b86e00}
[hidden]{display:none!important}*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.55 system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Noto Sans JP","PingFang SC",sans-serif}
button{font:inherit;color:var(--ink);background:transparent;border:1px solid var(--ink);padding:5px 14px;cursor:pointer}button:hover:not(:disabled){background:var(--ink);color:var(--paper)}button:disabled{opacity:.4;cursor:default}button.primary{background:var(--red);border-color:var(--red);color:var(--paper)}
input,select,textarea{font:inherit;color:var(--ink);background:#fff;border:1px solid var(--ink);padding:5px 8px;max-width:100%}textarea{width:100%;min-height:90px}
.top{display:flex;align-items:center;gap:20px;padding:12px 24px;border-bottom:1px solid var(--ink)}.wm{font:400 26px/1 Georgia,"Times New Roman",serif}.wm i{color:var(--red);font-style:normal}.sp{flex:1}
.top .tabs button.on{background:var(--ink);color:var(--paper)}.langs button{margin-left:4px}.langs button.on{background:var(--ink);color:var(--paper)}
main{max-width:1180px;margin:0 auto;padding:22px 24px 60px}h1{font:400 34px/1.2 Georgia,serif;margin:0 0 6px}h2{font:400 22px/1.3 Georgia,serif;margin:22px 0 8px}p.lead{color:var(--mute);margin:0 0 14px}
.drop{border:2px dashed var(--ink);background:rgba(255,255,255,.55);padding:28px;text-align:center;cursor:pointer}.drop.over{border-color:var(--red);background:#fff}.drop b{display:block;font:400 24px Georgia,serif}.drop small{color:var(--mute)}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:10px 0}label{display:flex;gap:6px;align-items:center}
.gridwrap{overflow:auto;border:1px solid var(--ink);background:#fff;max-height:340px}table.g{border-collapse:collapse;width:100%}table.g th,table.g td{border:1px solid var(--soft);padding:3px 8px;white-space:nowrap;text-align:left}table.g th{background:#ebe6da;position:sticky;top:0}table.g tr.hd td{background:#fff3cf;font-weight:600}table.g td.rn{color:var(--mute);background:#f4f1ea}
table.g select{width:100%;font-size:12.5px}.warns{border:1px solid var(--warn);background:#fff4dc;padding:8px 14px;margin:10px 0;color:#5a3a00}.warns li{margin:2px 0}.okline{color:var(--ok)}.err{color:var(--red)}
.parts{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px}.part{border:1px solid var(--ink);background:#fff;padding:8px 12px}.part b{display:block}.sw{display:inline-flex;align-items:center;gap:6px;margin:3px 10px 0 0;font:12px ui-monospace,Menlo,monospace}.sw i{width:22px;height:22px;border:1px solid var(--ink);display:inline-block}
.wiz .step{border:1px solid var(--ink);background:#fff;margin:10px 0}.wiz .step>h3{margin:0;padding:8px 14px;font-size:16px;display:flex;gap:10px;align-items:center;cursor:pointer;background:#ebe6da}.wiz .step.cur>h3{background:var(--ink);color:var(--paper)}.wiz .n{width:24px;height:24px;border:1px solid currentColor;border-radius:50%;display:grid;place-items:center;font-size:13px}
.wiz .body{padding:12px 16px;display:none}.wiz .step.cur .body{display:block}.hint{color:var(--mute);font-size:13px;margin:4px 0}.ex{font:12.5px ui-monospace,Menlo,monospace}.ex .pass{color:var(--ok)}.ex .fail{color:var(--red)}
pre{background:#fff;border:1px solid var(--ink);padding:10px;overflow:auto;max-height:300px;font-size:12.5px}
</style></head><body>
<div class="top"><span class="wm">Passato<i>.</i></span><span class="tabs"><button id="t1"></button> <button id="t2"></button></span><span class="sp"></span><span class="langs"><button data-l="ja">日本語</button><button data-l="en">English</button><button data-l="zh">中文</button></span><a href="/" id="back" style="color:var(--ink)"></a></div>
<main>
<section id="p1">
 <h1 id="h1"></h1><p class="lead" id="l1"></p>
 <div class="drop" id="dz"><b id="dzb"></b><small id="dzs"></small><input type="file" id="file" accept=".csv,.tsv,.txt,.xlsx" hidden></div>
 <div id="sheetui" hidden>
  <div class="row"><label><span id="lsheet"></span><select id="sheet"></select></label><label><span id="lhdr"></span><select id="hdr"></select></label><span class="hint" id="mapnote"></span></div>
  <div class="gridwrap"><table class="g" id="grid"></table></div>
  <div class="row"><label><span id="lchar"></span><input id="chara" type="text" size="16"></label><label><span id="ltol"></span><input id="tol" type="number" step="0.1" min="0.5" max="10" value="2" style="width:70px"></label><label><span id="lline"></span><input id="line" type="text" size="12" placeholder="20,15,15"></label></div>
  <div id="warns"></div><div class="row"><b id="sum"></b></div><div class="parts" id="parts"></div>
  <h2 id="hsave"></h2><div class="row"><input id="savepath" type="text" size="52" spellcheck="false"><button class="primary" id="save"></button><button id="dl"></button></div><div id="savemsg"></div>
 </div>
</section>
<section id="p2" hidden>
 <h1 id="h2"></h1><p class="lead" id="l2"></p>
 <div class="row"><label><span id="lload"></span><input id="loadpath" type="text" size="46" spellcheck="false"></label><button id="load"></button><span id="loadmsg"></span></div>
 <div class="wiz" id="wiz"></div>
 <h2 id="hprev"></h2><pre id="prev"></pre><div class="row"><input id="proffolder" type="text" size="52" spellcheck="false"><button class="primary" id="psave"></button><button id="pdl"></button></div><div id="pmsg"></div>
</section>
</main>
<script>
const TK="__TOKEN__";
const D={ja:{t1:"色指定表を取り込む",t2:"スタジオ設定ウィザード",back:"チェッカーに戻る",h1:"色指定表を取り込む",l1:"スタジオから届いた色指定表（CSVまたはExcel）を読み込み、palette.json にします。列の意味は自動で推測します。違っていたら直せます。",dzb:"ここに色指定表をドラッグ＆ドロップ",dzs:"またはクリックして選ぶ（.csv / .xlsx）",lsheet:"シート",lhdr:"見出しの行",
 mapnote:"列の上の選択で、各列の意味を変えられます。",lchar:"キャラクター名",ltol:"色の許容差 ΔE",lline:"線の色（空なら表から）",sum:"{u}部位を取り込みます（飛ばした行 {s}）",warn:"確認してください",hsave:"保存",savepath:"palette.json を置くカットのフォルダ",save:"palette.json を保存",dl:"ダウンロード",saved:"保存しました：{f}",exists:"palette.json がすでにあります。上書きする場合はもう一度押してください。",nopath:"フォルダのパスを入力してください",
 r_ignore:"使わない",r_name:"部位の名前",r_name_ja:"日本語名",r_layer:"レイヤー",r_character:"キャラクター",r_normal:"基本色",r_shadow:"影",r_shadow2:"影2",r_highlight:"ハイライト",hdrrow:"{n}行目",none:"なし",
 h2:"スタジオ設定ウィザード",l2:"スタジオの納品規格（画像の大きさ・ファイル名の決まり・検査しないレイヤー）を答えるだけで studio_profile.json を作ります。決めていない項目は空のままで大丈夫です。",lload:"既存の設定を読み込む（フォルダ）",load:"読み込む",loaded:"読み込みました",loadnone:"このフォルダには設定がありません",
 s1:"スタジオ名",s1h:"報告書などに表示される名前です。",s2:"画像の規格",s2h:"納品する画像の大きさなど。違うファイルがあれば「納品規格と違う」と知らせます。",s3:"名前の決まり",s3h:"ファイル名とレイヤー名の決まりです。正規表現で書きます。下の例で合っているか試せます。",s4:"検査しないレイヤー",s4h:"1行に1つ。名前の一部に含まれていれば検査から外します（例：下書き、メモ）。",s5:"確認して保存",s5h:"内容を確認して、カットのフォルダ（または納品フォルダ）に保存します。",
 size:"画像の大きさ",custom:"自分で指定",width:"幅",height:"高さ",dpi:"解像度(dpi)",depth:"ビット深度",unset:"決めない",file_pattern:"ファイル名の決まり（拡張子なし）",layer_pattern:"レイヤー名の決まり",examples:"試す名前（1行に1つ）",preset:"よくある決まり",next:"次へ",prev:"戻る",ok:"合格",ng:"不一致",badre:"正規表現が正しくありません",
 hprev:"できあがる設定",psave:"studio_profile.json を保存",pfolder:"studio_profile.json を置くフォルダ（カットまたは納品フォルダ）",pdl:"ダウンロード",psaved:"保存しました：{f}",pexists:"studio_profile.json がすでにあります。上書き（他の設定は残します）するには、もう一度押してください。"},
 en:{t1:"Import a colour sheet",t2:"Studio profile wizard",back:"Back to the checker",h1:"Import a colour sheet",l1:"Read the colour sheet a studio sent (CSV or Excel) and turn it into palette.json. The meaning of each column is guessed; change it if it is wrong.",dzb:"Drag and drop the colour sheet here",dzs:"or click to choose (.csv / .xlsx)",lsheet:"Sheet",lhdr:"Heading row",
 mapnote:"Use the choice above each column to change what it means.",lchar:"Character name",ltol:"Colour tolerance ΔE",lline:"Line colour (empty = from the sheet)",sum:"{u} parts will be imported (rows left out: {s})",warn:"Please check",hsave:"Save",savepath:"Cut folder to put palette.json in",save:"Save palette.json",dl:"Download",saved:"Saved: {f}",exists:"palette.json is already there. Press again to replace it.",nopath:"Enter a folder path",
 r_ignore:"Ignore",r_name:"Part name",r_name_ja:"Japanese name",r_layer:"Layer",r_character:"Character",r_normal:"Normal colour",r_shadow:"Shadow",r_shadow2:"Shadow 2",r_highlight:"Highlight",hdrrow:"Row {n}",none:"none",
 h2:"Studio profile wizard",l2:"Answer a few questions about the studio's delivery spec (image size, file naming, layers not to check) and get studio_profile.json. Leave anything you have not decided empty.",lload:"Load an existing profile (folder)",load:"Load",loaded:"Loaded",loadnone:"No profile in this folder",
 s1:"Studio name",s1h:"The name shown in reports.",s2:"Image spec",s2h:"The size and so on of the delivered images. A file that differs is reported as not matching the spec.",s3:"Naming rules",s3h:"How files and layers are named, as regular expressions. Try them on the examples below.",s4:"Layers not to check",s4h:"One per line. A layer whose name contains it is left out (for example: draft, memo).",s5:"Review and save",s5h:"Check it and save it in the cut folder (or the delivery folder).",
 size:"Image size",custom:"Custom",width:"Width",height:"Height",dpi:"Resolution (dpi)",depth:"Bit depth",unset:"not set",file_pattern:"File name rule (without extension)",layer_pattern:"Layer name rule",examples:"Names to try (one per line)",preset:"Common rules",next:"Next",prev:"Back",ok:"match",ng:"no match",badre:"Not a valid regular expression",
 hprev:"The profile",psave:"Save studio_profile.json",pfolder:"Folder to put studio_profile.json in (a cut or the delivery folder)",pdl:"Download",psaved:"Saved: {f}",pexists:"studio_profile.json is already there. Press again to replace it (other settings in it are kept)."},
 zh:{t1:"导入色指定表",t2:"工作室设置向导",back:"返回检查器",h1:"导入色指定表",l1:"读取工作室发来的色指定表（CSV 或 Excel），生成 palette.json。各列的含义会自动推测，不对可以修改。",dzb:"把色指定表拖放到这里",dzs:"或点击选择（.csv / .xlsx）",lsheet:"工作表",lhdr:"表头所在行",
 mapnote:"用每列上方的选项可以更改该列的含义。",lchar:"角色名",ltol:"色差容许值 ΔE",lline:"线条颜色（留空则取自表格）",sum:"将导入 {u} 个部位（跳过的行：{s}）",warn:"请确认",hsave:"保存",savepath:"放置 palette.json 的镜头文件夹",save:"保存 palette.json",dl:"下载",saved:"已保存：{f}",exists:"palette.json 已存在。再按一次将覆盖。",nopath:"请输入文件夹路径",
 r_ignore:"不使用",r_name:"部位名称",r_name_ja:"日文名",r_layer:"图层",r_character:"角色",r_normal:"基本色",r_shadow:"阴影",r_shadow2:"阴影2",r_highlight:"高光",hdrrow:"第 {n} 行",none:"无",
 h2:"工作室设置向导",l2:"回答几个关于工作室交付规格（图像尺寸、文件命名、不检查的图层）的问题，生成 studio_profile.json。没决定的项目可以留空。",lload:"读取已有设置（文件夹）",load:"读取",loaded:"已读取",loadnone:"此文件夹里没有设置",
 s1:"工作室名称",s1h:"显示在报告中的名称。",s2:"图像规格",s2h:"交付图像的尺寸等。不符的文件会被提示“与交付规格不符”。",s3:"命名规则",s3h:"文件名和图层名的规则，用正则表达式书写。可用下面的示例试一试。",s4:"不检查的图层",s4h:"每行一个。名称里包含它的图层不检查（例如：草稿、备忘）。",s5:"确认并保存",s5h:"确认内容后，保存到镜头文件夹（或交付文件夹）。",
 size:"图像尺寸",custom:"自定义",width:"宽",height:"高",dpi:"分辨率(dpi)",depth:"位深",unset:"不设定",file_pattern:"文件名规则（不含扩展名）",layer_pattern:"图层名规则",examples:"试用的名称（每行一个）",preset:"常见规则",next:"下一步",prev:"上一步",ok:"符合",ng:"不符",badre:"不是有效的正则表达式",
 hprev:"生成的设置",psave:"保存 studio_profile.json",pfolder:"放置 studio_profile.json 的文件夹（镜头或交付文件夹）",pdl:"下载",psaved:"已保存：{f}",pexists:"studio_profile.json 已存在。再按一次将覆盖（其中的其他设置会保留）。"}};
let L="ja";try{const v=localStorage.getItem("passato-lang");if(D[v])L=v}catch(e){}
const $=id=>document.getElementById(id),t=(k,v)=>{let s=(D[L][k]??D.en[k]??k);for(const a in v||{})s=s.split("{"+a+"}").join(v[a]);return s};
async function api(m,p,b){const r=await fetch(p,{method:m,headers:{"X-AnimeCheck-Token":TK,"Content-Type":"application/json"},body:b?JSON.stringify(b):undefined});let d=null;try{d=await r.json()}catch(e){}if(!r.ok){const e=new Error((d&&d.detail)||r.statusText);e.status=r.status;throw e}return d}
const S={name:"",b64:"",sheets:[],sheet:"",rows:[],map:{header_row:0,columns:{}},built:null,armed:false,parmed:false,step:0};
const ROLES=["ignore","name","name_ja","layer","character","normal","normal.r","normal.g","normal.b","shadow","shadow.r","shadow.g","shadow.b","shadow2","shadow2.r","shadow2.g","shadow2.b","highlight","highlight.r","highlight.g","highlight.b"];
const roleText=r=>{const [a,c]=r.split(".");return t("r_"+a)+(c?" ("+c.toUpperCase()+")":"")};
function texts(){document.documentElement.lang=L;for(const k of ["t1","t2","back","h1","l1","h2","l2","hsave","hprev"])$(k).textContent=t(k);$("dzb").textContent=t("dzb");$("dzs").textContent=t("dzs");$("lsheet").textContent=t("lsheet");$("lhdr").textContent=t("lhdr");$("mapnote").textContent=t("mapnote");$("lchar").textContent=t("lchar");$("ltol").textContent=t("ltol");$("lline").textContent=t("lline");
 $("save").textContent=t("save");$("dl").textContent=t("dl");$("savepath").placeholder=t("savepath");$("lload").textContent=t("lload");$("load").textContent=t("load");$("psave").textContent=t("psave");$("pdl").textContent=t("pdl");$("proffolder").placeholder=t("pfolder");
 document.querySelectorAll(".langs button").forEach(b=>b.classList.toggle("on",b.dataset.l===L));document.querySelectorAll(".tabs button").forEach(b=>b.classList.toggle("on",(b.id==="t1")===!$("p1").hidden))}
document.querySelectorAll(".langs button").forEach(b=>b.onclick=()=>{L=b.dataset.l;try{localStorage.setItem("passato-lang",L)}catch(e){}texts();renderGrid();renderBuilt();renderWiz()});
$("t1").onclick=()=>{$("p1").hidden=false;$("p2").hidden=true;texts()};$("t2").onclick=()=>{$("p1").hidden=true;$("p2").hidden=false;texts();renderWiz()};
// ---- the colour sheet
const b64=buf=>{let s="";const u=new Uint8Array(buf);for(let i=0;i<u.length;i+=0x8000)s+=String.fromCharCode.apply(null,u.subarray(i,i+0x8000));return btoa(s)};
async function takeFile(f){if(!f)return;S.name=f.name;S.b64=b64(await f.arrayBuffer());await readSheet(null)}
async function readSheet(sheet){try{const r=await api("POST","/api/setup/read",{name:S.name,data:S.b64,sheet});S.sheets=r.sheets;S.sheet=r.sheet;S.rows=r.rows;S.map=r.mapping;S.maxcols=r.cols;$("sheetui").hidden=false;if(!$("chara").value&&r.character)$("chara").value=r.character;
  const sh=$("sheet");sh.innerHTML="";r.sheets.forEach(s=>{const o=document.createElement("option");o.value=s;o.textContent=s;o.selected=s===r.sheet;sh.appendChild(o)});sh.disabled=r.sheets.length<2;renderGrid();await build()}catch(e){alert(e.message)}}
$("sheet").onchange=()=>readSheet($("sheet").value);
function renderGrid(){const g=$("grid");g.innerHTML="";if(!S.rows.length)return;const n=S.maxcols||Math.max(...S.rows.map(r=>r.length));
 const hs=$("hdr");hs.innerHTML="";S.rows.slice(0,15).forEach((_,i)=>{const o=document.createElement("option");o.value=i;o.textContent=t("hdrrow",{n:i+1});o.selected=i===S.map.header_row;hs.appendChild(o)});hs.onchange=()=>{S.map.header_row=+hs.value;renderGrid();build()};
 const tr=document.createElement("tr");tr.appendChild(document.createElement("th"));for(let j=0;j<n;j++){const th=document.createElement("th");const sel=document.createElement("select");const cur=S.map.columns[j]||"ignore";ROLES.forEach(r=>{const o=document.createElement("option");o.value=r;o.textContent=roleText(r);o.selected=r===cur;sel.appendChild(o)});sel.onchange=()=>{if(sel.value==="ignore")delete S.map.columns[j];else S.map.columns[j]=sel.value;build()};th.appendChild(sel);tr.appendChild(th)}g.appendChild(tr);
 S.rows.slice(0,40).forEach((r,i)=>{const tr=document.createElement("tr");if(i===S.map.header_row)tr.className="hd";const rn=document.createElement("td");rn.className="rn";rn.textContent=i+1;tr.appendChild(rn);for(let j=0;j<n;j++){const td=document.createElement("td");td.textContent=r[j]||"";tr.appendChild(td)}g.appendChild(tr)})}
let bt=0;async function build(){const my=++bt;try{const r=await api("POST","/api/setup/build",{name:S.name,data:S.b64,sheet:S.sheet,mapping:S.map,character:$("chara").value.trim()||null,line_color:$("line").value.trim()||null,tolerance:+$("tol").value||2});if(my!==bt)return;S.built=r;S.armed=false;renderBuilt()}catch(e){if(my===bt){S.built={error:e.message,warnings:[],parts:[]};renderBuilt()}}}
["chara","tol","line"].forEach(id=>$(id).addEventListener("change",build));
const hex=c=>c?"#"+c.map(v=>v.toString(16).padStart(2,"0")).join(""):null;
function renderBuilt(){const b=S.built;const w=$("warns");w.innerHTML="";const ps=$("parts");ps.innerHTML="";if(!b)return;
 if(b.error){w.innerHTML='<p class="err"></p>';w.firstChild.textContent=b.error}
 if(b.warnings&&b.warnings.length){const d=document.createElement("div");d.className="warns";const h=document.createElement("b");h.textContent=t("warn");d.appendChild(h);const ul=document.createElement("ul");b.warnings.forEach(x=>{const li=document.createElement("li");li.textContent=x;ul.appendChild(li)});d.appendChild(ul);w.appendChild(d)}
 $("sum").textContent=b.palette?t("sum",{u:b.used,s:b.skipped}):"";(b.parts||[]).forEach(p=>{const d=document.createElement("div");d.className="part";const nm=document.createElement("b");nm.textContent=p.name_ja;d.appendChild(nm);
  [["normal",p.normal],["shadow",p.shadow],["shadow2",p.shadow2],["highlight",p.highlight]].forEach(([k,c])=>{if(!c)return;const s=document.createElement("span");s.className="sw";s.innerHTML='<i></i>';s.firstChild.style.background=hex(c);s.appendChild(document.createTextNode(t("r_"+k)+" "+hex(c)));d.appendChild(s)});ps.appendChild(d)})}
$("save").onclick=async()=>{const p=$("savepath").value.trim(),m=$("savemsg");if(!p){m.className="err";m.textContent=t("nopath");return}
 try{const r=await api("POST","/api/setup/save-palette",{path:p,palette:S.built.palette,overwrite:S.armed});m.className="okline";m.textContent=t("saved",{f:r.file});S.armed=false}catch(e){if(e.status===409){S.armed=true;m.className="err";m.textContent=t("exists")}else{m.className="err";m.textContent=e.message}}};
function download(name,text){const a=document.createElement("a");a.href="data:application/json;charset=utf-8,"+encodeURIComponent(text);a.download=name;document.body.appendChild(a);a.click();a.remove()}
$("dl").onclick=()=>{if(S.built&&S.built.palette)download("palette.json",JSON.stringify(S.built.palette,null,2))};
const dz=$("dz");dz.onclick=()=>$("file").click();$("file").onchange=e=>takeFile(e.target.files[0]);["dragenter","dragover"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.add("over")}));["dragleave","drop"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.remove("over")}));dz.addEventListener("drop",e=>{const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0];if(f)takeFile(f)});window.addEventListener("dragover",e=>e.preventDefault());window.addEventListener("drop",e=>e.preventDefault());
// ---- the profile wizard
const P={step:0,studio:"",w:"",h:"",dpi:"",depth:"",file_pattern:"",layer_pattern:"",examples:"A_0001\nB_0012\nA-1\nmemo_01",skip:""};
const SIZES=[["",""],["1920x1080","1920 × 1080 (HD)"],["2048x1152","2048 × 1152"],["3840x2160","3840 × 2160 (4K)"],["custom",""]];
const PRESETS=[["","—"],["^[A-Z]_\\d{4}$","A_0001"],["^[A-Z]\\d{4}$","A0001"],["^[A-Za-z0-9]+_[A-Z]_\\d{4}$","c001_A_0001"]];
function profile(){const o={studio:P.studio.trim()};const c={};if(+P.w>0)c.width=+P.w;if(+P.h>0)c.height=+P.h;if(+P.dpi>0)c.dpi=+P.dpi;if(+P.depth>0)c.bit_depth=+P.depth;if(Object.keys(c).length)o.canvas=c;
 const n={};if(P.file_pattern.trim())n.file_pattern=P.file_pattern.trim();if(P.layer_pattern.trim())n.layer_pattern=P.layer_pattern.trim();if(Object.keys(n).length)o.naming=n;const sk=P.skip.split("\n").map(x=>x.trim()).filter(Boolean);if(sk.length)o.skip_layers=sk;return o}
function testRe(p,names){let re;try{re=new RegExp(p)}catch(e){return null}return names.map(n=>[n,re.test(n)])}
function renderWiz(){const w=$("wiz");w.innerHTML="";const steps=[
 ()=>{const i=document.createElement("input");i.type="text";i.size=40;i.value=P.studio;i.oninput=()=>{P.studio=i.value;prev()};return [i]},
 ()=>{const sel=document.createElement("select");SIZES.forEach(([v,l])=>{const o=document.createElement("option");o.value=v;o.textContent=v===""?t("unset"):v==="custom"?t("custom"):l;const cur=(!P.w&&!P.h)?"":(P.w+"x"+P.h);o.selected=v===cur||(v==="custom"&&!SIZES.some(s=>s[0]===cur));sel.appendChild(o)});
  const mk=(lab,key,type)=>{const l=document.createElement("label");l.append(lab+" ");const i=document.createElement("input");i.type=type||"number";i.style.width="90px";i.value=P[key];i.oninput=()=>{P[key]=i.value;prev()};l.appendChild(i);return l};
  const wd=mk(t("width"),"w"),ht=mk(t("height"),"h");sel.onchange=()=>{if(sel.value===""){P.w=P.h=""}else if(sel.value!=="custom"){const [a,b]=sel.value.split("x");P.w=a;P.h=b}renderWiz();prev()};
  const dp=mk(t("dpi"),"dpi");const bd=document.createElement("select");[["",t("unset")],["8","8 bit"],["16","16 bit"]].forEach(([v,l])=>{const o=document.createElement("option");o.value=v;o.textContent=l;o.selected=String(P.depth)===v;bd.appendChild(o)});bd.onchange=()=>{P.depth=bd.value;prev()};const bl=document.createElement("label");bl.append(t("depth")+" ");bl.appendChild(bd);
  const r=document.createElement("div");r.className="row";r.append(sel,wd,ht,dp,bl);return [r]},
 ()=>{const out=[];const mkp=(lab,key)=>{const d=document.createElement("div");d.className="row";const l=document.createElement("label");l.append(lab+" ");const i=document.createElement("input");i.type="text";i.size=36;i.className="ex";i.value=P[key];i.oninput=()=>{P[key]=i.value;prev();ex()};l.appendChild(i);d.appendChild(l);if(key==="file_pattern"){const ps=document.createElement("select");PRESETS.forEach(([v,l2])=>{const o=document.createElement("option");o.value=v;o.textContent=v===""?t("preset"):l2+"   "+v;ps.appendChild(o)});ps.onchange=()=>{if(ps.value){P.file_pattern=ps.value;renderWiz();prev()}};d.appendChild(ps)}return d};
  out.push(mkp(t("file_pattern"),"file_pattern"),mkp(t("layer_pattern"),"layer_pattern"));const ta=document.createElement("textarea");ta.value=P.examples;ta.oninput=()=>{P.examples=ta.value;ex()};const lab=document.createElement("div");lab.className="hint";lab.textContent=t("examples");const res=document.createElement("div");res.className="ex";res.id="exres";out.push(lab,ta,res);setTimeout(ex,0);return out},
 ()=>{const ta=document.createElement("textarea");ta.value=P.skip;ta.oninput=()=>{P.skip=ta.value;prev()};return [ta]},
 ()=>{const p=document.createElement("div");p.className="hint";p.textContent=t("s5h");return [p]}];
 for(let i=0;i<steps.length;i++){const st=document.createElement("div");st.className="step"+(i===P.step?" cur":"");const h=document.createElement("h3");h.innerHTML='<span class="n"></span><span></span>';h.firstChild.textContent=i+1;h.lastChild.textContent=t("s"+(i+1));h.onclick=()=>{P.step=i;renderWiz()};st.appendChild(h);
  const b=document.createElement("div");b.className="body";const hint=document.createElement("div");hint.className="hint";hint.textContent=t("s"+(i+1)+"h");b.appendChild(hint);steps[i]().forEach(x=>b.appendChild(x));
  const nav=document.createElement("div");nav.className="row";if(i>0){const bk=document.createElement("button");bk.textContent=t("prev");bk.onclick=()=>{P.step=i-1;renderWiz()};nav.appendChild(bk)}if(i<steps.length-1){const nx=document.createElement("button");nx.textContent=t("next");nx.onclick=()=>{P.step=i+1;renderWiz()};nav.appendChild(nx)}b.appendChild(nav);st.appendChild(b);w.appendChild(st)}prev()}
function ex(){const r=$("exres");if(!r)return;const names=P.examples.split("\n").map(x=>x.trim()).filter(Boolean);r.innerHTML="";for(const [lab,key] of [[t("file_pattern"),"file_pattern"],[t("layer_pattern"),"layer_pattern"]]){if(!P[key].trim())continue;const res=testRe(P[key].trim(),names);const d=document.createElement("div");if(res===null){d.className="fail";d.textContent=lab+": "+t("badre")}else{d.innerHTML="<b></b> ";d.firstChild.textContent=lab+": ";res.forEach(([n,ok])=>{const s=document.createElement("span");s.className=ok?"pass":"fail";s.textContent=n+(ok?" ✓ ":" ✗ ")+"  ";d.appendChild(s)})}r.appendChild(d)}}
function prev(){$("prev").textContent=JSON.stringify(profile(),null,2)}
$("load").onclick=async()=>{const p=$("loadpath").value.trim();if(!p)return;try{const r=await api("GET","/api/setup/profile?path="+encodeURIComponent(p));const pr=r.profile||{};if(!r.exists){$("loadmsg").textContent=t("loadnone");return}P.studio=pr.studio||"";const c=pr.canvas||{};P.w=c.width||"";P.h=c.height||"";P.dpi=c.dpi||"";P.depth=c.bit_depth||"";const n=pr.naming||{};P.file_pattern=n.file_pattern||"";P.layer_pattern=n.layer_pattern||"";P.skip=(pr.skip_layers||[]).join("\n");$("proffolder").value=p;$("loadmsg").textContent=t("loaded");renderWiz()}catch(e){$("loadmsg").textContent=e.message}};
$("psave").onclick=async()=>{const p=$("proffolder").value.trim(),m=$("pmsg");if(!p){m.className="err";m.textContent=t("nopath");return}try{const r=await api("POST","/api/setup/save-profile",{path:p,profile:profile(),overwrite:S.parmed});m.className="okline";m.textContent=t("psaved",{f:r.file});S.parmed=false}catch(e){if(e.status===409){S.parmed=true;m.className="err";m.textContent=t("pexists")}else{m.className="err";m.textContent=e.message}}};
$("pdl").onclick=()=>download("studio_profile.json",JSON.stringify(profile(),null,2));
texts();renderWiz();
</script></body></html>
"""
