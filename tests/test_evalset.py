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
        "cut_001", "cut_001_broken", "cut_002", "cut_002_broken", "cut_003", "cut_003_broken", "presets.json",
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


def test_presets_are_dealt_in_turn_and_recorded(tmp_path: Path) -> None:
    import json

    out = tmp_path / "set"
    make_evalset(out, seeds=4, errors=4, presets=["plain", "mixed_holds", "overlap_abc"], **SMALL)
    assert json.loads((out / "presets.json").read_text()) == {
        "cut_001": "plain", "cut_002": "mixed_holds", "cut_003": "overlap_abc", "cut_004": "plain",
    }
    assert load_cut(out / "cut_003").meta.layers == ["A", "B", "C"]


def test_a_cut_too_tight_for_its_errors_is_retried_with_another_injection_seed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from animecheck.synthetic import evalset as ev
    from animecheck.synthetic.inject import InjectionError

    calls: list[int] = []
    real = ev.inject_errors

    def flaky(src, out, n_errors, seed):  # type: ignore[no-untyped-def]
        calls.append(seed)
        if len(calls) == 1:
            Path(out).mkdir(parents=True)
            (Path(out) / "half.txt").write_text("partial")
            raise InjectionError("could not place a FLICKER error")
        return real(src, out, n_errors=n_errors, seed=seed)

    monkeypatch.setattr(ev, "inject_errors", flaky)
    messages: list[str] = []
    make_evalset(tmp_path / "set", seeds=1, errors=4, jobs=1, progress=messages.append, **SMALL)
    assert calls == [7, 1007] and "after 1 retries" in messages[0]
    assert not (tmp_path / "set" / "cut_001_broken" / "half.txt").exists()
