"""Build the demo set in demo/ (the cuts ``animecheck serve --demo`` opens). Deterministic: the same files every run.

    python scripts/build_demo.py            rebuild demo/ from the fixed seeds below (about 10 seconds)
    python scripts/build_demo.py --check    rebuild into a temp folder and say whether it matches demo/ byte for byte
    python scripts/build_demo.py --search   (only when the generator or a check changed) find new seeds and print them

demo/cut_pass     a clean cut: 1920x1080, 16 frames of one production-preset character (two shadow levels, highlights, coloured lines). Zero flags at or above 0.6 (合格).
demo/cut_flagged  the same cut with exactly one clear example of each of the nine kinds of mistake (truth.json lists them).

1920x1080: the resolution the checks' size limits are written for. Everything is synthetic, local, and about 2 MB. Needs nothing
beyond the project's own dependencies.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from animecheck.checks.dust import DustCheck  # noqa: E402
from animecheck.checks.flicker import FlickerCheck  # noqa: E402
from animecheck.checks.frame_order import FrameOrderCheck  # noqa: E402
from animecheck.checks.line_gaps import LineGapCheck  # noqa: E402
from animecheck.checks.missed_paint import MissedPaintCheck  # noqa: E402
from animecheck.checks.palette import PaletteCheck  # noqa: E402
from animecheck.checks.registration import RegistrationCheck  # noqa: E402
from animecheck.checks.runner import run_all  # noqa: E402
from animecheck.checks.trace_lines import TraceLinesCheck  # noqa: E402
from animecheck.checks.wrong_layer import WrongLayerCheck  # noqa: E402
from animecheck.config import REPORT_MIN_CONFIDENCE  # noqa: E402
from animecheck.fixes.apply import fix_cut  # noqa: E402
from animecheck.io.cut_folder import load_cut  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from animecheck.synthetic.inject import CODES, inject_errors  # noqa: E402
from animecheck.synthetic.truth import Truth, write_truth  # noqa: E402

DEMO_DIR = ROOT / "demo"
GENERATE = dict(seed=4, width=1920, height=1080, frames=16, characters=1, presets=["production"])
# One injection per kind, in this order, each with its own seed (found by --search). Order matters: later ones see earlier damage.
STEPS: list[tuple[str, int]] = [
    ("FLICKER", 2),
    ("REGISTRATION", 19),
    ("FRAME_ORDER", 8),
    ("WRONG_COLOR", 2),
    ("MISSED_PAINT", 1),
    ("WRONG_LAYER", 2),
    ("LINE_GAP", 5),
    ("TRACE_LEFT", 1),
    ("DUST", 7),
]
CHECKS = {
    "WRONG_COLOR": PaletteCheck, "MISSED_PAINT": MissedPaintCheck, "DUST": DustCheck, "LINE_GAP": LineGapCheck,
    "WRONG_LAYER": WrongLayerCheck, "FRAME_ORDER": FrameOrderCheck, "REGISTRATION": RegistrationCheck,
    "FLICKER": FlickerCheck, "TRACE_LEFT": TraceLinesCheck,
}
MIN_CONFIDENCE = 0.85  # every demo flag must be a clear one...
MIN_CONFIDENCE_BY_CODE = {"MISSED_PAINT": 0.75}  # ...except an unpainted patch inside one region (0.75): the cel's skin is one connected colour, so a whole region is never a single enclosed cell


MAX_BOX_AREA = 90_000  # px: a demo mistake is a spot, not a whole face
MIN_SEPARATION = 40  # px: two mistakes on the same drawing never touch, so each box can be read on its own
FIXABLE = ("DUST",)  # the demo's Fix button must have something to do. (A missed patch is only filled at 0.95 or more, i.e. a whole enclosed cell; the cel's connected skin never gives one, so it is left for a person, as in real use.)


def _apart(a, b) -> bool:  # type: ignore[no-untyped-def]
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    m = MIN_SEPARATION
    return ax + aw + m < bx or bx + bw + m < ax or ay + ah + m < by or by + bh + m < ay


def _tidy(mine, everything, cand: Path, code: str) -> bool:  # type: ignore[no-untyped-def]
    """True when the new flag is small, clear of the other flags on its drawing, and (for the fixable kinds) really gets fixed."""
    if mine.bbox is not None:
        if mine.bbox[2] * mine.bbox[3] > MAX_BOX_AREA and mine.code != "REGISTRATION":  # a whole-drawing shift has a figure-sized box
            return False
        for other in everything:
            if other.code != mine.code and "REGISTRATION" not in (other.code, mine.code) and other.bbox is not None and (other.layer, other.drawing) == (mine.layer, mine.drawing) and not _apart(mine.bbox, other.bbox):
                return False
    if code in FIXABLE:
        tmp = Path(tempfile.mkdtemp(prefix="demo-fix-"))
        try:
            log = fix_cut(cand, tmp / "out")
            return any(x.code == code for x in log.fixes)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return True


def shown(flags):  # type: ignore[no-untyped-def]
    return [f for f in flags if f.confidence >= REPORT_MIN_CONFIDENCE]


def make_clean(dest: Path) -> Path:
    return generate_cut(dest, GenerateParams(cut_id="demo-pass", **GENERATE))


def _inject(src: Path, dest: Path, code: str, seed: int) -> Truth:
    return inject_errors(src, dest, n_errors=1, seed=seed, skip=[c for c in CODES if c != code])


def make_flagged(clean: Path, dest: Path, steps: list[tuple[str, int]]) -> Truth:
    """Inject the steps one after another into a copy of ``clean``; ``dest`` gets the result and the merged truth.json."""
    work = Path(tempfile.mkdtemp(prefix="demo-build-"))
    try:
        cur, errors = clean, []
        for i, (code, seed) in enumerate(steps):
            nxt = work / f"s{i}"
            errors += _inject(cur, nxt, code, seed).errors
            cur = nxt
        shutil.copytree(cur, dest)
        truth = Truth(cut_id="demo-flagged", errors=errors)
        write_truth(truth, dest / "truth.json")
        cut_json = dest / "cut.json"
        cut_json.write_text(cut_json.read_text(encoding="utf-8").replace('"demo-pass"', '"demo-flagged"'), encoding="utf-8")
        return truth
    finally:
        shutil.rmtree(work, ignore_errors=True)


def build(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    clean = make_clean(dest / "cut_pass")
    make_flagged(clean, dest / "cut_flagged", STEPS)


def tree_hash(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def search() -> list[tuple[str, int]]:
    work = Path(tempfile.mkdtemp(prefix="demo-search-"))
    try:
        clean = make_clean(work / "clean")
        assert not shown(run_all(load_cut(clean)).flags), "the clean demo cut must have no flags at or above the display threshold"
        cur, chosen = clean, []
        for i, (code, _) in enumerate(STEPS):
            for seed in range(1, 120):
                cand = work / f"c{i}_{seed}"
                try:
                    _inject(cur, cand, code, seed)
                except Exception:
                    shutil.rmtree(cand, ignore_errors=True)
                    continue
                mine = [f for f in shown(CHECKS[code]().run(load_cut(cand))) if f.code == code]
                if len(mine) == 1 and mine[0].confidence >= MIN_CONFIDENCE_BY_CODE.get(code, MIN_CONFIDENCE):
                    everything = run_all(load_cut(cand)).flags
                    codes = [c for c, _ in STEPS[: i + 1]]
                    got = sorted(f.code for f in everything)  # every flag at any confidence: a demo cut has no strays
                    if got == sorted(codes) and all(f.confidence >= MIN_CONFIDENCE_BY_CODE.get(f.code, MIN_CONFIDENCE) for f in everything) and _tidy(mine[0], everything, cand, code):
                        print(f"  {code}: seed {seed}", flush=True)
                        chosen.append((code, seed))
                        cur = cand
                        break
                shutil.rmtree(cand, ignore_errors=True)
            else:
                raise SystemExit(f"no seed found for {code}")
        return chosen
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="rebuild into a temp folder and compare with demo/")
    ap.add_argument("--search", action="store_true", help="find the injection seeds and print STEPS")
    args = ap.parse_args()
    if args.search:
        found = search()
        print("STEPS: list[tuple[str, int]] = [")
        for code, seed in found:
            print(f'    ("{code}", {seed}),')
        print("]")
        return
    if args.check:
        tmp = Path(tempfile.mkdtemp(prefix="demo-check-"))
        try:
            build(tmp)
            same = tree_hash(tmp) == tree_hash(DEMO_DIR)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        print("demo/ matches a fresh build" if same else "demo/ differs from a fresh build")
        raise SystemExit(0 if same else 1)
    if DEMO_DIR.exists():
        shutil.rmtree(DEMO_DIR)
    build(DEMO_DIR)
    print(f"Wrote {DEMO_DIR}")


if __name__ == "__main__":
    main()
