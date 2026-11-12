"""Batch mode: every cut folder in an episode folder, one report per cut and one summary page (SPEC 11).

Cuts are independent, so they run in parallel. A cut that cannot be loaded or checked becomes a row with its error message
and never stops the run.
"""

from __future__ import annotations

import gc
import html
import json
import multiprocessing
import os
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Callable

from pydantic import BaseModel

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.io.cut_folder import load_cut
from animecheck.report.html import write_html
from animecheck.report.json_out import report_to_json


class CutRow(BaseModel):
    """One line of the summary: a cut's counts of displayed flags, or the reason it could not be checked."""

    cut: str
    high: int = 0
    medium: int = 0
    low: int = 0
    low_confidence: int = 0  # flags below the display threshold, kept in the report's collapsed section
    seconds: float = 0.0
    report: str | None = None  # file name of the cut's report, relative to the reports folder
    error: str | None = None


# Memory. One worker's peak is set mostly by the frame size (measured on generated cuts: about 0.3 to 0.4 GB at 720p, 0.45 to
# 0.75 GB at 1080p, 0.55 GB at 1440p, 1.2 GB at 4K). The estimate below is deliberately above those numbers.
MEMORY_SHARE = 0.6  # of the machine's RAM that a batch run may plan to use, the rest being for the system and other programs
FALLBACK_MEMORY_MB = 4096  # when the machine's RAM cannot be read
RECYCLE_AFTER_CUTS = 1  # a worker ends after each cut: an idle worker keeps the memory its last cut grew to (the allocator does not hand it back), and that residue is not in the running estimates


def estimate_peak_mb(width: int, height: int, drawings: int) -> float:
    """A safe over-estimate of one cut's peak memory while it is checked and its report written."""
    return 1.3 * (250 + 160 * width * height / 1e6 + 3 * drawings)


def default_memory_mb() -> float:
    """The memory a batch run plans to use: ``MEMORY_SHARE`` of the machine's RAM."""
    try:
        return MEMORY_SHARE * os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1048576
    except (ValueError, OSError, AttributeError):
        return FALLBACK_MEMORY_MB


def admit(running_mb: list[float], estimate_mb: float, budget_mb: float) -> bool:
    """May another cut start? Always when nothing is running (a cut bigger than the budget still runs, alone); otherwise only
    when the running cuts' estimates and this one fit in the budget."""
    return not running_mb or sum(running_mb) + estimate_mb <= budget_mb


def estimate_folder_mb(folder: Path) -> float:
    """The estimate for a cut folder, read from its cut.json and file count. A folder that cannot be read gets a middling guess
    (it is going to fail with a message anyway)."""
    try:
        meta = json.loads((folder / "cut.json").read_text(encoding="utf-8"))
        drawings = sum(1 for _ in (folder / "line").glob("*.png"))
        return estimate_peak_mb(int(meta["width"]), int(meta["height"]), drawings)
    except (OSError, ValueError, KeyError, TypeError):
        return 600.0


def cut_folders(episode: Path) -> list[Path]:
    """Every sub-folder of the episode folder (hidden ones skipped), in name order."""
    return sorted(p for p in episode.iterdir() if p.is_dir() and not p.name.startswith("."))


def _check_one(folder: Path, out: Path, use_masks: bool) -> CutRow:
    try:
        return _check(folder, out, use_masks)
    finally:
        gc.collect()  # the next cut starts with this one's frames gone


def _check(folder: Path, out: Path, use_masks: bool) -> CutRow:
    start = time.perf_counter()
    try:
        cut = load_cut(folder, use_masks=use_masks)
        report = run_all(cut)
        html_path = write_html(out / f"{folder.name}.html", cut, report)
        html_path.with_suffix(".json").write_text(report_to_json(report), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - whatever is wrong with this cut, the other cuts still run
        message = " ".join(str(e).split()) or type(e).__name__
        return CutRow(cut=folder.name, seconds=round(time.perf_counter() - start, 1), error=f"{type(e).__name__}: {message}")
    shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    return CutRow(
        cut=folder.name,
        high=sum(f.severity == "high" for f in shown),
        medium=sum(f.severity == "medium" for f in shown),
        low=sum(f.severity == "low" for f in shown),
        low_confidence=len(report.flags) - len(shown),
        seconds=round(time.perf_counter() - start, 1),
        report=html_path.name,
    )


def worst_first(rows: list[CutRow]) -> list[CutRow]:
    """Cuts that could not be checked first, then by high, medium and low counts, biggest first; ties by name."""
    return sorted(rows, key=lambda r: (r.error is None, -r.high, -r.medium, -r.low, r.cut))


def run_batch(
    episode: Path, out: Path, jobs: int = 0, use_masks: bool = True, progress: Callable[[CutRow], None] | None = None,
    memory_mb: float = 0.0,
) -> list[CutRow]:
    """Check every cut folder in ``episode``; write ``<cut>.html`` and ``<cut>.json`` plus ``index.html`` and ``summary.json`` to ``out``.

    Cuts run in parallel, but only as many at a time as fit in ``memory_mb`` (0 means ``default_memory_mb()``) by each cut's
    estimated peak, biggest cuts first, so a few 4K cuts never run together beyond the budget. A cut bigger than the whole budget
    still runs, alone. Workers are replaced every few cuts and each cut ends with a garbage collection.
    """
    folders = cut_folders(episode)
    out.mkdir(parents=True, exist_ok=True)
    workers = max(1, min(jobs or os.cpu_count() or 1, len(folders) or 1))
    budget = memory_mb or default_memory_mb()
    rows: list[CutRow] = []
    if workers == 1:
        for f in folders:
            rows.append(_check_one(f, out, use_masks))
            if progress:
                progress(rows[-1])
    else:
        queue = deque(sorted(((f, estimate_folder_mb(f)) for f in folders), key=lambda t: -t[1]))
        running: dict = {}
        # "spawn" gives clean workers that can be recycled (max_tasks_per_child does not work with "fork")
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx, max_tasks_per_child=RECYCLE_AFTER_CUTS) as pool:
            while queue or running:
                while queue and len(running) < workers:
                    folder, est = queue[0]
                    if not admit([e for _, e in running.values()], est, budget):
                        break  # wait for a cut to finish and give its memory back
                    queue.popleft()
                    running[pool.submit(_check_one, folder, out, use_masks)] = (folder, est)
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                for fut in finished:
                    folder, _est = running.pop(fut)
                    try:
                        row = fut.result()
                    except Exception as e:  # noqa: BLE001 - a worker that died outright is still just one row
                        row = CutRow(cut=folder.name, error=f"{type(e).__name__}: {e}")
                    rows.append(row)
                    if progress:
                        progress(row)
    rows = worst_first(rows)
    (out / "summary.json").write_text(json.dumps([r.model_dump() for r in rows], ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "index.html").write_text(render_summary(episode.name, rows), encoding="utf-8")
    return rows


def render_summary(episode_name: str, rows: list[CutRow]) -> str:
    """The summary page: plain HTML and CSS, Japanese first, worst cut at the top."""
    esc = html.escape
    body = []
    for r in rows:
        if r.error:
            body.append(f'<tr class="err"><td>{esc(r.cut)}</td><td colspan="4">読み込み失敗 / failed: {esc(r.error)}</td></tr>')
            continue
        name = f'<a href="{esc(r.report or "")}">{esc(r.cut)}</a>'
        cells = "".join(f'<td class="n {"zero" if v == 0 else ""}">{v}</td>' for v in (r.high, r.medium, r.low, r.low_confidence))
        body.append(f"<tr><td>{name}</td>{cells}</tr>")
    total = [sum(getattr(r, k) for r in rows) for k in ("high", "medium", "low")]
    failed = sum(r.error is not None for r in rows)
    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AnimeCheck {esc(episode_name)}</title>
<style>
body{{font-family:system-ui,"Hiragino Sans","Yu Gothic",sans-serif;margin:24px auto;max-width:880px;padding:0 16px;color:#222}}
table{{border-collapse:collapse;width:100%}} th,td{{padding:6px 10px;border-bottom:1px solid #ddd;text-align:left}}
th{{background:#f3f3f3}} td.n{{text-align:right;font-variant-numeric:tabular-nums}} td.zero{{color:#aaa}}
tr.err td{{background:#fde8e8;color:#8a1f1f}} a{{color:#0b57d0}} .note{{color:#666;font-size:.9em}}
</style></head><body>
<h1>{esc(episode_name)}</h1>
<p>{len(rows)} カット / cuts: 高 high {total[0]}, 中 medium {total[1]}, 低 low {total[2]}
{f", 失敗 failed {failed}" if failed else ""}</p>
<table><thead><tr><th>カット / Cut</th><th>高 / High</th><th>中 / Medium</th><th>低 / Low</th><th>要確認 / Low confidence</th></tr></thead>
<tbody>
{chr(10).join(body)}
</tbody></table>
<p class="note">悪い順 / worst first. 要確認 flags are below the {config.REPORT_MIN_CONFIDENCE} display threshold and sit in each report's collapsed section.</p>
</body></html>
"""
