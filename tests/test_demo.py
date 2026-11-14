"""The demo set (demo/, built by scripts/build_demo.py) and ``animecheck serve --demo``."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
import sys
from typer.testing import CliRunner

from animecheck import cli
from animecheck.checks.runner import run_all
from animecheck.config import REPORT_MIN_CONFIDENCE
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.truth import load_truth
from animecheck.web import app as webapp
from animecheck.web.app import create_app, demo_closed

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"

# The one flag of each kind the flagged demo cut must produce, and nothing else (code, layer, drawing).
EXPECTED = {
    ("WRONG_COLOR", "A", "0005"), ("MISSED_PAINT", "A", "0006"), ("DUST", "A", "0007"), ("FRAME_ORDER", "A", "0001"),
    ("FLICKER", "A", "0006"), ("WRONG_LAYER", "A", "0007"), ("TRACE_LEFT", "A", "0006"), ("LINE_GAP", "A", "0003"),
    ("REGISTRATION", "A", "0005"),
}


def build_script():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("build_demo", ROOT / "scripts" / "build_demo.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def reports():  # type: ignore[no-untyped-def]
    before = tree(DEMO)
    out = {name: run_all(load_cut(DEMO / name)) for name in ("cut_pass", "cut_flagged")}
    assert tree(DEMO) == before, "checking the demo must not change it"
    return out


def test_the_demo_is_small_and_has_both_cuts() -> None:
    files = [p for p in DEMO.rglob("*") if p.is_file()]
    assert (DEMO / "cut_pass" / "cut.json").is_file() and (DEMO / "cut_flagged" / "cut.json").is_file()
    assert sum(p.stat().st_size for p in files) < 4_000_000 and max(p.stat().st_size for p in files) < 600_000


@pytest.mark.skipif(sys.platform != "darwin", reason="the committed demo pins the PNG bytes of the Mac that built it; other platforms encode them differently")
def test_a_fresh_build_is_identical_to_the_committed_demo(tmp_path: Path) -> None:
    build_script().build(tmp_path / "demo")
    assert tree(tmp_path / "demo") == tree(DEMO)


def test_the_clean_demo_cut_passes_with_zero_flags(reports) -> None:  # type: ignore[no-untyped-def]
    assert [f for f in reports["cut_pass"].flags if f.confidence >= REPORT_MIN_CONFIDENCE] == []
    assert reports["cut_pass"].flags == []  # not even a low-confidence one
    assert load_truth(DEMO / "cut_pass" / "truth.json").errors == []


def test_the_flagged_demo_cut_has_exactly_one_clear_flag_of_each_kind(reports) -> None:  # type: ignore[no-untyped-def]
    flags = reports["cut_flagged"].flags
    assert {(f.code, f.layer, f.drawing) for f in flags} == EXPECTED and len(flags) == 9  # one each: no flood of DUST
    assert all(f.confidence >= (0.75 if f.code == "MISSED_PAINT" else 0.85) for f in flags)  # see MIN_CONFIDENCE_BY_CODE in build_demo.py
    truth = load_truth(DEMO / "cut_flagged" / "truth.json")
    assert sorted(e.code for e in truth.errors) == sorted(f.code for f in flags)


def test_the_demo_is_a_production_preset_character_with_two_shadow_levels_and_highlights() -> None:
    palette = json.loads((DEMO / "cut_pass" / "palette.json").read_text(encoding="utf-8"))
    names = {p["name"] for p in palette["parts"]}
    assert {"a_skin_face", "a_hair_back", "a_iris", "a_skirt", "a_blazer", "a_shoe"} <= names and len(names) >= 30
    for plane in ("line", "paint", "shadow", "shadow2", "highlight"):
        assert (DEMO / "cut_pass" / plane / "A_0001.png").is_file(), plane
    from PIL import Image
    import numpy as np

    alpha = np.array(Image.open(DEMO / "cut_pass" / "line" / "A_0001.png").convert("RGBA"))[..., 3]
    assert ((alpha > 0) & (alpha < 255)).sum() > 1000, "aa_lines: line edges fade instead of cutting off"


def test_the_demo_opens_in_japanese_with_a_button_to_the_passing_cut() -> None:
    app = create_app(token="t", demo=DEMO / "cut_flagged", demo_alt=DEMO / "cut_pass")
    page = next(r for r in app.routes if r.path == "/").endpoint()  # type: ignore[attr-defined]
    assert 'const DEMO = ' + json.dumps(str(DEMO / "cut_flagged")) in page.replace("\\/", "/") and "cut_pass" in page.split("const DEMO_ALT")[1][:200]
    assert 'let lang = "ja";' in page and "合格のカットを見る" in page and 'noflags:"合格"' in page
    plain = next(r for r in create_app(token="t").routes if r.path == "/").endpoint()  # type: ignore[attr-defined]
    assert 'const DEMO_ALT = "";' in plain


def test_serve_demo_refuses_both_flags_and_missing_demo_cuts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    both = runner.invoke(cli.app, ["serve", "--demo", "--demo-cut", str(DEMO / "cut_pass"), "--no-open"])
    assert both.exit_code == 1 and "not both" in both.output
    monkeypatch.setattr(cli, "DEMO_FOLDER", tmp_path / "nothing")
    missing = runner.invoke(cli.app, ["serve", "--demo", "--no-open"])
    assert missing.exit_code == 1 and "build_demo.py" in missing.output
    assert "--demo" in runner.invoke(cli.app, ["serve", "--help"]).output


def test_a_closed_demo_page_stops_the_server_but_a_reload_does_not() -> None:
    app = create_app(token="t", demo=DEMO / "cut_flagged")
    handler = {r.path: r.endpoint for r in app.routes if hasattr(r, "endpoint")}
    assert not demo_closed(app)
    handler["/api/bye"]()
    assert not demo_closed(app, grace=60)  # just said bye: still inside the grace period
    assert demo_closed(app, grace=-1)
    handler["/api/ping"]()  # the reloaded page pings again
    assert not demo_closed(app, grace=-1)
    assert webapp.CLOSE_GRACE_SECONDS >= 3


def test_the_demo_mistakes_are_apart_and_fix_has_dust_to_remove(tmp_path: Path) -> None:
    from animecheck.fixes.apply import fix_cut

    flags = [f for f in load_report_flags() if f.bbox and f.code != "REGISTRATION"]  # a whole-drawing shift has a figure-sized box
    for i, a in enumerate(flags):
        for b in flags[i + 1:]:
            if (a.layer, a.drawing) == (b.layer, b.drawing):
                ax, ay, aw, ah = a.bbox
                bx, by, bw, bh = b.bbox
                assert ax + aw < bx or bx + bw < ax or ay + ah < by or by + bh < ay, (a.code, b.code, "overlap on one drawing")
    log = fix_cut(DEMO / "cut_flagged", tmp_path / "fixed")
    assert any(x.code == "DUST" for x in log.fixes), "the demo's Fix button must have something to do"


def load_report_flags():  # type: ignore[no-untyped-def]
    from animecheck.checks.runner import run_all
    from animecheck.io.cut_folder import load_cut

    return run_all(load_cut(DEMO / "cut_flagged")).flags
