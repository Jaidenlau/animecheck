"""OFF_MODEL eval (SPEC 7.20): clean production cuts, then the same cuts with one drawing's head squeezed; run only the off-model check.

usage: python scripts/eval_off_model.py WORKDIR [--seeds 1,2,3,4,5,6] [--width 960 --height 540] [--frames 24]
Reports the flags the clean cuts raise (at or above 0.6, and below), and for the injected cuts how many were found at any confidence and
at the display line, and the false alarms on other drawings.
"""

from __future__ import annotations

import sys
from pathlib import Path

from animecheck import config
from animecheck.checks.off_model import OffModelCheck
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject_offmodel import inject_off_model


def _arg(argv: list[str], name: str, default: str) -> str:
    return argv[argv.index(name) + 1] if name in argv else default


def main(argv: list[str]) -> None:
    work = Path(argv[0])
    seeds = [int(s) for s in _arg(argv, "--seeds", "1,2,3,4,5,6").split(",")]
    w, h, frames = int(_arg(argv, "--width", "960")), int(_arg(argv, "--height", "540")), int(_arg(argv, "--frames", "24"))
    work.mkdir(parents=True, exist_ok=True)
    clean_shown = clean_low = injected = found_any = found_shown = other_any = 0
    for seed in seeds:
        clean = generate_cut(work / f"clean_{seed}", GenerateParams(seed=seed, width=w, height=h, presets=["production"], frames=frames))
        cut = load_cut(clean)
        flags = OffModelCheck().run(cut)
        clean_shown += sum(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in flags)
        clean_low += sum(f.confidence < config.REPORT_MIN_CONFIDENCE for f in flags)
        layer = cut.timesheet.layers[0]
        seq = OffModelCheck._sequence(cut, layer)
        target = seq[len(seq) // 2]
        box = inject_off_model(clean, work / f"broken_{seed}", layer, target)
        broken = OffModelCheck().run(load_cut(work / f"broken_{seed}"))
        injected += 1
        hits = [f for f in broken if f.layer == layer and f.drawing == target]
        found_any += bool(hits)
        found_shown += any(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in hits)
        other_any += sum(1 for f in broken if (f.layer, f.drawing) != (layer, target) and f not in flags)
        print(f"seed {seed}: clean flags {len(flags)} ({sum(f.confidence >= 0.6 for f in flags)} shown); injected {target} box {box}: "
              f"{[(f.confidence) for f in hits]}; other new flags {sum(1 for f in broken if (f.layer, f.drawing) != (layer, target))}")
    print(f"clean cuts: {clean_shown} flags at or above 0.6, {clean_low} below. injected {injected}: found at any confidence {found_any}, at 0.6 or above {found_shown}; "
          f"flags on other drawings of the broken cuts {other_any}")


if __name__ == "__main__":
    main(sys.argv[1:])
