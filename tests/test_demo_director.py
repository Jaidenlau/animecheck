"""The demo director (scripts/demo_director.py): the parts that can be tested without a browser. The recording itself was watched frame by frame by hand."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "demo_director.py"


@pytest.fixture(scope="module")
def director():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("demo_director", SCRIPT)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules["demo_director"] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def test_the_footage_is_one_parameter_and_nothing_is_hard_coded() -> None:
    src = SCRIPT.read_text(encoding="utf-8")
    for needle in ("demon", "slayer", "jjk", "black_clover", "trailer"):
        assert needle not in src.lower(), needle
    res = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
    assert res.returncode != 0 and "--source" in res.stderr  # a required argument, not a default clip
    assert '"--source"' in src and "required=True" in src


def test_only_the_slow_real_waits_are_sped_up_and_each_to_about_six_seconds(director) -> None:  # type: ignore[no-untyped-def]
    marks = {"check_start": 6.3, "check_end": 22.8, "verify_start": 80.0, "verify_end": 104.0, "review_start": 25.0}
    segs = director.speedups(marks)
    assert [(round(s, 1), round(e, 1)) for s, e, _ in segs] == [(7.5, 22.4), (81.2, 103.6)]
    assert all(abs((e - s) / k - 5.0) < 2.0 or abs((e - s) / k - 5.5) < 2.5 for s, e, k in segs)
    assert director.speedups({"check_start": 1.0, "check_end": 5.0}) == [], "a short wait is left alone"
    assert director.speedups({}) == []


def test_the_filter_graph_cuts_at_the_sped_up_stretches_and_joins_everything_in_order(director) -> None:  # type: ignore[no-untyped-def]
    flt = director.filter_for([(7.5, 22.4, 2.5), (81.2, 103.6, 4.0)])
    assert flt.count("trim=") == 5 and "concat=n=5:v=1:a=0" in flt and flt.endswith("fps=60,format=yuv420p[out]")
    assert "setpts=(PTS-STARTPTS)/2.500" in flt and "setpts=(PTS-STARTPTS)/4.000" in flt and "trim=start=103.600," in flt
    assert director.filter_for([]).count("trim=") == 1 and "concat=n=1" in director.filter_for([])


def test_the_injected_page_helpers_are_defined_before_the_document_exists(director) -> None:  # type: ignore[no-untyped-def]
    js = director.INIT
    for needle in ("window.__cap", "window.__chip", "window.__key", "window.__cam", "DOMContentLoaded", "mousedown", "isConnected"):
        assert needle in js, needle
    assert "document.documentElement.appendChild(css)" not in js, "building at document start fails: elements are created lazily"


def test_the_director_says_what_it_adds_that_is_not_the_app(director) -> None:  # type: ignore[no-untyped-def]
    assert "cursor" in director.__doc__ and "drag ghost" in director.__doc__ and "captions" in director.__doc__ and "sped up" in director.__doc__
    assert "sound effects" in director.__doc__ and "camera" in director.__doc__ and "60 fps" in director.__doc__


def test_a_time_in_the_recording_maps_to_the_final_video_through_the_speedups(director) -> None:  # type: ignore[no-untyped-def]
    segs = [(10.0, 30.0, 4.0)]
    assert director.retime(5.0, segs) == 5.0
    assert director.retime(20.0, segs) == pytest.approx(10.0 + 10.0 / 4.0)
    assert director.retime(40.0, segs) == pytest.approx(10.0 + 5.0 + 10.0)
    assert director.retime(7.0, []) == 7.0


def test_a_scan_wait_is_sped_up_like_the_check_and_the_verification(director) -> None:  # type: ignore[no-untyped-def]
    segs = director.speedups({"scan_start": 5.0, "scan_end": 41.0, "verify_start": 80.0, "verify_end": 84.0})
    assert [(round(s, 1), round(e, 1)) for s, e, _ in segs] == [(6.2, 40.6)]


# -- the synthesised sound effects ---------------------------------------------------------------------------------------
def test_sound_effects_are_synthesised_deterministic_and_in_the_right_place() -> None:
    import importlib.util as iu

    import numpy as np

    spec = iu.spec_from_file_location("demo_sfx", ROOT / "scripts" / "demo_sfx.py")
    sfx = iu.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(sfx)  # type: ignore[union-attr]
    ev = [{"t": 0.5, "kind": k} for k in sfx.KINDS]
    a, b = sfx.render(ev, 4.0), sfx.render(ev, 4.0)
    assert np.array_equal(a, b) and len(a) == 4 * sfx.SR and float(np.abs(a).max()) <= 0.9
    assert float(np.abs(a[: int(0.45 * sfx.SR)]).max()) == 0.0, "nothing before the first event"
    assert float(np.abs(a[int(0.5 * sfx.SR) : int(0.7 * sfx.SR)]).max()) > 0.05
