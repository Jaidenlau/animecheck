"""AnimeCheck command line. Commands are added step by step (SPEC.md Section 12)."""

from __future__ import annotations

from pathlib import Path
import os
from concurrent.futures import ProcessPoolExecutor
from typing import Annotated, Optional

import typer

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.eval.score import format_table, score_folders
from animecheck.fixes.apply import fix_cut
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.report.html import write_html
from animecheck.report.json_out import report_to_json
from animecheck.schemas import Flag

from animecheck.synthetic.evalset import make_evalset as build_evalset
from animecheck.synthetic.generate import GenerateParams, default_cut_id, generate_cut
from animecheck.synthetic.inject import InjectionError, inject_errors

app = typer.Typer(no_args_is_help=True, add_completion=False, help="AnimeCheck checks, it never draws.")


@app.callback()
def main() -> None:
    """AnimeCheck: check anime finishing work before delivery."""


@app.command()
def generate(
    out: Annotated[Path, typer.Option("--out", help="Output cut folder (must be empty or new).")],
    seed: Annotated[int, typer.Option(help="Random seed.")] = 1,
    width: Annotated[int, typer.Option(help="Frame width in px.")] = 1920,
    height: Annotated[int, typer.Option(help="Frame height in px.")] = 1080,
    drawings: Annotated[int, typer.Option(help="Drawings on layer A (held on 2s).")] = 12,
    line_width: Annotated[int, typer.Option(help="Line width in px.")] = 3,
    shadow_layer: Annotated[bool, typer.Option("--shadow-layer/--no-shadow-layer", help="Shadows on their own layer.")] = True,
    cut_id: Annotated[Optional[str], typer.Option(help="Cut id; default taken from the folder name.")] = None,
) -> None:
    """Generate a clean synthetic cut with an empty truth.json."""
    params = GenerateParams(
        seed=seed, width=width, height=height, drawings=drawings, line_width=line_width,
        shadow_layer=shadow_layer, cut_id=cut_id or default_cut_id(out),
    )
    try:
        generate_cut(out, params)
    except FileExistsError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"Generated clean cut at {out} (seed {seed})")


@app.command()
def inject(
    src: Annotated[Path, typer.Argument(help="Clean cut folder (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Output folder for the broken copy (must be empty or new).")],
    errors: Annotated[int, typer.Option(help="Number of errors to inject.")] = 20,
    seed: Annotated[int, typer.Option(help="Random seed.")] = 7,
) -> None:
    """Copy a clean cut and break it in known ways, writing truth.json."""
    try:
        truth = inject_errors(src, out, n_errors=errors, seed=seed)
    except (FileExistsError, InjectionError, ValueError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    by_code: dict[str, int] = {}
    for err in truth.errors:
        by_code[err.code] = by_code.get(err.code, 0) + 1
    summary = ", ".join(f"{c} {n}" for c, n in sorted(by_code.items()))
    typer.echo(f"Injected {len(truth.errors)} errors into {out} (seed {seed}): {summary}")


@app.command("make-evalset")
def make_evalset(
    out: Annotated[Path, typer.Option("--out", help="Output folder (must be empty or new).")],
    seeds: Annotated[int, typer.Option(help="Number of clean cuts, with seeds first-seed upward.")] = 10,
    errors: Annotated[int, typer.Option(help="Errors injected into each broken copy.")] = 20,
    first_seed: Annotated[int, typer.Option(help="First generation seed.")] = 1,
    width: Annotated[int, typer.Option(help="Frame width in px.")] = 1920,
    height: Annotated[int, typer.Option(help="Frame height in px.")] = 1080,
    drawings: Annotated[int, typer.Option(help="Drawings on layer A (held on 2s).")] = 12,
) -> None:
    """Write clean cuts and broken versions (cut_NNN, cut_NNN_broken) with truth.json for eval."""
    try:
        pairs = build_evalset(
            out, seeds=seeds, errors=errors, width=width, height=height, drawings=drawings,
            first_seed=first_seed, progress=typer.echo,
        )
    except (FileExistsError, InjectionError, ValueError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"Wrote {len(pairs)} clean cuts and {len(pairs)} broken cuts to {out}")


@app.command("check")
def check_cmd(
    cut: Annotated[Path, typer.Argument(help="Cut folder to check (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="Report file to write; report.json goes next to it.")] = Path("report.html"),
) -> None:
    """Run every check on a cut and write the HTML and JSON report."""
    try:
        loaded = load_cut(cut)
    except CutFormatError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    report = run_all(loaded)
    html_path = write_html(out, loaded, report)
    json_path = html_path.with_suffix(".json")
    json_path.write_text(report_to_json(report), encoding="utf-8")
    shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
    by_sev = {s: sum(f.severity == s for f in shown) for s in ("high", "medium", "low")}
    typer.echo(
        f"{len(shown)} problems found: {by_sev['high']} high, {by_sev['medium']} medium, {by_sev['low']} low "
        f"({len(report.flags) - len(shown)} low-confidence). {report.seconds:.1f}s"
    )
    typer.echo(f"Report: {html_path}  JSON: {json_path}")


def _flags_for(folder: Path) -> list[Flag]:
    return run_all(load_cut(folder)).flags


def _all_flags(folders: list[Path], jobs: int) -> dict[Path, list[Flag]]:
    """Run every check on each cut. The cuts are independent, so they run in parallel (SPEC 11)."""
    workers = max(1, min(jobs or os.cpu_count() or 1, len(folders)))
    if workers == 1:
        return {f: _flags_for(f) for f in folders}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return dict(zip(folders, pool.map(_flags_for, folders)))


@app.command("eval")
def eval_cmd(
    dir: Annotated[Path, typer.Option("--dir", help="Folder holding *_broken cuts with truth.json (and clean siblings).")],
    jobs: Annotated[int, typer.Option(help="Cuts checked in parallel; 0 uses every core, 1 runs them one by one.")] = 0,
) -> None:
    """Check every *_broken cut, score against truth.json, and print precision and recall."""
    broken = sorted(dir.glob("*_broken"))
    if not broken:
        typer.echo(f"no *_broken folders under {dir}", err=True)
        raise typer.Exit(1)
    clean = [p for p in sorted(dir.glob("cut_*")) if p.is_dir() and not p.name.endswith("_broken")]
    flags = _all_flags(broken + clean, jobs)
    typer.echo(format_table(score_folders(dir, lambda folder: flags[folder])))
    if clean:
        noisy = {p.name: n for p in clean if (n := sum(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in flags[p]))}
        total = sum(noisy.values())
        typer.echo(f"\nClean cuts: {total} flags across {len(clean)} cuts" + (f" {noisy}" if noisy else " (required: 0)"))


@app.command("fix")
def fix_cmd(
    cut: Annotated[Path, typer.Argument(help="Cut folder to fix (never modified).")],
    out: Annotated[Path, typer.Option("--out", help="New folder for the fixed copy and fixes.json.")],
) -> None:
    """Apply the two safe fixes (dust removal, fill missed paint) to a copy of the cut."""
    try:
        log = fix_cut(cut, out)
    except (CutFormatError, ValueError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"{len(log.fixes)} fixes applied, {len(log.unfixed)} left as flags for a person. Wrote {out} (see fixes.json)")


@app.command("serve")
def serve_cmd(
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = 8765,
    start: Annotated[Path, typer.Option("--start", help="Folder the picker opens in.")] = Path("."),
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in your browser.")] = True,
) -> None:
    """Start the local web UI. It listens on 127.0.0.1 only and never connects out."""
    try:
        import uvicorn

        from animecheck.web.app import create_app
    except ImportError as e:
        typer.echo('The web UI needs its optional packages: pip install -e ".[web]"', err=True)
        raise typer.Exit(1) from e
    import threading
    import webbrowser

    url = f"http://127.0.0.1:{port}/"
    typer.echo(f"AnimeCheck web UI on {url} (this computer only). Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.8, webbrowser.open, [url]).start()
    uvicorn.run(create_app(start_dir=start), host="127.0.0.1", port=port, log_level="warning")
