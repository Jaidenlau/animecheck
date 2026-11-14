"""Demo v4 (tools/demo_v4): the parts that can be tested without a browser: the duplicate-frame plant, the scene's virtual clock, the effect kinds, the tools' honesty notes."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import numpy as np

from animecheck.video.demo_plant import Recipe, _truth, apply_recipe

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools" / "demo_v4"


def test_a_planted_duplicate_is_one_frame_longer_and_the_truth_shifts_what_comes_after() -> None:
    a, b = np.full((8, 8, 3), 10, np.uint8), np.full((8, 8, 3), 20, np.uint8)
    out = apply_recipe(Recipe(kind="dup", first=10, n=2, box=(0, 0, 8, 8)), [a, b])
    assert len(out) == 3 and np.array_equal(out[2], out[1]), "the picture's last frame once more"
    plan = [Recipe(kind="dup", first=10, n=2, box=(0, 0, 8, 8)), Recipe(kind="jitter", first=30, n=1, box=(1, 1, 4, 4), dx=3, dy=0)]
    t = _truth(plan)
    assert t.errors[0].code == "FRAME_DUP_DROP" and t.errors[0].frames == [10, 11, 12] and t.errors[0].bbox is None
    assert t.errors[1].frames == [31], "a frame inserted before it moves it up by one in the planted clip"


def test_the_scene_is_a_pure_function_of_time_so_the_render_is_deterministic() -> None:
    html = (TOOLS / "scene.html").read_text(encoding="utf-8")
    assert "window.__render=render" in html and "window.__sfx=SFX" in html and "window.__duration" in html
    for banned in ("setTimeout", "setInterval", "requestAnimationFrame", "@keyframes", "animation:", "transition:", "Date.now", "performance.now", "Math.random", "fetch(", "http://", "https://"):
        assert banned not in html, banned


def test_the_render_driver_steps_a_virtual_clock_at_60_fps_and_never_uses_the_footage_audio() -> None:
    src = (TOOLS / "render.py").read_text(encoding="utf-8")
    assert "FPS = 60" in src and "window.__render" in src and "-framerate" in src
    assert "never used" in src and "sfx.wav" in src
    assert "import animecheck" not in src and "from animecheck" not in src, "a tool: it needs no part of the app"


def test_the_prepare_step_uses_the_apps_own_checks_and_writes_outside_the_repository() -> None:
    src = (TOOLS / "prepare.py").read_text(encoding="utf-8")
    for needle in ("check_video", "verify_video", "deltaE_ciede2000", "phaseCorrelate", "calcOpticalFlowFarneback"):
        assert needle in src, needle
    assert "never in the repository" in src


def test_the_new_effect_kinds_exist_and_are_deterministic() -> None:
    spec = importlib.util.spec_from_file_location("demo_sfx", ROOT / "scripts" / "demo_sfx.py")
    sfx = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(sfx)  # type: ignore[union-attr]
    assert {"hit", "riser", "count"} <= set(sfx.KINDS)
    ev = [{"t": 0.2, "kind": k} for k in ("hit", "riser", "count")]
    assert np.array_equal(sfx.render(ev, 2.5), sfx.render(ev, 2.5))
    assert float(np.abs(sfx.render([{"t": 0.0, "kind": "hit"}], 1.5)[: int(0.1 * sfx.SR)]).max()) > 0.2, "an impact is loud at once"


def test_the_story_asks_for_every_kind_of_catch() -> None:
    html = (TOOLS / "scene.html").read_text(encoding="utf-8")
    order = re.search(r"const ORDER=\[(.*?)\]", html).group(1)  # type: ignore[union-attr]
    for code in ("COLOR_POP", "ELEMENT_DROP", "JITTER", "FRAME_DUP_DROP", "BLANK_FRAME"):
        assert code in order, code
    for word in ("この1コマ、", "見逃していませんか？", "全フレームを自動チェック", "前後のコマと比較して判定", "リテイク表を自動作成", "合格", "全フレーム、納品前に合格へ。"):
        assert word in html, word
