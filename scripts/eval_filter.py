"""False-alarm filter v0 (SPEC 18): build the training rows from an eval set, then report precision and recall with the filter off and on.

    python scripts/eval_filter.py build OUT.jsonl --evalset DIR [--limit N]               every *_broken cut of DIR: run the checks, label each flag against truth.json
    python scripts/eval_filter.py build OUT.jsonl --production 101,102,103 [--errors 12]  generate production-preset cuts with those seeds, inject errors, same
    python scripts/eval_filter.py report V8.jsonl PROD.jsonl [--feedback FEEDBACK.jsonl] [--folds 5] [--save MODEL.json]

``report`` gives two honest numbers: (1) the first set by cross-validation, every cut judged by a model that never saw it (cuts are dealt into folds, never split);
(2) the second set, held out entirely, judged by a model trained on the whole first set (plus any feedback rows). It then says whether turning the filter on is
recommended: only when precision rose and recall did not fall on both. Light: one process, no parallel workers.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from animecheck import config, falsealarm as fa
from animecheck.checks.runner import run_all
from animecheck.eval.score import _hits, load_truth
from animecheck.io.cut_folder import load_cut


def build(out: Path, folders: list[Path]) -> None:
    lines: list[str] = []
    for folder in folders:
        cut = load_cut(folder)
        truth = load_truth(folder / "truth.json")
        cache: dict = {}
        flags = [f for f in run_all(cut).flags if f.confidence >= 0.5]
        lines.append(json.dumps({"kind": "cut", "cut": folder.name, "injected": len(truth.errors)}))
        for f in flags:
            hits = [i for i, t in enumerate(truth.errors) if _hits(f, t)]
            feats = fa.featurize(f.code, f.bbox, f.confidence, fa.crop_for_flag(cut, f, cache))
            lines.append(fa.Row(cut=folder.name, code=f.code, confidence=f.confidence, hits=hits, features=feats.tolist()).model_dump_json())
        print(f"{folder.name}: {len(flags)} flags", flush=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_rows(path: Path) -> tuple[list[fa.Row], dict[str, int]]:
    rows, injected = [], {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        if d.get("kind") == "cut":
            injected[d["cut"]] = d["injected"]
        else:
            rows.append(fa.Row(**d))
    return rows, injected


def fmt(s: dict[str, float]) -> str:
    return f"flags {int(s['flags'])}, false alarms {int(s['false_alarms'])}, found {int(s['found'])}/{int(s['injected'])}, precision {s['precision']:.4f}, recall {s['recall']:.4f}"


def cross_validate(rows: list[fa.Row], injected: dict[str, int], folds: int) -> np.ndarray:
    cuts = sorted(injected)
    fold_of = {c: i % folds for i, c in enumerate(cuts)}
    demote = np.zeros(len(rows), bool)
    for k in range(folds):
        train_rows = [r for r in rows if fold_of.get(r.cut, -1) != k]
        test_idx = [i for i, r in enumerate(rows) if fold_of.get(r.cut, -1) == k]
        if not test_idx or not [r for r in train_rows if r.confidence >= config.REPORT_MIN_CONFIDENCE]:
            continue
        model = fa.train_rows(train_rows)
        demote[test_idx] = fa.demote_mask(model, [rows[i] for i in test_idx])
    return demote


def report(first: Path, held: Path, feedback: Path | None, folds: int, save: Path | None) -> None:
    rows, inj = load_rows(first)
    prows, pinj = load_rows(held)
    off = fa.score_rows(rows, inj)
    on = fa.score_rows(rows, inj, cross_validate(rows, inj, folds))
    print(f"set 1, cross-validated over {folds} folds ({len(inj)} cuts)\n  filter off: {fmt(off)}\n  filter on : {fmt(on)}")
    train = list(rows)
    if feedback is not None:
        extra = fa.rows_from_feedback(feedback)
        print(f"feedback rows added to the training data: {len(extra)} ({sum(r.right for r in extra)} judged correct)")
        train += extra
    model = fa.train_rows(train)
    if save is not None:
        model.save(save)
    poff = fa.score_rows(prows, pinj)
    pon = fa.score_rows(prows, pinj, fa.demote_mask(model, prows))
    print(f"set 2, held out ({len(pinj)} cuts), model trained on set 1 (threshold {model.threshold:.3f})\n  filter off: {fmt(poff)}\n  filter on : {fmt(pon)}")
    better = lambda a, b: (b["precision"] > a["precision"]) and (b["recall"] >= a["recall"])  # noqa: E731
    verdict = better(off, on) and better(poff, pon)
    print("RECOMMEND turning the filter on" if verdict else "DO NOT recommend turning the filter on (precision did not rise with no recall loss on both sets)")


def main(argv: list[str]) -> None:
    cmd = argv[0]
    if cmd == "build":
        out = Path(argv[1])
        if "--evalset" in argv:
            root = Path(argv[argv.index("--evalset") + 1])
            folders = sorted(root.glob("*_broken"))
            if "--limit" in argv:
                folders = folders[: int(argv[argv.index("--limit") + 1])]
        else:
            from animecheck.synthetic.generate import GenerateParams, generate_cut
            from animecheck.synthetic.inject import inject_errors

            seeds = [int(s) for s in argv[argv.index("--production") + 1].split(",")]
            errors = int(argv[argv.index("--errors") + 1]) if "--errors" in argv else 12
            work = out.with_suffix("") .with_name(out.stem + "_cuts")
            work.mkdir(parents=True, exist_ok=True)
            folders = []
            for s in seeds:
                clean = generate_cut(work / f"p{s}", GenerateParams(seed=s, width=960, height=540, presets=["production"], frames=24))
                inject_errors(clean, work / f"p{s}_broken", n_errors=errors, seed=s + 6)
                folders.append(work / f"p{s}_broken")
        build(out, folders)
    else:
        feedback = Path(argv[argv.index("--feedback") + 1]) if "--feedback" in argv else None
        folds = int(argv[argv.index("--folds") + 1]) if "--folds" in argv else 5
        save = Path(argv[argv.index("--save") + 1]) if "--save" in argv else None
        report(Path(argv[1]), Path(argv[2]), feedback, folds, save)


if __name__ == "__main__":
    main(sys.argv[1:])
