"""The retake list (リテイク表) and the episode report (SPEC 15.5 Output). Plain files in the report folder; nothing leaves this computer."""

from __future__ import annotations

import base64
import csv
import html
from pathlib import Path

from animecheck import config
from animecheck.video.schemas import VideoReport

HEADER = ["No.", "タイムコード / Timecode", "コマ / Frame", "ショット / Shot", "コード / Code", "カテゴリ", "Category", "確信度 / Confidence", "重大度", "Severity", "内容", "Message", "判定 / Verdict"]


def rows(report: VideoReport, include_low: bool = False) -> list[list[str]]:
    out = []
    n = 0
    for f in report.flags:
        if f.confidence < config.REPORT_MIN_CONFIDENCE and not include_low:
            continue
        n += 1
        out.append([str(n), f.time, str(f.frame), str(f.shot + 1), f.code, config.VIDEO_CODE_LABELS["ja"][f.code], config.VIDEO_CODE_LABELS["en"][f.code],
                    f"{f.confidence:.2f}", config.SEVERITY_LABELS["ja"][f.severity], config.SEVERITY_LABELS["en"][f.severity], f.message_ja, f.message_en, ""])
    return out


def write_retake_csv(report: VideoReport, path: str | Path, include_low: bool = False) -> int:
    """The リテイク表 as CSV (UTF-8 with a BOM, so Excel shows the Japanese right). The 判定 column is left empty for the person who judges. Returns the rows written."""
    body = rows(report, include_low)
    with Path(path).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(body)
    return len(body)


_CSS = """:root{--bg:#f6f5f2;--panel:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#d9d7d0;--high:#d93a3a;--medium:#e8871e;--low:#2f78d9}
@media (prefers-color-scheme:dark){:root{--bg:#18181b;--panel:#222226;--ink:#f1f1f3;--mute:#a0a0a8;--line:#3a3a40}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Hiragino Sans","Yu Gothic",sans-serif}
main{max-width:1100px;margin:0 auto;padding:20px 16px}h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mute);font-size:13px}
table{border-collapse:collapse;width:100%;margin:12px 0;background:var(--panel)}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top;font-size:14px}
.sev{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}.high{background:var(--high)}.medium{background:var(--medium)}.low{background:var(--low)}
img{max-width:100%;border-radius:6px}.flag{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:10px 0}
button{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:8px;padding:4px 10px;cursor:pointer}
[data-l=en]{display:none}body.en [data-l=ja]{display:none}body.en [data-l=en]{display:inline}body.en div[data-l=en],body.en p[data-l=en]{display:block}
@media print{button{display:none}.flag{break-inside:avoid}}"""


def render_html(report: VideoReport, report_dir: Path | None = None) -> str:
    """The episode report: clip facts, shots with timecodes, every flag with timecode, label, confidence and crop. Japanese first, English one click away; self-contained."""
    e = html.escape
    low_html = ' (<span data-l="ja">低確信</span><span data-l="en">low confidence</span>)'
    info = report.info
    shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    parts = [f'<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>動画チェック報告 / Video check report: {e(info.name)}</title><style>{_CSS}</style></head><body><main>',
             f'<div style="display:flex;justify-content:space-between;align-items:center"><h1><span data-l="ja">動画チェック報告</span><span data-l="en">Video check report</span>: {e(info.name)}</h1>'
             '<button onclick="document.body.classList.toggle(\'en\')">日本語 / English</button></div>',
             f'<div class="sub">{info.width}×{info.height} · {info.fps:g} fps · {info.frame_count} <span data-l="ja">コマ</span><span data-l="en">frames</span> · {len(report.shots)} <span data-l="ja">ショット</span><span data-l="en">shots</span> · {report.created} · AnimeCheck {e(report.version)}</div>',
             f'<p><b><span data-l="ja">問題 {len(shown)}件</span><span data-l="en">{len(shown)} problem(s)</span></b>'
             + (f' ({len(report.flags) - len(shown)} <span data-l="ja">低確信</span><span data-l="en">low confidence</span>)' if len(report.flags) > len(shown) else "")
             + ("" if shown else ' <span data-l="ja">合格</span><span data-l="en">pass</span>') + "</p>",
             '<h2><span data-l="ja">ショット</span><span data-l="en">Shots</span></h2><table><tr><th>#</th><th>Start</th><th>End</th><th>Frames</th></tr>']
    parts += [f"<tr><td>{s.index + 1}</td><td>{s.start_tc}</td><td>{s.end_tc}</td><td>{s.start}–{s.end}</td></tr>" for s in report.shots]
    parts.append('</table><h2><span data-l="ja">問題</span><span data-l="en">Problems</span></h2>')
    for i, f in enumerate(report.flags):
        low = f.confidence < config.REPORT_MIN_CONFIDENCE
        img = ""
        crop = report.crops.get(str(i))
        if crop and report_dir is not None and (report_dir / crop).is_file():
            img = '<div><img alt="" src="data:image/png;base64,' + base64.b64encode((report_dir / crop).read_bytes()).decode("ascii") + '"></div>'
        parts.append(
            f'<div class="flag"><span class="sev {f.severity}"></span><b>{f.time}</b> #{f.frame} · <span data-l="ja">{e(config.VIDEO_CODE_LABELS["ja"][f.code])}</span><span data-l="en">{e(config.VIDEO_CODE_LABELS["en"][f.code])}</span> '
            f'· {round(f.confidence * 100)}%{low_html if low else ""} · <span data-l="ja">{e(config.SEVERITY_LABELS["ja"][f.severity])}</span><span data-l="en">{e(config.SEVERITY_LABELS["en"][f.severity])}</span>'
            f'<p data-l="ja" style="margin:4px 0">{e(f.message_ja)}</p><p data-l="en" style="margin:4px 0">{e(f.message_en)}</p>{img}</div>')
    parts.append("</main></body></html>")
    return "".join(parts)
