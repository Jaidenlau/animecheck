"""AnimeCheck command line. Commands are added step by step (SPEC.md Section 12)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer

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
