"""The studio page (/studio): the whole finishing check of an episode on one screen, in a dark glass look.

An episode is a row of items (a clip, a cel cut). Each item has three views: the live scan (thumbnails stream past a scan line, a heat strip fills, problems
arrive one by one while counters run), the review (the player zooms into each problem; a cel shows its colour swatches, one click fixes what is deterministic,
a before/after slider shows the fix, undo takes it back) and the verification (each problem turns 修正済み, a big 合格 when none is left). Marking 正しい goes
into the retake list. Japanese by default; English and Chinese one click away. Self-contained: no network, no library."""

STUDIO_PAGE = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passato</title>
<style>
:root{--bg:#0c0a09;--bg2:#161210;--glass:rgba(255,255,255,.055);--glass2:rgba(255,255,255,.09);--edge:rgba(255,255,255,.11);--ink:#f4efe9;--mute:#a69d94;--red:#ff4a2b;--red2:#ff7a4d;--ok:#3ddc97;--high:#ff4a2b;--medium:#ffb02e;--low:#5aa9ff}
[hidden]{display:none!important}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;background:radial-gradient(1200px 700px at 78% -10%,rgba(255,74,43,.16),transparent 60%),radial-gradient(900px 600px at -10% 110%,rgba(255,176,46,.07),transparent 60%),var(--bg);color:var(--ink);
 font:15px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic","Noto Sans JP","PingFang SC",sans-serif;display:flex;flex-direction:column;overflow:hidden;-webkit-user-select:none;user-select:none}
.glass{background:var(--glass);border:1px solid var(--edge);border-radius:16px;-webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px)}
.top{display:flex;align-items:center;gap:14px;padding:12px 22px;border-bottom:1px solid var(--edge);background:rgba(12,10,9,.6)}
.logo{display:flex;align-items:center;gap:10px;font-size:20px;letter-spacing:.04em}.mark{display:inline-grid;place-items:center;width:32px;height:32px;border-radius:9px;background:linear-gradient(135deg,var(--red),var(--red2));color:#fff;font-weight:800;box-shadow:0 0 24px rgba(255,74,43,.5)}
.tabs{display:flex;gap:8px;flex:1;min-width:0;overflow:hidden}.tab{display:flex;align-items:center;gap:8px;padding:6px 14px;border-radius:99px;border:1px solid var(--edge);background:var(--glass);color:var(--mute);cursor:pointer;white-space:nowrap;transition:all .25s}
.tab.on{color:var(--ink);border-color:rgba(255,74,43,.7);background:rgba(255,74,43,.14);box-shadow:0 0 18px rgba(255,74,43,.25)}.tab .dot{width:8px;height:8px;border-radius:50%;background:var(--mute)}.tab .dot.run{background:var(--medium);animation:pulse 1s infinite}.tab .dot.bad{background:var(--red)}.tab .dot.good{background:var(--ok)}
@keyframes pulse{50%{opacity:.3}}
.langs button{font:inherit;border:1px solid var(--edge);background:var(--glass);color:var(--mute);border-radius:8px;padding:3px 10px;cursor:pointer;margin-left:5px}.langs button.on{background:var(--red);color:#fff;border-color:var(--red)}
.hud{display:flex;gap:12px;padding:12px 22px 0}.stat{flex:1;padding:10px 16px;display:flex;flex-direction:column;gap:0}.stat small{color:var(--mute);font-size:12px;letter-spacing:.06em}.stat b{font-size:30px;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.15}.stat b.red{color:var(--red2)}.stat b.green{color:var(--ok)}
.bar{height:6px;border-radius:99px;background:rgba(255,255,255,.08);overflow:hidden;margin:12px 22px 0}.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,var(--red),var(--medium));border-radius:99px;transition:width .25s linear;box-shadow:0 0 12px var(--red)}
.view{flex:1;min-height:0;padding:14px 22px 18px}
.drop{display:grid;place-items:center}.dz{width:min(1000px,94%);height:min(480px,62vh);border:2px dashed rgba(255,255,255,.22);border-radius:28px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;transition:all .25s}
.dz.over{border-color:var(--red);background:rgba(255,74,43,.1);transform:scale(1.01);box-shadow:0 0 60px rgba(255,74,43,.25)}.dz .ico{font-size:64px}.dz h1{margin:0;font-size:30px}.dz p{margin:0;color:var(--mute)}
.tray{display:flex;gap:10px;margin-top:18px;justify-content:center;flex-wrap:wrap}.tray .item{padding:10px 18px;border-radius:12px;cursor:pointer;border:1px solid var(--edge);background:var(--glass)}.tray .item:hover{border-color:var(--red)}
button.primary{font:inherit;font-weight:700;background:linear-gradient(135deg,var(--red),var(--red2));color:#fff;border:0;border-radius:11px;padding:10px 22px;cursor:pointer;box-shadow:0 6px 22px rgba(255,74,43,.35);transition:transform .15s,box-shadow .15s}
button.primary:hover{transform:translateY(-1px)}button.primary:disabled{opacity:.35;box-shadow:none;cursor:default}
button.ghost{font:inherit;border:1px solid var(--edge);background:var(--glass);color:var(--ink);border-radius:11px;padding:8px 16px;cursor:pointer}button.ghost:hover{border-color:rgba(255,255,255,.35)}button.ghost:disabled{opacity:.35;cursor:default}
kbd{font:11px ui-monospace,Menlo,monospace;border:1px solid var(--edge);border-radius:5px;padding:0 5px;margin-left:6px;color:var(--mute);background:rgba(0,0,0,.35)}
/* scan view */
.scan{display:grid;grid-template-columns:minmax(0,1fr) 400px;gap:16px}.scan .main{display:flex;flex-direction:column;gap:14px;min-height:0}
.strip{position:relative;padding:14px;overflow:hidden}.strip .reel{display:grid;grid-template-columns:repeat(6,1fr);gap:8px}.th{position:relative;aspect-ratio:16/9;border-radius:8px;background:rgba(255,255,255,.05);overflow:hidden;border:1px solid var(--edge)}
.th img{width:100%;height:100%;object-fit:cover;display:block;opacity:0;transition:opacity .4s}.th img.in{opacity:1}.th.hot{border-color:var(--red);box-shadow:0 0 18px rgba(255,74,43,.5)}.th span{position:absolute;left:5px;bottom:3px;font-size:11px;color:#fff;text-shadow:0 1px 3px #000}
.th.scanning::after{content:"";position:absolute;top:0;bottom:0;width:3px;left:0;background:var(--red);box-shadow:0 0 16px 4px var(--red);animation:sweep 1.1s ease-in-out infinite alternate}@keyframes sweep{to{left:calc(100% - 3px)}}
.heat{height:54px;position:relative;padding:0;overflow:hidden}.heat canvas{width:100%;height:100%;display:block}.heat .cap{position:absolute;left:14px;top:6px;font-size:12px;color:var(--mute);letter-spacing:.06em}
.feed{padding:12px;display:flex;flex-direction:column;min-height:0}.feed h2{margin:2px 4px 10px;font-size:16px;display:flex;justify-content:space-between}.feed .list{overflow:hidden;display:flex;flex-direction:column;gap:8px;flex:1}
/* review */
.work{display:grid;grid-template-columns:350px minmax(0,1fr) 380px;gap:14px;height:100%}.col{padding:12px;min-height:0;display:flex;flex-direction:column}.col h2{margin:2px 4px 10px;font-size:16px}
.rows{overflow:auto;display:flex;flex-direction:column;gap:7px;padding:2px;scrollbar-width:thin}
.row{display:flex;align-items:center;gap:10px;border:1px solid var(--edge);border-radius:12px;padding:8px 10px;cursor:pointer;background:var(--glass);opacity:0;transform:translateX(-18px);transition:opacity .35s,transform .35s,border-color .2s,background .2s}
.row.in{opacity:1;transform:none}.row:hover{border-color:rgba(255,255,255,.3)}.row.sel{border-color:var(--red);background:rgba(255,74,43,.14);box-shadow:0 0 20px rgba(255,74,43,.2)}.row b{display:block;font-size:15px}.row small{color:var(--mute);font-size:12px}.row .txt{flex:1;min-width:0}
.row.flash{animation:flash 1s}@keyframes flash{0%{background:rgba(255,74,43,.5);transform:scale(1.03)}100%{}}
.sev{width:10px;height:10px;border-radius:50%;flex:none}.sev.high{background:var(--high);box-shadow:0 0 10px var(--high)}.sev.medium{background:var(--medium)}.sev.low{background:var(--low)}
.kind{font-size:11px;color:var(--mute);border:1px solid var(--edge);border-radius:6px;padding:0 6px}
.st{font-size:12px;font-weight:700;border-radius:99px;padding:2px 10px;white-space:nowrap}.st.ok{background:rgba(255,74,43,.25);color:#ffb8a8}.st.no{background:rgba(255,255,255,.1);color:var(--mute)}.st.fixed{background:var(--ok);color:#04301d}.st.auto{background:rgba(61,220,151,.22);color:var(--ok)}.st.nf{background:var(--red);color:#fff}.st.wait{background:rgba(255,176,46,.25);color:var(--medium)}
.center{display:flex;flex-direction:column;gap:10px;min-height:0;position:relative}.stage{position:relative;background:#000;border-radius:14px;overflow:hidden;line-height:0;border:1px solid var(--edge);box-shadow:0 20px 60px rgba(0,0,0,.5)}canvas{width:100%;height:auto;display:block}
.tl{position:relative;height:28px;border-radius:9px;flex:none}.tl .ph{position:absolute;top:-3px;bottom:-3px;width:2px;background:#fff;box-shadow:0 0 8px #fff}.tl .mk{position:absolute;top:5px;width:9px;height:18px;margin-left:-4px;border-radius:3px;cursor:pointer}
.tl .mk.high{background:var(--high)}.tl .mk.medium{background:var(--medium)}.tl .mk.low{background:var(--low)}.tl .mk.sel{outline:2px solid #fff}
.card{display:grid;grid-template-columns:minmax(0,1.1fr) auto auto;gap:16px;align-items:center;padding:12px 16px;flex:none}.card h3{margin:0;font-size:24px}.card .meta{color:var(--mute);font-size:13px;margin:2px 0 6px}.card .what{font-size:17px}
.ba{display:flex;gap:10px;align-items:center}.ba figure{margin:0;text-align:center;font-size:12px;color:var(--mute)}.ba canvas{width:200px;height:112px;border-radius:9px;border:1px solid var(--edge);background:#111}
.sw{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}.sw span{display:inline-flex;align-items:center;gap:6px;font-size:13px;border:1px solid var(--edge);border-radius:99px;padding:2px 10px 2px 3px;background:rgba(0,0,0,.3)}.sw i{width:20px;height:20px;border-radius:50%;border:2px solid rgba(255,255,255,.7)}
.slider{position:relative;width:340px;height:190px;border-radius:10px;overflow:hidden;border:1px solid var(--edge);background:#111;cursor:ew-resize;touch-action:none}.slider img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#fff}
.slider .a{clip-path:inset(0 50% 0 0)}.slider .hd{position:absolute;top:0;bottom:0;width:3px;background:#fff;left:50%;box-shadow:0 0 12px #000}.slider .hd::after{content:"⇆";position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:28px;height:28px;border-radius:50%;background:#fff;color:#000;display:grid;place-items:center;font-size:14px}
.slider em{position:absolute;bottom:4px;font-size:11px;font-style:normal;background:rgba(0,0,0,.65);padding:0 6px;border-radius:5px}.slider em.l{left:4px}.slider em.r{right:4px}
.btns{display:flex;flex-direction:column;gap:7px}.btns button{font:inherit;font-weight:700;border-radius:10px;padding:9px 16px;cursor:pointer;border:1.5px solid var(--red);background:transparent;color:var(--ink);min-width:150px}
.btns button:disabled{opacity:.3;cursor:default}.btns button.yes{background:linear-gradient(135deg,var(--red),var(--red2));border-color:transparent}.btns button.on{outline:3px solid rgba(255,255,255,.4)}.btns button.no{border-color:var(--edge);color:var(--mute)}.btns button.no.on{background:rgba(255,255,255,.15)}
.btns button.fix{border-color:var(--ok);color:var(--ok)}
.rt{display:flex;flex-direction:column;gap:10px}.rt .list{flex:1;overflow:auto;display:flex;flex-direction:column;gap:6px;scrollbar-width:thin}.rtrow{display:flex;gap:10px;align-items:center;border:1px solid var(--edge);border-radius:10px;padding:6px 10px;background:var(--glass);animation:pop .45s}
@keyframes pop{from{opacity:0;transform:translateX(26px)}to{opacity:1;transform:none}}.rtrow .n{width:24px;height:24px;border-radius:50%;background:var(--red);color:#fff;display:grid;place-items:center;font-size:12px;font-weight:700;flex:none}.rtrow small{color:var(--mute);display:block;font-size:12px}
.acts{display:flex;gap:8px;flex-wrap:wrap}.vz{border:2px dashed rgba(255,255,255,.2);border-radius:14px;padding:12px;text-align:center;color:var(--mute);transition:all .2s;font-size:14px}.vz.over{border-color:var(--ok);background:rgba(61,220,151,.1);color:var(--ok)}
.pass{position:absolute;inset:0;display:grid;place-items:center;pointer-events:none;z-index:20}.pass div{font-size:min(16vw,230px);font-weight:900;color:var(--ok);text-shadow:0 0 60px rgba(61,220,151,.7),0 0 140px rgba(61,220,151,.35);letter-spacing:.05em;animation:passpop .8s cubic-bezier(.2,1.5,.4,1) both}
.pass small{display:block;text-align:center;font-size:28px;color:#bff5dc;font-weight:600;margin-top:-14px}@keyframes passpop{0%{transform:scale(.6);opacity:0}100%{transform:none;opacity:1}}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.65);display:grid;place-items:center;z-index:50;animation:fade .25s}@keyframes fade{from{opacity:0}to{opacity:1}}
.sheet{width:min(1260px,92vw);height:min(880px,90vh);background:#fff;color:#111;border-radius:14px;padding:22px 28px;display:flex;flex-direction:column;box-shadow:0 20px 80px rgba(0,0,0,.6);-webkit-user-select:text;user-select:text}
.sheet h1{margin:0;font-size:28px}.sheet .sub{color:#666;font-size:14px;margin-bottom:10px}.sheet .body{flex:1;overflow:auto;border:1px solid #bbb}.sheet table{border-collapse:collapse;width:100%;font-size:14px}.sheet th,.sheet td{border:1px solid #999;padding:5px 8px;text-align:left;vertical-align:top}.sheet th{background:#eee}.sheet img{max-width:330px;display:block}
.sheet .bar2{display:flex;gap:10px;margin-top:12px;align-items:center}.sheet .bar2 span{flex:1;color:#666;font-size:13px}.sheet button.ghost{color:#111;border-color:#bbb;background:#f4f4f4}
.ph-row{height:54px;border-radius:12px;background:linear-gradient(90deg,rgba(255,255,255,.04) 25%,rgba(255,255,255,.1) 50%,rgba(255,255,255,.04) 75%);background-size:300% 100%;animation:sh 1.3s linear infinite}@keyframes sh{from{background-position:100% 0}to{background-position:-100% 0}}
.sp{display:inline-block;width:12px;height:12px;border:2px solid var(--medium);border-top-color:transparent;border-radius:50%;animation:spin .8s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}
/* presentation mode (key P): one problem at a time, large enough to read on a phone; the player pauses, then zooms slowly */
body.present .hud,body.present .bar,body.present .work>.col{display:none}
body.present .work{grid-template-columns:minmax(0,1fr)}
body.present .center{display:grid;grid-template-columns:1000px minmax(0,1fr);grid-template-rows:auto auto auto;gap:12px 30px;align-content:start;justify-content:center;width:100%}
body.present .card{display:contents}
body.present .stage{grid-column:1;grid-row:1}body.present .tl{grid-column:1;grid-row:2}
body.present .card>div:first-child{grid-column:2;grid-row:1 / span 2;align-self:start;padding:6px 0}
body.present .card h3{font-size:84px;line-height:1.1;margin:0 0 10px;color:#fff;text-shadow:0 0 40px rgba(255,74,43,.55)}body.present .card .meta{font-size:26px;margin-bottom:18px}body.present .card .what{font-size:44px;line-height:1.35;color:#ffe9e2}
body.present .ba{grid-column:1;grid-row:3;display:grid;grid-template-columns:1fr 1fr;gap:16px}body.present .ba figure{font-size:20px;color:#fff}body.present .ba canvas{width:100%;height:auto;aspect-ratio:16/9}
body.present .btns{grid-column:2;grid-row:3;align-self:end}body.present .btns button{font-size:26px;padding:14px 20px}
.chap{position:fixed;left:50%;top:78px;transform:translateX(-50%);z-index:30;padding:8px 26px;font-size:30px;font-weight:700;border-radius:99px;background:rgba(255,74,43,.2);border:1px solid rgba(255,74,43,.7);animation:fade .5s}
#root{flex:1;display:flex;flex-direction:column;min-height:0;transform-origin:50% 50%;will-change:transform}
</style></head><body>
<div class="top"><div class="logo"><span class="mark">P</span><b>Passato</b></div><div class="tabs" id="tabs"></div><div class="langs"><button data-l="ja">日本語</button><button data-l="en">English</button><button data-l="zh">中文</button></div></div>
<div id="root">
<div class="hud" id="hud" hidden>
 <div class="stat glass"><small id="s1l"></small><b id="s1">0</b></div><div class="stat glass"><small id="s2l"></small><b class="red" id="s2">0</b></div>
 <div class="stat glass"><small id="s3l"></small><b class="red" id="s3">0</b></div><div class="stat glass"><small id="s4l"></small><b id="s4">0</b></div></div>
<div class="bar" id="pbar" hidden><i id="pfill"></i></div>
<main class="view drop" id="v_drop"><div><div class="dz glass" id="dz"><div class="ico">🎞</div><h1 id="dzh"></h1><p id="dzp"></p><button class="primary" id="pick"></button><input type="file" id="file" accept=".mp4,.mov,video/mp4,video/quicktime" hidden></div><div class="tray" id="tray"></div></div></main>
<main class="view scan" id="v_scan" hidden>
 <div class="main"><div class="strip glass"><div class="reel" id="reel"></div></div><div class="heat glass"><div class="cap" id="heatcap"></div><canvas id="heat" width="1600" height="54"></canvas></div></div>
 <aside class="feed glass"><h2><span id="feedh"></span><span id="feedn"></span></h2><div class="list" id="feed"></div></aside></main>
<main class="view" id="v_work" hidden><div class="work">
 <aside class="col glass"><h2 id="lh"></h2><div class="rows" id="rows"></div></aside>
 <section class="center"><div class="stage" id="stage"><canvas id="cv" width="1280" height="720"></canvas></div><div class="tl glass" id="tl"></div>
  <div class="card glass" id="card"><div><h3 id="c_label"></h3><div class="meta" id="c_meta"></div><div class="what" id="c_what"></div><div class="sw" id="c_sw"></div></div>
   <div class="ba" id="ba"><figure><canvas id="c_a" width="800" height="450"></canvas><figcaption id="c_ac"></figcaption></figure><figure id="figb"><canvas id="c_b" width="800" height="450"></canvas><figcaption id="c_bc"></figcaption></figure>
    <div class="slider" id="slider" hidden><img class="b" id="sl_b" alt=""><img class="a" id="sl_a" alt=""><div class="hd" id="sl_h"></div><em class="l" id="sl_l"></em><em class="r" id="sl_r"></em></div></div>
   <div class="btns"><button class="yes" id="b_yes"></button><button class="no" id="b_no"></button></div></div>
  <div class="pass" id="pass" hidden><div><span id="pass_t"></span><small id="pass_s"></small></div></div></section>
 <aside class="col glass rt"><h2 id="rh"></h2><div class="list" id="rtlist"></div><div class="acts"><button class="ghost" id="b_fix" hidden></button><button class="ghost" id="b_undo" hidden></button><button class="ghost" id="b_ver" hidden></button></div><button class="primary" id="export"></button><div class="vz" id="vz"></div></aside>
</div></main></div>
<div class="modal" id="modal" hidden><div class="sheet"><h1 id="m_title"></h1><div class="sub" id="m_sub"></div><div class="body" id="m_body"></div><div class="bar2"><span id="m_note"></span><button class="ghost" id="m_pdf"></button><button class="ghost" id="m_xlsx"></button><button class="primary" id="m_close"></button></div></div></div>
<script>
const TK="__TOKEN__";
const D={ja:{drop_h:"ここに動画をドラッグ＆ドロップ",drop_p:"mp4・mov。全フレームを自動でチェックします。ファイルはこのパソコンの外に出ません。",pick:"ファイルを選ぶ",tray:"このエピソードのカット",up:"アップロード中",
 frames:"検査済みフレーム",found:"検出",high:"重大",time:"経過",scanning:"全フレーム検査中",live:"見つかった問題",heat:"問題の集中",need:"要修正",pass:"合格",all_fixed:"全件 修正済み",problems:"問題リスト",rt:"リテイク表",
 export:"リテイク表を出力",vz:"修正版をここにドロップ（リテイク確認）",yes:"正しい",no:"誤検出",before:"前のコマ",after:"このコマ",frame:"コマ",conf:"確信度",tc:"タイムコード",fixed:"修正済み",notfixed:"未修正",auto:"自動修正済み",
 wait:"確認中",pdf:"PDFを保存",xlsx:"Excelを保存",close:"閉じる",pdf_note:"PDF（印刷表示）のプレビューです",sel:"問題を選んでください",newp:"新たな指摘",fix:"自動修正",undo:"元に戻す",ver:"修正を確認",
 orig:"修正前",fixd:"修正後",exp:"期待",fnd:"実際",cel:"セル",vid:"動画",reviewed:"すべて確認しました",fixmsg:"件を自動修正。残りは人の確認が必要です",secs:"秒",sec:"s",verifying:"確認中",fixed_n:"件 修正済み"},
 en:{drop_h:"Drag and drop a clip here",drop_p:"mp4 or mov. Every frame is checked automatically. Files never leave this computer.",pick:"Choose a file",tray:"Cuts in this episode",up:"Uploading",
 frames:"FRAMES CHECKED",found:"FOUND",high:"CRITICAL",time:"ELAPSED",scanning:"Checking every frame",live:"Problems found",heat:"Where problems cluster",need:"Needs fixing:",pass:"PASS",all_fixed:"All fixed",problems:"Problems",rt:"Retake list",
 export:"Export the retake list",vz:"Drop the fixed version here (retake check)",yes:"Correct",no:"False alarm",before:"Frame before",after:"This frame",frame:"Frame",conf:"Confidence",tc:"Timecode",fixed:"Fixed",notfixed:"Not fixed",auto:"Auto-fixed",
 wait:"Checking",pdf:"Save PDF",xlsx:"Save Excel",close:"Close",pdf_note:"Preview of the PDF (print view)",sel:"Pick a problem",newp:"New problems",fix:"Auto-fix",undo:"Undo",ver:"Verify the fix",
 orig:"Before",fixd:"After",exp:"Expected",fnd:"Found",cel:"cel",vid:"video",reviewed:"All reviewed",fixmsg:" auto-fixed. The rest need a person",secs:"s",sec:"s",verifying:"Verifying",fixed_n:" fixed"},
 zh:{drop_h:"把视频拖放到这里",drop_p:"mp4、mov。自动检查每一帧。文件不会离开这台电脑。",pick:"选择文件",tray:"本集的镜头",up:"上传中",
 frames:"已检查帧数",found:"发现",high:"严重",time:"用时",scanning:"正在检查每一帧",live:"发现的问题",heat:"问题集中处",need:"需要修改",pass:"合格",all_fixed:"全部已修正",problems:"问题列表",rt:"重拍清单",
 export:"导出重拍清单",vz:"把修正版拖到这里（重拍确认）",yes:"属实",no:"误报",before:"前一帧",after:"本帧",frame:"帧",conf:"置信度",tc:"时间码",fixed:"已修正",notfixed:"未修正",auto:"已自动修正",
 wait:"确认中",pdf:"保存PDF",xlsx:"保存Excel",close:"关闭",pdf_note:"PDF（打印视图）预览",sel:"请选择一个问题",newp:"新问题",fix:"自动修正",undo:"撤销",ver:"确认修正",
 orig:"修正前",fixd:"修正后",exp:"期望",fnd:"实际",cel:"赛璐珞",vid:"视频",reviewed:"已全部确认",fixmsg:"项已自动修正，其余需人工确认",secs:"秒",sec:"s",verifying:"确认中",fixed_n:"项已修正"}};
let L="ja";try{const v=localStorage.getItem("ac_lang");if(D[v])L=v}catch(e){}
const $=id=>document.getElementById(id),t=k=>D[L][k];
const api=async(p,b)=>{const r=await fetch(p,{method:"POST",headers:{"X-AnimeCheck-Token":TK,"Content-Type":"application/json"},body:JSON.stringify(b||{})});if(!r.ok)throw new Error(await r.text());return r.json()};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const TABS=[];let T=null;
function mk(kind,name){const x={id:TABS.length,kind,name,job:null,phase:"scan",items:[],live:[],marks:{},sel:-1,tok:0,N:0,F0:0,VW:1920,VH:1080,fps:24,lo:new Map(),hi:new Map(),fixes:[],vres:null,vshown:null,heat:new Map(),scanned:0,since:0,thumbs:new Map(),stride:1,secs:0,fixed:false,counted:{}};TABS.push(x);return x}
const key=it=>it.code+"|"+it.frame+"|"+(it.bbox?it.bbox.join(","):"-");
const mkey=it=>T.kind==="cut"?it.code+"|"+it.layer+"|"+it.drawing+"|"+(it.bbox?it.bbox.join(","):"-"):key(it);
function tcOf(f){const b=Math.max(1,Math.round(T.fps)),s=Math.floor(f/b),p=n=>String(n).padStart(2,"0");return `${p(Math.floor(s/3600))}:${p(Math.floor(s/60)%60)}:${p(s%60)}:${p(f%b)}`}
// ---- counters ------------------------------------------------------------------------------------------------------------------
const shown={};function count(id,v){const e=$(id),from=shown[id]||0;shown[id]=v;if(from===v){e.textContent=v.toLocaleString();return}const t0=performance.now(),d=420;const step=n=>{const p=Math.min(1,(n-t0)/d);e.textContent=Math.round(from+(v-from)*(1-Math.pow(1-p,3))).toLocaleString();if(p<1&&shown[id]===v)requestAnimationFrame(step)};requestAnimationFrame(step)}
function hud(){if(!T){$("hud").hidden=true;return}$("hud").hidden=false;$("s1l").textContent=t("frames");$("s2l").textContent=t("found");$("s3l").textContent=t("high");$("s4l").textContent=t("time");
 const list=T.phase==="scan"?T.live:T.items;count("s1",T.phase==="scan"?T.scanned:T.N);count("s2",list.length);count("s3",list.filter(i=>i.severity==="high").length);$("s4").textContent=T.secs.toFixed(1)+t("sec");
 if(T.phase==="verified"||T.phase==="verifying"){}}
function setBar(f){$("pbar").hidden=f==null;if(f!=null)$("pfill").style.width=Math.round(f*100)+"%"}
// ---- tabs and views ----------------------------------------------------------------------------------------------------------------
function renderTabs(){const b=$("tabs");b.innerHTML="";TABS.forEach(x=>{const d=document.createElement("div");d.className="tab"+(x===T?" on":"");const st=x.phase==="scan"||x.phase==="verifying"?"run":x.phase==="verified"&&x.vres&&x.vres.items.every(i=>i.status==="fixed")?"good":x.items.length?"bad":"good";
  d.innerHTML=`<span class="dot ${st}"></span><span>${x.kind==="cut"?"✎":"🎞"} ${x.name}</span>`;d.onclick=()=>{T=x;view()};b.appendChild(d)});
 const p=document.createElement("div");p.className="tab";p.textContent="＋";p.onclick=()=>{T=null;view()};b.appendChild(p)}
function view(){renderTabs();const d=!T,s=T&&T.phase==="scan",w=T&&!s;$("v_drop").hidden=!d;$("v_scan").hidden=!s;$("v_work").hidden=!w;hud();setBar(T&&(T.phase==="scan"||T.phase==="verifying")?T.fraction||0:null);texts();
 if(d)tray();if(s){reel();feedAll();heatDraw()}if(w){cv.height=Math.round(1280*T.VH/T.VW);renderRows();renderTl();renderRt();acts();T.sel>=0?showCard(T.sel):idle();banner()}}
function texts(){document.documentElement.lang=L;$("dzh").textContent=t("drop_h");$("dzp").textContent=t("drop_p");$("pick").textContent=t("pick");$("lh").textContent=t("problems");$("feedh").textContent=t("live");$("heatcap").textContent=t("heat");
 $("export").textContent=t("export");$("vz").textContent=t("vz");$("b_yes").innerHTML=t("yes")+"<kbd>1</kbd>";$("b_no").innerHTML=t("no")+"<kbd>2</kbd>";$("c_ac").textContent=t("before");$("c_bc").textContent=t("after");$("sl_l").textContent=t("orig");$("sl_r").textContent=t("fixd");
 $("b_fix").innerHTML=t("fix")+"<kbd>F</kbd>";$("b_undo").innerHTML=t("undo")+"<kbd>Z</kbd>";$("b_ver").innerHTML=t("ver")+"<kbd>V</kbd>";document.querySelectorAll(".langs button").forEach(b=>b.classList.toggle("on",b.dataset.l===L));
 if(T){const n=Object.values(T.marks).filter(v=>v==="correct").length;$("rh").textContent=t("rt")+" ("+n+")"}}
document.querySelectorAll(".langs button").forEach(b=>b.onclick=()=>{L=b.dataset.l;try{localStorage.setItem("ac_lang",L)}catch(e){}view()});
async function tray(){const box=$("tray");try{const r=await api("/api/studio/offered");box.innerHTML="";if(r.items.length){const h=document.createElement("div");h.style.cssText="width:100%;text-align:center;color:var(--mute);font-size:13px";h.textContent=t("tray");box.appendChild(h)}
 r.items.forEach(o=>{const d=document.createElement("div");d.className="item";d.textContent="✎ "+o.name;d.onclick=()=>startCut(o);box.appendChild(d)})}catch(e){}}
// ---- banner (pass) ----------------------------------------------------------------------------------------------------------------------
function banner(){const p=$("pass");p.hidden=true;if(!T)return;if(T.phase==="verified"){const r=T.vres,nf=r.items.filter(i=>i.status!=="fixed").length,np=(r.new_problems||0).length??r.new_problems;if(!nf&&!np){$("pass_t").textContent="✓ "+t("pass");$("pass_s").textContent=`${t("all_fixed")} · ${r.items.length}/${r.items.length}`;p.hidden=false;setTimeout(()=>{if(T&&T.phase==="verified")p.hidden=true},4200)}}}
// ---- scan view ----------------------------------------------------------------------------------------------------------------------------
const COLS=6,ROWS=4;
function reel(){const b=$("reel");b.innerHTML="";T.stride=Math.max(1,Math.ceil(T.N/(COLS*ROWS)));for(let i=0;i<COLS*ROWS;i++){const f=T.F0+i*T.stride;if(f>=T.F0+T.N)break;const d=document.createElement("div");d.className="th";d.dataset.f=f;d.innerHTML=`<img alt=""><span>${tcOf(f)}</span>`;b.appendChild(d)}thumbs()}
async function thumbs(){if(!T||T.phase!=="scan"||!T.job)return;const me=T;const ids=[...document.querySelectorAll("#reel .th")].map(d=>+d.dataset.f).filter(f=>f-T.F0<=T.scanned+T.stride&&!me.thumbs.has(f));
 await Promise.all(ids.slice(0,6).map(async f=>{me.thumbs.set(f,"");try{const u=me.kind==="cut"?(await api("/api/studio/cut-frame",{job:me.job,frame:f,width:240})).image:(await api("/api/studio/frames",{job:me.job,indices:[f],width:240})).images[0];me.thumbs.set(f,u);if(T===me)paintThumb(f,u)}catch(e){me.thumbs.delete(f)}}));}
function paintThumb(f,u){const d=document.querySelector(`#reel .th[data-f="${f}"]`);if(!d)return;const i=d.querySelector("img");i.src=u;i.onload=()=>i.classList.add("in")}
function scanMarks(){document.querySelectorAll("#reel .th").forEach(d=>{const f=+d.dataset.f,lo=f,hi=f+T.stride;d.classList.toggle("scanning",f-T.F0<=T.scanned&&f-T.F0+T.stride>T.scanned&&T.phase==="scan");d.classList.toggle("hot",[...T.heat.keys()].some(n=>n>=lo&&n<hi));const u=T.thumbs.get(f);if(u&&!d.querySelector("img").src)paintThumb(f,u)})}
function heatDraw(){const c=$("heat"),g=c.getContext("2d");g.clearRect(0,0,c.width,c.height);if(!T||!T.N)return;const w=c.width,N=T.N;g.fillStyle="rgba(255,255,255,.07)";g.fillRect(0,34,w*Math.min(1,T.scanned/N),14);
 T.heat.forEach((v,n)=>{const x=(n-T.F0)/N*w,a=Math.min(1,.45+v*.2);const gr=g.createLinearGradient(0,0,0,54);gr.addColorStop(0,`rgba(255,74,43,${a})`);gr.addColorStop(1,"rgba(255,74,43,0)");g.fillStyle=gr;g.fillRect(x-4,6,8,42)});
 const sx=w*Math.min(1,T.scanned/N);g.fillStyle="#fff";g.shadowColor="#ff4a2b";g.shadowBlur=18;g.fillRect(sx-1,2,2,50);g.shadowBlur=0}
function feedItem(it,flash){const d=document.createElement("div");d.className="row"+(flash?" flash":"");d.innerHTML=`<span class="sev ${it.severity}"></span><div class="txt"><b>${it.label[L]}</b><small>${T.kind==="cut"?it.layer+" "+it.drawing:(it.time||tcOf(it.frame))} · ${t("frame")} ${it.frame}</small></div><span class="kind">${T.kind==="cut"?t("cel"):t("vid")}</span>`;requestAnimationFrame(()=>d.classList.add("in"));return d}
function feedAll(){const b=$("feed");b.innerHTML="";T.live.slice(-9).reverse().forEach(it=>b.appendChild(feedItem(it,false)));$("feedn").textContent=T.live.length}
function feedAdd(items){const b=$("feed");items.forEach(it=>{b.insertBefore(feedItem(it,true),b.firstChild);while(b.children.length>9)b.removeChild(b.lastChild)});$("feedn").textContent=T.live.length}
async function scanLoop(me){for(;;){let s;try{s=await api("/api/studio/status",{job:me.job,since:me.since})}catch(e){await sleep(500);continue}
  if(s.state==="error"){me.phase="error";alert(s.error);return}
  me.since=s.live_total;me.live.push(...s.live);me.fraction=s.fraction;me.scanned=me.kind==="cut"?s.scanned:s.scanned;me.secs=s.elapsed;if(s.frames>1&&me.kind==="video"&&me.N!==s.frames){me.N=s.frames;if(T===me)reel()}s.heat.forEach(([n,c])=>me.heat.set(n,c));
  if(T===me){hud();setBar(s.fraction);if(s.live.length)feedAdd(s.live);scanMarks();heatDraw();thumbs()}
  if(s.state==="done"){await finish(me,s.result);return}await sleep(220)}}
async function finish(me,r){me.items=r.items;me.info=r.info;me.secs=r.seconds||me.secs;if(me.kind==="cut"){me.N=r.info.frames;me.F0=r.info.frame_min;me.fps=24}else{me.fps=r.info.fps;me.N=r.info.frame_count}me.VW=r.info.width;me.VH=r.info.height;me.scanned=me.N;me.phase="results";me.lo.clear();me.hi.clear();
  if(T===me){hud();await sleep(500);setBar(null);view()}else renderTabs();prefetch(me)}
async function prefetch(me){/* the frames around every problem, fetched quietly so a click shows its picture at once */for(const it of me.items){if(me.phase==='scan')return;const f=it.frame,span=me.kind==="cut"?8:16,a=Math.max(me.F0,f-span);try{await frames(Array.from({length:f-a+1},(_,k)=>a+k),960,null,me);await frames(Array.from({length:2},(_,k)=>f-1+k),1920,null,me)}catch(e){}}}

// ---- start ---------------------------------------------------------------------------------------------------------------------------------
function upload(file){return new Promise((res,rej)=>{const x=new XMLHttpRequest();x.open("PUT","/api/studio/upload?name="+encodeURIComponent(file.name));x.setRequestHeader("X-AnimeCheck-Token",TK);x.upload.onprogress=e=>{if(e.lengthComputable)setBar(e.loaded/e.total)};
 x.onload=()=>x.status===200?res(JSON.parse(x.responseText).upload):rej(new Error(x.responseText));x.onerror=()=>rej(new Error("upload"));x.send(file)})}
async function startVideo(file){const x=mk("video",file.name);T=x;x.N=1;view();const up=await upload(file);const j=await api("/api/studio/check",{upload:up,name:file.name});x.job=j.job;x.N=0;setBar(0);
 const s0=await api("/api/studio/status",{job:j.job});x.N=s0.frames||x.N;scanLoop(x)}
async function startCut(o){const x=mk("cut",o.name);T=x;const j=await api("/api/studio/cut",{id:o.id});x.job=j.job;const s0=await api("/api/studio/status",{job:j.job});x.N=s0.frames||1;x.F0=s0.f0||0;view();scanLoop(x)}
async function handleFile(file){if(!file)return;if(T&&T.kind==="video"&&T.phase==="results")return verifyVideo(file);startVideo(file)}
// ---- review: list, timeline, cards --------------------------------------------------------------------------------------------------------
const cv=$("cv"),cx=cv.getContext("2d");
function fixOf(it){return T.fixes.find(f=>f.code===it.code&&f.layer===it.layer&&f.drawing===it.drawing&&ov(f.bbox,it.bbox))}
function ov(a,b){if(!a||!b)return false;const iw=Math.min(a[0]+a[2],b[0]+b[2])-Math.max(a[0],b[0]),ih=Math.min(a[1]+a[3],b[1]+b[3])-Math.max(a[1],b[1]);return iw>0&&ih>0&&iw*ih/Math.max(1,Math.min(a[2]*a[3],b[2]*b[3]))>.3}
function vstatus(it,i){if(!T.vres||!T.vshown||!T.vshown.has(i))return null;if(T.kind==="cut"){const v=T.vres.items.find(x=>x.code===it.code&&x.frame===it.frame);return v?v.status:null}const v=T.vres.items.find(x=>x.code===it.code&&x.frame===it.frame);return v?v.status:null}
function renderRows(stagger){const box=$("rows");box.innerHTML="";T.items.forEach((it,i)=>{const d=document.createElement("div");d.className="row"+(T.sel===i?" sel":"");d.dataset.i=i;const m=T.marks[mkey(it)],vs=vstatus(it,i),fx=T.kind==="cut"&&fixOf(it);let chip="";
  if(T.phase==="verifying")chip=`<span class="st wait"><span class="sp"></span> ${t("wait")}</span>`;else if(vs)chip=`<span class="st ${vs==="fixed"?"fixed":"nf"}">${vs==="fixed"?"✓ "+t("fixed"):t("notfixed")}</span>`;else if(fx)chip=`<span class="st auto">⚡ ${t("auto")}</span>`;else if(m)chip=`<span class="st ${m==="correct"?"ok":"no"}">${m==="correct"?"✓ "+t("yes"):t("no")}</span>`;
  d.innerHTML=`<span class="sev ${it.severity}"></span><div class="txt"><b>${it.label[L]}</b><small>${T.kind==="cut"?it.layer+" "+it.drawing:it.time} · ${t("frame")} ${it.frame} · ${Math.round(it.confidence*100)}%</small></div>${chip}`;d.onclick=()=>select(i);box.appendChild(d);
  if(stagger)setTimeout(()=>d.classList.add("in"),i*140);else d.classList.add("in")})}
function renderTl(){const tl=$("tl");tl.innerHTML='<div class="ph" id="ph"></div>';T.items.forEach((it,i)=>{const m=document.createElement("div");m.className="mk "+it.severity;m.style.left=((it.frame-T.F0)/Math.max(1,T.N-1)*100)+"%";m.dataset.i=i;m.onclick=()=>select(i);tl.appendChild(m)})}
function tlMark(){document.querySelectorAll(".tl .mk").forEach(m=>m.classList.toggle("sel",+m.dataset.i===T.sel))}
function renderRt(){const L2=$("rtlist");L2.innerHTML="";let n=0;T.items.forEach(it=>{if(T.marks[mkey(it)]==="correct"){n++;const d=document.createElement("div");d.className="rtrow";d.innerHTML=`<span class="n">${n}</span><div><b>${it.label[L]}</b><small>${T.kind==="cut"?it.layer+" "+it.drawing:it.time} · ${t("frame")} ${it.frame}</small></div>`;L2.appendChild(d)}});$("rh").textContent=t("rt")+" ("+n+")"}
function acts(){const cut=T.kind==="cut";$("b_fix").hidden=!cut||T.phase!=="results";$("b_undo").hidden=!cut||!T.fixes.length;$("b_ver").hidden=!cut||!T.fixes.length||T.phase!=="results";$("b_fix").disabled=false;$("vz").hidden=cut}
// ---- frames and the player ------------------------------------------------------------------------------------------------------------------
async function frames(idx,w,store,tab){const me=tab||T,map=store||(w>1000?me.hi:me.lo);const need=idx.filter(i=>i>=me.F0&&i<me.F0+me.N&&!map.has(i));if(!need.length)return;
 let imgs;if(me.kind==="cut"){imgs=await Promise.all(need.map(i=>api("/api/studio/cut-frame",{job:me.job,frame:i,width:w}).then(r=>r.image).catch(()=>"")))}else{imgs=(await api("/api/studio/frames",{job:me.job,indices:need.slice(0,48),width:w})).images}
 await Promise.all(imgs.map((u,k)=>new Promise(res=>{if(!u)return res();const im=new Image();im.onload=()=>{map.set(need[k],im);res()};im.onerror=res;im.src=u})));if(map.size>260&&w<=1000)map.delete(map.keys().next().value)}
function paint(im,z){cx.fillStyle="#000";cx.fillRect(0,0,cv.width,cv.height);if(!im)return;const sx=im.naturalWidth/T.VW,sy=im.naturalHeight/T.VH;cx.drawImage(im,z.x*T.VW*sx,z.y*T.VH*sy,z.w*T.VW*sx,z.h*T.VH*sy,0,0,cv.width,cv.height)}
function outline(it,z,a){if(!it.bbox)return;const k=cv.width/(z.w*T.VW),x=(it.bbox[0]-z.x*T.VW)*k,y=(it.bbox[1]-z.y*T.VH)*k,w=it.bbox[2]*k,h=it.bbox[3]*k;cx.save();cx.globalAlpha=a;cx.strokeStyle="#ff4a2b";cx.lineWidth=5;cx.shadowColor="#ff4a2b";cx.shadowBlur=18;cx.strokeRect(x-8,y-8,w+16,h+16);cx.restore()}
const ease=x=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;
function target(it){const bb=it.bbox||[T.VW*.3,T.VH*.3,T.VW*.4,T.VH*.4],asp=T.VW/T.VH;let w=Math.max(bb[2]*3.0,T.VW*.2),h=w/asp;if(h<bb[3]*2.3){h=bb[3]*2.3;w=h*asp}w=Math.min(w,T.VW);h=Math.min(h,T.VH);
 let x=bb[0]+bb[2]/2-w/2,y=bb[1]+bb[3]/2-h/2;x=Math.max(0,Math.min(T.VW-w,x));y=Math.max(0,Math.min(T.VH-h,y));return{x:x/T.VW,y:y/T.VH,w:w/T.VW,h:h/T.VH}}
async function select(i){const me=T,my=++me.tok;me.sel=i;const it=me.items[i];tlMark();renderRows();document.querySelector(`.row[data-i="${i}"]`)?.scrollIntoView({block:"nearest"});showCard(i,true);
 const f=it.frame,span=me.kind==="cut"?8:16,a=Math.max(me.F0,f-span);await Promise.all([frames(Array.from({length:f-a+1},(_,k)=>a+k),me.kind==="cut"?960:960),frames([f-1,f],1920)]);if(my!==me.tok||T!==me)return;
 const full={x:0,y:0,w:1,h:1},calm=document.body.classList.contains("present"),pace=me.kind==="cut"?1000/me.fps*1.6:1000/me.fps*.85;
 if(calm){paint(me.hi.get(f)||me.lo.get(f),full);$("ph").style.left=((f-me.F0)/Math.max(1,me.N-1)*100)+"%";await sleep(600)}else for(let k=a;k<=f;k++){if(my!==me.tok||T!==me)return;paint(me.lo.get(k)||me.hi.get(k),full);$("ph").style.left=((k-me.F0)/Math.max(1,me.N-1)*100)+"%";await sleep(pace)}
 const tg=target(it),im=me.hi.get(f)||me.lo.get(f),t0=performance.now(),Dm=calm?1300:650;if(calm)showCard(i,false);await new Promise(res=>{const step=now=>{if(my!==me.tok||T!==me)return res();const p=ease(Math.min(1,(now-t0)/Dm)),z={x:tg.x*p,y:tg.y*p,w:1+(tg.w-1)*p,h:1+(tg.h-1)*p};paint(im,z);outline(it,z,p);p<1?requestAnimationFrame(step):res()};requestAnimationFrame(step)});
 if(my!==me.tok||T!==me)return;showCard(i,false);me.zoomDone=i}
function crop(canvas,im,it,mark){const c=canvas.getContext("2d");c.fillStyle="#111";c.fillRect(0,0,canvas.width,canvas.height);if(!im)return;const bb=it.bbox||[0,0,T.VW,T.VH],cw=Math.max(bb[2]*2.4,T.VW*.12),ch=cw*(canvas.height/canvas.width),x=bb[0]+bb[2]/2-cw/2,y=bb[1]+bb[3]/2-ch/2,k=im.naturalWidth/T.VW;
 c.drawImage(im,x*k,y*k,cw*k,ch*k,0,0,canvas.width,canvas.height);if(mark){const q=canvas.width/cw;c.strokeStyle="#ff4a2b";c.lineWidth=4;c.strokeRect((bb[0]-x)*q-4,(bb[1]-y)*q-4,bb[2]*q+8,bb[3]*q+8)}}
function swatches(it){const b=$("c_sw");b.innerHTML="";if(T.kind!=="cut")return;(it.swatches||[]).forEach(s=>{const e=document.createElement("span");e.innerHTML=`<i style="background:rgb(${s.rgb.join(",")})"></i>${s.role==="expected"?t("exp"):t("fnd")} · ${L==="en"?s.name_en:s.name_ja}`;b.appendChild(e)})}
async function showCard(i,pending){const it=T.items[i];$("b_yes").disabled=$("b_no").disabled=false;const fx=T.kind==="cut"&&fixOf(it);
 $("c_label").textContent=it.label[L];$("c_meta").textContent=T.kind==="cut"?`${it.layer} ${it.drawing} · ${t("frame")} ${it.frame} · ${t("conf")} ${Math.round(it.confidence*100)}%`:`${t("tc")} ${it.time} · ${t("frame")} ${it.frame} · ${t("conf")} ${Math.round(it.confidence*100)}%`;$("c_what").textContent=it.what[L];swatches(it);
 const m=T.marks[mkey(it)];$("b_yes").classList.toggle("on",m==="correct");$("b_no").classList.toggle("on",m==="false_alarm");
 const sl=!!fx&&!pending;$("slider").hidden=!sl;$("c_a").parentElement.hidden=sl;$("figb").hidden=sl;
 if(sl){const me=T;const [a,b]=await Promise.all(["orig","fixed"].map(v=>api("/api/studio/cut-frame",{job:me.job,frame:it.frame,width:520,bbox:fx.bbox,version:v,crop:true})));$("sl_a").src=a.image;$("sl_b").src=b.image;setSlider(.5)}
 else if(!pending){crop($("c_a"),T.hi.get(it.frame-1),it,false);crop($("c_b"),T.hi.get(it.frame),it,true)}else for(const c of ["c_a","c_b"]){const k=$(c).getContext("2d");k.fillStyle="#111";k.fillRect(0,0,$(c).width,$(c).height)}}
function setSlider(p){p=Math.max(0,Math.min(1,p));$("sl_a").style.clipPath=`inset(0 ${100-p*100}% 0 0)`;$("sl_h").style.left=(p*100)+"%"}
(()=>{const s=$("slider");let drag=false;const mv=e=>{const r=s.getBoundingClientRect();setSlider((e.clientX-r.left)/r.width)};s.onpointerdown=e=>{drag=true;s.setPointerCapture(e.pointerId);mv(e)};s.onpointermove=e=>{if(drag)mv(e)};s.onpointerup=()=>drag=false})();
window.__slide=setSlider;
async function idle(){T.tok++;T.sel=-1;tlMark();renderRows();await frames([T.F0],960);paint(T.lo.get(T.F0),{x:0,y:0,w:1,h:1});$("c_label").textContent="";$("c_meta").textContent="";$("c_what").textContent=Object.keys(T.marks).length?t("reviewed"):t("sel");$("c_sw").innerHTML="";$("slider").hidden=true;$("c_a").parentElement.hidden=false;$("figb").hidden=false;
 for(const c of ["c_a","c_b"]){const k=$(c).getContext("2d");k.fillStyle="#111";k.fillRect(0,0,$(c).width,$(c).height)}$("b_yes").classList.remove("on");$("b_no").classList.remove("on");$("b_yes").disabled=$("b_no").disabled=true}
async function mark(v){if(!T||T.sel<0)return;const it=T.items[T.sel],cur=T.marks[mkey(it)],nv=cur===v?null:v;const r=await api("/api/studio/mark",{job:T.job,code:it.code,frame:it.frame,bbox:it.bbox,verdict:nv,layer:it.layer||"",drawing:it.drawing||""});
 if(T.kind==="cut"){if(nv)T.marks[mkey(it)]=nv;else delete T.marks[mkey(it)]}else T.marks=(()=>{const o={};Object.entries(r.marks).forEach(([k,v])=>{o[k]=v});return o})();
 if(T.kind==="video"){/* server keys are code|frame|bbox */}renderRows();renderRt();showCard(T.sel,false);texts();if(nv){const me=T,my=T.tok;await sleep(850);if(my!==me.tok||T!==me)return;if(me.sel<me.items.length-1)select(me.sel+1);else idle()}}
$("b_yes").onclick=()=>mark("correct");$("b_no").onclick=()=>mark("false_alarm");
// ---- cel: auto-fix, undo, verify ---------------------------------------------------------------------------------------------------------------
async function autoFix(){if(!T||T.kind!=="cut"||T.phase!=="results")return;const r=await api("/api/studio/cut-fix",{job:T.job});T.fixes=r.fixes;T.unfixed=r.unfixed;T.hi.clear();T.lo.clear();acts();renderRows();if(T.sel>=0)showCard(T.sel);flashFix()}
function flashFix(){document.querySelectorAll(".row").forEach(d=>{if(d.querySelector(".st.auto"))d.classList.add("flash")})}
async function undoFix(){if(!T||T.kind!=="cut"||!T.fixes.length)return;const it=T.sel>=0?T.items[T.sel]:null,fx=it&&fixOf(it);const r=await api("/api/studio/cut-undo",{job:T.job,fix:fx?fx.id:null});T.fixes=r.fixes;T.hi.clear();T.lo.clear();T.vres=null;T.vshown=null;T.phase="results";acts();renderRows();if(T.sel>=0)showCard(T.sel);banner()}
async function verifyCut(){if(!T||T.kind!=="cut"||!T.fixes.length)return;const me=T;me.phase="verifying";renderRows();renderTabs();const r=await api("/api/studio/cut-verify",{job:me.job});await sleep(500);await showVerified(me,{items:r.items,new_problems:new Array(r.new_problems),headline:r.headline})}
async function verifyVideo(file){const me=T;me.phase="verifying";renderRows();renderTabs();setBar(0);const up=await upload(file);const j=await api("/api/studio/verify",{job:me.job,upload:up});setBar(.05);let s;for(;;){s=await api("/api/studio/status",{job:j.job});setBar(s.fraction);if(s.state==="error")throw new Error(s.error);if(s.state==="done")break;await sleep(250)}setBar(null);await showVerified(me,s.result)}
async function showVerified(me,r){me.vres=r;me.phase="verified";me.vshown=new Set();renderRows();renderTabs();for(let i=0;i<me.items.length;i++){me.vshown.add(i);if(T===me)renderRows();await sleep(450)}await sleep(300);if(T===me)banner();renderTabs()}
$("b_fix").onclick=autoFix;$("b_undo").onclick=undoFix;$("b_ver").onclick=verifyCut;
document.addEventListener("keydown",e=>{if(!T||T.phase==="scan"||e.metaKey||e.ctrlKey)return;const k=e.key.toLowerCase();if(k==="j"||k==="arrowdown")select(Math.min(T.items.length-1,T.sel+1));else if(k==="k"||k==="arrowup")select(Math.max(0,T.sel-1));else if(k==="1")mark("correct");else if(k==="2")mark("false_alarm");
 else if(k==="f")autoFix();else if(k==="z")undoFix();else if(k==="v")verifyCut();else if(k==="e")$("export").click();else if(k==="p")present();else if(k==="escape")$("modal").hidden=true});
function present(on){const b=document.body.classList;on=on===undefined?!b.contains("present"):on;b.toggle("present",on);if(T&&T.phase!=="scan"){cv.height=Math.round(1280*T.VH/T.VW);if(T.sel>=0)showCard(T.sel,false);else idle()}}
window.__present=present;
// ---- export ---------------------------------------------------------------------------------------------------------------------------------------------
let expo=null;
$("export").onclick=async()=>{if(!T)return;expo=await api("/api/studio/export",{job:T.job,lang:L==="zh"?"zh":L});$("m_title").textContent=expo.title;$("m_sub").textContent=`${T.name} · ${expo.count}`;
 const cols=[0,4,5,6,10];let h="<table><tr>"+cols.map(c=>`<th>${expo.columns[c]}</th>`).join("")+"</tr>";expo.rows.forEach(r=>{h+="<tr>"+cols.map(c=>c===10?`<td>${r.image?`<img alt="" src="${r.image}">`:""}</td>`:`<td>${r.cells[c]}</td>`).join("")+"</tr>"});$("m_body").innerHTML=h+"</table>";
 $("m_note").textContent=t("pdf_note");$("m_pdf").textContent=t("pdf");$("m_xlsx").textContent=t("xlsx");$("m_close").textContent=t("close");$("m_pdf").hidden=!expo.files.some(f=>f.endsWith(".pdf"));$("modal").hidden=false};
$("m_close").onclick=()=>$("modal").hidden=true;
async function dl(ext){const n=expo.files.find(f=>f.endsWith(ext));if(!n)return;const r=await api("/api/studio/file",{job:T.job,name:n});const a=document.createElement("a");a.href="data:application/octet-stream;base64,"+r.data;a.download=r.name;document.body.appendChild(a);a.click();a.remove()}
$("m_pdf").onclick=()=>dl(".pdf");$("m_xlsx").onclick=()=>dl(".xlsx");
// ---- drops ---------------------------------------------------------------------------------------------------------------------------------------------------
function wire(el,cls){["dragenter","dragover"].forEach(ev=>el.addEventListener(ev,e=>{e.preventDefault();el.classList.add(cls)}));["dragleave","drop"].forEach(ev=>el.addEventListener(ev,e=>{e.preventDefault();el.classList.remove(cls)}));
 el.addEventListener("drop",e=>{const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0];if(f)handleFile(f)})}
wire($("dz"),"over");wire($("vz"),"over");window.addEventListener("dragover",e=>e.preventDefault());window.addEventListener("drop",e=>e.preventDefault());
$("pick").onclick=()=>$("file").click();$("file").onchange=e=>handleFile(e.target.files[0]);
setInterval(()=>{if(T&&T.phase==="scan")hud()},400);
view();
</script></body></html>
"""
