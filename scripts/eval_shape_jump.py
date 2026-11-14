"""SHAPE_JUMP eval (SPEC 7.16): inject into clean cuts, run only the shape check, print recall and precision.

usage: python scripts/eval_shape_jump.py WORKDIR CLEAN_CUT [CLEAN_CUT ...] [--n 6]
Reports at the display line (0.6) and at any confidence, the false alarms on the clean cuts, and how many injected errors sat on a
drawing the check can judge at all (steady line art).
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from animecheck import config
from animecheck.checks.shape_jump import ShapeJumpCheck, judgeable
from animecheck.eval.score import load_truth, score_cut
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.inject_shape import inject_shape


def main(argv: list[str]) -> None:
    n = 6
    if "--n" in argv:
        i = argv.index("--n")
        n = int(argv[i + 1])
        del argv[i : i + 2]
    while "--set" in argv:  # --set SHAPE_STRONG_COVERAGE=0.9 : try a threshold without editing config.py
        i = argv.index("--set")
        name, value = argv[i + 1].split("=")
        setattr(config, name, type(getattr(config, name))(value))
        del argv[i : i + 2]
    work, cuts = Path(argv[0]), [Path(c) for c in argv[1:]]
    work.mkdir(parents=True, exist_ok=True)
    clean_any = clean_shown = injected = found_shown = found_any = judged = found_judged = 0
    flags_shown = true_shown = flags_any = true_any = 0
    for src in cuts:
        cut = load_cut(src)
        c = ShapeJumpCheck().run(cut)
        clean_any += len(c)
        clean_shown += sum(f.confidence >= config.REPORT_MIN_CONFIDENCE for f in c)
        out = work / f"{src.name}_broken"
        if out.exists():
            shutil.rmtree(out)
        try:
            inject_shape(src, out, n=n, seed=7)
        except ValueError as e:
            print(f"{src.name}: skipped ({e})")
            continue
        truth = load_truth(out / "truth.json")
        bcut = load_cut(out)
        flags = ShapeJumpCheck().run(bcut)
        raw = json.loads((out / "truth.json").read_text())["errors"]
        for t, r in zip(truth.errors, raw):
            ok = judgeable(cut, t.layer, r["plane"], t.drawing)
            judged += ok
            hit = lambda th: any(  # noqa: E731
                f.code == "SHAPE_JUMP" and score_cut(truth.model_copy(update={"errors": [t]}), [f], th).get("SHAPE_JUMP") and score_cut(truth.model_copy(update={"errors": [t]}), [f], th)["SHAPE_JUMP"].found
                for f in flags
            )
            injected += 1
            s, a = hit(config.REPORT_MIN_CONFIDENCE), hit(0.0)
            found_shown += s
            found_any += a
            found_judged += a and ok
        for th, key in ((config.REPORT_MIN_CONFIDENCE, "shown"), (0.0, "any")):
            sc = score_cut(truth, flags, th).get("SHAPE_JUMP")
            if sc:
                if key == "shown":
                    flags_shown += sc.flags
                    true_shown += sc.true_flags
                else:
                    flags_any += sc.flags
                    true_any += sc.true_flags
    pct = lambda a, b: "-" if not b else f"{a / b:.2f}"  # noqa: E731
    print(f"clean cuts: {len(cuts)}  SHAPE_JUMP flags >= 0.6: {clean_shown}   below 0.6: {clean_any - clean_shown}")
    print(f"injected: {injected}  judgeable (steady line art): {judged}")
    print(f"at >= 0.6 : found {found_shown}  recall {pct(found_shown, injected)}  precision {pct(true_shown, flags_shown)}  ({flags_shown} flags)")
    print(f"any conf. : found {found_any}  recall {pct(found_any, injected)}  precision {pct(true_any, flags_any)}  ({flags_any} flags)")
    print(f"recall on judgeable drawings (any confidence): {found_judged}/{judged} = {pct(found_judged, judged)}")


if __name__ == "__main__":
    main(sys.argv[1:])
