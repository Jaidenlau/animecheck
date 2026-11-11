"""Build an evaluation set: N clean cuts and their broken versions (SPEC.md Section 10).

Layout under ``out``::

    cut_001/          clean cut, truth.json has zero errors
    cut_001_broken/   same cut with injected errors, truth.json lists them
    cut_002/ ...

``animecheck eval --dir <out>`` runs ``check`` on every ``*_broken`` folder and scores it against
its ``truth.json``. Clean cuts must produce zero flags (the most important test in the project).
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import InjectionError, inject_errors

# Seeds rotate through these, so 50 seeds give 5 cuts of each. "plain" is the original easy art, kept as a control.
DEFAULT_ROTATION: tuple[str, ...] = (
    "plain", "hair_strands", "finger_slits", "thin_lines", "thick_lines", "line_mix",
    "close_colors", "mixed_holds", "overlap_abc", "hard",
)
PRESET_INDEX = "presets.json"  # cut folder name -> preset, written at the root of the evalset

# Injection seed = generation seed + this, so cut 1 matches `generate --seed 1` + `inject --seed 7`.
INJECT_SEED_OFFSET = 6


MAX_INJECT_RETRIES = 5  # a seed whose cut is too tight for 20 errors gets another injection seed, up to this many times
RETRY_SEED_STEP = 1000


def _build_one(args: tuple[Path, int, str, int, int, int, int]) -> tuple[str, str, int, int, int]:
    """One seed: the clean cut, then the broken copy. Returns (name, preset, errors, injection seed, retries)."""
    root, seed, preset, errors, width, height, drawings = args
    name = f"cut_{seed:03d}"
    clean = generate_cut(
        root / name,
        GenerateParams(seed=seed, width=width, height=height, drawings=drawings, cut_id=f"{seed:03d}", presets=[preset]),
    )
    broken = root / f"{name}_broken"
    for retry in range(MAX_INJECT_RETRIES + 1):
        inject_seed = seed + INJECT_SEED_OFFSET + retry * RETRY_SEED_STEP
        try:
            truth = inject_errors(clean, broken, n_errors=errors, seed=inject_seed)
            return name, preset, len(truth.errors), inject_seed, retry
        except InjectionError:
            shutil.rmtree(broken, ignore_errors=True)
            if retry == MAX_INJECT_RETRIES:
                raise
    raise AssertionError("unreachable")


def make_evalset(
    out: str | Path,
    seeds: int = 10,
    errors: int = 20,
    width: int = 1920,
    height: int = 1080,
    drawings: int = 12,
    first_seed: int = 1,
    presets: list[str] | None = None,
    progress: Callable[[str], None] | None = None,
    jobs: int = 0,
) -> list[tuple[Path, Path]]:
    """Write ``seeds`` clean cuts and their broken versions; return the (clean, broken) pairs.

    ``presets`` (see ``generate.PRESETS``) are dealt to the seeds in turn; none means the original easy art.
    Cuts are independent, so they are built in parallel (``jobs``: 0 uses every core). If a cut is too
    tight for the requested number of errors, injection is retried with another seed; the progress line says so.
    """
    if seeds < 1:
        raise ValueError("seeds must be at least 1")
    root = Path(out)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"{root} already exists and is not empty; refusing to overwrite")
    root.mkdir(parents=True, exist_ok=True)

    plan = [
        (root, seed, presets[(seed - first_seed) % len(presets)] if presets else "plain", errors, width, height, drawings)
        for seed in range(first_seed, first_seed + seeds)
    ]
    workers = max(1, min(jobs or os.cpu_count() or 1, len(plan)))
    results = []

    def report(done: tuple[str, str, int, int, int]) -> None:
        name, preset, n, inject_seed, retries = done
        results.append((name, preset))
        if progress:
            again = f", after {retries} retries" if retries else ""
            progress(f"{name} [{preset}]: injected {n} errors (seed {inject_seed}{again})")

    if workers == 1:
        for item in plan:
            report(_build_one(item))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for done in pool.map(_build_one, plan):
                report(done)
    (root / PRESET_INDEX).write_text(json.dumps(dict(results), indent=1), encoding="utf-8")
    return [(root / name, root / f"{name}_broken") for name, _ in results]
