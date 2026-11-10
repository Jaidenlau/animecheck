"""7.7 registration: jump-and-jump-back on the figure's position track."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from animecheck.checks.registration import RegistrationCheck, line_shift
from animecheck.io.cut_folder import load_cut
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import _shift
from tests.fixtures.builder import LINE, PALETTE

W, H = 200, 120


def figure(ox: float, oy: float) -> np.ndarray:
    """An asymmetric line drawing (ring, box, diagonal) with its origin at (ox, oy)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = (*LINE, 255)
    x, y = round(ox), round(oy)
    d.ellipse((x, y, x + 30, y + 30), outline=c, width=3)
    d.rectangle((x + 6, y + 36, x + 40, y + 70), outline=c, width=3)
    d.line((x + 40, y + 36, x + 62, y + 12), fill=c, width=3)
    d.line((x - 8, y + 50, x + 6, y + 44), fill=c, width=3)
    return np.asarray(img).copy()


def make(tmp: Path, positions: list[tuple[float, float]], numbers: list[str] | None = None,
         sheet: list[str] | None = None) -> Path:
    numbers = numbers or [f"{i + 1:04d}" for i in range(len(positions))]
    root = tmp / "c"
    (root / "line").mkdir(parents=True)
    for n, (x, y) in zip(numbers, positions):
        Image.fromarray(figure(x, y), "RGBA").save(root / "line" / f"A_{n}.png")
    shown = sheet or numbers
    (root / "timesheet.csv").write_text("frame,A\n" + "".join(f"{i + 1},{n}\n" for i, n in enumerate(shown)), encoding="utf-8")
    (root / "palette.json").write_text(json.dumps(PALETTE), encoding="utf-8")
    (root / "cut.json").write_text(json.dumps({"cut_id": "t", "width": W, "height": H, "fps": 24, "layers": ["A"],
                                               "shadow_on_paint_layer": False}), encoding="utf-8")
    return root


def accelerating(n: int = 9) -> list[tuple[float, float]]:
    return [(10 + 3 * k + 0.5 * k * k, 20 + 8 * math.sin(0.7 * k)) for k in range(n)]


def run(root: Path):
    return RegistrationCheck().run(load_cut(root))


def test_estimated_shift_has_the_right_sign_and_size(tmp_path: Path) -> None:
    cut = load_cut(make(tmp_path, [(20, 20), (27, 16)]))
    dx, dy = line_shift(cut, "A", "0001", "0002")  # type: ignore[misc]
    assert abs(dx - 7) < 0.6 and abs(dy + 4) < 0.6


def test_smooth_acceleration_and_direction_reversal_have_zero_flags(tmp_path: Path) -> None:
    assert run(make(tmp_path, accelerating())) == []
    sway = [(60 + 25 * math.sin(0.8 * k), 20 + 6 * math.sin(1.6 * k)) for k in range(10)]
    assert run(make(tmp_path / "x", sway)) == []


def test_one_shifted_drawing_is_flagged_with_the_right_drawing(tmp_path: Path) -> None:
    pos = accelerating()
    pos[4] = (pos[4][0] + 8, pos[4][1] - 6)
    (flag,) = run(make(tmp_path, pos))
    assert (flag.code, flag.layer, flag.drawing, flag.frames) == ("REGISTRATION", "A", "0005", [5])
    assert (flag.confidence, flag.severity) == (0.85, "high")
    x, y, w, h = flag.bbox
    assert x >= 0 and y >= 0 and x + w <= W and y + h <= H
    assert "A_0005" in flag.message_en and "A_0005" in flag.message_ja and flag.expected
    m = re.search(r"x ([+-]\d+), y ([+-]\d+)", flag.found)
    assert m, flag.found
    assert abs(int(m.group(1)) - 8) <= 2 and abs(int(m.group(2)) + 6) <= 2  # the injected shift, within rounding


def test_shift_under_3px_is_not_flagged(tmp_path: Path) -> None:
    pos = accelerating()
    pos[4] = (pos[4][0] + 2, pos[4][1] + 1)
    assert run(make(tmp_path, pos)) == []


def test_a_move_that_stays_is_ordinary_animation_not_a_jump_back(tmp_path: Path) -> None:
    pos = accelerating()
    pos = pos[:5] + [(x + 12, y + 5) for x, y in pos[5:]]
    assert run(make(tmp_path, pos)) == []


def test_a_blip_at_the_second_drawing_is_never_blamed_on_a_neighbour(tmp_path: Path) -> None:
    pos = accelerating()
    pos[1] = (pos[1][0] + 9, pos[1][1] + 5)
    assert run(make(tmp_path, pos)) == []  # one-sided fit: not judged, and no off-by-one blame


def test_fewer_than_five_drawings_are_not_judged(tmp_path: Path) -> None:
    pos = accelerating(4)
    pos[2] = (pos[2][0] + 10, pos[2][1])
    assert run(make(tmp_path, pos)) == []


def test_a_swapped_sheet_is_not_a_registration_error(tmp_path: Path) -> None:
    numbers = [f"{i + 1:04d}" for i in range(9)]
    sheet = numbers[:3] + [numbers[4], numbers[3]] + numbers[5:]  # 0004 and 0005 swapped on the sheet
    assert run(make(tmp_path, accelerating(), sheet=sheet)) == []  # 7.6's finding, not this check's


def test_a_missing_drawing_is_only_a_longer_step(tmp_path: Path) -> None:
    pos = accelerating(10)
    keep = [i for i in range(10) if i != 5]
    numbers = [f"{i + 1:04d}" for i in keep]
    assert run(make(tmp_path, [pos[i] for i in keep], numbers=numbers)) == []


def test_a_bouncing_axis_is_not_judged_but_the_smooth_axis_still_is(tmp_path: Path) -> None:
    bounce = [(20 + 14 * k, 8 + 40 * abs(math.sin(1.1 * k))) for k in range(9)]  # x linear, y kinks
    assert run(make(tmp_path, bounce)) == []
    bounce[4] = (bounce[4][0] + 9, bounce[4][1])
    (flag,) = run(make(tmp_path / "b", bounce))
    assert flag.drawing == "0005" and "x +9" in flag.message_en and "y" not in flag.message_en.split("(")[1]


def test_blank_line_layers_are_skipped_without_flags(tmp_path: Path) -> None:
    root = make(tmp_path, accelerating())
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(root / "line" / "A_0005.png")
    assert run(root) == []


def test_clean_generated_cuts_have_zero_flags(tmp_path: Path) -> None:
    for seed in (1, 2, 3):
        cut = load_cut(generate_cut(tmp_path / f"cut_{seed}", GenerateParams(seed=seed, width=960, height=540)))
        assert RegistrationCheck().run(cut) == [], seed


def test_a_shifted_drawing_in_a_generated_cut_is_found(tmp_path: Path) -> None:
    root = generate_cut(tmp_path / "cut_001", GenerateParams(seed=1, width=960, height=540))
    path = root / "line" / "A_0006.png"
    arr = np.asarray(Image.open(path).convert("RGBA")).copy()
    Image.fromarray(_shift(arr, 9, -6), "RGBA").save(path)
    flags = RegistrationCheck().run(load_cut(root))
    assert [(f.layer, f.drawing) for f in flags] == [("A", "0006")]
