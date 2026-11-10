"""make-evalset tests (SPEC.md Section 10 needs 10 cuts, 20 errors each)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck.cli import app
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.evalset import make_evalset
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors
from animecheck.synthetic.truth import load_truth

SMALL = dict(width=640, height=360, drawings=6)


@pytest.fixture(scope="module")
def evalset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("evalset") / "evalset"
    pairs = make_evalset(out, seeds=3, errors=8, **SMALL)
    assert len(pairs) == 3
    return out


def test_layout_and_truth(evalset: Path) -> None:
    assert sorted(p.name for p in evalset.iterdir()) == [
        "cut_001", "cut_001_broken", "cut_002", "cut_002_broken", "cut_003", "cut_003_broken",
    ]
    for i in (1, 2, 3):
        clean, broken = evalset / f"cut_{i:03d}", evalset / f"cut_{i:03d}_broken"
        assert load_cut(clean).meta.cut_id == f"{i:03d}" == load_cut(broken).meta.cut_id
        assert load_truth(clean / "truth.json").errors == []
        assert len(load_truth(broken / "truth.json").errors) == 8


def test_cuts_differ_by_seed(evalset: Path) -> None:
    def digest(p: Path) -> str:
        return hashlib.sha256(b"".join(f.read_bytes() for f in sorted((p / "line").glob("*.png")))).hexdigest()

    assert len({digest(evalset / f"cut_{i:03d}") for i in (1, 2, 3)}) == 3


def test_cut_one_matches_generate_seed1_inject_seed7(evalset: Path, tmp_path: Path) -> None:
    clean = generate_cut(tmp_path / "cut_001", GenerateParams(seed=1, **SMALL))
    inject_errors(clean, tmp_path / "cut_001_broken", n_errors=8, seed=7)
    assert load_truth(tmp_path / "cut_001_broken" / "truth.json") == load_truth(evalset / "cut_001_broken" / "truth.json")


def test_refuses_non_empty_output(evalset: Path) -> None:
    with pytest.raises(FileExistsError):
        make_evalset(evalset, seeds=1, errors=2, **SMALL)


def test_cli_make_evalset(tmp_path: Path) -> None:
    out = tmp_path / "set"
    res = CliRunner().invoke(app, ["make-evalset", "--seeds", "2", "--errors", "8", "--out", str(out),
                                   "--width", "640", "--height", "360", "--drawings", "6"])
    assert res.exit_code == 0, res.output
    assert "Wrote 2 clean cuts and 2 broken cuts" in res.output
    assert len(list(out.glob("cut_*_broken"))) == 2
    assert CliRunner().invoke(app, ["make-evalset", "--out", str(out)]).exit_code == 1
