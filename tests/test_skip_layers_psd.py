"""The PSD adapter and the importer apply the same not-checked list, and record what they leave out."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("psd_tools")

from animecheck.checks.runner import run_all  # noqa: E402
from animecheck.io.adapters.psd import StudioProfile, convert_psds, read_psd  # noqa: E402
from animecheck.io.cut_folder import load_cut, read_rgba  # noqa: E402
from animecheck.report.html import render_html  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from tests.fixtures.delivery import write_delivery  # noqa: E402
from tests.fixtures.psd_builder import G, L, build_psd, rect  # noqa: E402

W, H = 120, 90
LINE, SKIN, EFFECT = (20, 15, 15), (255, 220, 190), (123, 77, 201)
RULES = [{"match": "^(線|line)$", "kind": "line"}, {"match": "^(塗り|paint)$", "kind": "paint"}]
PROFILE = StudioProfile(rules=RULES, ignore=["^(メモ|memo)$"])


def psd(tmp: Path, name: str, items: list) -> Path:  # type: ignore[no-untyped-def]
    path = tmp / name
    path.write_bytes(build_psd(W, H, items))
    return path


def art() -> list:
    return [L("塗り", rect(W, H, (12, 12, 58, 58), SKIN)), L("線", rect(W, H, (10, 10, 60, 60), LINE))]


def test_effect_and_background_layers_are_recorded_and_never_imported(tmp_path: Path) -> None:
    items = [L("特効", rect(W, H, (0, 0, W, H), EFFECT)), L("BG", rect(W, H, (0, 0, W, H), EFFECT)),
             L("エフェクト01", rect(W, H, (0, 0, 40, 40), EFFECT)), L("fx", rect(W, H, (0, 0, 9, 9), EFFECT), visible=False),
             L("メモ", rect(W, H, (0, 0, 4, 4), EFFECT)), *art()]
    d = read_psd(psd(tmp_path, "A_1.psd", items), PROFILE)
    assert sorted(d.skipped) == [("BG", "BG"), ("エフェクト01", "エフェクト"), ("特効", "特効")]
    assert sorted(d.planes["A"]) == ["line", "paint"]
    painted = {tuple(int(v) for v in c[:3]) for c in np.unique(d.planes["A"]["paint"].reshape(-1, 4), axis=0) if c[3] > 0}
    assert painted == {SKIN}, "the effect layers' pixels must not reach the paint plane"
    assert any("特効" in n and "not checked" in n for n in d.notes), "each skipped layer is also noted"
    assert not any(name == "fx" for name, _ in d.skipped), "a hidden layer is just hidden, not a skipped one"
    assert not any(name == "メモ" for name, _ in d.skipped), "the profile's own ignore patterns come first"


def test_a_profile_can_replace_or_empty_the_list(tmp_path: Path) -> None:
    items = [L("特効", rect(W, H, (0, 0, 30, 30), EFFECT)), L("雲", rect(W, H, (0, 0, 30, 30), EFFECT)), *art()]
    custom = read_psd(psd(tmp_path, "A_1.psd", items), StudioProfile(rules=RULES, skip_layers=["雲"]))
    assert custom.skipped == [("雲", "雲")] and any("特効" in n and "matches no rule" in n for n in custom.notes)
    empty = read_psd(psd(tmp_path, "A_2.psd", items), StudioProfile(rules=RULES, skip_layers=[]))
    assert empty.skipped == [], "an empty list skips nothing"


def test_a_group_name_counts_when_layers_are_matched_by_path(tmp_path: Path) -> None:
    profile = StudioProfile(file_pattern=r"^(?P<number>\d{1,4})$", match_on="path", rules=[
        {"match": r"^(?P<cel>[A-Z])/線$", "kind": "line"}, {"match": r"^(?P<cel>[A-Z])/塗り$", "kind": "paint"}])
    items = [G("特効", [L("線", rect(W, H, (0, 0, 50, 50), EFFECT)), L("塗り", rect(W, H, (0, 0, 50, 50), EFFECT))]),
             G("A", [L("線", rect(W, H, (10, 10, 60, 60), LINE)), L("塗り", rect(W, H, (12, 12, 58, 58), SKIN))])]
    d = read_psd(psd(tmp_path, "0003.psd", items), profile)
    assert sorted(d.planes) == ["A"] and sorted(d.skipped) == [("特効/塗り", "特効"), ("特効/線", "特効")]


def test_converting_several_drawings_lists_each_skipped_layer_once(tmp_path: Path) -> None:
    paths = [psd(tmp_path, f"A_{n}.psd", [L("特効", rect(W, H, (0, 0, 30, 30), EFFECT)), *art()]) for n in (1, 2, 3)]
    result = convert_psds(paths, PROFILE, tmp_path / "out")
    assert result.skipped_layers == [("特効", "特効")]


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate_cut(tmp_path_factory.mktemp("c") / "cut_001", GenerateParams(seed=2, width=640, height=360, drawings=6))


def test_import_writes_the_skipped_layers_into_cut_json_and_the_report_lists_them(clean: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from animecheck.cli import app

    src = write_delivery(clean, tmp_path / "delivery", extra_layers=("特効", "BG"))
    out = tmp_path / "cut"
    res = CliRunner().invoke(app, ["import", str(src), "--out", str(out), "--studio-profile", str(src / "studio_profile.json")])
    assert res.exit_code == 0, res.output
    meta = json.loads((out / "cut.json").read_text(encoding="utf-8"))
    assert sorted((n["name"], n["pattern"]) for n in meta["skipped_layers"]) == [("BG", "BG"), ("特効", "特効")]
    assert meta["skip_layers"] is None, "no list in the profile: the default in config.py applies"
    cut = load_cut(out)
    report = run_all(cut)
    assert report.flags == [], "the effect layers were not imported, so a clean cut stays clean"
    assert sorted((s.name, s.layer, s.source) for s in report.skipped_layers) == [("BG", None, "import"), ("特効", None, "import")]
    s = next(x for x in report.skipped_layers if x.name == "特効")
    assert "取り込まず" in s.reason_ja and "not imported" in s.reason_en
    page = render_html(cut, report)
    assert "未検査レイヤー" in page and "Not checked" in page and "特効" in page and "BG" in page
    for kind in ("line", "paint", "shadow"):
        for p in sorted((out / kind).glob("*.png")):
            px = read_rgba(p)
            assert not ((px[..., :3] == EFFECT).all(axis=2) & (px[..., 3] > 0)).any(), f"effect pixels reached {p.name}"


def test_import_carries_the_studios_own_list_into_cut_json(clean: Path, tmp_path: Path) -> None:
    from animecheck.io.importer import import_delivery

    src = write_delivery(clean, tmp_path / "delivery", extra_layers=("雲", "特効"))
    profile_path = src / "studio_profile.json"
    doc = json.loads(profile_path.read_text(encoding="utf-8"))
    doc["skip_layers"] = ["雲"]
    profile_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    from animecheck.io.adapters.psd import load_profile

    result = import_delivery(src, tmp_path / "cut", profile=load_profile(profile_path), palette=load_cut(clean).palette)
    meta = json.loads((result.out / "cut.json").read_text(encoding="utf-8"))
    assert meta["skip_layers"] == ["雲"] and [(n["name"], n["pattern"]) for n in meta["skipped_layers"]] == [("雲", "雲")]


def test_the_example_profile_carries_the_default_list() -> None:
    from animecheck import config

    example = json.loads((Path(__file__).resolve().parent.parent / "examples" / "studio_profile.json").read_text(encoding="utf-8"))
    assert tuple(example["skip_layers"]) == config.SKIP_LAYER_NAMES
