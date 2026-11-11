"""animecheck import: a studio delivery folder -> our cut folder (PSD adapter + XDTS + colour model)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck.checks.runner import run_all
from animecheck.cli import app
from animecheck.io.cut_folder import load_cut, read_rgba
from animecheck.synthetic.generate import GenerateParams, generate_cut
from tests.fixtures.delivery import write_delivery

pytest.importorskip("psd_tools")


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("c") / "cut_001", GenerateParams(seed=2, width=640, height=360, drawings=6))


def tree_digest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def run(*args: str, input: str | None = None):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(app, ["import", *args], input=input)


def test_round_trip_through_psd_and_xdts_gives_zero_flags(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "delivery")
    before = tree_digest(src)
    out = tmp_path / "cut"
    res = run(str(src), "--out", str(out), "--studio-profile", str(src / "studio_profile.json"))
    assert res.exit_code == 0, res.output
    assert tree_digest(src) == before, "the delivery folder must never be modified"

    cut, original = load_cut(out), load_cut(clean)
    assert cut.timesheet == original.timesheet
    assert (cut.meta.width, cut.meta.height, cut.meta.layers, cut.meta.cut_id) == (640, 360, ["A", "B"], "001")
    assert cut.palette == original.palette
    for kind in ("line", "paint", "shadow"):
        for p in sorted((clean / kind).glob("*.png")):
            a, b = read_rgba(p), read_rgba(out / kind / p.name)
            assert (a[..., 3] == b[..., 3]).all() and (a[a[..., 3] > 0] == b[a[..., 3] > 0]).all()
    assert run_all(cut).flags == [], "a clean cut must stay clean after the PSD + XDTS round trip"


def test_profile_defaults_to_the_one_in_the_delivery_folder(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "d")
    res = run(str(src), "--out", str(tmp_path / "cut"))
    assert res.exit_code == 0, res.output


def test_colour_model_from_an_image_with_named_parts(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "d", palette="image")
    out = tmp_path / "cut"
    res = run(str(src), "--out", str(out), "--palette-image", str(src / "model.png"), "--character", "Hero A",
              "--parts", "skin=肌,hair=髪,shirt=シャツ,ball=ボール", "--line-color", "20,15,15")
    assert res.exit_code == 0, res.output
    assert load_cut(out).palette == load_cut(clean).palette
    assert run_all(load_cut(out)).flags == []


def test_colour_model_image_can_be_named_interactively(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "d", palette="image")
    answers = "Hero A\nskin\n肌\nhair\n髪\nshirt\nシャツ\nball\nボール\n20,15,15\n"
    res = run(str(src), "--out", str(tmp_path / "cut"), "--palette-image", str(src / "model.png"), input=answers)
    assert res.exit_code == 0, res.output
    assert load_cut(tmp_path / "cut").palette == load_cut(clean).palette


def test_no_colour_model_is_an_error_that_says_what_to_pass(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "d", palette="none")
    res = run(str(src), "--out", str(tmp_path / "cut"))
    assert res.exit_code == 1 and "palette" in res.output.lower() and "Traceback" not in res.output
    assert not (tmp_path / "cut").exists(), "a failed import leaves nothing behind"


def test_refuses_to_write_into_a_non_empty_folder(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "d")
    out = tmp_path / "cut"
    out.mkdir()
    (out / "keep.txt").write_text("x")
    res = run(str(src), "--out", str(out))
    assert res.exit_code == 1 and (out / "keep.txt").read_text() == "x" and not (out / "cut.json").exists()


def test_a_timesheet_csv_can_stand_in_for_the_xdts(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "d")
    next(src.glob("*.xdts")).unlink()
    (src / "timesheet.csv").write_text((clean / "timesheet.csv").read_text(encoding="utf-8"), encoding="utf-8")
    res = run(str(src), "--out", str(tmp_path / "cut"))
    assert res.exit_code == 0, res.output
    assert load_cut(tmp_path / "cut").timesheet == load_cut(clean).timesheet


def test_a_delivery_without_shadow_layers_skips_the_wrong_layer_check(clean: Path, tmp_path: Path) -> None:
    src = write_delivery(clean, tmp_path / "d")
    prof = json.loads((src / "studio_profile.json").read_text(encoding="utf-8"))
    prof["rules"] = [r for r in prof["rules"] if r["kind"] != "shadow"]
    prof["ignore"].append("^(影|shadow)$")
    (src / "studio_profile.json").write_text(json.dumps(prof, ensure_ascii=False), encoding="utf-8")
    res = run(str(src), "--out", str(tmp_path / "cut"))
    assert res.exit_code == 0, res.output
    assert load_cut(tmp_path / "cut").meta.shadow_on_paint_layer is True
