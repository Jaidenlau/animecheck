"""Build an evaluation set: N clean cuts and their broken versions (SPEC.md Section 10).

Layout under ``out``::

    cut_001/          clean cut, truth.json has zero errors
    cut_001_broken/   same cut with injected errors, truth.json lists them
    cut_002/ ...

``animecheck eval --dir <out>`` runs ``check`` on every ``*_broken`` folder and scores it against
its ``truth.json``. Clean cuts must produce zero flags (the most important test in the project).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors

# Injection seed = generation seed + this, so cut 1 matches `generate --seed 1` + `inject --seed 7`.
INJECT_SEED_OFFSET = 6


def make_evalset(
    out: str | Path,
    seeds: int = 10,
    errors: int = 20,
    width: int = 1920,
    height: int = 1080,
    drawings: int = 12,
    first_seed: int = 1,
    progress: Callable[[str], None] | None = None,
) -> list[tuple[Path, Path]]:
    """Write ``seeds`` clean cuts and their broken versions; return the (clean, broken) pairs."""
    if seeds < 1:
        raise ValueError("seeds must be at least 1")
    root = Path(out)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"{root} already exists and is not empty; refusing to overwrite")
    root.mkdir(parents=True, exist_ok=True)

    pairs: list[tuple[Path, Path]] = []
    for seed in range(first_seed, first_seed + seeds):
        name = f"cut_{seed:03d}"
        clean = generate_cut(
            root / name,
            GenerateParams(seed=seed, width=width, height=height, drawings=drawings, cut_id=f"{seed:03d}"),
        )
        broken = root / f"{name}_broken"
        truth = inject_errors(clean, broken, n_errors=errors, seed=seed + INJECT_SEED_OFFSET)
        pairs.append((clean, broken))
        if progress:
            progress(f"{name}: generated seed {seed}, injected {len(truth.errors)} errors (seed {seed + INJECT_SEED_OFFSET})")
    return pairs
